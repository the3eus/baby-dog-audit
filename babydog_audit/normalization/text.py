"""Normalização de textos (nomes de pacientes, tutores, veterinários, procedimentos)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_PUNCT = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACES = re.compile(r"\s+")

# Títulos profissionais removidos apenas do nome do veterinário.
_VET_TITLES = {"dr", "dra", "doutor", "doutora", "mv", "med", "vet", "medico", "medica", "veterinario", "veterinaria"}


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    try:
        # NaN / NaT / pd.NA
        if value != value:  # noqa: PLR0124
            return True
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text == "" or text.lower() in {"nan", "nat", "none", "null", "-", "—", "n/a"}


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def clean_display(value: Any) -> str | None:
    """Texto para exibição: preserva acentos/maiúsculas, remove espaços sobrando."""
    if is_blank(value):
        return None
    return _SPACES.sub(" ", str(value)).strip()


def normalize_text(value: Any) -> str:
    """Forma canônica para comparação: minúsculas, sem acentos, sem pontuação."""
    if is_blank(value):
        return ""
    text = strip_accents(str(value)).lower()
    text = text.replace("_", " ")
    text = _PUNCT.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def normalize_vet(value: Any) -> str:
    """Remove títulos como 'Dr.', 'Dra.', 'M.V.' antes de comparar veterinários."""
    text = re.sub(r"\bm v\b", " ", normalize_text(value))  # "M.V." vira "m v" após normalizar
    tokens = [t for t in text.split() if t not in _VET_TITLES]
    return " ".join(tokens)


def normalize_header(value: Any) -> str:
    """Normaliza cabeçalhos de colunas para sugerir mapeamentos."""
    return normalize_text(value)
