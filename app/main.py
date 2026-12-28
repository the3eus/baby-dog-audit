"""Baby Dog Audit — ponto de entrada da interface.

Execute a partir da raiz do projeto:
    streamlit run app/main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.ui.components import sidebar_brand  # noqa: E402
from app.ui.theme import inject_css  # noqa: E402

st.set_page_config(
    page_title="Baby Dog Audit",
    page_icon="🐾",
    layout="wide",
    initial_sidebar_state="auto",
)
inject_css()

pages = {
    "Auditoria": [
        st.Page("views/dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
        st.Page("views/conferencia_massa.py", title="Conferência em massa (PDF)", icon=":material/library_add_check:"),
        st.Page("views/nova_auditoria.py", title="Nova auditoria", icon=":material/upload_file:"),
        st.Page("views/conferencia.py", title="Conferência", icon=":material/compare_arrows:"),
        st.Page("views/revisao.py", title="Revisão de divergências", icon=":material/fact_check:"),
        st.Page("views/historico.py", title="Histórico", icon=":material/history:"),
    ],
    "Configuração": [
        st.Page("views/configuracoes.py", title="Regras e equivalências", icon=":material/tune:"),
    ],
}

navigation = st.navigation(pages)
sidebar_brand()
navigation.run()
