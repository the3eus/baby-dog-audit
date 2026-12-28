"""C. Conferência — resultado da comparação."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.batch import batch_summary
from app.ui.components import (
    audit_selector,
    badge_html,
    components_bars,
    fictitious_banner,
    get_db,
    kpi_grid,
    OCCURRENCE_COLUMN_CONFIG,
    no_audit_message,
    occurrences_for_display,
    page_header,
    render_record_panel,
    style_occurrences,
)
from babydog_audit.domain.enums import AuditType, DivergenceType, MatchLevel, ReviewDecision

db = get_db()
page_header("Conferência", "Resultado da comparação entre SimplesVet e Petlove.")

audit = audit_selector("conf_audit")
if audit is None:
    no_audit_message()
    st.stop()

fictitious_banner(bool(audit["ficticio"]))
resumo = audit["resumo"]
occ = db.load_occurrences(audit["id"])

st.caption(
    f"{AuditType(audit['tipo']).label} · SimplesVet: **{audit['arquivo_simplesvet']}** · "
    f"Petlove: **{audit['arquivo_petlove']}**"
)
pend = int((occ["requer_revisao"] & occ["decisao"].isin(["PENDENTE", "NECESSITA_INVESTIGACAO"])).sum())
kpi_grid(
    [
        ("Registros SimplesVet", resumo["registros_simplesvet"], "linhas importadas", "#5B8DEF"),
        ("Registros Petlove", resumo["registros_petlove"], "linhas importadas", "#5B8DEF"),
        ("Pares conciliados", resumo["pares_conciliados"], "correspondências 1:1", "#2EBD85"),
        ("Divergências", resumo["divergencias"], "ocorrências a analisar", "#EF4444"),
        ("Pendências", pend, "sem decisão de revisão", "#FACC15"),
    ]
)

levels = resumo.get("por_nivel", {})
st.markdown(
    "**Níveis de correspondência:** "
    + " · ".join(f"{MatchLevel(k).label.replace('Correspondência ', '')}: **{v}**" for k, v in levels.items())
)
private = resumo.get("por_tipo", {}).get(DivergenceType.PROVAVEL_PARTICULAR.value, 0)
if private:
    st.info(
        f"**{private} atendimento(s) do SimplesVet parecem particulares**: o paciente não aparece em nenhum arquivo da "
        "Petlove. Eles não contam como divergência. Para vê-los, marque *Provável particular* em *Tipos de ocorrência*."
    )
batch_summary(audit, db)
if resumo.get("registros_ignorados"):
    st.warning(
        f"{resumo['registros_ignorados']} registro(s) foram ignorados por falta de dados obrigatórios "
        "(veja a pré-visualização normalizada na importação)."
    )
if audit["tipo"] == AuditType.FINANCEIRA:
    st.info(
        "Auditoria financeira: valores só são comparados entre lançamentos da **mesma natureza** "
        "(autorizado, recebimento, ajuste, comissão...). Naturezas que só existem em um dos arquivos aparecem "
        "como *Sem contraparte comparável*."
    )

# ------------------------------------------------------------------ filtros
counts = occ["tipo"].value_counts().to_dict()
present = [t for t in DivergenceType if counts.get(t.value)]
st.markdown(" ".join(badge_html(t.value, counts[t.value]) for t in present), unsafe_allow_html=True)

f1, f2 = st.columns([3, 1])
default_types = [t.value for t in present if t.is_divergence]
selected = f1.multiselect(
    "Tipos de ocorrência",
    [t.value for t in present],
    default=default_types,
    format_func=lambda v: f"{DivergenceType(v).label} ({counts[v]})",
    key=f"conf_types_{audit['id']}",
)
search = f2.text_input("Buscar paciente ou tutor", key=f"conf_search_{audit['id']}")
only_review = st.toggle("Somente o que exige revisão humana", value=False, key=f"conf_rev_{audit['id']}")

view = occ[occ["tipo"].isin(selected)] if selected else occ.iloc[0:0]
if search:
    s = search.strip().lower()
    view = view[
        view[["paciente", "tutor", "paciente_petlove", "tutor_petlove"]]
        .fillna("")
        .apply(lambda r: any(s in str(v).lower() for v in r), axis=1)
    ]
if only_review:
    view = view[view["requer_revisao"]]

st.caption(f"{len(view)} ocorrência(s). Clique em uma linha para ver o detalhe lado a lado.")
display = occurrences_for_display(view)
event = st.dataframe(
    style_occurrences(display),
    width="stretch",
    height=min(560, 38 + 35 * max(1, len(display))),
    on_select="rerun",
    selection_mode="single-row",
    key=f"conf_table_{audit['id']}",
    column_config=OCCURRENCE_COLUMN_CONFIG,
)

# ------------------------------------------------------------------ detalhe
rows = event.selection.rows if event and event.selection else []
if rows:
    item = view.iloc[rows[0]]
    st.divider()
    st.markdown(
        f"### Ocorrência nº {int(item['id'])} &nbsp; {badge_html(item['tipo'])}", unsafe_allow_html=True
    )
    st.write(item["detalhe"])
    left, mid, right = st.columns([5, 3, 5], gap="medium")
    with left:
        render_record_panel("SimplesVet", item["registro_sv_id"], db)
    with mid:
        if pd.notna(item["score"]):
            nivel = MatchLevel(item["nivel"]).label if isinstance(item["nivel"], str) else None
            st.metric("Pontuação", f"{item['score']:.0f}/100", nivel, delta_color="off", delta_arrow="off")
        components_bars(item["componentes_json"])
        st.caption(f"Revisão atual: **{ReviewDecision(item['decisao']).label}**")
        if st.button("Revisar esta ocorrência", type="primary", width="stretch"):
            st.session_state["review_occurrence_id"] = int(item["id"])
            st.switch_page("views/revisao.py")
    with right:
        if item["tipo"] == DivergenceType.POSSIVEL_DUPLICIDADE:
            render_record_panel("Registro repetido (mesmo arquivo)", item["registro_relacionado_id"], db)
        else:
            render_record_panel("Petlove", item["registro_pl_id"], db)
