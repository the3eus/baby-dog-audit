"""Junta as linhas físicas que pertencem ao mesmo registro."""

from __future__ import annotations

import itertools
import statistics
from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.columns import _Col

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Chunk, _Line
    from babydog_audit.importers.pdf.records import _Body


def _join_same_line(parts: list[_Chunk]) -> str:
    out = parts[0].text
    for a, b in itertools.pairwise(parts):
        out += ("" if b.words[0].join == "+" or 0 <= b.x0 - a.x1 < 0.8 else " ") + b.text
    return out


def _only_numbers(line: _Line) -> bool:
    return all(c.kind in {"money", "int"} for c in line.chunks)


def _cols_from_body(rows: list[_Line]) -> list[_Col]:
    counts = Counter(len(r.chunks) for r in rows)
    m = max(counts, key=lambda k: (counts[k], k))
    model_rows = [r for r in rows if len(r.chunks) == m]
    return [
        _Col(
            "",
            statistics.median(r.chunks[j].x0 for r in model_rows),
            statistics.median(r.chunks[j].x1 for r in model_rows),
        )
        for j in range(m)
    ]


def _hole_size(bodies: list[_Body]) -> float:
    """Distância entre linhas que já não é entrelinha: acima dela, começa outro registro."""
    last: dict[int, _Line] = {}
    steps: list[float] = []
    size = statistics.median(b.line.size for b in bodies) if bodies else 10.0
    for b in bodies:
        for j, _ in b.cells:
            above = last.get(j)
            if above is not None and above.page == b.line.page and b.line.y - above.y >= 0.95 * size:
                steps.append(b.line.y - above.y)
            last[j] = b.line
    if not steps:
        return 1.6 * size
    steps.sort()
    leading = steps[min(len(steps) // 100 + 1, len(steps) - 1)]  # a menor, sem contar um caso isolado
    return min(1.25 * leading, 1.6 * size) if leading < 1.6 * size else 1.6 * size


def _group_lines(bodies: list[_Body], mode: str, hole: float) -> tuple[list[list[_Body]], float, list[_Body]]:
    """Junta as continuações ao registro certo, supondo células alinhadas no topo, no meio ou na base.

    Devolve os grupos, o custo (quantas células contrariam o alinhamento) e os registros duvidosos.
    """
    anchors = [i for i, b in enumerate(bodies) if b.anchor]
    if not anchors:
        return [bodies], 0.5, []
    gaps = [list(range(a + 1, b)) for a, b in zip([-1, *anchors], [*anchors, len(bodies)])]
    orphans: list[int] = []
    if mode == "top":
        orphans, cuts = gaps[0], [0, *(len(g) for g in gaps[1:])]
        gaps[0] = []
    elif mode == "bottom":
        orphans, cuts = gaps[-1], [0] * len(gaps)
        gaps[-1] = []
    else:
        cuts = _best_cuts(bodies, anchors, gaps, hole)
    groups, doubtful, cost = [], [], 0.6 * len(orphans)
    for n, a in enumerate(anchors):
        members = [*gaps[n][cuts[n] :], a, *gaps[n + 1][: cuts[n + 1]]]
        wrong = _misaligned(bodies, members, mode) + _holes(bodies, members, hole)
        if wrong:
            cost += wrong
            doubtful.append(bodies[a])
        groups.append(members)
    if orphans:
        groups += [[i] for i in orphans]
        groups.sort(key=lambda g: g[0])
    return [[bodies[i] for i in g] for g in groups], cost, doubtful


def _best_cuts(bodies: list[_Body], anchors: list[int], gaps: list[list[int]], hole: float) -> list[int]:
    """Para cada intervalo entre registros, quantas linhas ficam com o registro de cima (células centralizadas)."""
    best: dict[int, tuple[float, list[int]]] = {0: (0.0, [0])}  # tudo antes do 1º registro é dele
    for n, a in enumerate(anchors):
        above, below = gaps[n], gaps[n + 1]
        last = n == len(anchors) - 1
        following: dict[int, tuple[float, list[int]]] = {}
        for cut in [len(below)] if last else range(len(below) + 1):
            options = []
            for start, (cost, path) in best.items():
                members = [*above[start:], a, *below[:cut]]
                extra = 2.0 * _holes(bodies, members, hole)
                if any(bodies[i].line.page != bodies[a].line.page for i in members):
                    extra += 2  # cortado pela quebra de página: o alinhamento não diz nada
                else:
                    extra += _misaligned(bodies, members, "middle")
                options.append((cost + extra, path))
            cost, path = min(options, key=lambda o: o[0])
            if below and not last:  # em caso de empate, corta no maior espaço
                seq = [a, *below, anchors[n + 1]]
                up, down = bodies[seq[cut]].line, bodies[seq[cut + 1]].line
                cost -= 0.004 * min(down.y - up.y if up.page == down.page else 50.0, 50.0)
            following[cut] = (cost, [*path, cut])
        best = following
    return min(best.values(), key=lambda o: o[0])[1]


_TIE = 1e-5


def _height(record: list[_Body]) -> float:
    """Altura ocupada pelo registro, em alturas de letra."""
    lines = [b.line for b in record]
    return sum((b.y - a.y) / b.size if a.page == b.page else 3.0 for a, b in itertools.pairwise(lines))


def _holes(bodies: list[_Body], members: list[int], hole: float) -> int:
    """Espaços maiores que uma entrelinha dentro do registro: sinal de que são registros diferentes."""
    lines = [bodies[i].line for i in members]
    return sum(a.page == b.page and b.y - a.y > hole for a, b in itertools.pairwise(lines))


def _misaligned(bodies: list[_Body], members: list[int], mode: str) -> float:
    """Quantas células do registro não começam (topo), centralizam (meio) ou terminam (base) juntas."""
    if len(members) == 1:
        return 0.0
    page = bodies[members[0]].line.page
    ys: dict[int, list[float]] = defaultdict(list)
    for i in members:
        line = bodies[i].line
        if line.page == page:
            for j, _ in bodies[i].cells:
                ys[j].append(line.y)
    if len(ys) < 2:
        return 0.0
    points = {
        "top": [min(v) for v in ys.values()],
        "bottom": [max(v) for v in ys.values()],
        "middle": [(min(v) + max(v)) / 2 for v in ys.values()],
    }[mode]
    size = bodies[members[0]].line.size
    target = min(points) if mode == "top" else max(points) if mode == "bottom" else statistics.median(points)
    return float(sum(abs(p - target) > 0.3 * size for p in points))
