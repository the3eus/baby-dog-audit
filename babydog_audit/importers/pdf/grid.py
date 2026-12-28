"""Linhas desenhadas na página: grades e faixas de tabela."""

from __future__ import annotations

import re
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.kinds import _EMAIL_RE, _STRONG, _kind
from babydog_audit.importers.pdf.labels import _starts_with_label
from babydog_audit.importers.pdf.layout import _Chunk, _Line

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Page, _Word


class _Rules:
    """Linhas retas agrupadas por posição, para achar a mais próxima que cobre um ponto."""

    def __init__(self, segments: Iterable[tuple[float, float, float]], tolerance: float = 1.6):
        self.positions: list[float] = []
        self.spans: list[list[list[float]]] = []
        for pos, a, b in sorted(segments):
            if self.positions and pos - self.positions[-1] <= tolerance:
                self.spans[-1].append([a, b])
            else:
                self.positions.append(pos)
                self.spans.append([[a, b]])
        for i, spans in enumerate(self.spans):
            spans.sort()
            merged = [spans[0]]
            for a, b in spans[1:]:
                if a <= merged[-1][1] + 3:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            self.spans[i] = merged

    def around(self, pos: float, at: float) -> tuple[float | None, float | None]:
        """Posições das linhas antes e depois de ``pos`` que passam por ``at``."""
        k = bisect_right(self.positions, pos)
        before = next((self.positions[i] for i in range(k - 1, -1, -1) if self._covers(i, at)), None)
        after = next((self.positions[i] for i in range(k, len(self.positions)) if self._covers(i, at)), None)
        return before, after

    def _covers(self, i: int, at: float) -> bool:
        return any(a - 1 <= at <= b + 1 for a, b in self.spans[i])

    def wide(self, x0: float, x1: float, share: float = 0.6) -> list[float]:
        """Posições das linhas que cobrem pelo menos ``share`` do intervalo."""
        width = max(x1 - x0, 1)
        out = []
        for pos, spans in zip(self.positions, self.spans):
            if sum(max(0.0, min(b, x1) - max(a, x0)) for a, b in spans) >= share * width:
                out.append(pos)
        return out


_EMAIL_DONE_RE = re.compile(r"\.(?:br|com|net|org)$", re.I)

_EMAIL_START_RE = re.compile(r"(?=.*[a-z])[a-z0-9._+\-]*[\d._+\-][a-z0-9._+\-]*")


def _splits_email(last: str, following: list[str]) -> bool:
    """A quebra entre ``last`` e a próxima linha caiu no meio de um e-mail (cortado em duas ou mais partes)?"""
    if _EMAIL_RE.fullmatch(last):
        first = following[0].split(" ")[0]
        whole = _EMAIL_DONE_RE.search(last) and not first.startswith(".")
        return not whole and not first[:1].isupper() and "@" not in first and bool(_EMAIL_RE.fullmatch(last + first))
    rest = ""
    for piece in following[:4]:
        words = piece.split(" ")
        rest += words[0]
        if _EMAIL_RE.fullmatch(last + rest):
            if last.count("@") + rest.count("@") != 1:
                return False
            # "João" / "ana@exemplo.com.br" são duas coisas; "bia.souza59" / "5@exemplo.com.br", uma só.
            return (
                not _EMAIL_RE.fullmatch(rest)
                or bool(_EMAIL_START_RE.fullmatch(last))
                or (last.isalpha() and last.islower() and not rest[0].isalpha())
            )
        if len(words) > 1:
            return False
    return False


def _join_pieces(pieces: list[str]) -> str:
    """Une as linhas de uma célula quebrada com um espaço, sem partir e-mails, datas, valores e hifens."""
    out = pieces[0]
    for i, piece in enumerate(pieces[1:], 1):
        last, first = out.split(" ")[-1], piece.split(" ")[0]
        glued = last + first
        if (
            (re.search(r"\w-$", out) and piece[:1].isalnum())
            or _splits_email(last, pieces[i:])
            or (
                last[-1:] in "0123456789,./"
                and first[:1] in "0123456789,./"
                and _kind(last) not in _STRONG
                and _kind(glued) in _STRONG
            )
        ):
            out += piece
        else:
            out += " " + piece
    return out


def _apply_rules(page: _Page, lines: list[_Line]) -> list[_Line]:
    """Usa as linhas desenhadas: junta grades completas em linhas prontas e marca as faixas."""
    if not lines:
        return lines
    if page.vrules:
        vertical = _Rules(page.vrules)
        for line in lines:
            mid = line.y - 0.3 * line.size
            line.chunks = [c for chunk in line.chunks for c in _split_at_rules(chunk, vertical, mid)]
            for chunk in line.chunks:
                left, right = vertical.around(chunk.words[0].x0 + min(2.0, line.size / 4), mid)
                if left is not None and right is not None:
                    chunk.bounds = (left, right)
        if page.hrules or page.fills:
            lines = _grid_rows(lines, _Rules(page.hrules + page.fills))
    if page.hrules or page.fills:
        rules = _Rules(page.hrules + page.fills)
        cache: dict[tuple[int, int], list[float]] = {}
        for line in lines:
            if line.atomic:
                continue
            key = (round(line.x0 / 10), round(line.x1 / 10))
            if key not in cache:
                cache[key] = rules.wide(line.x0, line.x1)
            ys = cache[key]
            k = bisect_right(ys, line.y - 0.3 * line.size)
            line.band = (ys[k - 1] if k else -1.0, ys[k] if k < len(ys) else page.height + 1)
    return lines


def _split_at_rules(chunk: _Chunk, vertical: _Rules, mid: float) -> list[_Chunk]:
    if len(chunk.words) < 2 or not any(w.join in "~+" for w in chunk.words[1:]):
        return [chunk]
    groups: list[list[_Word]] = [[chunk.words[0]]]
    for word in chunk.words[1:]:
        before, _ = vertical.around(word.x0 + 1, mid)
        if word.join in "~+" and before is not None and groups[-1][-1].x1 - 1 <= before:
            word.join = ""
            groups.append([word])
        else:
            groups[-1].append(word)
    return [chunk] if len(groups) == 1 else [_Chunk(g).refresh() for g in groups]


def _grid_rows(lines: list[_Line], horizontal: _Rules) -> list[_Line]:
    cells: dict[tuple[float, float, float, float], list[tuple[_Line, _Chunk]]] = defaultdict(list)
    for line in lines:
        mid = line.y - 0.3 * line.size
        for chunk in line.chunks:
            if chunk.bounds is None:
                continue
            top, bottom = horizontal.around(mid, chunk.words[0].x0 + min(2.0, line.size / 4))
            if top is not None and bottom is not None:
                cells[(top, bottom, *chunk.bounds)].append((line, chunk))
    if not cells:
        return lines

    # Linhas da grade = faixas formadas pelas células mais baixas que não contêm outras faixas.
    bands = sorted({(k[0], k[1]) for k in cells}, key=lambda b: (b[1] - b[0], b[0]))
    base: list[tuple[float, float]] = []
    for band in bands:
        if not any(b[0] >= band[0] - 2 and b[1] <= band[1] + 2 for b in base):
            base.append(band)
    base.sort()

    used: set[int] = set()
    grid_lines: list[_Line] = []
    for top, bottom in base:
        own = {k: v for k, v in cells.items() if abs(k[0] - top) <= 2 and abs(k[1] - bottom) <= 2}
        if not _is_grid_row(own):
            continue
        chunks, spans, sizes, fonts = [], set(), [], Counter()
        for key, members in sorted(cells.items(), key=lambda kv: kv[0][2]):
            in_row = key in own
            starts_here = not in_row and abs(key[0] - top) <= 2 and key[1] > bottom + 2 and len(own) >= 1
            if not in_row and not starts_here:
                continue
            chunk = _cell_chunk(members, (key[2], key[3]))
            if starts_here:
                spans.add(len(chunks))
            chunks.append(chunk)
            for line, c in members:
                used.add(id(c))
                sizes.append(line.size)
                fonts[line.font] += 1
        first = min(line.y for members in own.values() for line, _ in members)
        grid_lines.append(
            _Line(
                lines[0].page,
                first,
                statistics.median(sizes),
                chunks,
                fonts.most_common(1)[0][0],
                atomic=True,
                band=(top, bottom),
                rowspans=spans,
            )
        )
    if not grid_lines:
        return lines
    rest = []
    for line in lines:
        line.chunks = [c for c in line.chunks if id(c) not in used]
        if line.chunks:
            rest.append(line)
    return sorted(rest + grid_lines, key=lambda ln: ln.y)


def _is_grid_row(cells: dict) -> bool:
    """Falso para molduras em volta de várias linhas (sem linha horizontal entre os registros)."""
    for members in cells.values():
        kinds = Counter(c.kind for _, c in members)
        ys = {round(line.y) for line, c in members if c.kind in _STRONG or _starts_with_label(c.text)}
        if len(ys) >= 2 and (kinds["date"] >= 2 or kinds["money"] >= 2 or not kinds.keys() & _STRONG):
            return False
        if len({round(line.y) for line, _ in members}) != len(members) and len(members) > 3:
            return False  # várias colunas dentro da mesma moldura
    if len(cells) >= 2:
        return True
    # Uma única célula: título/grupo que ocupa a largura toda, se for uma linha só.
    members = next(iter(cells.values()), [])
    return len(members) == 1


def _cell_chunk(members: list[tuple[_Line, _Chunk]], bounds: tuple[float, float]) -> _Chunk:
    by_line: dict[int, list[_Chunk]] = defaultdict(list)
    for line, chunk in sorted(members, key=lambda m: (m[0].y, m[1].x0)):
        by_line[id(line)].append(chunk)
    pieces = [" ".join(c.text for c in parts) for parts in by_line.values()]
    text = _join_pieces(pieces)
    chunks = [c for _, c in members]
    words = [w for c in chunks for w in c.words]
    return _Chunk(words, text, _kind(text), min(c.x0 for c in chunks), max(c.x1 for c in chunks), bounds)
