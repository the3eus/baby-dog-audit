"""Interpretação de datas em formatos variados (padrão brasileiro primeiro)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from babydog_audit.normalization.text import is_blank

# Formatos oferecidos na interface. "auto" tenta todos na ordem abaixo.
DATE_FORMATS: dict[str, str] = {
    "auto": "Automático (DD/MM/AAAA primeiro)",
    "%d/%m/%Y": "DD/MM/AAAA",
    "%d/%m/%y": "DD/MM/AA",
    "%Y-%m-%d": "AAAA-MM-DD",
    "%d-%m-%Y": "DD-MM-AAAA",
    "%d.%m.%Y": "DD.MM.AAAA",
    "%Y/%m/%d": "AAAA/MM/DD",
    "%m/%d/%Y": "MM/DD/AAAA (americano)",
}

_AUTO_ORDER = ["%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"]
_TIME_SUFFIX = re.compile(r"[ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")
_EXCEL_EPOCH = date(1899, 12, 30)


class DateParseError(ValueError):
    pass


def parse_date(value: Any, fmt: str = "auto") -> date | None:
    """Converte para ``date``. Retorna ``None`` se vazio; levanta erro se inválido.

    Aceita ``date``/``datetime``/``pandas.Timestamp``, número serial do Excel
    e textos com ou sem horário.
    """
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "to_pydatetime"):  # pandas.Timestamp
        return value.to_pydatetime().date()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _from_excel_serial(float(value), value)

    text = str(value).strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", text):
        return _from_excel_serial(float(text), value)
    text = _TIME_SUFFIX.sub("", text).strip()

    formats = _AUTO_ORDER if fmt == "auto" else [fmt]
    for candidate in formats:
        try:
            return datetime.strptime(text, candidate).date()
        except ValueError:
            continue
    raise DateParseError(f"Data não reconhecida: {value!r}")


def try_parse_date(value: Any, fmt: str = "auto") -> tuple[date | None, str | None]:
    try:
        return parse_date(value, fmt), None
    except DateParseError as exc:
        return None, str(exc)


def format_date_br(value: Any) -> str:
    if value is None or is_blank(value):
        return "—"
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    return value.strftime("%d/%m/%Y")


def _from_excel_serial(serial: float, original: Any) -> date:
    # Faixa plausível: 1954 a 2119. Fora disso, provavelmente não é data.
    if not 20000 <= serial <= 80000:
        raise DateParseError(f"Número não parece uma data do Excel: {original!r}")
    return _EXCEL_EPOCH + timedelta(days=int(serial))
