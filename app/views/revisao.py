"""D. Revisão de divergências — decisão humana sobre cada ocorrência."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.components import (
    audit_selector,
    badge_html,
    fictitious_banner,
    get_db,
    no_audit_message,
    page_header,
    render_record_panel,
)
from babydog_audit.domain.enums import DivergenceType, ReviewDecision
from babydog_audit.normalization.dates import format_date_br
from babydog_audit.normalization.money import format_brl

DECISIONS = [d for d in ReviewDecision]
LABEL_TO_DECISION = {d.label: d for d in DECISIONS}

db = get_db()
page_header(
    "Revisão de divergências",
    "Classifique cada ocorrência. Toda decisão fica registrada com data e não pode ser apagada.",
)

audit = audit_selector("rev_audit")
if audit is None:
    no_audit_message()
    st.stop()
fictitious_banner(bool(audit["ficticio"]))

occ = db.load_occurrences(audit["id"])
scope = st.segmented_control(
    "Mostrar",
    ["Pendentes", "Exigem revisão", "Todas as ocorrências"],
    default="Pendentes",
    key=f"rev_scope_{audit['id']}",
)
if scope == "Pendentes":
    view = occ[occ["requer_revisao"] & occ["decisao"].isin(["PENDENTE", "NECESSITA_INVESTIGACAO"])]
elif scope == "Exigem revisão":
    view = occ[occ["requer_revisao"]]
else:
    view = occ

if view.empty:
    st.success("Nada pendente nesta auditoria. 🎉")
else:
    st.caption(
        f"{len(view)} ocorrência(s). Altere a coluna **Decisão** (e, se quiser, o **Comentário**) e clique em "
        "*Salvar decisões*."
    )
    table = pd.DataFrame(
        {
            "Nº": view["id"].astype(int),
            "Tipo": view["tipo"].map(lambda t: DivergenceType(t).label),
            "Paciente": view["paciente"],
            "Tutor": view["tutor"],
            "Data": view["data"].map(format_date_br),
            "Serviço": view["procedimento"],
            "Valor SimplesVet": view["valor_simplesvet"].map(lambda v: format_brl(v) if pd.notna(v) else "—"),
            "Valor Petlove": view["valor_petlove"].map(lambda v: format_brl(v) if pd.notna(v) else "—"),
            "Detalhe": view["detalhe"],
            "Decisão": view["decisao"].map(lambda d: ReviewDecision(d).label),
            "Comentário": view["comentario_revisao"].fillna(""),
        }
    ).reset_index(drop=True)

    edited = st.data_editor(
        table,
        hide_index=True,
        width="stretch",
        disabled=[c for c in table.columns if c not in ("Decisão", "Comentário")],
        column_config={
            "Decisão": st.column_config.SelectboxColumn(
                "Decisão", options=[d.label for d in DECISIONS], required=True, width="medium"
            ),
            "Comentário": st.column_config.TextColumn("Comentário", width="medium"),
            "Detalhe": st.column_config.TextColumn("Detalhe", width="large"),
            "Nº": st.column_config.NumberColumn("Nº", format="%d", width="small"),
        },
        key=f"rev_editor_{audit['id']}_{scope}",
    )

    changed = edited[(edited["Decisão"] != table["Decisão"]) | (edited["Comentário"] != table["Comentário"])]
    if st.button(f"Salvar decisões ({len(changed)} alterada(s))", type="primary", disabled=changed.empty):
        for _, row in changed.iterrows():
            db.add_review(int(row["Nº"]), LABEL_TO_DECISION[row["Decisão"]], row["Comentário"])
        st.success(f"{len(changed)} decisão(ões) registrada(s).")
        st.rerun()

# ------------------------------------------------------------------ detalhe individual
st.divider()
st.subheader("Revisar uma ocorrência em detalhe")
# Mesmo recorte da tabela acima (pendentes primeiro); a ocorrência vinda da Conferência entra sempre.
preferred = st.session_state.pop("review_occurrence_id", None)
ids = [int(i) for i in (view["id"] if not view.empty else occ["id"])]
if preferred is not None and preferred not in ids and preferred in set(occ["id"].astype(int)):
    ids.insert(0, int(preferred))
if ids:
    chosen = st.selectbox(
        "Ocorrência",
        ids,
        index=ids.index(preferred) if preferred in ids else 0,
        format_func=lambda i: (
            lambda r: (
                f"nº {i} — {DivergenceType(r['tipo']).label} — {r['paciente'] or '—'} ({format_date_br(r['data'])})"
            )
        )(occ.set_index("id").loc[i]),
        key=f"rev_detail_{audit['id']}",
    )
    item = occ.set_index("id").loc[chosen]
    st.markdown(badge_html(item["tipo"]), unsafe_allow_html=True)
    st.write(item["detalhe"])
    c1, c2 = st.columns(2)
    with c1:
        render_record_panel("SimplesVet", item["registro_sv_id"], db)
    with c2:
        other = (
            item["registro_relacionado_id"]
            if item["tipo"] == DivergenceType.POSSIVEL_DUPLICIDADE
            else item["registro_pl_id"]
        )
        render_record_panel(
            "Petlove" if item["tipo"] != DivergenceType.POSSIVEL_DUPLICIDADE else "Registro repetido", other, db
        )

    with st.form(f"review_form_{chosen}"):
        current = ReviewDecision(item["decisao"])
        decision = st.radio(
            "Decisão",
            [d for d in DECISIONS if d != ReviewDecision.PENDENTE],
            index=max(0, [d for d in DECISIONS if d != ReviewDecision.PENDENTE].index(current))
            if current != ReviewDecision.PENDENTE
            else 0,
            format_func=lambda d: d.label,
            horizontal=True,
        )
        comment = st.text_area("Comentário (opcional)", placeholder="Ex.: lançamento corrigido na Petlove em 05/12.")
        if st.form_submit_button("Registrar decisão", type="primary"):
            db.add_review(int(chosen), decision, comment)
            st.success("Decisão registrada.")
            st.rerun()

    history = db.review_history(int(chosen))
    if not history.empty:
        history["decisao"] = history["decisao"].map(lambda d: ReviewDecision(d).label)
        st.markdown("**Histórico de decisões**")
        st.dataframe(
            history.rename(columns={"decisao": "Decisão", "comentario": "Comentário", "criado_em": "Data"}),
            hide_index=True,
            width="stretch",
        )
