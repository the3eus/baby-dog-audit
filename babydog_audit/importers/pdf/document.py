"""Percorre as linhas do documento e monta os registros."""

from __future__ import annotations

import itertools
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.blocks import _Blocks
from babydog_audit.importers.pdf.columns import _Col, _Model
from babydog_audit.importers.pdf.grid import _join_pieces
from babydog_audit.importers.pdf.grouping import (
    _TIE,
    _cols_from_body,
    _group_lines,
    _height,
    _hole_size,
    _join_same_line,
    _only_numbers,
)
from babydog_audit.importers.pdf.headers import _find_headers, _parse_total_line_strict, _Region
from babydog_audit.importers.pdf.kinds import (
    _CURRENCY_ONLY_RE,
    _DATE,
    _LONE_DATE_RE,
    _STRONG,
    _TYPED,
    _page_list,
)
from babydog_audit.importers.pdf.labels import _numbers_in, _Pair, _parse_pairs, _parse_total_line, _Total
from babydog_audit.importers.pdf.layout import _Line
from babydog_audit.importers.pdf.noise import _repeated_lines, _stamp_lines
from babydog_audit.importers.pdf.records import DEFAULT_GROUP, _Body, _Record

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.columns import _Cells
    from babydog_audit.importers.pdf.headers import _Header
    from babydog_audit.importers.pdf.layout import _Chunk


class _Document:
    def __init__(self, lines: list[_Line], pages: int):
        self.lines = lines
        self.pages = pages
        self.warnings: list[str] = []
        self.skipped: list[str] = []
        self.context_lines: list[str] = []
        self.totals: list[_Total] = []
        self.records: list[_Record] = []
        self.tables: dict[tuple[str, ...], int] = {}
        self.headers: list[list[str]] = []  # nomes das colunas de cada tabela
        self.regions: list[_Region] = []
        self.itemless = 0
        self.pair_lines: set[int] = set()  # linhas de "Rótulo: valor"

    # -- preparação -----------------------------------------------------------

    def run(self) -> None:
        for i, ln in enumerate(self.lines):
            ln.index = i
        self.noise = _stamp_lines(self.lines)
        headers, self.row_like = _find_headers(self.lines, self.noise)
        self.header_lines = {k for h in headers.values() for k in range(h.first, h.first + h.count)}
        self.noise |= _repeated_lines(self.lines, self.header_lines)
        for header in headers.values():
            for text in header.loose:
                self._context(text)
        self._make_regions(headers)
        self._find_chains()
        self._fit_models()
        self._walk()

    def _make_regions(self, headers: dict[int, _Header]) -> None:
        starts = sorted(headers)
        first_header = starts[0] if starts else len(self.lines)
        early = [i for i in range(first_header) if self.row_like[i] and i not in self.noise]
        if len(early) >= 2:  # linhas de tabela sem nenhum título acima
            self.regions.append(_Region(None, early[0], first_header))
        for n, s in enumerate(starts):
            end = starts[n + 1] if n + 1 < len(starts) else len(self.lines)
            self.regions.append(_Region(headers[s], s + headers[s].count, end))

    def _fit_models(self) -> None:
        """Um modelo por cabeçalho + posição: tabelas repetidas podem ter larguras diferentes."""
        groups: list[tuple[tuple, list[float], list[_Region]]] = []
        for region in self.regions:
            if region.header is None:
                groups.append((("",), [], [region]))
                continue
            xs = [x for c in region.header.cols for x in (c.hx0, c.hx1)]
            for sig, other, members in groups:
                if (
                    sig == region.header.signature
                    and len(other) == len(xs)
                    and all(abs(a - b) <= 2 for a, b in zip(xs, other))
                ):
                    members.append(region)
                    break
            else:
                groups.append((region.header.signature, xs, [region]))
        for _sig, _xs, members in groups:
            rows = [
                self._whole_row(i, r)
                for r in members
                for i in range(r.start, r.end)
                if self.row_like[i] and i not in self.noise
            ]
            head = members[0].header
            if head is None:
                cols = _cols_from_body(rows)
            else:
                cols = [_Col(c.name, c.hx0, c.hx1, c.bounds, words=c.words) for c in head.cols]
            model = _Model(cols)
            model.fit(rows)
            for r in members:
                r.model = model
        # Partes com o mesmo cabeçalho formam uma única tabela.
        by_header: dict[tuple[str, ...], int] = {}
        for region in self.regions:
            names = [c.name or f"Coluna {i + 1}" for i, c in enumerate(region.model.cols)]
            key = region.header.signature if region.header else ("",)
            if key not in by_header or len(self.headers[by_header[key]]) != len(names):
                by_header[key] = len(self.headers)
                self.headers.append(names)
            region.table = by_header[key]
        self._mark_wrapped_totals()
        self._find_row_bands()

    def _whole_row(self, i: int, region: _Region) -> _Line:
        """Linha com as células que só aparecem nas linhas vizinhas do mesmo registro (textos quebrados)."""
        line = self.lines[i]
        if line.atomic:
            return line
        chunks = list(line.chunks)
        for step in (-1, 1):
            k, near = i + step, line
            while region.start <= k < region.end and not self.row_like[k] and k not in self.noise:
                other = self.lines[k]
                if (
                    other.page != line.page
                    or abs(other.y - near.y) > 1.45 * line.size
                    or other.band != line.band
                    or other.font != line.font
                    or _parse_pairs(other)
                    or _parse_total_line_strict(other)
                ):
                    break
                for c in other.chunks:
                    if not any(min(c.x1, o.x1) - max(c.x0, o.x0) > -2 for o in chunks):
                        chunks.append(c)
                k, near = k + step, other
        if len(chunks) == len(line.chunks):
            return line
        return _Line(line.page, line.y, line.size, sorted(chunks, key=lambda c: c.x0), line.font)

    _first_cell_titles: bool | None = None

    def _mark_wrapped_totals(self) -> None:
        """ "Ultrassonografia abdominal" / "total  26/11/2026  R$ 294,54": a segunda linha é a do registro."""
        for i, line in enumerate(self.lines):
            if (
                not self.row_like[i]
                and i not in self.noise
                and line.has(_STRONG)
                and len(line.chunks) >= 2
                and _parse_total_line_strict(line)
                and self._wrapped_total(line)
                and not self.lines[i - 1].has(_STRONG)
            ):
                self.row_like[i] = True

    def _find_row_bands(self) -> None:
        """Faixas desenhadas (bordas ou fundo alternado) que contêm exatamente um registro cada."""
        self.row_bands: set[tuple[int, tuple[float, float]]] = set()
        per_table: dict[int, dict[tuple, Counter]] = defaultdict(lambda: defaultdict(Counter))
        without: Counter = Counter()
        shared: set[tuple] = set()  # faixas em que há também uma linha de total
        for region in self.regions:
            for i in range(region.start, region.end):
                line = self.lines[i]
                if (
                    line.band is not None
                    and i not in self.noise
                    and not line.atomic
                    and _parse_total_line_strict(line)
                    and not self._wrapped_total(line)
                ):
                    shared.add((line.page, line.band))
                if not self.row_like[i] or i in self.noise or line.atomic:
                    continue
                if line.band is None:
                    without[region.table] += 1
                    continue
                cells, _ = region.model.assign(line)
                kinds = {j for j, c in cells if c.kind in _TYPED and c.kind == region.model.cols[j].kind}
                per_table[region.table][line.page, line.band].update(kinds or {-1})
        for table, bands in per_table.items():
            single = [b for b, count in bands.items() if max(count.values()) == 1]
            if len(single) >= 0.95 * len(bands) and without[table] <= 0.05 * len(bands):
                self.row_bands.update(b for b in single if b not in shared)

    def _find_chains(self) -> None:
        """Linhas ligadas, sem espaço extra, a uma linha de registro logo abaixo."""
        n = len(self.lines)
        self.chain = [False] * (n + 1)
        for i in range(n - 2, -1, -1):
            a, b = self.lines[i], self.lines[i + 1]
            if (
                a.page == b.page
                and b.y - a.y < 1.45 * max(a.size, b.size)
                and i + 1 not in self.noise
                and i + 1 not in self.header_lines
            ):
                self.chain[i] = self.row_like[i + 1] or (
                    self.chain[i + 1]
                    and _parse_pairs(b) is None
                    and (_parse_total_line_strict(b) is None or self._wrapped_total(b))
                )

    def _in_row_band(self, line: _Line) -> bool:
        return line.band is not None and (line.page, line.band) in self.row_bands

    # -- classificação das linhas ----------------------------------------------

    def _walk(self) -> None:
        self.block = _Blocks(self)
        region_at = {}
        for k, region in enumerate(self.regions):
            for i in range(region.start, region.end):
                region_at[i] = k
        first = self.regions[0].start if self.regions else len(self.lines)
        if self.regions and self.regions[0].header:
            first = self.regions[0].header.first
        run: list[_Body] = []
        run_region: int | None = None
        self.modes = {}
        runs: list[tuple[int, list[_Body]]] = []
        events: list[tuple[int, str, object]] = []

        def close_run() -> None:
            nonlocal run
            if run:
                runs.append((run_region, run))
            run = []

        for i, line in enumerate(self.lines):
            if i in self.noise:
                self._context(line.text)
                continue
            if i in self.header_lines:
                # Cabeçalho repetido no topo da página não separa uma célula que continua.
                continued = line.pos <= 8 and run and run[-1].line.page != line.page
                if region_at.get(i - 1) is not None and i - 1 not in self.header_lines and not continued:
                    close_run()
                continue
            k = region_at.get(i)
            if k is None or (k is not None and i < first):
                self._outside(line, events)
                continue
            if k != run_region:
                if (run and not self._same_table(run_region, k)) or (run and run[-1].line.page == line.page):
                    close_run()
                run_region = k
            body = self._classify(line, self.regions[k], run, events)
            if body is None:
                if events and events[-1][0] == i:
                    close_run()
                continue
            run.append(body)
        close_run()

        for k, bodies in runs:
            self.modes.setdefault(self.regions[k].table, []).append((k, bodies))
        for table, members in self.modes.items():
            self._assemble(table, members, events)
        events.sort(key=lambda e: e[0])
        self._first_group(events)
        self.pair_lines = {index for index, kind, _ in events if kind == "pairs"}
        self._trailing_text(events)
        self.block.resolve(events)

    def _first_group(self, events: list) -> None:
        """O título do primeiro grupo fica acima da primeira tabela, onde se parece com texto solto."""
        groups = [payload[1] for _, kind, payload in events if kind == "pairs" and payload[0][0].label == DEFAULT_GROUP]
        if not groups or not self.regions or self.regions[0].header is None:
            return
        k = self.regions[0].header.first - 1
        while k in self.noise:
            k -= 1
        for n, (index, kind, line) in enumerate(events):
            if (
                index == k
                and kind == "text"
                and len(line.chunks) == 1
                and any(
                    g.font == line.font and abs(g.size - line.size) < 0.3 and abs(g.x0 - line.x0) < 2 for g in groups
                )
            ):
                c = line.chunks[0]
                pair = _Pair(DEFAULT_GROUP, c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)
                events[n] = (index, "pairs", ([pair], line))

    def _same_table(self, a: int | None, b: int) -> bool:
        return a is not None and self.regions[a].table == self.regions[b].table

    def _outside(self, line: _Line, events: list) -> None:
        """Linha antes da primeira tabela (ou documento sem tabela)."""
        totals = _parse_total_line_strict(line)
        pairs = _parse_pairs(line)
        if totals:
            events.append((line.index, "total", (totals, pairs, line)))
        elif pairs:
            events.append((line.index, "pairs", (pairs, line)))
        elif len(line.chunks) == 1 and _LONE_DATE_RE.fullmatch(line.chunks[0].text) and self.regions:
            events.append((line.index, "pairs", ([self._date_pair(line)], line)))
        else:
            events.append((line.index, "text", line))

    def _date_pair(self, line: _Line) -> _Pair:
        c = line.chunks[0]
        m = re.search(_DATE, c.text)
        return _Pair("Data", m.group() if m else c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)

    def _classify(self, line: _Line, region: _Region, run: list[_Body], events: list) -> _Body | None:
        i, model = line.index, region.model
        totals = None if self._wrapped_total(line) else _parse_total_line(line)
        cells, worst = model.assign(line)
        by_col: dict[int, list[_Chunk]] = defaultdict(list)
        for j, c in cells:
            by_col[j].append(c)
        strong = {
            j
            for j, cs in by_col.items()
            if model.cols[j].kind in _STRONG and any(c.kind == model.cols[j].kind for c in cs)
        }
        weak = {
            j
            for j, cs in by_col.items()
            if model.cols[j].kind in {"int", "code", "percent"} and any(c.kind in _TYPED for c in cs)
        }
        date_hit = any(model.cols[j].kind == "date" for j in strong)

        if totals is not None and not date_hit:
            if totals:
                for t in totals:
                    t.column = self._total_column(t, cells, model)
                events.append((i, "total", (totals, _parse_pairs(line), line)))
                return None
            following = self._next_line(i)
            if following is not None and _only_numbers(following) and not self.row_like_fit(following, region):
                below, _ = model.assign(following)
                for c in following.chunks:
                    for kind, amount in _numbers_in(c.text):
                        t = _Total(line.chunks[0].text.rstrip(" :"), kind, amount, line.page, i, chunk=c)
                        t.column = self._total_column(t, below, model)
                        totals.append(t)
                self.noise.add(following.index)
                events.append((i, "total", (totals, None, line)))
                return None

        if self._extends_total_label(line, events):
            return None
        pairs = _parse_pairs(line)
        if (
            pairs
            and not (strong and len(by_col) >= max(2, 0.5 * len(model.cols)) and not line.chunks[0].text.endswith(":"))
            and not self._continues(line, cells, worst, run, model, only_middle=True)
        ):
            events.append((i, "pairs", (pairs, line)))
            return None
        if (((strong or weak) and len(by_col) >= 2) or (strong and self.row_like[i])) and worst <= 45:
            return _Body(line, cells, True, strong or weak)
        if (
            len(line.chunks) == 1
            and _LONE_DATE_RE.fullmatch(line.chunks[0].text)
            and not self._tight(line, run, 0.95)
            and not self._time_below(line)
        ) and not self._continues(line, cells, worst, run, model, only_middle=True):
            events.append((i, "pairs", ([self._date_pair(line)], line)))
            return None
        if len(line.chunks) == 1 and line.chunks[0].kind in _TYPED and strong and not self._tight(line, run, 1.45):
            events.append((i, "loose", line))
            return None
        if worst <= 45 and (line.atomic or self._continues(line, cells, worst, run, model)):
            filled = len(by_col)
            anchor = (line.atomic and (filled >= 2 or len(model.cols) == 1)) or (
                not line.atomic
                and filled >= 2
                and filled >= 0.5 * len(model.cols)
                and not self._wraps(cells, run, model)
            )
            if line.atomic and filled == 1 and not line.chunks[0].bounds:
                anchor = False
            if line.atomic and not anchor:
                if self._cut_cell(line, cells, run, model):
                    return _Body(line, cells, False, set())
                return self._group_or_loose(line, cells, region, events, run)
            if anchor and line.atomic and self._page_break_piece(line, cells, run, model):
                anchor = False
            return _Body(line, cells, anchor, strong or weak)
        if len(by_col) >= 2 and len(by_col) >= 0.5 * len(model.cols) and worst <= 45:
            return _Body(line, cells, True, strong or weak)
        return self._group_or_loose(line, cells, region, events, run)

    def _wrapped_total(self, line: _Line) -> bool:
        """ "Ultrassonografia abdominal" / "total": a palavra é o resto de uma célula, não uma linha de total."""
        first = next((c for c in line.chunks if c.kind == "text"), None)
        if first is None or not first.text[:1].islower() or line.index == 0:
            return False
        above = self.lines[line.index - 1]
        half_value = any(_CURRENCY_ONLY_RE.fullmatch(c.text) for c in above.chunks)  # "R$" em cima, número embaixo
        if above.has(_STRONG) and line.has(_STRONG) and not half_value:
            return False  # "total  R$ 750,00" logo abaixo de um registro completo é mesmo um total
        return (
            above.page == line.page
            and line.y - above.y < 1.45 * line.size
            and above.font == line.font
            and any(min(c.x1, first.x1) - max(c.x0, first.x0) > 0 for c in above.chunks)
        )

    def _extends_total_label(self, line: _Line, events: list) -> bool:
        """Segunda linha de um rótulo de total ("Total do" / "cliente")."""
        if not events or events[-1][1] != "total" or len(line.chunks) != 1 or line.has(_TYPED):
            return False
        totals, _, above = events[-1][2]
        first = above.chunks[0]
        if (
            above.page != line.page
            or line.index - above.index > 2
            or line.y - above.y > 1.45 * line.size
            or line.font != above.font
            or abs(line.x0 - first.x0) > 2
            or first.x1 - first.x0 > 160
        ):
            return False
        for t in totals:
            if t.label and first.text.startswith(t.label):
                t.label = f"{t.label} {line.text}"
        events[-1] = (events[-1][0], "total", (totals, None, above))
        self.noise.add(line.index)
        return True

    def row_like_fit(self, line: _Line, region: _Region) -> bool:
        cells, _worst = region.model.assign(line)
        return len({j for j, _ in cells}) >= 0.5 * len(region.model.cols) and any(c.kind == "date" for _, c in cells)

    def _cut_cell(self, line: _Line, cells: _Cells, run: list[_Body], model: _Model) -> bool:
        """Grade com uma célula só, na largura da coluna, no topo da página: fim de um registro da página anterior."""
        if not run or run[-1].line.page == line.page:
            return False
        if (
            any(j == 0 for j, _ in cells)
            and not self._time_of(cells, run)
            and (self._titles_in_first_cell() or not self._filled_above(cells, run))
        ):
            return False
        return all(
            c.bounds
            and model.cols[j].bounds
            and abs(c.bounds[0] - model.cols[j].bounds[0]) < 3
            and abs(c.bounds[1] - model.cols[j].bounds[1]) < 3
            for j, c in cells
        )

    def _page_break_piece(self, line, cells, run, model) -> bool:
        """Resto de uma linha da grade cortada pela quebra de página."""
        if not run or run[-1].line.page == line.page:
            return False
        keys = {j for j, c in enumerate(model.cols) if c.kind in _STRONG}
        mine = {j for j, _ in cells}
        if self._time_of(cells, run):  # "10/04/2026" no fim de uma página e "18:52" no começo da outra
            return not any(c.kind in _STRONG for _, c in cells) and self._filled_above(cells, run)
        return bool(keys) and not mine & keys and len(mine) < 0.5 * len(model.cols)

    @staticmethod
    def _filled_above(cells: _Cells, run: list[_Body]) -> bool:
        """Todas as colunas desta linha têm texto no último registro lido."""
        start = next((k for k in range(len(run) - 1, -1, -1) if run[k].anchor), 0)
        return {j for j, _ in cells} <= {j for b in run[start:] for j, _ in b.cells}

    @staticmethod
    def _time_of(cells: _Cells, run: list[_Body]) -> bool:
        """Há uma hora solta na coluna em que o último registro tem uma data sem hora."""
        start = next((k for k in range(len(run) - 1, -1, -1) if run[k].anchor), 0)
        dates = {j for b in run[start:] for j, c in b.cells if c.kind == "date" and _LONE_DATE_RE.fullmatch(c.text)}
        return any(c.kind == "time" and j in dates for j, c in cells)

    def _titles_in_first_cell(self) -> bool:
        """O relatório usa linhas só com a primeira célula preenchida como título de grupo?"""
        if self._first_cell_titles is None:
            first = next((i for i, row in enumerate(self.row_like) if row), 0)
            self._first_cell_titles = any(
                ln.atomic
                and len(ln.chunks) == 1
                and i > 0
                and self.lines[i - 1].page == ln.page
                and (self.row_like[i - 1] or (i < first and i - 1 in self.header_lines))
                and self._leads_to_rows(i)
                for i, ln in enumerate(self.lines)
            )
        return self._first_cell_titles

    def _group_or_loose(self, line, cells, region, events, run) -> None:
        """Linha de um texto só: título de grupo, se vier antes de registros; senão, sobra."""
        follows = self._leads_to_rows(line.index)
        if len(line.chunks) == 1 and line.chunks[0].kind in {"text", "code"} and follows and len(line.text) <= 120:
            c = line.chunks[0]
            left = min(col.zone[0] for col in region.model.cols)
            if c.x0 <= left + 4 * line.size or line.atomic:
                pair = _Pair(DEFAULT_GROUP, c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)
                events.append((line.index, "pairs", ([pair], line)))
                return None
        events.append((line.index, "loose", line))
        return None

    def _next_line(self, i: int) -> _Line | None:
        for k in range(i + 1, min(i + 6, len(self.lines))):
            if k not in self.noise and k not in self.header_lines:
                return self.lines[k]
        return None

    def _leads_to_rows(self, i: int) -> bool:
        for k in range(i + 1, min(i + 9, len(self.lines))):
            if k in self.noise:
                continue
            if k in self.header_lines or self.row_like[k]:
                return True
            if _parse_total_line_strict(self.lines[k]):
                return False
        return False

    def _neighbors(self, line: _Line) -> tuple[float, float]:
        """Distância até a linha de cima e até a de baixo, na mesma página."""
        before = after = 1e9
        if line.index > 0:
            up = self.lines[line.index - 1]
            if up.page == line.page:
                before = line.y - up.y
        if line.index + 1 < len(self.lines):
            down = self.lines[line.index + 1]
            if down.page == line.page:
                after = down.y - line.y
        return before, after

    def _tight(self, line: _Line, run: list[_Body], factor: float) -> bool:
        before, after = self._neighbors(line)
        return min(before if run else 1e9, after) < factor * line.size

    def _continues(self, line, cells, worst, run, model, only_middle: bool = False) -> bool:
        """A linha é continuação de uma célula quebrada (e não um título ou registro novo)?"""
        before, after = self._neighbors(line)
        size = line.size
        same_band = self._in_row_band(line)
        if same_band and (not only_middle or line.x0 > model.cols[0].zone[1]) and self._linked_in_band(line):
            return True
        near_row = (run and before < 0.95 * size) or (after < 0.95 * size and self._is_body_next(line))
        if near_row:
            return True
        if only_middle:
            return False
        for j, c in cells:
            kind = model.cols[j].kind
            if kind in _STRONG and c.kind == "text" and not (kind == "money" and _CURRENCY_ONLY_RE.fullmatch(c.text)):
                return False
        if worst > 8 and any(c.x1 > model.cols[j].right + 40 for j, c in cells):
            return False
        page_start = bool(run) and run[-1].line.page != line.page
        if not run and not (after < 1.45 * size and self._is_body_next(line)):
            return False
        if not page_start and min(before, after if self._is_body_next(line) else 1e9) > 1.55 * size:
            return False
        reference = (
            run[-1].line
            if run
            else next((self.lines[k] for k in range(line.index + 1, len(self.lines)) if self.row_like[k]), line)
        )
        fonts = {w.font for c in reference.chunks for w in c.words}
        if line.font not in fonts or abs(line.size - reference.size) > 1.2:
            return False
        first_only = all(j == 0 for j, _ in cells)
        if first_only and run and before <= after:
            return self._wraps(cells, run, model)
        return True

    def _linked_in_band(self, line: _Line) -> bool:
        """As linhas de um registro são seguidas; uma linha afastada na mesma faixa é um título de grupo."""
        near = [
            abs(other.y - line.y) / (1.6 if other.font == line.font else 1.3)
            for other in (self.lines[k] for k in (line.index - 1, line.index + 1) if 0 <= k < len(self.lines))
            if (other.page, other.band) == (line.page, line.band)
        ]
        return not near or min(near) <= line.size

    def _time_below(self, line: _Line) -> bool:
        """ "03/11/2026" com "14:30" logo embaixo, na mesma coluna: uma célula de duas linhas."""
        if line.index + 1 >= len(self.lines):
            return False
        below = self.lines[line.index + 1]
        return (
            below.page == line.page
            and below.y - line.y < 1.45 * line.size
            and any(
                c.kind == "date"
                and _LONE_DATE_RE.fullmatch(c.text)
                and o.kind == "time"
                and min(o.x1, c.x1) > max(o.x0, c.x0)
                for c in line.chunks
                for o in below.chunks
            )
        )

    def _is_body_next(self, line: _Line) -> bool:
        return self.chain[line.index]

    def _wraps(self, cells: _Cells, run: list[_Body], model: _Model) -> bool:
        """A quebra é plausível: a primeira palavra não caberia na linha de cima da mesma coluna?"""
        good = bad = 0
        for j, c in cells:
            above = None
            for body in reversed(run[-6:]):
                above = next((o for k, o in body.cells if k == j), None)
                if above is not None or body.anchor:
                    break
            if above is None:
                bad += 1
                continue
            first = c.words[0]
            needed = (above.x1 - above.x0) + 0.25 * run[-1].line.size + (first.x1 - first.x0)
            if needed >= 0.93 * model.cols[j].width or above.text[-1:] in "-/,(":
                good += 1
            else:
                bad += 1
        return good > bad

    @staticmethod
    def _total_column(total: _Total, cells: _Cells, model: _Model) -> int | None:
        for j, c in cells:
            if c is total.chunk:
                kind = model.cols[j].kind
                if (total.kind == "valor" and kind == "money") or (total.kind == "quantidade" and kind == "int"):
                    return j
        return None

    # -- montagem dos registros --------------------------------------------------

    def _assemble(self, table: int, members: list[tuple[int, list[_Body]]], events: list) -> None:
        bodies = [b for _, run in members for b in run]
        loose = [b for b in bodies if not b.line.atomic]
        banded = sum(self._in_row_band(b.line) for b in loose)
        if banded >= 0.8 * len(loose):
            for k, run in members:
                self._emit_groups(k, self._group_by_band(run, _hole_size(bodies)), events)
            return
        self._keep_primary_anchors(bodies)
        hole = _hole_size(bodies)
        best = None
        for mode in ("top", "middle", "bottom"):
            groups, cost, doubtful = [], 0.0, []
            for k, run in members:
                g, c, d = _group_lines(run, mode, hole)
                groups.append((k, g))
                cost += c + _TIE * sum(_height(record) for record in g)  # no empate, as linhas mais próximas
                doubtful += d
            if best is None or cost < best[0] - 1e-6:
                best = (cost, groups, doubtful)
        for k, groups in best[1]:
            self._emit_groups(k, groups, events)
        if best[2]:
            pages = sorted({b.line.page for b in best[2]})
            n = len(best[2])
            self.warnings.append(
                f"{n} registro{'s' if n != 1 else ''} com células de várias linhas em posição ambígua "
                f"({_page_list(pages).lower()}): confira se cada texto ficou no registro certo."
            )

    def _keep_primary_anchors(self, bodies: list[_Body]) -> None:
        """Data em uma linha e valor meia linha abaixo, nunca juntos, são pedaços do mesmo registro.

        A coluna-chave mais presente define os registros; as outras linhas com data ou
        valor só abrem um registro próprio se não completarem o vizinho.
        """
        anchored = Counter(j for b in bodies if b.anchor for j in b.strong)
        if not anchored:
            return
        seen = Counter(j for b in bodies if not b.line.atomic for j in b.strong) or anchored
        key = min(seen, key=lambda j: (-seen[j], -anchored[j], j))
        for b in bodies:
            if key in b.strong and not b.line.atomic:
                b.anchor = True  # a chave sozinha na sua linha também marca um registro
        for a, b in itertools.pairwise(bodies):
            if a.anchor and b.anchor and not a.line.atomic and self._time_below(a.line):
                (a if len(b.strong) > len(a.strong) else b).anchor = False
        main = [i for i, b in enumerate(bodies) if b.anchor and key in b.strong]
        for i, b in enumerate(bodies):
            if not b.anchor or key in b.strong or b.line.atomic:
                continue
            # Linhas a menos de uma altura de letra uma da outra não podem ser registros diferentes.
            if any(
                0 <= m < len(bodies)
                and bodies[m].line.page == b.line.page
                and abs(bodies[m].line.y - b.line.y) < 0.95 * b.line.size
                for m in (i - 1, i + 1)
            ):
                b.anchor = False
                continue
            k = bisect_right(main, i)
            for m in main[max(k - 1, 0) : k + 1]:
                other = bodies[m]
                if other.line.page != b.line.page:
                    continue
                distance = abs(other.line.y - b.line.y) / min(b.line.size, other.line.size)
                if distance < 0.95 or (distance < 1.45 and b.strong and not b.strong & other.strong):
                    b.anchor = False

    def _group_by_band(self, bodies: list[_Body], hole: float) -> list[list[_Body]]:
        groups: list[list[_Body]] = []
        for b in bodies:
            previous = groups[-1][-1] if groups else None
            if (
                previous
                and not b.line.atomic
                and (b.line.page, b.line.band) == (previous.line.page, previous.line.band)
                and not (b.strong & {j for o in groups[-1] for j in o.strong})
                and b.line.y - previous.line.y <= hole
            ):
                groups[-1].append(b)
            elif (
                previous
                and not b.strong
                and previous.line.page != b.line.page
                and not (b.line.atomic and b.anchor)
                and self._apart_below(b.line, hole)
            ):
                groups[-1].append(b)  # célula cortada pela quebra de página
            else:
                groups.append([b])
        return groups

    def _apart_below(self, line: _Line, hole: float) -> bool:
        """Entre esta linha e o próximo registro há um espaço maior que uma entrelinha."""
        for a, b in zip(self.lines[line.index :], self.lines[line.index + 1 :]):
            if b.page != line.page or b.y - a.y > hole or b.band != line.band:
                return True
            if self.row_like[b.index]:
                return False
        return True

    def _emit_groups(self, region: int, groups: list[list[_Body]], events: list) -> None:
        model = self.regions[region].model
        for group in groups:
            filled = {j for b in group for j, _ in b.cells}
            anchor = next((b for b in group if b.anchor), None)
            if anchor is None and len(filled) < 2 and len(model.cols) > 1:
                for b in group:
                    self._group_or_loose(b.line, b.cells, self.regions[region], events, [])
                continue
            cells: dict[int, str] = {}
            pieces: dict[int, list[str]] = defaultdict(list)
            spans: set[int] = set()
            for b in group:
                here: dict[int, list[_Chunk]] = defaultdict(list)
                for n, (j, c) in enumerate(b.cells):
                    here[j].append(c)
                    if n in b.line.rowspans:
                        spans.add(j)
                for j, parts in here.items():
                    pieces[j].append(_join_same_line(parts))
            for j, parts in pieces.items():
                cells[j] = _join_pieces(parts)
            lead = anchor or group[0]
            self.records.append(
                _Record(lead.line.page, lead.line.index, self.regions[region].table, cells, spans=spans)
            )

    # -- textos fora da tabela -----------------------------------------------------

    def _context(self, text: str) -> None:
        if text and text not in self.context_lines[-40:]:
            self.context_lines.append(text)

    def _trailing_text(self, events: list) -> None:
        """Texto sem dados depois da última linha é rodapé; no meio da tabela, é sobra."""
        rows = sorted(r.index for r in self.records)
        for index, kind, payload in events:
            if kind == "text":
                continue
            if kind == "loose":
                line: _Line = payload
                after = bisect_right(rows, index)
                next_header = any(h > index for h in self.header_lines)
                if (after == len(rows) or (next_header and not self._rows_before_header(index, rows))) and not line.has(
                    _STRONG
                ):
                    self._context(line.text)
                else:
                    self.skipped.append(f"Pág. {line.page}: {line.text}")

    def _rows_before_header(self, index: int, rows: list[int]) -> bool:
        header = min((h for h in self.header_lines if h > index), default=len(self.lines))
        k = bisect_right(rows, index)
        return k < len(rows) and rows[k] < header
