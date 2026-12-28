import io

import pandas as pd
import pytest
from openpyxl import Workbook

from babydog_audit.domain.enums import AuditType
from babydog_audit.importers.mapping import (
    ColumnMapping,
    apply_mapping,
    guess_audit_type,
    missing_information_summary,
    suggest_mapping,
    validate_mapping,
)
from babydog_audit.importers.profiles import PROFILES, ProfileKey
from babydog_audit.importers.readers import FileReadError, detect_separator, read_table

CSV_ROWS = (
    "Animal{s}Responsável{s}Data{s}Valor\nThor{s}Mariana{s}03/11/2026{s}R$ 180,00\nMel{s}Patrícia{s}04/11/2026{s}95\n"
)


@pytest.mark.parametrize("sep", [";", ",", "\t", "|"])
def test_read_csv_detects_separator(sep):
    content = CSV_ROWS.format(s=sep).encode("utf-8")
    table = read_table(content, "arquivo.csv")
    assert table.separator == sep
    assert table.columns == ["Animal", "Responsável", "Data", "Valor"]
    assert len(table.df) == 2


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_read_csv_detects_encoding(encoding):
    content = CSV_ROWS.format(s=";").encode(encoding)
    table = read_table(content, "arquivo.csv")
    assert "Responsável" in table.columns
    assert table.df.iloc[1]["Responsável"] == "Patrícia"


def test_read_csv_keeps_values_as_text():
    content = b"Codigo;Valor\n00123;1.234,56\n"
    table = read_table(content, "a.csv")
    assert table.df.iloc[0]["Codigo"] == "00123"  # zeros à esquerda preservados
    assert table.df.iloc[0]["Valor"] == "1.234,56"


def test_read_csv_drops_empty_rows_and_columns_and_names_unnamed():
    content = b"A;;B\n1;;2\n;;\n3;;4\n"
    table = read_table(content, "a.csv")
    assert len(table.df) == 2
    assert list(table.df.columns) == ["A", "B"]


def test_read_csv_duplicate_headers_are_made_unique():
    content = b"Valor;Valor\n1;2\n"
    table = read_table(content, "a.csv")
    assert len(set(table.columns)) == 2


def _xlsx_bytes(rows, title=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Dados"
    if title:
        ws.append([title])
    for r in rows:
        ws.append(r)
    wb.create_sheet("Outra")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_read_xlsx_with_header_row_and_sheets():
    content = _xlsx_bytes([["Pet", "Valor"], ["Thor", 180.0]], title="Relatório")
    table = read_table(content, "rel.xlsx", header_row=1)
    assert table.sheets == ["Dados", "Outra"]
    assert table.sheet == "Dados"
    assert table.columns == ["Pet", "Valor"]
    assert table.df.iloc[0]["Pet"] == "Thor"


def test_read_rejects_unsupported_and_empty():
    with pytest.raises(FileReadError):
        read_table(b"x", "arquivo.pdf")
    with pytest.raises(FileReadError):
        read_table(b"", "arquivo.csv")
    with pytest.raises(FileReadError):
        read_table(b"Somente;Cabecalho\n", "arquivo.csv")


def test_detect_separator_fallback():
    assert detect_separator("a;b;c\n1;2;3") == ";"


def test_suggest_mapping_uses_generic_synonyms_only_once_per_column():
    cols = ["Animal", "Responsável", "Data", "Profissional", "Serviço", "Valor", "Situação", "Observação"]
    s = suggest_mapping(cols, PROFILES[ProfileKey.SV_ATENDIMENTOS])
    assert s["paciente"] == "Animal"
    assert s["tutor"] == "Responsável"
    assert s["data"] == "Data"
    assert s["valor"] == "Valor"
    assert s["status"] == "Situação"
    assert "Observação" not in s.values()
    assert len(set(s.values())) == len(s)


def test_suggest_mapping_leaves_unknown_headers_blank():
    s = suggest_mapping(["Col A", "Col B"], PROFILES[ProfileKey.PL_HISTORICO])
    assert s == {}


def test_guess_audit_type():
    assert guess_audit_type(["Pet", "Valor autorizado", "Comissão"])[0] == AuditType.FINANCEIRA
    assert guess_audit_type(["Pet", "Tutor", "Data"])[0] == AuditType.OPERACIONAL
    # Lista de vendas com "valor líquido" e "data de pagamento" continua sendo lista de atendimentos
    sales = ["Data e hora da venda", "Animal", "Cliente", "Produto ou serviço", "Valor líquido", "Data de pagamento"]
    assert guess_audit_type(sales)[0] == AuditType.OPERACIONAL
    assert guess_audit_type(["Data", "Pet", "Serviço", "Tipo", "Valor", "Repasse"])[0] == AuditType.FINANCEIRA
    assert guess_audit_type(["Data", "Pet", "Tutor", "Serviço", "Tipo de valor", "Valor"])[0] == AuditType.FINANCEIRA


def test_fixed_status_for_whole_file_and_chip_is_not_a_record_code():
    df = pd.DataFrame({"Pet": ["Thor"], "Quando": ["03/11/2026"], "Número do chip": ["963001"]})
    profile = PROFILES[ProfileKey.PL_HISTORICO]
    columns = {"paciente": "Pet", "data": "Quando"}
    mapping = ColumnMapping(columns=columns, constants={"status": "GLOSADO"})
    assert validate_mapping(df, profile, mapping).ok
    assert apply_mapping(df, profile, mapping).iloc[0]["status"] == "GLOSADO"

    report = validate_mapping(df, profile, ColumnMapping(columns={**columns, "id_externo": "Número do chip"}))
    assert any("chip" in e for e in report.errors)


def test_validate_reports_missing_required_and_recommended_fields():
    df = pd.DataFrame({"Pet": ["Thor"], "Quando": ["03/11/2026"]})
    profile = PROFILES[ProfileKey.SV_ATENDIMENTOS]
    report = validate_mapping(df, profile, ColumnMapping(columns={"paciente": "Pet"}))
    assert not report.ok
    assert any("Data" in e for e in report.errors)

    report = validate_mapping(df, profile, ColumnMapping(columns={"paciente": "Pet", "data": "Quando"}))
    assert report.ok
    # Explica o que falta e por quê
    assert any("Nome do tutor" in w and "forte" in w for w in report.warnings)


def test_validate_rejects_same_column_for_two_fields():
    df = pd.DataFrame({"Nome": ["Thor"], "Data": ["03/11/2026"]})
    report = validate_mapping(
        df,
        PROFILES[ProfileKey.SV_ATENDIMENTOS],
        ColumnMapping(columns={"paciente": "Nome", "tutor": "Nome", "data": "Data"}),
    )
    assert any("mais de um campo" in e for e in report.errors)


def test_validate_detects_unparseable_dates():
    df = pd.DataFrame({"Pet": ["A", "B", "C"], "Data": ["ontem", "hoje", "03/11/2026"]})
    report = validate_mapping(
        df, PROFILES[ProfileKey.SV_ATENDIMENTOS], ColumnMapping(columns={"paciente": "Pet", "data": "Data"})
    )
    assert not report.ok
    assert any("não foram reconhecidos" in e for e in report.errors)


def test_validate_financial_requires_natureza_but_accepts_constant():
    df = pd.DataFrame({"Data": ["03/11/2026"], "Valor": ["162,00"]})
    profile = PROFILES[ProfileKey.SV_FINANCEIRO]
    report = validate_mapping(df, profile, ColumnMapping(columns={"data": "Data", "valor": "Valor"}))
    assert any("Natureza do valor" in e for e in report.errors)
    mapping = ColumnMapping(columns={"data": "Data", "valor": "Valor"}, constants={"natureza_valor": "RECEBIMENTO"})
    assert validate_mapping(df, profile, mapping).ok
    out = apply_mapping(df, profile, mapping)
    assert out.iloc[0]["natureza_valor"] == "RECEBIMENTO"


def test_apply_mapping_normalizes_and_flags_invalid_rows():
    df = pd.DataFrame(
        {
            "Pet": ["Paçoca", "", "Thor"],
            "Dono": ["José Antônio", "X", "Mariana"],
            "Data": ["05/11/2026", "06/11/2026", "data ruim"],
            "Valor": ["R$ 1.234,56", "10", "abc"],
            "Sit": ["Cancelado", "Realizado", ""],
        }
    )
    mapping = ColumnMapping(
        columns={"paciente": "Pet", "tutor": "Dono", "data": "Data", "valor": "Valor", "status": "Sit"}
    )
    out = apply_mapping(df, PROFILES[ProfileKey.SV_ATENDIMENTOS], mapping)
    first = out.iloc[0]
    assert first["paciente"] == "Paçoca" and first["paciente_norm"] == "pacoca"
    assert first["tutor_norm"] == "jose antonio"
    assert first["valor"] == 1234.56
    assert first["status"] == "CANCELADO"
    assert first["linha"] == 2  # linha 1 é o cabeçalho
    assert bool(first["valido"])
    assert not bool(out.iloc[1]["valido"])  # sem paciente
    assert not bool(out.iloc[2]["valido"])  # data inválida
    assert "abc" in out.iloc[2]["problemas"]


def test_missing_information_summary():
    msgs = missing_information_summary(
        PROFILES[ProfileKey.PL_HISTORICO], ColumnMapping(columns={"paciente": "x", "data": "y"})
    )
    assert any(m.startswith("Nome do tutor (recomendado)") for m in msgs)


def test_guess_header_row_skips_title_lines():
    from babydog_audit.importers.readers import guess_header_row

    xlsx = _xlsx_bytes([["Pet", "Tutor", "Valor"], ["Thor", "Mariana", 180.0]], title="Relatório de atendimentos")
    assert guess_header_row(xlsx, "rel.xlsx") == 1
    csv_bytes = "Relatório gerado em 01/12\n\nPet;Tutor;Valor\nThor;Mariana;180\n".encode()
    assert guess_header_row(csv_bytes, "rel.csv") == 1  # linhas em branco não contam
    assert guess_header_row(b"Pet;Tutor\nThor;Mariana\n", "a.csv") == 0
