"""Abre cada página da interface (sem navegador) com dados fictícios e verifica que não há erros."""

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
MAIN = str(Path(__file__).resolve().parents[1] / "app" / "main.py")
PAGES = [
    "views/dashboard.py",
    "views/conferencia_massa.py",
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


def test_bulk_demo_shows_what_was_left_out(app_db):
    at = _open("views/conferencia_massa.py")
    at.button(key="bulk_demo").click().run()
    assert not at.exception, [e.value for e in at.exception]
    for page in PAGES:
        at = _open(page)
        assert not at.exception, f"{page}: {[e.value for e in at.exception]}"

    at = _open("views/conferencia.py")
    text = " ".join([m.value for m in at.markdown] + [i.value for i in at.info])
    assert "Período conferido: **01/11/2026 a 30/11/2026**" in text and "fora do período comum" in text
    # Nada some calado: os particulares são contados, mas não entram na lista de divergências
    assert "2 atendimento(s) do SimplesVet parecem particulares" in text
    assert "PROVAVEL_PARTICULAR" not in at.multiselect[0].value and "GLOSADO" in at.multiselect[0].value


def test_bulk_page_confirms_each_layout_once(app_db):
    header = "Data;Paciente;Tutor;Procedimento;Valor;Situação\n"
    sv = [
        (f"sv{i}.csv", (header + f"0{i}/11/2026;Pet{i};Ana Lima;Consulta;R$ 100,00;Realizado\n").encode())
        for i in (1, 2)
    ]
    pl = [
        (
            "pl.csv",
            (
                header + "01/11/2026;Pet1;Ana Lima;Consulta;R$ 90,00;Realizado\n"
                "02/11/2026;Pet2;Ana Lima;Consulta;R$ 100,00;Realizado\n"
            ).encode(),
        )
    ]
    at = _open("views/conferencia_massa.py")
    at.file_uploader[0].set_value(_files(sv))
    at.file_uploader[1].set_value(_files(pl)).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.button(key="bulk_run").disabled
    confirmed = 0
    while confirm := [b for b in at.button if b.label == "Confirmar este formato"]:
        assert at.button(key="bulk_run").disabled
        confirm[0].click().run()
        assert not at.exception, [e.value for e in at.exception]
        confirmed += 1
    assert confirmed == 2  # um por layout, não um por arquivo
    assert not at.button(key="bulk_run").disabled
    at.button(key="bulk_run").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Divergências" in m.value for m in at.markdown)

    at = _open("views/conferencia_massa.py")  # nova sessão, mesmos layouts: nada a confirmar
    at.file_uploader[0].set_value(_files(sv[:1])).run()
    assert not [b for b in at.button if b.label == "Confirmar este formato"]


def _files(uploads):
    return [(name, content, "text/csv") for name, content in uploads]
