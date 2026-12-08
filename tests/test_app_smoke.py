"""Abre cada página da interface (sem navegador) com dados fictícios e verifica que não há erros."""

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
MAIN = str(Path(__file__).resolve().parents[1] / "app" / "main.py")
PAGES = [
    "views/dashboard.py",
    "views/nova_auditoria.py",
    "views/conferencia.py",
    "views/revisao.py",
    "views/historico.py",
    "views/configuracoes.py",
]


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    import streamlit as st

    monkeypatch.setenv("BABYDOG_DB_PATH", str(tmp_path / "app.db"))
    st.cache_resource.clear()
    yield tmp_path / "app.db"
    st.cache_resource.clear()


def _open(page=None):
    at = st_testing.AppTest.from_file(MAIN, default_timeout=60)
    at.run()
    if page:
        at.switch_page(page)
        at.run()
    return at


def test_pages_open_without_data(app_db):
    for page in PAGES:
        at = _open(page)
        assert not at.exception, f"{page}: {[e.value for e in at.exception]}"


def test_demo_flow_and_pages_with_data(app_db):
    at = _open("views/nova_auditoria.py")
    next(b for b in at.button if "fictícios" in b.label).click().run()
    assert not at.exception
    assert app_db.exists()

    for page in PAGES:
        at = _open(page)
        assert not at.exception, f"{page}: {[e.value for e in at.exception]}"

    at = _open("views/dashboard.py")
    html = " ".join(m.value for m in at.markdown)
    assert "DADOS FICTÍCIOS" in html  # aviso explícito de dados fictícios
