"""Tipos que representam um registro montado a partir das linhas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.columns import _Cells
    from babydog_audit.importers.pdf.layout import _Line


DEFAULT_GROUP = "Grupo"


@dataclass
class _Record:
    page: int
    index: int
    table: int
    cells: dict[int, str]
    context: dict[str, str] = field(default_factory=dict)
    spans: set[int] = field(default_factory=set)  # colunas mescladas com as linhas de baixo


@dataclass
class _Body:
    """Linha do corpo da tabela já associada às colunas."""

    line: _Line
    cells: _Cells
    anchor: bool
    strong: set[int]  # colunas-chave preenchidas nesta linha
