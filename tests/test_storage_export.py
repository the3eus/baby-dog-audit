import io
import sqlite3
from pathlib import Path

import pytest
from openpyxl import load_workbook

from babydog_audit.bulk.demo import run_pdf_demo
from babydog_audit.demo import load_demo_into_db
from babydog_audit.domain.enums import AuditType, ReviewDecision
from babydog_audit.engine import AuditRules, run_audit
from babydog_audit.export import EXPORT_COLUMNS, export_audit_to_excel
from babydog_audit.importers.profiles import ProfileKey
from babydog_audit.integrations.base import NotImplementedIntegration, ReportRequest
from babydog_audit.integrations.petlove.downloader import PetloveDownloader
from babydog_audit.integrations.simplesvet.downloader import SimplesVetDownloader
from babydog_audit.storage.db import Database


def _run_demo_audit(db, audit_type="OPERACIONAL"):
    ids = load_demo_into_db(db)
    sv_id, pl_id = ids[audit_type]
    rules = db.load_rules()
    result = run_audit(db.load_normalized(sv_id), db.load_normalized(pl_id), rules, AuditType(audit_type))
    return db.save_audit(sv_id, pl_id, rules, result), result


def test_import_preserves_raw_rows_and_mapping(db):
    ids = load_demo_into_db(db)
    sv_id, _ = ids["OPERACIONAL"]
    imp = db.get_import(sv_id)
    assert imp["ficticio"] == 1 and imp["origem"] == "SIMPLESVET" and len(imp["hash_sha256"]) == 64
    norm = db.load_normalized(sv_id)
    assert len(norm) == imp["total_linhas"] == 24
    raw = db.load_raw_record(int(norm.index[0]))
    assert raw["dados"]["Animal"] == "Thor"
    assert raw["dados"]["Valor"] == "R$ 180,00"  # valor original, sem conversão
    # Mapeamento confirmado fica salvo para a próxima importação do mesmo perfil
    assert db.saved_mapping(ProfileKey.SV_ATENDIMENTOS).columns["paciente"] == "Animal"


def test_audit_saved_and_reloaded_from_db(db):
    audit_id, result = _run_demo_audit(db)
    occ = db.load_occurrences(audit_id)
    assert len(occ) == len(result.items)
    assert set(occ["decisao"]) == {"PENDENTE"}
    audit = db.get_audit(audit_id)
    assert audit["ficticio"] == 1
    assert audit["resumo"]["pares_conciliados"] == result.summary["pares_conciliados"]
    assert audit["regras"]["date_tolerance_days"] == 1


def test_reviews_are_append_only_and_latest_wins(db):
    audit_id, _ = _run_demo_audit(db)
    occ = db.load_occurrences(audit_id)
    target = int(occ[occ["requer_revisao"]].iloc[0]["id"])
    before = db.dashboard_metrics()["pendencias"]

    db.add_review(target, ReviewDecision.NECESSITA_INVESTIGACAO, "Ligar para a recepção")
    assert db.dashboard_metrics()["pendencias"] == before  # investigação ainda é pendência
    db.add_review(target, ReviewDecision.ERRO_CONFIRMADO, "Faltou lançar na Petlove")
    assert db.dashboard_metrics()["pendencias"] == before - 1

    occ = db.load_occurrences(audit_id).set_index("id")
    assert occ.loc[target, "decisao"] == "ERRO_CONFIRMADO"
    assert len(db.review_history(target)) == 2

    with db.connect() as conn, pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE revisoes SET decisao = 'PENDENTE'")


def test_rules_and_equivalences_persist(db):
    rules = AuditRules(date_tolerance_days=2, value_tolerance_abs=0.5)
    db.save_rules(rules)
    db.add_equivalence("Consulta clínica", "Consulta geral")
    loaded = db.load_rules()
    assert loaded.date_tolerance_days == 2 and loaded.value_tolerance_abs == 0.5
    assert loaded.procedure_equivalences == [("Consulta clínica", "Consulta geral")]
    eq_id = int(db.list_equivalences().iloc[0]["id"])
    db.delete_equivalence(eq_id)
    assert db.load_rules().procedure_equivalences == []


def test_dashboard_metrics(db):
    _run_demo_audit(db)
    m = db.dashboard_metrics()
    assert m["registros_importados"] == 24 + 22 + 6 + 9
    assert m["auditorias"] == 1
    assert m["divergencias"] > 0 and m["pendencias"] > 0
    assert m["ficticios"] == 4


def test_no_credentials_columns_in_schema(db):
    with db.connect() as conn:
        cols = [
            r[1].lower()
            for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            for r in conn.execute(f"PRAGMA table_info({t[0]})")
        ]
    assert not any(word in c for c in cols for word in ("senha", "password", "token", "credencial"))


def test_excel_export_contains_required_columns(db):
    audit_id, _ = _run_demo_audit(db)
    occ = db.load_occurrences(audit_id)
    db.add_review(int(occ.iloc[0]["id"]), ReviewDecision.DIVERGENCIA_JUSTIFICADA, "ok")
    content = export_audit_to_excel(db.load_occurrences(audit_id), db.get_audit(audit_id))

    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == ["Resumo", "Ocorrências"]
    assert "FICTÍCIOS" in str(wb["Resumo"]["B1"].value)
    ws = wb["Ocorrências"]
    headers = [c.value for c in ws[1]]
    for required in [
        "Paciente",
        "Tutor",
        "Data",
        "Veterinário",
        "Serviço",
        "Valor SimplesVet",
        "Valor Petlove",
        "Tipo de divergência",
        "Status da revisão",
    ]:
        assert required in headers
    assert headers == [label for _, label in EXPORT_COLUMNS]
    assert ws.max_row == len(occ) + 1
    status_col = headers.index("Status da revisão")
    assert "Divergência justificada" in {row[status_col] for row in ws.iter_rows(min_row=2, values_only=True)}


OLD_ROWS = """
INSERT INTO importacoes (id, criado_em, arquivo, hash_sha256, origem, perfil, tipo_auditoria, tipo_arquivo,
                         mapeamento_json, colunas_json, total_linhas, linhas_validas)
VALUES (1, '2026-10-01 10:00:00', 'sv.csv', 'aa', 'SIMPLESVET', 'SV_ATENDIMENTOS', 'OPERACIONAL', 'csv',
        '{"columns": {"paciente": "Animal", "data": "Dia"}}', '["Animal", "Dia"]', 1, 1),
       (2, '2026-10-01 10:01:00', 'pl.xlsx', 'bb', 'PETLOVE', 'PL_HISTORICO', 'OPERACIONAL', 'xlsx',
        '{"columns": {"paciente": "Pet", "data": "Data"}}', '["Pet", "Data"]', 1, 1);
INSERT INTO registros_brutos (id, importacao_id, linha, dados_json)
VALUES (1, 1, 2, '{"Animal": "Thor", "Dia": "03/09/2026"}'), (2, 2, 3, '{"Pet": "Thor", "Data": "03/09/2026"}');
INSERT INTO registros_normalizados (id, importacao_id, bruto_id, linha, paciente, data, valor, status, valido)
VALUES (1, 1, 1, 2, 'Thor', '2026-09-03', 180.5, 'REALIZADO', 1), (2, 2, 2, 3, 'Thor', '2026-09-03', 170.0, 'REALIZADO', 1);
INSERT INTO auditorias (id, criado_em, tipo, importacao_simplesvet_id, importacao_petlove_id, regras_json, resumo_json)
VALUES (1, '2026-10-01 10:02:00', 'OPERACIONAL', 1, 2, '{"date_tolerance_days": 1}', '{"divergencias": 1}');
INSERT INTO ocorrencias (id, auditoria_id, tipo, gravidade, requer_revisao, registro_sv_id, registro_pl_id, paciente,
                         valor_simplesvet, valor_petlove, detalhe)
VALUES (1, 1, 'VALOR_DIVERGENTE', 'ALTA', 1, 1, 2, 'Thor', 180.5, 170.0, 'diferença');
INSERT INTO revisoes (id, ocorrencia_id, decisao, comentario) VALUES (1, 1, 'ERRO_CONFIRMADO', 'corrigir');
"""


def _all_rows(conn):
    tables = [
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    ]
    return {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in tables}


def test_older_database_is_updated_in_place_without_losing_anything(tmp_path):
    path = tmp_path / "antigo.db"
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(Path(__file__).with_name("schema_antes_dos_lotes.sql").read_text(encoding="utf-8") + OLD_ROWS)
    before = _all_rows(conn)
    conn.close()

    for _ in range(2):  # abrir de novo não muda nada
        db = Database(path)
        with db.connect() as conn:
            after = _all_rows(conn)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        for table, rows in before.items():
            assert len(after[table]) == len(rows)
            for old, new in zip(rows, after[table], strict=True):
                assert {k: new[k] for k in old} == old

    raw = db.load_raw_record(2)
    assert (raw["arquivo"], raw["pagina"], raw["linha"], raw["dados"]["Pet"]) == ("pl.xlsx", None, 3, "Thor")
    occ = db.load_occurrences(1).iloc[0]
    assert (occ["arquivo_sv"], occ["arquivo_pl"], occ["decisao"]) == ("sv.csv", "pl.xlsx", "ERRO_CONFIRMADO")
    content = export_audit_to_excel(db.load_occurrences(1), db.get_audit(1))
    assert load_workbook(io.BytesIO(content)).sheetnames == ["Resumo", "Ocorrências"]

    assert run_pdf_demo(db).audits  # e a conferência em massa funciona no banco antigo
    assert len(db.list_audits()) == 3 and db.get_audit(1)["resumo"] == {"divergencias": 1}


def test_batch_excel_shows_file_page_and_what_was_left_out(db):
    result = run_pdf_demo(db)
    audit = db.get_audit(result.audits[AuditType.OPERACIONAL])
    content = export_audit_to_excel(
        db.load_occurrences(audit["id"]),
        audit,
        files=db.get_batch(result.batch_id)["arquivos"],
        out_of_period=db.load_out_of_period(audit["id"]),
    )
    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == ["Resumo", "Ocorrências", "Arquivos", "Fora do período"]
    resumo = {r[0]: r[1] for r in wb["Resumo"].iter_rows(values_only=True)}
    assert resumo["Fora do período comum (SimplesVet)"] == 2 and resumo["  Provável particular"] == 2
    assert resumo["Já estavam em outro arquivo (SimplesVet)"] == 13
    ws = wb["Ocorrências"]
    col = {c.value: i for i, c in enumerate(ws[1])}
    simba = next(r for r in ws.iter_rows(min_row=2, values_only=True) if r[col["Paciente"]] == "Simba")
    assert simba[col["Arquivo (SimplesVet)"]] == "FICTICIO_simplesvet_atendimentos_2.pdf"
    assert simba[col["Página (SimplesVet)"]] == 2 and simba[col["Arquivo (Petlove)"]] is None
    assert wb["Arquivos"].max_row == 9 and wb["Fora do período"].max_row == 3


def test_future_integrations_are_explicit_stubs(tmp_path):
    from datetime import date

    from babydog_audit.domain.enums import Source

    req = ReportRequest(Source.SIMPLESVET, ProfileKey.SV_ATENDIMENTOS, date(2026, 11, 1), date(2026, 11, 30))
    for downloader in (SimplesVetDownloader(), PetloveDownloader()):
        with pytest.raises(NotImplementedIntegration):
            downloader.download(req, tmp_path)
