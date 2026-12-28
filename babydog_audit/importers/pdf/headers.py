"""Reconhecimento dos cabeçalhos de tabela."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.columns import _Col
from babydog_audit.importers.pdf.grid import _join_pieces
from babydog_audit.importers.pdf.kinds import _STRONG, _TYPED
from babydog_audit.importers.pdf.labels import _parse_pairs, _parse_total_line
from babydog_audit.normalization.text import normalize_text

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.columns import _Model
    from babydog_audit.importers.pdf.labels import _Total
    from babydog_audit.importers.pdf.layout import _Chunk, _Line


@dataclass
class _Header:
    cols: list[_Col]
    raw: list[str]  # texto normalizado de cada linha do cabeçalho
    first: int  # índice da primeira linha no documento
    count: int  # quantas linhas ocupa
    loose: list[str] = field(default_factory=list)  # títulos que cobrem várias colunas

    @property
    def signature(self) -> tuple[str, ...]:
        return tuple(normalize_text(c.name) for c in self.cols)


@dataclass
class _Region:
    """Trecho de tabela: do cabeçalho até o próximo cabeçalho."""

    header: _Header | None
    start: int  # primeira linha depois do cabeçalho
    end: int = 0
    table: int = 0
    model: _Model | None = None


def _row_like(line: _Line) -> bool:
    if len(line.chunks) < 2 or not line.has(_TYPED):
        return False
    if not line.has(_STRONG) and sum(c.kind in _TYPED for c in line.chunks) * 4 < len(line.chunks):
        return False
    return _parse_pairs(line) is None and _parse_total_line(line) is None


def _header_like(line: _Line) -> bool:
    if len(line.chunks) < 2 or line.has(_TYPED - {"code"}):
        return False
    if any(len(c.text) > 45 for c in line.chunks) or not any(c.kind == "text" for c in line.chunks):
        return False
    return _parse_pairs(line) is None and _parse_total_line_strict(line) is None


def _parse_total_line_strict(line: _Line) -> list[_Total] | None:
    """Um cabeçalho pode ter a palavra "Total"; só é linha de total se trouxer números."""
    totals = _parse_total_line(line)
    return totals or None


def _raw(line: _Line) -> str:
    return "|".join(normalize_text(c.text) for c in line.chunks)


def _find_headers(lines: list[_Line], noise: set[int]) -> tuple[dict[int, _Header], list[bool]]:
    row_like = [i not in noise and _row_like(ln) for i, ln in enumerate(lines)]
    for i, ln in enumerate(lines[:-1]):
        # Células centralizadas: data e valor podem estar em meias linhas separadas, uma célula em cada.
        nxt = lines[i + 1]
        if (
            nxt.page == ln.page
            and nxt.y - ln.y < 0.95 * ln.size
            and not row_like[i]
            and not row_like[i + 1]
            and ln.has(_STRONG)
            and nxt.has(_STRONG)
            and i not in noise
            and len(ln.chunks) + len(nxt.chunks) >= 2
            and _parse_pairs(ln) is None
            and _parse_total_line(nxt) is None
        ):
            row_like[i] = True
    found: dict[int, _Header] = {}
    known: dict[str, _Header] = {}
    consumed: set[int] = set()
    last_row: int | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        text = _raw(line)
        if text in known and not row_like[i]:
            model = known[text]
            if all(i + k < len(lines) and _raw(lines[i + k]) == raw for k, raw in enumerate(model.raw)):
                header = _build_header(lines[i : i + len(model.raw)], i)
                found[i] = header
                consumed.update(range(i, i + header.count))
                i += header.count
                last_row = i - 1
                continue
        if row_like[i]:
            header = _header_above(lines, i, noise, consumed, row_like, last_row)
            if header is not None:
                found[header.first] = header
                known[header.raw[0]] = header
                consumed.update(range(header.first, header.first + header.count))
            last_row = i
        i += 1
    if not found and not any(row_like):
        header = _text_only_header(lines, noise)
        if header is not None:
            found[header.first] = header
            for k in range(header.first + header.count, len(lines)):
                row_like[k] = (
                    k not in noise
                    and len(lines[k].chunks) >= max(2, len(header.cols) // 2)
                    and _parse_pairs(lines[k]) is None
                    and _parse_total_line_strict(lines[k]) is None
                )
                if _raw(lines[k]) == header.raw[0] and header.count == 1:
                    row_like[k] = False
                    found[k] = _build_header([lines[k]], k)
    return found, row_like


def _header_above(lines, r, noise, consumed, row_like, last_row) -> _Header | None:
    row = lines[r]
    if last_row in consumed:
        return None  # primeira linha logo abaixo de um cabeçalho repetido
    stack: list[int] = []
    below = row
    for k in range(r - 1, max(-1, r - 9), -1):
        ln = lines[k]
        if k in noise:
            continue
        if ln.page != row.page or row_like[k] or k in consumed:
            break
        if below.y - ln.y > 5 * max(ln.size, below.size) or _parse_total_line_strict(ln):
            break
        if _parse_pairs(ln):
            below = ln  # grupo ("Cliente: Fulano") entre o cabeçalho e as linhas
            continue
        stack.append(k)
        below = ln
    candidates = [k for k in stack if _header_like(lines[k])]
    if not candidates:
        return None
    n = len(row.chunks)

    def score(k: int) -> tuple:
        ln = lines[k]
        overlap = sum(any(min(h.x1, c.x1) - max(h.x0, c.x0) > -12 for c in row.chunks) for h in ln.chunks)
        style = ln.font != row.font or ln.size > row.size + 0.4 or ln.atomic
        return (overlap + (1.5 if style else 0), -k)  # empate: a linha mais alta

    best = max(candidates, key=score)
    head = lines[best]
    style = head.font != row.font
    tight = 0 < row.y - head.y < 0.95 * row.size
    if tight and not style:
        return None  # parte de cima de uma célula centralizada na vertical
    if last_row is not None:
        # Já existe uma tabela em andamento: só aceita com evidência forte.
        barrier = (
            len(stack) > 1 or lines[last_row].page != row.page or any(k not in stack for k in range(last_row + 1, r))
        )
        enough = len(head.chunks) >= max(2, 0.6 * n)
        if not enough or not (style or (barrier and len(head.chunks) >= 3)):
            return None
        if not style and _looks_like_wrap(head, row, lines[last_row]):
            return None
    elif len(head.chunks) < max(2, 0.34 * n):
        return None

    # Cabeçalho de duas ou mais linhas: vizinhas bem próximas, com a mesma fonte.
    pitch = 1e9
    if (
        r + 1 < len(lines)
        and row_like[r + 1]
        and lines[r + 1].page == row.page
        and lines[r + 1].y - row.y >= row.size
        and len(lines[r + 1].chunks) >= 0.7 * len(row.chunks)
    ):
        pitch = lines[r + 1].y - row.y
    group = [best]
    for step in (-1, 1):
        k = best + step
        while k in stack:
            ln, near = lines[k], lines[group[0] if step < 0 else group[-1]]
            if ln.font != head.font or ln.atomic or head.atomic or ln.size > head.size + 0.6:
                break
            if any(c.kind in _TYPED or len(c.text) > 30 for c in ln.chunks):
                break
            last = max(k, group[-1])
            if not _same_header(ln, near, head, min(pitch, lines[last + 1].y - lines[last].y)):
                break
            group = [k, *group] if step < 0 else [*group, k]
            k += step
    return _build_header([lines[g] for g in group], group[0])


def _same_header(line: _Line, near: _Line, head: _Line, pitch: float) -> bool:
    """``line`` é outra linha do cabeçalho, e não um título do relatório ou de um grupo?

    Títulos quebrados ficam mais juntos do que as linhas da tabela, ou só foram
    quebrados porque a palavra seguinte não caberia na coluna. Um título de
    relatório com o mesmo espaçamento das linhas não atende a nenhum dos dois.
    """
    gap = abs(line.y - near.y)
    if gap < 0.95 * line.size:
        return True  # meia linha de distância: células centralizadas na vertical
    tight = gap < 0.9 * pitch
    if gap > 1.5 * line.size or (gap > 1.35 * line.size and not tight) or line.band != head.band:
        return False
    wraps, under = 0, []
    for c in line.chunks:
        over = [o for o in head.chunks if min(c.x1, o.x1) - max(c.x0, o.x0) > 1]
        beside = [o for o in near.chunks if min(c.x1, o.x1) - max(c.x0, o.x0) > 1] or over
        under.append(over)
        if len(over) <= 1 and len(beside) == 1:
            upper, lower = (c, beside[0]) if line.y < near.y else (beside[0], c)
            wraps += _needs_wrap(upper, lower, head, line.size)
    if len(line.chunks) >= 2:
        return tight or 2 * wraps >= len(line.chunks)
    chunk, over = line.chunks[0], under[0]
    capitals = sum(c.text[:1].isupper() for c in head.chunks) > 0.5 * len(head.chunks)
    upper, lower = (chunk, over[0] if over else None) if line.y < near.y else (over[0] if over else None, chunk)
    goes_on = bool(over) and (capitals and lower.text[:1].islower()) + bool(_OPEN_END_RE.search(upper.text))
    if chunk.x0 <= head.chunks[0].x1:
        # Na primeira coluna, um título curto ("Relatório" sobre "Data") também pareceria quebrado:
        # o texto precisa continuar ("Data do" / "atendimento").
        return wraps + goes_on + tight >= 2
    if len(over) == 1 and goes_on == 2:
        return True
    if wraps:
        return True
    if len(over) >= 2:  # título que cobre algumas colunas ("Valores" sobre "Bruto" e "Líquido")
        return tight
    if not tight:
        return False
    # Acima, no centro da tabela, é um título do relatório.
    return not over or line.y > near.y or abs(chunk.center - (head.x0 + head.x1) / 2) >= 3


_OPEN_END_RE = re.compile(r"(?:\b(?:d[eoa]s?|e|por|para|em|n[oa]|com|[ao])|[-/(.])$", re.I)


def _needs_wrap(upper: _Chunk, lower: _Chunk, head: _Line, size: float) -> bool:
    """A primeira palavra de baixo não caberia ao lado do texto de cima, na mesma coluna."""
    x0, x1 = min(upper.x0, lower.x0), max(upper.x1, lower.x1)
    rooms = [o.x0 - x0 for o in head.chunks if o.x0 >= x1 - 1][:1] + [x1 - o.x1 for o in head.chunks if o.x1 <= x0 + 1][
        -1:
    ]
    word = lower.words[0]
    needed = upper.x1 - upper.x0 + 0.25 * size + word.x1 - word.x0
    return bool(rooms) and needed >= 0.93 * min(rooms)


def _looks_like_wrap(head: _Line, row: _Line, previous: _Line) -> bool:
    """Linha de texto no meio da tabela, mais perto de um registro do que um cabeçalho ficaria."""
    near = min(abs(row.y - head.y), abs(head.y - previous.y) if previous.page == head.page else 1e9)
    return near < 1.35 * row.size


def _build_header(group: list[_Line], first: int) -> _Header:
    """Une as linhas do cabeçalho por sobreposição horizontal."""
    chunks = [(ln.y, c) for ln in group for c in ln.chunks]
    loose: list[str] = []
    if len(group) > 1:
        widest = max(group, key=lambda ln: len(ln.chunks))
        kept = []
        for y, c in chunks:
            others = [o for oy, o in chunks if oy != y and min(c.x1, o.x1) - max(c.x0, o.x0) > 1]
            rows = Counter(oy for oy, o in chunks if o in others)
            if any(v >= 2 for v in rows.values()) and c not in widest.chunks:
                loose.append(c.text)  # título que cobre várias colunas
            else:
                kept.append((y, c))
        chunks = kept
    clusters: list[list[tuple[float, _Chunk]]] = []
    for y, c in sorted(chunks, key=lambda t: (t[1].x0, t[0])):
        for cluster in clusters:
            cx0, cx1 = min(o.x0 for _, o in cluster), max(o.x1 for _, o in cluster)
            overlap = min(c.x1, cx1) - max(c.x0, cx0)
            if overlap > 0.3 * min(c.x1 - c.x0, cx1 - cx0) and all(oy != y for oy, _ in cluster):
                cluster.append((y, c))
                break
        else:
            clusters.append([(y, c)])
    cols = []
    for cluster in clusters:
        cluster.sort(key=lambda t: t[0])
        words = [w for _, c in cluster for w in c.words]
        cols.append(
            _Col(
                _join_pieces([c.text for _, c in cluster]),
                min(c.x0 for _, c in cluster),
                max(c.x1 for _, c in cluster),
                bounds=cluster[0][1].bounds,
                words=words if len(cluster) == 1 else [],
            )
        )
    cols.sort(key=lambda c: c.hx0)
    return _Header(cols, [_raw(ln) for ln in group], first, len(group), loose)


def _text_only_header(lines: list[_Line], noise: set[int]) -> _Header | None:
    """Tabela sem datas, valores ou números: procura linhas seguidas com as mesmas colunas."""
    for i, line in enumerate(lines[:-1]):
        if i in noise or not _header_like(line):
            continue
        nxt = next((k for k in range(i + 1, len(lines)) if k not in noise), None)
        if (
            nxt is None
            or lines[nxt].page != line.page
            or len(lines[nxt].chunks) != len(line.chunks)
            or not _header_like(lines[nxt])
        ):
            continue
        if all(
            min(abs(a.x0 - b.x0), abs(a.x1 - b.x1), abs(a.center - b.center)) < 6
            for a, b in zip(line.chunks, lines[nxt].chunks)
        ):
            return _build_header([line], i)
    return None
