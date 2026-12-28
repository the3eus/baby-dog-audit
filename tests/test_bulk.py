"""Conferência em massa: vários arquivos de cada sistema, sem interface."""

from __future__ import annotations

import hashlib
import io
from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from babydog_audit.bulk import (
    ControlResult,
    FileStatus,
    LayoutConfig,
    PlanFilter,
    group_layouts,
    load_layouts,
    prepare_batch,
    read_files,
    run_batch,
    save_layout,
    suggest_plan_filter,
)
from babydog_audit.bulk.demo import run_pdf_demo
from babydog_audit.bulk.files import guess_source
from babydog_audit.bulk.layout import layout_signature, profile_for, suggest_audit_type, suggest_columns
from babydog_audit.bulk.period import Interval, compare_periods, file_period
from babydog_audit.domain.enums import AuditType, DivergenceType, Source
from babydog_audit.engine import AuditRules
from babydog_audit.importers import readers
from babydog_audit.importers.mapping import ColumnMapping
from babydog_audit.importers.pdf_types import DeclaredTotal, PdfInfo
from babydog_audit.importers.readers import FileReadError, RawTable

SV, PL = Source.SIMPLESVET, Source.PETLOVE
OP, FIN = AuditType.OPERACIONAL, AuditType.FINANCEIRA
HEADERS = ["Data", "Paciente", "Tutor", "Procedimento", "Valor", "Situação"]
NOV = "Período: 01/11/2026 a 30/11/2026"


def row(
    day="03/11/2026",
    pet="Thor",
    tutor="Mariana Albuquerque",
    service="Consulta clínica",
    value="R$ 180,00",
    status="Realizado",
    *more,
):
    return (day, pet, tutor, service, value, status, *more)


class FakePdfs:
    """Substitui só a leitura do PDF: cada nome de arquivo devolve a tabela combinada no teste."""

    def __init__(self):
        self.tables: dict[bytes, RawTable | Exception] = {}
        self.reads: list[str] = []

    def add(self, name, rows=(), headers=HEADERS, *, text=NOV, totals=(), pages=None, error=None, **info):
        content = f"{name}|{rows!r}|{headers!r}|{text}".encode()
        if error is None:
            pdf = PdfInfo(
                pages=max(pages or [1]),
                strategy="tabela",
                context_text=text,
                row_pages=pages or [1] * len(rows),
                declared_totals=list(totals),
                **info,
            )
            table = RawTable(
                pd.DataFrame(list(rows), columns=list(headers)),
                name,
                "pdf",
                hashlib.sha256(content).hexdigest(),
                pdf=pdf,
            )
        else:
            table = error
        self.tables[content] = table
        return name, content

    def read(self, content, filename, **_):
        self.reads.append(filename)
        result = self.tables[content]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def pdfs(monkeypatch):
    fake = FakePdfs()
    monkeypatch.setattr(readers, "read_table", fake.read)
    return fake


def config_for(file, audit_type=OP, plan_filter=None, constants=None, **changes):
    """Confirma a sugestão automática, como a pessoa faria na tela."""
    columns = {**suggest_columns(file.raw, profile_for(file.source, audit_type)), **changes}
    mapping = ColumnMapping({k: v for k, v in columns.items() if v}, constants or {})
    return LayoutConfig.confirm(file.source, file.raw, audit_type, mapping, plan_filter)


def prepare(sv, pl, **kwargs):
    files = read_files(sv, pl)
    configs = {(g.source, g.signature): config_for(g.files[0], **kwargs) for g in group_layouts(files, {})}
    return prepare_batch(files, configs)


def run(db, batch, audit_type=OP, **kwargs):
    result = run_batch(db, batch, AuditRules(), **kwargs)
    audit_id = result.audits[audit_type]
    return db.load_occurrences(audit_id), db.get_audit(audit_id), db.get_batch(result.batch_id)


def total(amount, kind="valor", grand=True, label="Total geral", column=""):
    return DeclaredTotal(label, kind, Decimal(str(amount)), 1, grand, column)


# ------------------------------------------------------------------ leitura


def test_one_bad_file_does_not_stop_the_batch(pdfs):
    good = pdfs.add("bom.pdf", [row()])
    broken = pdfs.add("quebrado.pdf", error=FileReadError("PDF protegido por senha."))
    crash = pdfs.add("pane.pdf", error=RuntimeError("falha interna"))
    files = read_files([broken, good], [crash])
    assert [f.status for f in files] == [FileStatus.ERRO, FileStatus.LIDO, FileStatus.ERRO]
    assert "senha" in files[0].message and "falha interna" in files[2].message


def test_same_file_twice_is_counted_once_and_read_once(pdfs):
    name, content = pdfs.add("nov.pdf", [row()])
    files = read_files([(name, content), ("copia.pdf", content)], [])
    assert [f.status for f in files] == [FileStatus.LIDO, FileStatus.REPETIDO]
    assert "nov.pdf" in files[1].message and pdfs.reads == ["nov.pdf"]


def test_same_file_in_both_boxes_is_never_compared_with_itself(pdfs):
    upload = pdfs.add("nov.pdf", [row()])
    assert {f.status for f in read_files([upload], [upload])} == {FileStatus.ERRO}


def test_cache_avoids_reading_again(pdfs):
    upload, cache = pdfs.add("nov.pdf", [row()]), {}
    read_files([upload], [], cache=cache)
    read_files([upload], [], cache=cache)
    assert pdfs.reads == ["nov.pdf"]


def test_petlove_pdf_with_only_the_total_is_explained(pdfs):
    error = FileReadError("Nenhum registro encontrado.")
    error.pdf = PdfInfo(1, "texto", declared_totals=[total("4350.00")])
    upload = pdfs.add("mes.pdf", error=error)
    petlove, simplesvet = read_files([], [upload])[0], read_files([upload], [])[0]
    assert petlove.status == FileStatus.SO_TOTAL
    assert "4.350,00" in petlove.message and "baixar relatório financeiro" in petlove.message
    assert simplesvet.status == FileStatus.ERRO


@pytest.mark.parametrize(
    ("text", "metadata", "expected"),
    [
        ("Relatório emitido por SimplesVet", {}, SV),
        ("https://app.simples.vet/vendas", {}, SV),
        ("Categoria: Repasse Petlove", {}, None),  # a palavra sozinha não prova nada
        ("Consulta simples. Veterinário: Ana", {}, None),
        ("Central de Saúde", {}, PL),
        ("", {"Title": "Central Petlove"}, PL),
        ("CNPJ 10.864.846/0033-00", {}, PL),
        ("SimplesVet - conciliação da Central de Saúde", {}, SV),
    ],
)
def test_source_marks(text, metadata, expected):
    assert guess_source(PdfInfo(1, "tabela", text, metadata)) == expected


def test_wrong_box_is_a_warning_not_a_block(pdfs):
    file = read_files([pdfs.add("x.pdf", [row()], text="Central de Saúde")], [])[0]
    assert file.ready and "Petlove" in file.warnings[0]


def test_layout_confirmed_for_the_other_system_gives_a_warning(pdfs):
    known = config_for(read_files([], [pdfs.add("pl.pdf", [row()])])[0])
    file = read_files([pdfs.add("outro.pdf", [row(pet="Nina")])], [], known=[known])[0]
    assert "já foi confirmado como Petlove" in file.warnings[0]


def test_excel_and_csv_enter_beside_pdf(db):
    csv = "Relatório\nData;Paciente;Tutor;Procedimento;Valor;Situação\n" + ";".join(row()) + "\n"
    batch = prepare([("sv.csv", csv.encode())], [("pl.csv", (csv + "\n").encode())])
    occ, _, saved = run(db, batch)
    assert occ["tipo"].tolist() == ["CORRESPONDENTE"]
    assert batch.prepared[0].control.result == ControlResult.SEM_TOTAL
    assert saved["arquivos"]["paginas"].isna().all()


# ------------------------------------------------------------------ layouts


def test_signature_ignores_order_accents_and_case_but_not_the_system():
    a = layout_signature(SV, ["Data", "Situação", "Valor"])
    assert a == layout_signature(SV, ["VALOR:", "situacao", "Data"])
    assert a != layout_signature(PL, ["Data", "Situação", "Valor"])
    assert a != layout_signature(SV, ["Data", "Situação", "Valor", "Valor:"])


def test_layout_is_confirmed_once_and_reused_from_the_database(pdfs, db):
    first = read_files([pdfs.add("out.pdf", [row()])], [])
    group = group_layouts(first, load_layouts(db))[0]
    assert group.is_new
    save_layout(db, config_for(first[0], plan_filter=PlanFilter("Situação", ("realizado",))))

    # Mesmo layout com outra ordem, maiúsculas e sem acento
    shuffled = ["VALOR", "situacao", "Data", "Tutor", "Procedimento", "PACIENTE"]
    later = read_files(
        [
            pdfs.add(
                "nov.pdf", [("R$ 90,00", "Realizado", "04/11/2026", "Ana Lima", "Retorno", "Nina")], headers=shuffled
            )
        ],
        [],
    )
    batch = prepare_batch(later, load_layouts(db))
    assert not batch.pending
    record = batch.prepared[0].records.iloc[0]
    assert (record["paciente"], record["valor"], record["data"]) == ("Nina", 90.0, date(2026, 11, 4))


def test_unconfirmed_layout_blocks_the_run_and_nothing_is_assumed(pdfs):
    batch = prepare_batch(read_files([pdfs.add("a.pdf", [row()])], [pdfs.add("b.pdf", [row()])]), {})
    assert len(batch.pending) == 2 and not batch.prepared and not batch.can_run()


def test_date_printed_once_per_group(pdfs):
    """O leitor cria "Data (preenchido)" só quando precisa: o layout continua sendo o mesmo."""
    filled = {"Data": "Data (preenchido)"}
    grouped = pdfs.add(
        "a.pdf",
        [row() + ("03/11/2026",), row("", pet="Nina") + ("03/11/2026",)],
        [*HEADERS, "Data (preenchido)"],
        filled_columns=filled,
    )
    single = pdfs.add("b.pdf", [row(pet="Nina")])
    with_copy, without = read_files([grouped, single], [])
    assert with_copy.signature == without.signature
    for example in (with_copy, without):  # vale confirmando por qualquer um dos dois
        batch = prepare_batch([with_copy, without], {(SV, example.signature): config_for(example)})
        assert batch.prepared[0].records["data"].tolist() == [date(2026, 11, 3)] * 2
        assert batch.prepared[1].records["data"].tolist() == [date(2026, 11, 3)]
        assert batch.comparisons[0].simplesvet.repeated == 1  # Nina, com a célula de data vazia em um deles


def test_report_type_is_suggested_from_the_content_when_headers_are_not_enough(pdfs):
    headers = ["Data", "Pet", "Serviço", "Valor", "Tipo"]
    money = pdfs.add(
        "fin.pdf",
        [
            ("03/11/2026", "Thor", "Consulta", "162,00", "Repasse"),
            ("03/11/2026", "Thor", "Consulta", "18,00", "Comissão"),
        ],
        headers,
    )
    visits = pdfs.add(
        "at.pdf",
        [("03/11/2026", "Thor", "Consulta", "162,00", "Serviço"), ("04/11/2026", "Nina", "Vacina", "18,00", "Produto")],
        headers,
    )
    assert [suggest_audit_type(f.raw)[0] for f in read_files([], [money, visits])] == [FIN, OP]


# ------------------------------------------------------------------ filtro do plano


def test_plan_filter_is_suggested_only_for_a_mixed_column():
    df = pd.DataFrame({"Item": ["a", "b", "c"], "Convênio": ["Petlove", "Particular", ""], "Origem": ["petlove"] * 3})
    assert suggest_plan_filter(df) == PlanFilter("Convênio", ("petlove",))
    assert suggest_plan_filter(df[["Item", "Origem"]]) is None


def test_plan_filter_leaves_private_sales_out_after_the_total_check(pdfs, db):
    headers = [*HEADERS, "Convênio"]
    rows = [row() + ("Plano PETLOVE",), row(pet="Nina", tutor="Ana Lima", value="R$ 90,00") + ("Particular",)]
    sv = pdfs.add("sv.pdf", rows, headers, totals=[total(270)])
    pl = pdfs.add("pl.pdf", [row()])
    files = read_files([sv], [pl])
    configs = {
        (SV, files[0].signature): config_for(files[0], plan_filter=PlanFilter("Convênio", ("petlove",))),
        (PL, files[1].signature): config_for(files[1]),
    }
    batch = prepare_batch(files, configs)
    assert batch.prepared[0].control.result == ControlResult.CONFERE  # total inclui os particulares
    assert batch.prepared[0].filtered_out == 1 and not batch.private_sales_default
    occ, audit, saved = run(db, batch)
    assert occ["tipo"].tolist() == ["CORRESPONDENTE"]
    assert audit["resumo"]["lote"]["fora_do_filtro"] == {"SIMPLESVET": 1, "PETLOVE": 0}
    assert saved["arquivos"]["fora_do_filtro"].tolist() == [1, 0]
    assert db.list_imports()["total_linhas"].tolist() == [1, 1]  # particular não é gravado


def test_filter_that_matches_nothing_is_an_error_not_an_empty_audit(pdfs):
    file = read_files([pdfs.add("sv.pdf", [row()])], [])[0]
    config = config_for(file, plan_filter=PlanFilter("Situação", ("petlove",)))
    prepared = prepare_batch([file], {(SV, file.signature): config}).prepared[0]
    assert not prepared.usable and "filtro" in prepared.errors[0]


# ------------------------------------------------------------------ total impresso


@pytest.mark.parametrize(
    ("totals", "result", "difference"),
    [
        ([total(270)], ControlResult.CONFERE, 0),
        ([total(300)], ControlResult.NAO_CONFERE, -30),
        ([], ControlResult.SEM_TOTAL, None),
        ([total(100, grand=False), total(170, grand=False)], ControlResult.CONFERE, 0),
        ([total(270), total(50, grand=False)], ControlResult.CONFERE, 0),  # total geral vale mais que subtotal
        ([total(270), total(2, "quantidade")], ControlResult.CONFERE, 0),
        ([total(270), total(3, "quantidade")], ControlResult.NAO_CONFERE, 0),
        ([total(2, "quantidade")], ControlResult.CONFERE, None),
        ([total(270, column="Valor")], ControlResult.CONFERE, 0),
        ([total(271, column="Valor")], ControlResult.NAO_CONFERE, -1),
        # total da coluna de valor certo não esconde o erro em outra coluna
        ([total(270, column="Valor"), total(5, "quantidade", column="Qtd")], ControlResult.NAO_CONFERE, 0),
        ([total(270, column="Valor"), total(4, "quantidade", column="Qtd")], ControlResult.CONFERE, 0),
        # "Total de clientes: 1" não é o número de registros
        ([total(270), total(1, "quantidade", grand=False)], ControlResult.CONFERE, 0),
        ([total(1, "quantidade", grand=False)], ControlResult.NAO_VERIFICADO, None),
    ],
)
def test_control_check(pdfs, totals, result, difference):
    rows = [row() + ("1",), row(pet="Nina", value="R$ 90,00") + ("3",)]
    control = prepare([pdfs.add("a.pdf", rows, [*HEADERS, "Qtd"], totals=totals)], []).prepared[0].control
    assert control.result == result
    assert control.difference == (None if difference is None else Decimal(difference))


def test_mismatch_and_skipped_lines_are_always_shown(pdfs, db):
    sv = pdfs.add("sv.pdf", [row()], totals=[total(300)], skipped_lines=["linha ilegível 1", "linha ilegível 2"])
    _, _, saved = run(db, prepare([sv], [pdfs.add("pl.pdf", [row()])]))
    record = saved["arquivos"].iloc[0]
    assert record["conferencia"] == "NAO_CONFERE" and "-R$ 120,00" in record["observacoes"]
    assert "2 linha(s) do PDF" in record["observacoes"] and "ilegível 2" in record["linhas_puladas_json"]


def test_control_hints(pdfs):
    cancelled = [row(), row(pet="Nina", value="R$ 90,00", status="Cancelado")]
    control = prepare([pdfs.add("a.pdf", cancelled, totals=[total(180)])], []).prepared[0].control
    assert control.result == ControlResult.NAO_CONFERE and "cancelados" in control.message

    gross = [row() + ("R$ 200,00",), row(pet="Nina", value="R$ 90,00") + ("R$ 100,00",)]
    control = (
        prepare([pdfs.add("b.pdf", gross, [*HEADERS, "Valor bruto"], totals=[total(300)])], []).prepared[0].control
    )
    assert control.result == ControlResult.CONFERE and "Valor bruto" in control.message


def test_total_without_a_value_column_is_not_called_checked(pdfs):
    file = read_files([pdfs.add("a.pdf", [row()], totals=[total(180)])], [])[0]
    batch = prepare_batch([file], {(SV, file.signature): config_for(file, valor=None)})
    assert batch.prepared[0].control.result == ControlResult.NAO_VERIFICADO


# ------------------------------------------------------------------ consolidação


def test_repeats_across_files_keep_the_highest_count_of_a_single_file(pdfs, db):
    once, twice, other = row(), row(), row(pet="Nina", tutor="Ana Lima")
    sv = [pdfs.add("a.pdf", [once, other], pages=[1, 2]), pdfs.add("b.pdf", [twice, twice], pages=[3, 4])]
    batch = prepare(sv, [pdfs.add("pl.pdf", [once, other])])
    side = batch.comparisons[0].simplesvet
    assert len(side.records) == 3 and side.repeated == 1
    assert batch.prepared[0].repeated == 1 and batch.prepared[1].repeated == 0

    occ, audit, _ = run(db, batch)
    counts = occ["tipo"].value_counts().to_dict()
    assert counts == {"CORRESPONDENTE": 2, "POSSIVEL_DUPLICIDADE": 1}  # repetição dentro do arquivo é apontada
    duplicate = occ[occ["tipo"] == "POSSIVEL_DUPLICIDADE"].iloc[0]
    assert "b.pdf, pág. 3 e b.pdf, pág. 4" in duplicate["detalhe"]
    assert audit["resumo"]["lote"]["repetidos"] == {"SIMPLESVET": 1, "PETLOVE": 0}


def test_row_number_column_does_not_hide_repeats(pdfs):
    headers = ["Nº", *HEADERS]
    rows = [row(), row(pet="Nina"), row(pet="Bob")]
    a = pdfs.add("a.pdf", [(str(i), *r) for i, r in enumerate(rows, 1)], headers)
    b = pdfs.add("b.pdf", [(str(i), *r) for i, r in enumerate([row(pet="Zeca"), *rows], 1)], headers)
    assert prepare([a, b], []).comparisons[0].simplesvet.repeated == 3


def test_records_that_differ_in_an_unmapped_column_are_kept_and_reported(pdfs):
    headers = [*HEADERS, "Hora"]
    batch = prepare(
        [pdfs.add("a.pdf", [row() + ("09:00",)], headers), pdfs.add("b.pdf", [row() + ("15:30",)], headers)], []
    )
    side = batch.comparisons[0].simplesvet
    assert side.repeated == 0 and side.similar_kept == 2 and side.similar_fields == ["hora"]
    assert any("hora" in n for n in batch.notices())


def test_time_inside_the_date_separates_two_visits(pdfs):
    batch = prepare([pdfs.add("a.pdf", [row("03/11/2026 09:00")]), pdfs.add("b.pdf", [row("03/11/2026 15:30")])], [])
    assert batch.comparisons[0].simplesvet.repeated == 0


def test_glosa_replaces_the_same_appointment_from_another_petlove_file(pdfs, db):
    glosa_headers = ["Data", "Pet", "Cliente", "Procedimento", "Motivo da recusa"]
    history = pdfs.add("historico.pdf", [row(), row(), row(pet="Nina", tutor="Ana Lima")])
    glosa = pdfs.add(
        "glosa.pdf", [("03/11/2026", "Thor", "Mariana Albuquerque", "Consulta clínica", "Sem laudo")], glosa_headers
    )
    files = read_files([pdfs.add("sv.pdf", [row(), row(pet="Nina", tutor="Ana Lima")])], [history, glosa])
    configs = {(f.source, f.signature): config_for(f) for f in files[:2]}
    configs[(PL, files[2].signature)] = config_for(files[2], constants={"status": "GLOSADO"})
    batch = prepare_batch(files, configs)
    side = batch.comparisons[0].petlove
    assert side.replaced_by_glosa == 1 and len(side.records) == 3  # uma glosa troca um atendimento, não dois
    occ, audit, _ = run(db, batch)
    assert (occ["tipo"] == DivergenceType.GLOSADO.value).sum() <= 1
    assert audit["resumo"]["lote"]["trocados_por_glosa"] == 1


def test_glosa_reported_once_and_does_not_extend_the_period(pdfs, db):
    glosa = pdfs.add(
        "glosa.pdf",
        [
            ("05/12/2026", "Rex", "Paulo Dias", "Retorno", "x"),
            ("03/11/2026", "Thor", "Mariana Albuquerque", "Consulta clínica", "x"),
        ],
        ["Data", "Pet", "Cliente", "Procedimento", "Motivo"],
        text="01/11/2026 a 31/12/2026",
    )
    files = read_files(
        [pdfs.add("sv.pdf", [row(), row("10/12/2026", pet="Bob", tutor="Caio Reis")], text="01/11/2026 a 31/12/2026")],
        [pdfs.add("hist.pdf", [row()]), glosa],
    )
    configs = {(f.source, f.signature): config_for(f) for f in files[:2]}
    configs[(PL, files[2].signature)] = config_for(files[2], constants={"status": "GLOSADO"})
    occ, audit, _ = run(db, prepare_batch(files, configs))
    assert occ["tipo"].tolist() == ["GLOSADO"]
    assert audit["resumo"]["lote"]["periodo"]["PETLOVE"] == "01/11/2026 a 30/11/2026"
    assert audit["resumo"]["lote"]["fora_do_periodo"] == {"SIMPLESVET": 1, "PETLOVE": 1}


# ------------------------------------------------------------------ período


def day(d, month=11):
    return date(2026, month, d)


def test_printed_period_wins_and_issue_dates_are_ignored():
    dates = [day(5), day(20)]
    assert file_period("Emissão 01/12/2026 - 02/12/2026. Período de 01/11/2026 até 30/11/2026", dates) == Interval(
        day(1), day(30)
    )
    assert file_period("Emitido em 01/12/2026", dates) == Interval(day(5), day(20), estimated=True)


def test_period_comparison_sees_a_missing_month_in_the_middle():
    months = [Interval(day(1, 10), day(31, 10)), Interval(day(1), day(30)), Interval(day(1, 12), day(31, 12))]
    result = compare_periods(months, [months[0], months[2]])
    assert not result.same and result.common == [months[0], months[2]]


def test_file_without_a_printed_period_inside_another_does_not_change_it():
    result = compare_periods([Interval(day(1), day(30)), Interval(day(5), day(7), True)], [Interval(day(1), day(30))])
    assert result.same and not result.estimated


def test_estimated_periods_do_not_hide_the_edges():
    result = compare_periods([Interval(day(3), day(28), True)], [Interval(day(4), day(30), True)])
    assert result.same and result.common == [Interval(day(3), day(30), True)]
    far = compare_periods([Interval(day(1), day(30), True)], [Interval(day(10), day(29), True)])
    assert not far.same and far.common == [Interval(day(10), day(30), True)]


def test_common_period_is_the_default_and_left_out_records_are_listed(pdfs, db):
    sv = pdfs.add("sv.pdf", [row(), row("10/12/2026", pet="Nina", tutor="Ana Lima")], text="01/11/2026 a 31/12/2026")
    batch = prepare([sv], [pdfs.add("pl.pdf", [row()])])
    assert batch.comparisons[0].outside_common() == {SV: 1, PL: 0}
    occ, audit, _ = run(db, batch, separate_private=False)
    assert occ["tipo"].tolist() == ["CORRESPONDENTE"]
    assert audit["resumo"]["lote"]["fora_do_periodo"] == {"SIMPLESVET": 1, "PETLOVE": 0}
    assert db.load_out_of_period(audit["id"])[["paciente", "arquivo", "pagina"]].values.tolist() == [
        ["Nina", "sv.pdf", 1]
    ]

    occ, _, _ = run(db, batch, limit_to_common_period=False, separate_private=False)
    assert sorted(occ["tipo"]) == ["AUSENTE_PETLOVE", "CORRESPONDENTE"]


def test_pair_one_day_after_the_common_period_is_still_found(pdfs, db):
    pl = pdfs.add(
        "pl.pdf", [row("01/12/2026"), row("01/12/2026", pet="Nina", tutor="Ana Lima")], text="01/11/2026 a 31/12/2026"
    )
    occ, audit, _ = run(db, prepare([pdfs.add("sv.pdf", [row("30/11/2026")])], [pl]))
    assert occ["tipo"].tolist() == ["CORRESPONDENTE"]
    assert audit["resumo"]["lote"]["fora_do_periodo"] == {"SIMPLESVET": 0, "PETLOVE": 1}


def test_periods_that_never_meet_do_not_run_silently(pdfs):
    batch = prepare(
        [pdfs.add("sv.pdf", [row("03/10/2026")], text="01/10/2026 a 31/10/2026")], [pdfs.add("pl.pdf", [row()])]
    )
    assert not batch.can_run() and batch.can_run(limit_to_common_period=False)
    assert any("não se cruzam" in n for n in batch.notices())


# ------------------------------------------------------------------ execução


def test_private_sales_toggle(pdfs, db):
    sv = pdfs.add("sv.pdf", [row(), row(pet="Nina", tutor="Ana Lima")])
    batch = prepare([sv], [pdfs.add("pl.pdf", [row()])])
    assert batch.private_sales_default
    occ, audit, _ = run(db, batch)
    assert sorted(occ["tipo"]) == ["CORRESPONDENTE", "PROVAVEL_PARTICULAR"] and audit["regras"]["separar_particulares"]
    assert db.dashboard_metrics()["divergencias"] == 0
    assert not db.load_rules().separar_particulares  # vale só para o lote
    occ, _, _ = run(db, batch, separate_private=False)
    assert sorted(occ["tipo"]) == ["AUSENTE_PETLOVE", "CORRESPONDENTE"]


def test_patient_seen_at_petlove_outside_the_period_is_not_called_private(pdfs, db):
    pl = pdfs.add("pl.pdf", [row(), row("05/10/2026", pet="Nina", tutor="Ana Lima")], text="01/10/2026 a 30/11/2026")
    sv = pdfs.add("sv.pdf", [row(), row(pet="Nina", tutor="Ana Lima")])
    occ, _, _ = run(db, prepare([sv], [pl]))
    assert sorted(occ["tipo"]) == ["AUSENTE_PETLOVE", "CORRESPONDENTE"]


def test_sum_of_repasse_and_coparticipacao_is_not_a_divergence(pdfs, db):
    pl = pdfs.add("pl.pdf", [row(value="R$ 150,00") + ("R$ 30,00",)], [*HEADERS, "Coparticipação"])
    occ, _, _ = run(db, prepare([pdfs.add("sv.pdf", [row()])], [pl]))
    assert occ["tipo"].tolist() == ["CORRESPONDENTE"] and occ["detalhe"][0].startswith("Valores batem")


def test_operational_and_financial_run_together_and_one_sided_types_are_explained(pdfs, db):
    fin = ["Data", "Descrição", "Cliente", "Valor", "Categoria"]
    entry = ("03/11/2026", "Repasse", "Mariana Albuquerque", "R$ 150,00", "Repasse Petlove")
    files = read_files([pdfs.add("a.pdf", [row()]), pdfs.add("fin.pdf", [entry], fin)], [pdfs.add("b.pdf", [row()])])
    configs = {(f.source, f.signature): config_for(f) for f in (files[0], files[2])}
    configs[(SV, files[1].signature)] = config_for(files[1], FIN, natureza_valor="Categoria")
    batch = prepare_batch(files, configs)
    assert any("relatório financeiro" in n and "Falta o Petlove" in n for n in batch.notices())
    result = run_batch(db, batch, AuditRules())
    assert list(result.audits) == [OP]
    assert len(db.list_imports()) == 3  # o financeiro fica gravado, só não é comparado

    pl_fin = read_files([], [pdfs.add("pf.pdf", [entry], fin)])[0]
    configs[(PL, pl_fin.signature)] = config_for(pl_fin, FIN, natureza_valor="Categoria")
    assert set(run_batch(db, prepare_batch([*files, pl_fin], configs), AuditRules()).audits) == {OP, FIN}


def test_every_record_keeps_its_file_and_page(pdfs, db):
    sv = [pdfs.add("a.pdf", [row()], pages=[2]), pdfs.add("b.pdf", [row(pet="Nina", tutor="Ana Lima")], pages=[7])]
    pl = pdfs.add("pl.pdf", [row(), row(pet="Nina", tutor="Ana Lima")], pages=[1, 3])
    occ, _, _ = run(db, prepare(sv, [pl]))
    places = occ.set_index("paciente")[["arquivo_sv", "pagina_sv", "arquivo_pl", "pagina_pl"]].to_dict("index")
    assert places["Thor"] == {"arquivo_sv": "a.pdf", "pagina_sv": 2, "arquivo_pl": "pl.pdf", "pagina_pl": 1}
    assert places["Nina"] == {"arquivo_sv": "b.pdf", "pagina_sv": 7, "arquivo_pl": "pl.pdf", "pagina_pl": 3}
    raw = db.load_raw_record(int(occ[occ["paciente"] == "Nina"]["registro_sv_id"].iloc[0]))
    assert (raw["arquivo"], raw["pagina"], raw["dados"]["Valor"]) == ("b.pdf", 7, "R$ 180,00")


def test_failure_in_the_middle_saves_nothing(pdfs, db, monkeypatch):
    batch = prepare([pdfs.add("a.pdf", [row()])], [pdfs.add("b.pdf", [row()])])
    monkeypatch.setattr("babydog_audit.bulk.pipeline.run_audit", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run_batch(db, batch, AuditRules())
    assert db.list_imports().empty and db.get_batch(1) is None


# ------------------------------------------------------------------ PDFs de verdade (sem substituir o leitor)


def test_demo_covers_every_scenario(db):
    result = run_pdf_demo(db)
    audit = db.get_audit(result.audits[OP])
    occ = db.load_occurrences(audit["id"])
    found = occ[occ["tipo"] != "CORRESPONDENTE"].groupby("tipo")["paciente"].agg(sorted).to_dict()
    assert found == {
        "GLOSADO": ["Amora"],
        "REVISAO_HUMANA": ["Pretinha"],
        "VALOR_DIVERGENTE": ["Belinha", "Max"],
        "PROVAVEL_PARTICULAR": ["Princesa", "Simba"],
        "AUSENTE_PETLOVE": ["Fiona", "Thor"],  # Fiona foi cancelada; Thor tem plano e faltou o hemograma
        "AUSENTE_SIMPLESVET": ["Duque", "Lola"],
        "POSSIVEL_DUPLICIDADE": ["Rex"],
        "STATUS_DIVERGENTE": ["Chico"],
    }
    shared = occ[occ["paciente"] == "Floquinho"].iloc[0]
    assert shared["tipo"] == "CORRESPONDENTE" and shared["detalhe"].startswith("Valores batem")
    info = audit["resumo"]["lote"]
    assert info["repetidos"] == {"SIMPLESVET": 13, "PETLOVE": 3} and info["trocados_por_glosa"] == 1
    assert info["fora_do_periodo"] == {"SIMPLESVET": 2, "PETLOVE": 0}
    assert set(db.get_batch(result.batch_id)["arquivos"]["conferencia"]) == {"CONFERE"}
    assert audit["ficticio"] and db.list_layouts() == []


def test_plan_patient_in_another_report_type_is_not_called_private(db):
    """A Nina só está no histórico da Petlove; o recebimento dela no financeiro não é particular."""
    occ = db.load_occurrences(run_pdf_demo(db).audits[FIN])
    assert occ[occ["paciente"] == "Nina"]["tipo"].tolist() == ["AUSENTE_PETLOVE"]


def _real_pdf(lines):
    canvas_module = pytest.importorskip("reportlab.pdfgen.canvas")
    buffer = io.BytesIO()
    canvas = canvas_module.Canvas(buffer, invariant=1)
    for i, cells in enumerate(lines):
        for x, text in zip((40, 120, 200, 340, 470), cells, strict=False):
            canvas.drawString(x, 780 - 18 * i, text)
    canvas.save()
    return buffer.getvalue()


def test_real_pdfs_from_upload_to_result(db):
    head = ["Data", "Paciente", "Tutor", "Procedimento", "Valor"]
    thor = ["03/11/2026", "Thor", "Mariana Albuquerque", "Consulta", "180,00"]
    nina = ["12/11/2026", "Nina", "Ana Lima", "Retorno", "90,00"]
    bob = ["20/11/2026", "Bob", "Caio Reis", "Vacina", "120,00"]

    def pdf(issued, rows, printed_total):
        return _real_pdf(
            [["Lista de atendimentos"], [f"Emitido em: {issued}"], head, *rows, [f"Total geral: {printed_total}"]]
        )

    sv = [
        ("a.pdf", pdf("15/11/2026 08:10", [thor, nina], "270,00")),
        ("b.pdf", pdf("01/12/2026 09:45", [nina, bob], "210,00")),
    ]
    pl = [("p.pdf", pdf("02/12/2026 11:00", [thor, bob], "310,00"))]
    batch = prepare(sv, pl)
    assert [p.control.result for p in batch.prepared.values()] == ["CONFERE", "CONFERE", "NAO_CONFERE"]
    assert batch.comparisons[0].simplesvet.repeated == 1  # a hora de emissão não impede reconhecer a Nina
    occ, _, _ = run(db, batch, separate_private=False)
    assert occ.set_index("paciente")["tipo"].to_dict() == {
        "Thor": "CORRESPONDENTE",
        "Bob": "CORRESPONDENTE",
        "Nina": "AUSENTE_PETLOVE",
    }


def test_real_petlove_pdf_with_only_a_total():
    file = read_files([], [("mes.pdf", _real_pdf([["Resumo do mês"], ["Total geral: R$ 4.350,00"]]))])[0]
    assert file.status == FileStatus.SO_TOTAL and "4.350,00" in file.message


def test_broken_pdf_is_reported_by_name():
    files = read_files([("ruim.pdf", b"isto nao e um pdf"), ("vazio.pdf", b""), ("foto.png", b"123")], [])
    assert [f.status for f in files] == [FileStatus.ERRO] * 3 and all(f.message for f in files)
