import io
import sqlite3

import pytest
from openpyxl import load_workbook

from babydog_audit.demo import load_demo_into_db
from babydog_audit.domain.enums import AuditType, ReviewDecision
from babydog_audit.engine import AuditRules, run_audit
from babydog_audit.export import EXPORT_COLUMNS, export_audit_to_excel
from babydog_audit.importers.profiles import ProfileKey
from babydog_audit.integrations.base import NotImplementedIntegration, ReportRequest
from babydog_audit.integrations.petlove.downloader import PetloveDownloader
from babydog_audit.integrations.simplesvet.downloader import SimplesVetDownloader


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
        cols = [r[1].lower() for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                for r in conn.execute(f"PRAGMA table_info({t[0]})")]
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
    for required in ["Paciente", "Tutor", "Data", "Veterinário", "Serviço", "Valor SimplesVet", "Valor Petlove",
                     "Tipo de divergência", "Status da revisão"]:
        assert required in headers
    assert headers == [label for _, label in EXPORT_COLUMNS]
    assert ws.max_row == len(occ) + 1
    status_col = headers.index("Status da revisão")
    assert "Divergência justificada" in {row[status_col] for row in ws.iter_rows(min_row=2, values_only=True)}


def test_future_integrations_are_explicit_stubs(tmp_path):
    from datetime import date

    from babydog_audit.domain.enums import Source

    req = ReportRequest(Source.SIMPLESVET, ProfileKey.SV_ATENDIMENTOS, date(2026, 11, 1), date(2026, 11, 30))
    for downloader in (SimplesVetDownloader(), PetloveDownloader()):
        with pytest.raises(NotImplementedIntegration):
            downloader.download(req, tmp_path)
