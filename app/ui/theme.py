"""Identidade visual: tema escuro administrativo."""

from __future__ import annotations

import streamlit as st

SURFACE = "#0F1420"
PANEL = "#172033"
BORDER = "#24304A"
TEXT = "#E6EAF2"
MUTED = "#8A97B1"
PRIMARY = "#5B8DEF"

_CSS = f"""
<style>
:root {{
  --bd-surface: {SURFACE}; --bd-panel: {PANEL}; --bd-border: {BORDER};
  --bd-text: {TEXT}; --bd-muted: {MUTED}; --bd-primary: {PRIMARY};
}}
.block-container {{ padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1400px; }}
h1, h2, h3 {{ letter-spacing: -0.01em; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid var(--bd-border); }}

/* Cabeçalho de página */
.bd-header {{ margin-bottom: 1.2rem; }}
.bd-header h1 {{ font-size: 1.75rem; margin: 0; padding: 0; font-weight: 700; }}
.bd-header p {{ color: var(--bd-muted); margin: .25rem 0 0 0; font-size: .95rem; }}

/* Marca no menu lateral */
.bd-brand {{ display: flex; align-items: center; gap: .6rem; padding: .2rem 0 .8rem 0; }}
.bd-brand .logo {{ width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center;
  background: linear-gradient(135deg, #5B8DEF, #8B5CF6); font-size: 1.25rem; }}
.bd-brand .name {{ font-weight: 700; font-size: 1.05rem; line-height: 1.1; }}
.bd-brand .sub {{ color: var(--bd-muted); font-size: .75rem; }}
.bd-local {{ font-size: .75rem; color: var(--bd-muted); border: 1px solid var(--bd-border);
  border-radius: 8px; padding: .45rem .6rem; margin-top: .4rem; }}

/* Cards de indicadores (grade responsiva) */
.bd-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: .2rem 0 1.2rem 0; }}
.bd-kpi {{ background: var(--bd-panel); border: 1px solid var(--bd-border); border-radius: 14px;
  padding: 14px 16px 12px 16px; position: relative; overflow: hidden; }}
.bd-kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px; background: var(--accent, {PRIMARY}); }}
.bd-kpi .label {{ color: var(--bd-muted); font-size: .72rem; text-transform: uppercase; letter-spacing: .07em; font-weight: 600; }}
.bd-kpi .value {{ color: var(--bd-text); font-size: 1.85rem; font-weight: 700; line-height: 1.25; margin-top: 2px; }}
.bd-kpi .hint {{ color: var(--bd-muted); font-size: .78rem; }}

/* Etiquetas (badges) de tipo de divergência */
.bd-badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .76rem; font-weight: 600;
  border: 1px solid; white-space: nowrap; margin: 2px 4px 2px 0; }}

/* Faixa de dados fictícios */
.bd-ficticio {{ background: rgba(250, 204, 21, .10); border: 1px solid #FACC15; color: #FDE68A;
  padding: 10px 14px; border-radius: 10px; font-weight: 600; margin-bottom: 1rem; font-size: .9rem; }}

/* Painel de detalhe */
.bd-panel {{ background: var(--bd-panel); border: 1px solid var(--bd-border); border-radius: 12px; padding: 14px 16px; }}
.bd-panel h4 {{ margin: 0 0 .5rem 0; font-size: .95rem; }}
.bd-kv {{ display: grid; grid-template-columns: 120px 1fr; gap: 4px 10px; font-size: .88rem; }}
.bd-kv .k {{ color: var(--bd-muted); }}

@media (max-width: 640px) {{
  .block-container {{ padding-top: 3.2rem; }}
  .bd-kpi .value {{ font-size: 1.45rem; }}
  .bd-header h1 {{ font-size: 1.4rem; }}
  .bd-kv {{ grid-template-columns: 100px 1fr; }}
}}
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
