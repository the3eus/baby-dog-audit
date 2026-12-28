"""Modelo de colunas: aprende onde fica cada coluna a partir do corpo."""

from __future__ import annotations

import itertools
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.kinds import _STRONG
from babydog_audit.importers.pdf.layout import _Chunk

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Line, _Word


@dataclass
class _Col:
    name: str
    hx0: float
    hx1: float
    bounds: tuple[float, float] | None = None
    left: float = 0.0
    right: float = 0.0
    mid: float = 0.0
    zone: tuple[float, float] = (0.0, 0.0)
    align: str = ""  # "l", "r", "c" ou "" (indefinido)
    kind: str = "text"
    seen: int = 0
    width: float = 0.0  # maior largura observada de uma linha de texto
    words: list[_Word] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.left, self.right, self.mid = self.hx0, self.hx1, (self.hx0 + self.hx1) / 2
        self.zone = (self.hx0, self.hx1)


_Cells = list[tuple[int, _Chunk]]


class _Model:
    """Associa os pedaços de texto de uma linha às colunas, preservando a ordem."""

    def __init__(self, cols: list[_Col]):
        self.cols = cols

    # -- ajuste -------------------------------------------------------------

    def fit(self, rows: list[_Line]) -> None:
        rows = [r for r in rows if len(r.chunks) >= 2] or rows
        if not rows:
            return
        self._match_body_columns(rows)
        n = len(self.cols)
        full = [r for r in rows if len(r.chunks) == n]
        if full:
            self._learn([list(enumerate(r.chunks)) for r in full if self._plausible(r)])
        for _ in range(3):
            self._learn([self.assign(r)[0] for r in rows])

    def _plausible(self, row: _Line) -> bool:
        gaps = [max(c.hx0 - ch.x1, ch.x0 - c.hx1, 0) for c, ch in zip(self.cols, row.chunks)]
        return sum(gaps) / len(gaps) < 45

    def _match_body_columns(self, rows: list[_Line]) -> None:
        """Compara as colunas do corpo com as do cabeçalho: separa títulos colados e cria as sem título."""
        counts = Counter(len(r.chunks) for r in rows)
        n = len(self.cols)
        wide = {k: v for k, v in counts.items() if k > n}
        if not wide or sum(wide.values()) < max(1, 0.25 * len(rows)):
            return
        m = max(wide, key=lambda k: (wide[k], k))
        body = []
        for j in range(m):
            cells = [r.chunks[j] for r in rows if len(r.chunks) == m]
            body.append(
                _Col(
                    "",
                    statistics.median(c.x0 for c in cells),
                    statistics.median(c.x1 for c in cells),
                    bounds=cells[0].bounds,
                )
            )
        # 1) títulos com várias palavras que cobrem mais de uma coluna do corpo
        cols: list[_Col] = []
        for col in self.cols:
            under = [b for b in body if self._owner(b) is col]
            if len(under) >= 2 and len(col.words) >= 2:
                cols.extend(_split_header(col, under[: len(col.words)]))
            else:
                cols.append(col)
        self.cols = cols
        # 2) colunas do corpo sem nenhum título por perto
        if len(self.cols) < m:
            taken = self._pair_up(body)
            for j, b in enumerate(body):
                if j not in taken and not any(c.hx0 - 2 <= b.mid <= c.hx1 + 2 for c in self.cols):
                    self.cols.append(_Col("", b.hx0, b.hx1, bounds=b.bounds))
            self.cols.sort(key=lambda c: c.hx0)

    def _owner(self, b: _Col) -> _Col:
        def distance(c: _Col) -> tuple[float, float]:
            overlap = min(b.hx1, c.hx1) - max(b.hx0, c.hx0)
            return (max(-overlap, 0), abs(b.mid - (c.hx0 + c.hx1) / 2))

        return min(self.cols, key=distance)

    def _pair_up(self, body: list[_Col]) -> set[int]:
        """Pares (coluna do corpo, título) em ordem, com o menor deslocamento total."""
        n, m = len(self.cols), len(body)
        inf = float("inf")
        best = [[inf] * (n + 1) for _ in range(m + 1)]
        back: dict[tuple[int, int], str] = {}
        best[0] = [0.0] * (n + 1)
        for i in range(1, m + 1):
            best[i][0] = best[i - 1][0] + 60
            back[i, 0] = "skip"
            for j in range(1, n + 1):
                b, c = body[i - 1], self.cols[j - 1]
                gap = max(c.hx0 - b.hx1, b.hx0 - c.hx1, 0)
                cost = gap + 0.3 * min(abs(b.hx0 - c.hx0), abs(b.hx1 - c.hx1), abs(b.mid - (c.hx0 + c.hx1) / 2))
                options = [
                    (best[i - 1][j - 1] + cost, "pair"),
                    (best[i - 1][j] + 60, "skip"),
                    (best[i][j - 1] + 1, "blank"),
                ]
                best[i][j], back[i, j] = min(options)
        taken, i, j = set(), m, n
        while i > 0:
            step = back[i, j]
            if step == "pair":
                taken.add(i - 1)
                i, j = i - 1, j - 1
            elif step == "skip":
                i -= 1
            else:
                j -= 1
        return taken

    def _learn(self, rows: list[_Cells]) -> None:
        cells: dict[int, list[_Chunk]] = defaultdict(list)
        for row in rows:
            single = Counter(j for j, _ in row)
            for j, chunk in row:
                if single[j] == 1:
                    cells[j].append(chunk)
        for j, col in enumerate(self.cols):
            found = cells.get(j)
            if not found:
                continue
            lefts, rights = [c.x0 for c in found], [c.x1 for c in found]
            mids = [c.center for c in found]
            col.seen = len(found)
            col.left, col.right, col.mid = map(statistics.median, (lefts, rights, mids))
            col.width = max(b - a for a, b in zip(lefts, rights))
            spread = {"l": _spread(lefts, col.left), "r": _spread(rights, col.right), "c": _spread(mids, col.mid)}
            name = min(spread, key=lambda k: (round(spread[k], 1), "lrc".index(k)))
            distinct = len({round(b - a) for a, b in zip(lefts, rights)}) > 1
            col.align = name if len(found) >= 3 and distinct and spread[name] <= 2.5 else ""
            order = sorted(range(len(found)), key=lambda i: rights[i] - lefts[i])
            typical = found[order[len(order) // 2]]
            col.zone = (min(col.hx0, typical.x0, col.left), max(col.hx1, typical.x1))
            kinds = Counter(c.kind for c in found if c.kind not in {"dash", "currency"})
            if kinds["date"] >= 0.8 * kinds["time"]:
                del kinds["time"]  # "03/11/2026" e "14:30" em linhas separadas da mesma célula
            if kinds:
                kind, count = kinds.most_common(1)[0]
                col.kind = kind if count >= 0.7 * sum(kinds.values()) else "text"
            limits = Counter(c.bounds for c in found if c.bounds)
            if limits and col.bounds is None:
                bounds, count = limits.most_common(1)[0]
                if count >= 0.6 * len(found):
                    col.bounds = bounds

    # -- associação ----------------------------------------------------------

    def _cost(self, chunk: _Chunk, col: _Col) -> float:
        if chunk.bounds and col.bounds:
            middle = (chunk.bounds[0] + chunk.bounds[1]) / 2
            if col.bounds[0] - 1 <= middle <= col.bounds[1] + 1:
                return 0.0
        dl, dr, dc = abs(chunk.x0 - col.left), abs(chunk.x1 - col.right), abs(chunk.center - col.mid)
        shift = {"l": dl, "r": dr, "c": dc}.get(col.align, min(dl, dr, dc))
        gap = max(col.zone[0] - chunk.x1, chunk.x0 - col.zone[1], 0)
        cost = min(shift, 40.0) + 1.5 * min(gap, 60.0)
        if gap and not col.align:
            # Sem amostras suficientes: número alinhado à direita fica depois do título; texto, antes.
            if chunk.kind in {"money", "int", "percent"}:
                cost += 25 if chunk.x1 < col.zone[0] else 0
            elif chunk.x0 > col.zone[1]:
                cost += 10
        if (
            col.seen >= 2
            and chunk.kind not in {col.kind, "dash", "currency"}
            and (chunk.kind, col.kind) != ("time", "date")
        ):
            if col.kind in _STRONG or (chunk.kind in _STRONG and col.kind != "text"):
                cost += 12
            elif chunk.kind in _STRONG:
                cost += 5
        return cost

    def assign(self, line: _Line) -> tuple[_Cells, float]:
        """Devolve as células e o pior custo (deslocamento em pontos) da linha."""
        chunks = line.chunks
        cells, worst, total = self._align(chunks)
        if len(chunks) < len(self.cols):
            for candidate in self._splits(chunks, {j for j, _ in cells}):
                cells2, worst2, total2 = self._align(candidate)
                if total2 <= total + 3 and len({j for j, _ in cells2}) > len({j for j, _ in cells}):
                    cells, worst, total, chunks = cells2, worst2, total2, candidate
        return cells, worst

    def _align(self, chunks: list[_Chunk]) -> tuple[_Cells, float, float]:
        n, m = len(self.cols), len(chunks)
        costs = [[self._cost(ch, col) for col in self.cols] for ch in chunks]
        if m == 1:
            j = min(range(n), key=costs[0].__getitem__)
            return [(j, chunks[0])], costs[0][j], costs[0][j]
        inf = float("inf")
        # best[i][j]: menor custo com os chunks 0..i e o chunk i na coluna j
        best = [costs[0][:]]
        back: list[list[int]] = []
        for i in range(1, m):
            row, prev_of = [inf] * n, [0] * n
            low, low_j = inf, 0
            together = _same_cell_cost(chunks[i - 1], chunks[i])
            for j in range(n):
                same = best[i - 1][j] + together + (20 if self.cols[j].kind in _STRONG else 0)
                if low <= same:
                    row[j], prev_of[j] = low + costs[i][j], low_j
                else:
                    row[j], prev_of[j] = same + costs[i][j], j
                if best[i - 1][j] < low:
                    low, low_j = best[i - 1][j], j
            best.append(row)
            back.append(prev_of)
        j = min(range(n), key=best[-1].__getitem__)
        total = best[-1][j]
        order = [j]
        for prev_of in reversed(back):
            order.append(prev_of[order[-1]])
        order.reverse()
        return [(j, ch) for j, ch in zip(order, chunks)], max(costs[i][j] for i, j in enumerate(order)), total

    def _splits(self, chunks: list[_Chunk], used: set[int]) -> Iterator[list[_Chunk]]:
        """Separa células encostadas quando uma palavra começa (ou termina) exatamente em outra coluna."""
        for i, chunk in enumerate(chunks):
            for k in range(1, len(chunk.words)):
                if chunk.words[k].join not in "~+":
                    continue
                x0, x1 = chunk.words[k].x0, chunk.words[k - 1].x1
                for j, col in enumerate(self.cols):
                    if j in used or col.seen == 0:
                        continue
                    starts = col.align in ("l", "") and abs(x0 - col.left) <= 1.3
                    ends = col.align == "r" and (abs(chunk.x1 - col.right) <= 1.3 or abs(x1 - col.right) <= 1.3)
                    if starts or ends:
                        left = _Chunk(chunk.words[:k], bounds=chunk.bounds).refresh()
                        right = _Chunk(chunk.words[k:], bounds=chunk.bounds).refresh()
                        yield chunks[:i] + [left, right] + chunks[i + 1 :]
                        break


def _same_cell_cost(a: _Chunk, b: _Chunk) -> float:
    """Quão improvável é que dois textos vizinhos sejam a mesma célula."""
    if a.bounds and a.bounds == b.bounds:
        return 0.0
    em = max(b.x1 - b.x0, 1) / max(len(b.text), 1) * 2
    cost = 4 + 14 * max((b.x0 - a.x1) / em - 0.6, 0)
    if a.kind != "currency" and (a.kind, b.kind) != ("date", "time") and (a.kind in _STRONG or b.kind in _STRONG):
        cost += 40
    return min(cost, 90.0)


def _spread(values: list[float], center: float) -> float:
    """Desvio mediano: tolera algumas células fora do lugar."""
    ordered = sorted(abs(v - center) for v in values)
    return ordered[int(0.7 * (len(ordered) - 1))]


def _split_header(col: _Col, under: list[_Col]) -> list[_Col]:
    """Divide um título de várias palavras entre as colunas do corpo que ficam embaixo dele."""
    words, k = col.words, len(under)

    def distance(group: list[_Word], b: _Col) -> float:
        x0, x1 = group[0].x0, group[-1].x1
        return min(abs(x0 - b.hx0), abs(x1 - b.hx1), abs((x0 + x1) / 2 - b.mid))

    best: dict[tuple[int, int], tuple[float, list[int]]] = {(0, 0): (0.0, [])}
    for g in range(1, k + 1):
        for end in range(g, len(words) - (k - g) + 1):
            options = [
                (best[g - 1, start][0] + distance(words[start:end], under[g - 1]), best[g - 1, start][1] + [start])
                for start in range(g - 1, end)
                if (g - 1, start) in best
            ]
            if options:
                best[g, end] = min(options)
    starts = best[k, len(words)][1] + [len(words)]
    out = []
    for a, b in itertools.pairwise(starts):
        chunk = _Chunk(words[a:b]).refresh()
        out.append(_Col(chunk.text, chunk.x0, chunk.x1, words=words[a:b]))
    return out
