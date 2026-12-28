"""Ruído de página: cabeçalho e rodapé repetidos, numeração, data de impressão."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.headers import _raw
from babydog_audit.importers.pdf.labels import (
    _PAGE_RE,
    _PAGE_SHORT_RE,
    _REPORT_LABEL_RE,
    _STAMP_RE,
    _URL_RE,
    _parse_pairs,
)
from babydog_audit.normalization.text import normalize_text

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Line


def _strip_page_numbers(lines: list[_Line], total_pages: int) -> list[_Line]:
    """Tira "Página 1 de 5" das linhas; o resto da linha continua valendo."""
    out = []
    for line in lines:
        edge = line.pos <= 2 or line.pos_end <= 3
        keep = []
        for chunk in line.chunks:
            text = chunk.text
            is_page = bool(_PAGE_RE.fullmatch(text))
            if not is_page and edge:
                m = _PAGE_SHORT_RE.fullmatch(text)
                alone = len(line.chunks) == 1 or bool(
                    line.chunks[0].kind == "text" and _URL_RE.match(line.chunks[0].text)
                )
                if (
                    m
                    and int(m.group(1)) == line.page
                    and (int(m.group(2)) == total_pages if m.group(2) else alone and line.pos_end == 0)
                ):
                    is_page = alone or ((line.pos_end == 0 or line.pos == 0) and not line.has({"money"}))
            if not is_page:
                keep.append(chunk)
        if keep:
            line.chunks = keep
            out.append(line)
    return out


def _stamp_lines(lines: list[_Line]) -> set[int]:
    """Endereço da página (navegador) e "Impresso em ..."."""
    noise = set()
    for i, ln in enumerate(lines):
        first = ln.chunks[0].text
        edge = ln.pos < 8 or ln.pos_end < 5
        if (edge and _URL_RE.match(first)) or (_STAMP_RE.match(first) and not ln.has({"money"})):
            noise.add(i)
    return noise


def _repeated_lines(lines: list[_Line], header_lines: set[int]) -> set[int]:
    """Cabeçalho e rodapé de página: a mesma linha, na mesma altura, no topo ou no fim de várias páginas."""
    where: dict[str, list[tuple[int, float]]] = defaultdict(list)
    pages: dict[int, list[int]] = defaultdict(list)
    for i, ln in enumerate(lines):
        pages[ln.page].append(i)
        where[_raw(ln)].append((ln.page, ln.y))

    def repeated(ln: _Line) -> bool:
        if ln.has({"money"}) or (ln.has({"date"}) and len(ln.chunks) > 2):
            return False
        pairs = _parse_pairs(ln)
        if pairs and not all(_REPORT_LABEL_RE.fullmatch(normalize_text(p.label)) for p in pairs):
            return False
        same = {page for page, y in where[_raw(ln)] if abs(y - ln.y) <= 2.5}
        return len(same) >= max(2, 0.6 * (len(pages) - 1))

    noise: set[int] = set()
    for members in pages.values():
        top: list[int] = []
        for i in members[:8]:
            if i in header_lines or not repeated(lines[i]):
                break
            top.append(i)
        # Sem cabeçalho de tabela logo abaixo, exige um espaço que separe do primeiro registro.
        while top and top[-1] + 1 not in header_lines and top[-1] != members[-1]:
            line, below = lines[top[-1]], lines[top[-1] + 1]
            if below.y - line.y > 1.7 * below.size or abs(line.size - below.size) > 0.6:
                break
            top.pop()
        noise.update(top)
        bottom: list[int] = []
        for i in reversed(members[-5:]):
            if i in header_lines or i in noise or not repeated(lines[i]):
                break
            bottom.append(i)
        # O rodapé fica afastado da tabela; uma última linha de registro, não.
        while bottom:
            line = lines[bottom[-1]]
            above = lines[line.index - 1] if line.index > members[0] else None
            if above is None or line.y - above.y > 1.7 * above.size or abs(line.size - above.size) > 0.6:
                break
            bottom.pop()
        noise.update(bottom)
    return noise
