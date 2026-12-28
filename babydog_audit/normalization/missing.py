"""Valores ausentes: o pandas troca ``None`` por ``NaN`` em colunas numéricas."""

from __future__ import annotations

from typing import Any


def is_null(value: Any) -> bool:
    """``None`` ou ``NaN``. Texto vazio NÃO conta (para isso, ``text.is_blank``)."""
    return value is None or (isinstance(value, float) and value != value)


def to_float(value: Any) -> float | None:
    return None if is_null(value) else float(value)
