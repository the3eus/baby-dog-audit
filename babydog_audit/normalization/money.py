"""Conversão de valores monetários no formato brasileiro (e variações)."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from babydog_audit.normalization.text import is_blank

_THOUSANDS_DOT_ONLY = re.compile(r"^\d{1,3}(\.\d{3})+$")
_THOUSANDS_COMMA_ONLY = re.compile(r"^\d{1,3}(,\d{3}){2,}$")
_ALLOWED = re.compile(r"[^0-9,.\-]")


class MoneyParseError(ValueError):
    pass


def parse_brl(value: Any) -> Decimal | None:
    """Converte um valor para ``Decimal`` com 2 casas.

    Aceita, entre outros: ``"R$ 1.234,56"``, ``"1234,56"``, ``"1.234"``,
    ``"1234.56"``, ``"1,234.56"``, ``"-R$ 10,00"``, ``"(10,00)"``, ``"10,00-"``,
    números ``int``/``float`` vindos do Excel. Retorna ``None`` para vazio.
    Levanta ``MoneyParseError`` se o texto não for interpretável.
    """
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise MoneyParseError(f"Valor inválido: {value!r}")
    if isinstance(value, (int, float, Decimal)):
        return _quantize(Decimal(str(value)))

    raw = str(value).strip()
    negative = False
    if raw.startswith("(") and raw.endswith(")"):
        negative, raw = True, raw[1:-1]
    if raw.endswith("-"):
        negative, raw = True, raw[:-1]
    raw = raw.replace(" ", " ")
    raw = re.sub(r"(?i)r\$|brl", "", raw).strip()
    if raw.startswith("-"):
        negative, raw = True, raw[1:]
    raw = raw.replace(" ", "")
    if _ALLOWED.search(raw) or raw == "":
        raise MoneyParseError(f"Valor monetário não reconhecido: {value!r}")
    if raw.count("-"):
        raise MoneyParseError(f"Valor monetário não reconhecido: {value!r}")

    has_dot, has_comma = "." in raw, "," in raw
    if has_dot and has_comma:
        # O último separador é o decimal.
        if raw.rfind(",") > raw.rfind("."):
            number = raw.replace(".", "").replace(",", ".")  # 1.234,56
        else:
            number = raw.replace(",", "")  # 1,234.56
    elif has_comma:
        number = raw.replace(",", "") if _THOUSANDS_COMMA_ONLY.match(raw) else raw.replace(",", ".")
        if number.count(".") > 1:
            raise MoneyParseError(f"Valor monetário não reconhecido: {value!r}")
    elif has_dot:
        # "1.234" / "12.345.678" no padrão brasileiro são milhares.
        number = raw.replace(".", "") if _THOUSANDS_DOT_ONLY.match(raw) else raw
        if number.count(".") > 1:
            raise MoneyParseError(f"Valor monetário não reconhecido: {value!r}")
    else:
        number = raw

    try:
        result = Decimal(number)
    except InvalidOperation as exc:
        raise MoneyParseError(f"Valor monetário não reconhecido: {value!r}") from exc
    return _quantize(-result if negative else result)


def try_parse_brl(value: Any) -> tuple[Decimal | None, str | None]:
    """Versão que não levanta exceção: retorna (valor, mensagem_de_erro)."""
    try:
        return parse_brl(value), None
    except MoneyParseError as exc:
        return None, str(exc)


def format_brl(value: Any) -> str:
    """Formata para exibição: ``R$ 1.234,56``."""
    if value is None or is_blank(value):
        return "—"
    amount = Decimal(str(value))
    sign = "-" if amount < 0 else ""
    text = f"{abs(amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sign}R$ {text}"


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
