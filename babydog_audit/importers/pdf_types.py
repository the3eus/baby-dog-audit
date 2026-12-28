"""Contrato entre o leitor de PDF e o restante do sistema.

O leitor (``pdf_reader``) devolve uma ``RawTable`` comum, com ``file_type="pdf"``
e o atributo ``pdf`` preenchido com um ``PdfInfo``. Assim o mapeamento, a
normalização e o motor de conferência não precisam saber que a origem é um PDF.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class DeclaredTotal:
    """Total impresso no próprio relatório (usado para provar que nenhuma linha se perdeu)."""

    label: str  # texto como está no PDF, ex.: "Total geral"
    kind: str  # "valor" | "quantidade"
    amount: Decimal
    page: int  # 1 = primeira página
    # True quando o total se refere ao relatório inteiro; False para subtotais de grupo/página.
    is_grand_total: bool = False
    # Coluna de RawTable.df em que o total está impresso (soma daquela coluna). Vazio quando o total
    # não está alinhado a uma coluna: nesse caso "quantidade" é o número de registros declarado.
    column: str = ""


@dataclass
class PdfInfo:
    pages: int
    # "tabela" (com linhas desenhadas), "texto" (colunas alinhadas sem linhas) ou "ficha" (rótulo: valor)
    strategy: str
    # Texto fora da tabela (título, período, filtros, rodapé): usado para reconhecer origem e período.
    context_text: str = ""
    metadata: dict[str, str] = field(default_factory=dict)  # Producer, Creator, Title...
    row_pages: list[int] = field(default_factory=list)  # página (1..n) de cada linha de RawTable.df
    declared_totals: list[DeclaredTotal] = field(default_factory=list)
    # Linhas de texto da área da tabela que não viraram registro (nunca descartar em silêncio).
    skipped_lines: list[str] = field(default_factory=list)
    # Colunas criadas a partir de rótulos de grupo/cabeçalho (ex.: "Cliente: Fulano" repetido nas linhas abaixo).
    context_columns: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Coluna impressa só na primeira linha de cada grupo -> cópia preenchida para baixo
    # (ex.: {"Data": "Data (preenchido)"}). A coluna original fica como está no PDF.
    filled_columns: dict[str, str] = field(default_factory=dict)
    unreadable_pages: list[int] = field(default_factory=list)  # páginas digitalizadas, sem texto
