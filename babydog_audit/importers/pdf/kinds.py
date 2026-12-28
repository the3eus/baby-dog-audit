"""Tipos de conteúdo nos formatos brasileiros (data, dinheiro, número...)."""

from __future__ import annotations

import re

_DATE = r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})"

_TIME = r"\d{1,2}(?::\d{2}(?::\d{2})?h?|h\d{2})"

_NUMBER = r"(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}|\d{1,3}(?:,\d{3})*\.\d{2}"

_DATE_RE = re.compile(rf"{_DATE}(?:(?:\s*[,\-T]\s*|\s+)(?:[àa]s\s+)?{_TIME})?", re.I)

_TIME_RE = re.compile(_TIME, re.I)

_MONEY_RE = re.compile(
    rf"(?:[-+]?\s*(?:R\$\s*)?[-+]?\s*(?:{_NUMBER})\s*-?|\(\s*(?:R\$\s*)?-?(?:{_NUMBER})\s*\)"
    rf"|[-+]?\s*R\$\s*[-+]?\s*\d{{1,3}}(?:\.?\d{{3}})*)",
    re.I,
)

_INT_RE = re.compile(r"-?\d{1,3}(?:\.\d{3})+|-?\d{1,18}")

_CODE_RE = re.compile(r"#?[A-Z]{0,5}[-./]?\d{2,}(?:[-./]\d+)*", re.I)

_PERCENT_RE = re.compile(r"-?\d+(?:[.,]\d+)?\s*%")

_DASH_RE = re.compile(r"[-–—_.*]{1,3}")

_CURRENCY_ONLY_RE = re.compile(r"[-+(]?\s*R\$", re.I)

_EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")

_WEEKDAY = r"(?:segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo)(?:-feira)?"

_MONTHS = r"(?:janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"

_LONE_DATE_RE = re.compile(
    rf"(?:{_WEEKDAY}\s*[,\-–]?\s*)?(?:{_DATE}|\d{{1,2}}º?\s+de\s+{_MONTHS}(?:\s+de\s+\d{{4}})?)(?:\s*[,\-–(]?\s*{_WEEKDAY}\)?)?",
    re.I,
)


def _kind(text: str) -> str:
    """Tipo do conteúdo de uma célula: date, money, currency, time, int, code, percent, dash ou text."""
    if text[:1].isalpha() and not any(c.isdigit() for c in text) and not text.startswith(("R$", "r$")):
        return "text"
    if _DATE_RE.fullmatch(text):
        return "date"
    if _MONEY_RE.fullmatch(text):
        return "money"
    if _TIME_RE.fullmatch(text):
        return "time"
    if _INT_RE.fullmatch(text):
        return "int"
    if _PERCENT_RE.fullmatch(text):
        return "percent"
    if _DASH_RE.fullmatch(text):
        return "dash"
    if _CURRENCY_ONLY_RE.fullmatch(text):
        return "currency"
    if _CODE_RE.fullmatch(text):
        return "code"
    return "text"


_STRONG = {"date", "money"}

_TYPED = {"date", "money", "int", "code", "percent", "time"}


def _page_list(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"Página {numbers[0]}"
    shown = ", ".join(str(n) for n in numbers[:15])
    return f"Páginas {shown}" + (f" e mais {len(numbers) - 15}" if len(numbers) > 15 else "")
