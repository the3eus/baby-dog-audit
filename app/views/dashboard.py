"""A. Dashboard."""

from __future__ import annotations

import json

import altair as alt
import pandas as pd
import streamlit as st

from app.ui.components import fictitious_banner, get_db, kpi_grid, page_header
from app.ui.theme import BORDER, MUTED, PANEL, PRIMARY, TEXT
from babydog_audit.domain.enums import AuditType, DivergenceType

db = get_db()
page_header("Dashboard", "Visão geral das importações, conferências e pendências de revisão.")

m = db.dashboard_metrics()
audits = db.list_audits()
fictitious_banner(bool(m["ficticios"]))

kpi_grid(
    [
        (
            "Registros importados",
            f"{m['registros_importados']:,}".replace(",", "."),
            f"{m['importacoes']} importação(ões)",
            PRIMARY,
        ),
        (
            "Registros conferidos",
            f"{m['registros_conferidos']:,}".replace(",", "."),
            f"em {m['auditorias']} auditoria(s)",
            "#2EBD85",
        ),
        ("Divergências", m["divergencias"], "ocorrências a analisar", "#EF4444"),
        ("Pendências", m["pendencias"], "aguardando decisão humana", "#FACC15"),
    ]
)

if audits.empty:
    st.info(
        "Ainda não há auditorias. Em **Conferência em massa** você envia todos os PDFs do SimplesVet e da Petlove "
        "de uma vez, ou vê uma demonstração com **dados fictícios**."
    )
    if st.button("Começar a conferência", type="primary"):
        st.switch_page("views/conferencia_massa.py")
    st.stop()

last = audits.iloc[0]
resumo = json.loads(last["resumo_json"])
por_tipo = resumo.get("por_tipo", {})

col_chart, col_side = st.columns([3, 2], gap="large")
with col_chart:
    st.subheader("Última auditoria — ocorrências por tipo")
    st.caption(
        f"Auditoria nº {last['id']} · {AuditType(last['tipo']).label} · {last['criado_em'][:16]}"
        + (" · FICTÍCIA" if last["ficticio"] else "")
    )
    chart_df = pd.DataFrame(
        [{"Tipo": DivergenceType(t).label, "Ocorrências": int(n)} for t, n in por_tipo.items() if n]
    ).sort_values("Ocorrências", ascending=False)
    if chart_df.empty:
        st.write("Sem ocorrências.")
    else:
        base = alt.Chart(chart_df).encode(
            y=alt.Y(
                "Tipo:N",
                sort="-x",
                title=None,
                axis=alt.Axis(labelColor=TEXT, labelLimit=220, ticks=False, domain=False),
            ),
            x=alt.X(
                "Ocorrências:Q",
                title=None,
                axis=alt.Axis(
                    labelColor=MUTED, gridColor=BORDER, gridWidth=1, domain=False, ticks=False, tickMinStep=1
                ),
            ),
            tooltip=[alt.Tooltip("Tipo:N"), alt.Tooltip("Ocorrências:Q")],
        )
        bars = base.mark_bar(color=PRIMARY, size=20, cornerRadiusEnd=4)
        labels = base.mark_text(align="left", dx=6, color=TEXT, fontWeight=600).encode(text="Ocorrências:Q")
        chart = (
            (bars + labels)
            .properties(height=max(160, 38 * len(chart_df)))
            .configure_view(stroke=None)
            .configure(background=PANEL)
        )
        st.altair_chart(chart, width="stretch")

with col_side:
    st.subheader("Resumo")
    st.markdown(
        f"""
- **{resumo.get("registros_simplesvet", 0)}** registros do SimplesVet · **{resumo.get("registros_petlove", 0)}** da Petlove
- **{resumo.get("pares_conciliados", 0)}** pares conciliados
- **{resumo.get("divergencias", 0)}** divergências · **{resumo.get("requer_revisao", 0)}** exigem revisão
- **{resumo.get("registros_ignorados", 0)}** registros ignorados por dados insuficientes
"""
    )
    c1, c2 = st.columns(2)
    if c1.button("Abrir conferência", type="primary", width="stretch"):
        st.session_state["audit_id"] = int(last["id"])
        st.switch_page("views/conferencia.py")
    if c2.button("Revisar pendências", width="stretch"):
        st.session_state["audit_id"] = int(last["id"])
        st.switch_page("views/revisao.py")

st.subheader("Histórico das auditorias")
hist = audits.copy()
hist["Resumo"] = hist["resumo_json"].map(json.loads)
table = pd.DataFrame(
    {
        "Nº": hist["id"],
        "Data": hist["criado_em"].str[:16],
        "Tipo": hist["tipo"].map(lambda t: AuditType(t).label),
        "Arquivo SimplesVet": hist["arquivo_simplesvet"],
        "Arquivo Petlove": hist["arquivo_petlove"],
        "Conferidos": hist["Resumo"].map(lambda r: r.get("registros_conferidos")),
        "Pares": hist["Resumo"].map(lambda r: r.get("pares_conciliados")),
        "Divergências": hist["Resumo"].map(lambda r: r.get("divergencias")),
        "Fictícia": hist["ficticio"].map(lambda f: "Sim" if f else "Não"),
    }
)
st.dataframe(table, hide_index=True, width="stretch")
