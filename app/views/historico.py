"""E. Histórico — auditorias anteriores, importações e exportação para Excel."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from app.ui.components import audit_label, get_db, page_header
from babydog_audit.domain.enums import AuditType
from babydog_audit.export import export_audit_to_excel
from babydog_audit.importers import PROFILES, ProfileKey

db = get_db()
page_header("Histórico", "Auditorias realizadas, arquivos utilizados e exportação do relatório.")

audits = db.list_audits()
if audits.empty:
    st.info("Nenhuma auditoria registrada ainda.")
    st.stop()


def _pending(audit_id: int) -> int:
    occ = db.load_occurrences(audit_id)
    return int((occ["requer_revisao"] & occ["decisao"].isin(["PENDENTE", "NECESSITA_INVESTIGACAO"])).sum())


resumos = audits["resumo_json"].map(json.loads)
table = pd.DataFrame(
    {
        "Nº": audits["id"],
        "Data da auditoria": audits["criado_em"].str[:16],
        "Tipo": audits["tipo"].map(lambda t: AuditType(t).label),
        "Arquivo SimplesVet": audits["arquivo_simplesvet"],
        "Arquivo Petlove": audits["arquivo_petlove"],
        "Registros": audits["linhas_simplesvet"] + audits["linhas_petlove"],
        "Pares": resumos.map(lambda r: r.get("pares_conciliados")),
        "Divergências": resumos.map(lambda r: r.get("divergencias")),
        "Pendências": audits["id"].map(lambda i: _pending(int(i))),
        "Fictícia": audits["ficticio"].map(lambda f: "⚠️ Sim" if f else "Não"),
    }
)
st.dataframe(table, hide_index=True, width="stretch")

st.subheader("Exportar relatório")
rows = audits.to_dict(orient="records")
ids = [int(r["id"]) for r in rows]
current = st.session_state.get("audit_id")
chosen = st.selectbox(
    "Auditoria",
    ids,
    index=ids.index(current) if current in ids else 0,
    format_func=lambda i: audit_label(next(r for r in rows if int(r["id"]) == i)),
)
audit = db.get_audit(int(chosen))
occ = db.load_occurrences(int(chosen))
in_batch = "lote" in audit["resumo"]
files = db.get_batch(int(audit["lote_id"]))["arquivos"] if in_batch else None
out_of_period = db.load_out_of_period(int(chosen)) if in_batch else None
suffix = "_FICTICIO" if audit["ficticio"] else ""
st.download_button(
    "⬇️ Exportar para Excel",
    data=export_audit_to_excel(occ, audit, files=files, out_of_period=out_of_period),
    file_name=f"baby-dog-audit_auditoria_{chosen}_{audit['criado_em'][:10]}{suffix}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    type="primary",
)
st.caption(
    "O Excel inclui paciente, tutor, data, veterinário, serviço, valor de cada sistema, tipo de divergência, "
    "status da revisão, arquivo e página de origem, além de uma aba de resumo. Contém dados de pacientes: guarde-o em local seguro."
)

st.subheader("Importações")
imports = db.list_imports()
st.dataframe(
    pd.DataFrame(
        {
            "Nº": imports["id"],
            "Data": imports["criado_em"].str[:16],
            "Arquivo": imports["arquivo"],
            "Relatório": imports["perfil"].map(lambda p: PROFILES[ProfileKey(p)].label),
            "Linhas": imports["total_linhas"],
            "Válidas": imports["linhas_validas"],
            "Fictício": imports["ficticio"].map(lambda f: "⚠️ Sim" if f else "Não"),
            "SHA-256": imports["hash_sha256"].str[:12] + "…",
        }
    ),
    hide_index=True,
    width="stretch",
)
