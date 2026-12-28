from datetime import date, datetime
from decimal import Decimal

import pytest

from babydog_audit.domain.enums import NaturezaValor, StatusAtendimento
from babydog_audit.normalization.dates import DateParseError, format_date_br, parse_date
from babydog_audit.normalization.money import MoneyParseError, format_brl, parse_brl
from babydog_audit.normalization.status import normalize_natureza, normalize_status
from babydog_audit.normalization.text import is_blank, normalize_text, normalize_vet


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("R$ 1.234,56", "1234.56"),
        ("R$1.234,56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1234,56", "1234.56"),
        ("180,00", "180.00"),
        ("1.234", "1234.00"),
        ("1.234.567,89", "1234567.89"),
        ("1234.56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("-R$ 10,00", "-10.00"),
        ("R$ -10,00", "-10.00"),
        ("(10,00)", "-10.00"),
        ("10,00-", "-10.00"),
        ("R$ 250,00", "250.00"),
        ("0", "0.00"),
        (180, "180.00"),
        (180.5, "180.50"),
        (1850.0, "1850.00"),
    ],
)
def test_parse_brl(raw, expected):
    assert parse_brl(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "  ", "-", "—", float("nan")])
def test_parse_brl_blank(raw):
    assert parse_brl(raw) is None


@pytest.mark.parametrize("raw", ["abc", "R$ 12,34,56,7", "1-2", "12.34.56", True])
def test_parse_brl_invalid(raw):
    with pytest.raises(MoneyParseError):
        parse_brl(raw)


def test_format_brl():
    assert format_brl(1234.5) == "R$ 1.234,50"
    assert format_brl(-150) == "-R$ 150,00"
    assert format_brl(None) == "—"


@pytest.mark.parametrize(
    ("raw", "fmt", "expected"),
    [
        ("03/11/2026", "auto", date(2026, 11, 3)),
        ("03/11/26", "auto", date(2026, 11, 3)),
        ("2026-11-03", "auto", date(2026, 11, 3)),
        ("2026-11-03T14:30:00", "auto", date(2026, 11, 3)),
        ("03/11/2026 14:30", "auto", date(2026, 11, 3)),
        ("03-11-2026", "auto", date(2026, 11, 3)),
        ("03.11.2026", "auto", date(2026, 11, 3)),
        ("11/03/2026", "%m/%d/%Y", date(2026, 11, 3)),
        (datetime(2026, 11, 3, 9, 0), "auto", date(2026, 11, 3)),
        (date(2026, 11, 3), "auto", date(2026, 11, 3)),
        (46329, "auto", date(2026, 11, 3)),  # número serial do Excel
        ("46329", "auto", date(2026, 11, 3)),
    ],
)
def test_parse_date(raw, fmt, expected):
    assert parse_date(raw, fmt) == expected


def test_parse_date_dayfirst_by_default():
    # Padrão brasileiro: 05/11 é 5 de novembro, não 11 de maio.
    assert parse_date("05/11/2026") == date(2026, 11, 5)


@pytest.mark.parametrize("raw", ["31/02/2026", "ontem", "2026-13-01", 123])
def test_parse_date_invalid(raw):
    with pytest.raises(DateParseError):
        parse_date(raw)


def test_parse_date_blank():
    assert parse_date("") is None
    assert parse_date(None) is None


def test_format_date_br():
    assert format_date_br(date(2026, 11, 3)) == "03/11/2026"
    assert format_date_br("2026-11-03") == "03/11/2026"


def test_normalize_text_removes_accents_case_and_punctuation():
    assert normalize_text("  Paçoca  ") == "pacoca"
    assert normalize_text("José Antônio") == "jose antonio"
    assert normalize_text("Cláudia M. Martins") == "claudia m martins"
    assert normalize_text(None) == ""


def test_normalize_vet_removes_titles():
    assert normalize_vet("Dra. Helena Prado") == "helena prado"
    assert normalize_vet("Dr Caio Fontes") == "caio fontes"
    assert normalize_vet("M.V. Ana") == "ana"


def test_is_blank():
    assert is_blank(None) and is_blank("") and is_blank("nan") and is_blank(float("nan"))
    assert not is_blank("0") and not is_blank(0)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Realizado", StatusAtendimento.REALIZADO),
        ("Concluído", StatusAtendimento.REALIZADO),
        ("CANCELADO", StatusAtendimento.CANCELADO),
        ("Não realizado", StatusAtendimento.CANCELADO),
        ("Negado", StatusAtendimento.CANCELADO),
        ("Agendado", StatusAtendimento.AGENDADO),
        ("Aguardando", StatusAtendimento.PENDENTE),
        ("ok", StatusAtendimento.REALIZADO),
        ("Baixado", StatusAtendimento.REALIZADO),
        ("Baixa parcial", StatusAtendimento.REALIZADO),
        ("Em atendimento", StatusAtendimento.PENDENTE),
        ("Em aberto", StatusAtendimento.PENDENTE),
        ("Orçamento", StatusAtendimento.ORCAMENTO),
        ("Glosado", StatusAtendimento.GLOSADO),
        ("", StatusAtendimento.DESCONHECIDO),
        ("xpto", StatusAtendimento.DESCONHECIDO),
    ],
)
def test_normalize_status(raw, expected):
    assert normalize_status(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Valor autorizado", NaturezaValor.AUTORIZADO),
        ("Repasse", NaturezaValor.RECEBIMENTO),
        ("Recebimento", NaturezaValor.RECEBIMENTO),
        ("Comissão", NaturezaValor.COMISSAO),
        ("Ajuste", NaturezaValor.AJUSTE),
        ("Glosa", NaturezaValor.AJUSTE),
        ("Coparticipação", NaturezaValor.COPARTICIPACAO),
        ("Repasse Petlove em aberto", NaturezaValor.RECEBIMENTO),
        ("Valor líquido", NaturezaValor.COBRADO),
        ("COBRADO", NaturezaValor.COBRADO),
        ("qualquer coisa", NaturezaValor.OUTRO),
        ("", None),
    ],
)
def test_normalize_natureza(raw, expected):
    assert normalize_natureza(raw) == expected
