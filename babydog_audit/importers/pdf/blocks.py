"""Blocos: rótulos que valem para as linhas abaixo (grupos e fichas)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.grid import _join_pieces
from babydog_audit.importers.pdf.kinds import _STRONG, _kind
from babydog_audit.importers.pdf.labels import (
    _ALL_VALUES,
    _CLINIC_LABEL_RE,
    _REPORT_LABEL_RE,
    _is_total_text,
    _numbers_in,
    _Pair,
    _Total,
)
from babydog_audit.importers.pdf.records import DEFAULT_GROUP, _Record
from babydog_audit.normalization.text import normalize_text

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.document import _Document
    from babydog_audit.importers.pdf.layout import _Line


@dataclass
class _Entry:
    pair: _Pair
    total: _Total | None = None


class _Blocks:
    """Liga os rótulos aos registros e transforma fichas sem tabela em registros."""

    def __init__(self, doc: _Document):
        self.doc = doc
        self.rank: dict[str, int] = {}
        self.names: dict[str, str] = {}
        self.current: dict[str, str] = {}
        self.block_rows: list[_Record] = []
        self.pending: list[_Entry] = []
        self.blocks = 0
        self.labels_per_block: list[int] = []
        self.report_pairs: list[_Pair] = []

    def resolve(self, events: list[tuple[int, str, object]]) -> None:
        doc = self.doc
        self._mark_report_labels(events)
        stream = [(i, 0, kind, payload) for i, kind, payload in events] + [(r.index, 1, "row", r) for r in doc.records]
        stream.sort(key=lambda e: (e[0], e[1]))
        self.has_rows = bool(doc.records)
        last_pairs: tuple[list[_Pair], _Line] | None = None
        previous = -1
        for index, _, kind, payload in stream:
            if kind == "row":
                self._settle(True)
                payload.context = dict(self.current)
                self.block_rows.append(payload)
                last_pairs = None
            elif kind == "pairs":
                pairs, line = payload
                self._add_pairs(pairs)
                last_pairs = (pairs, line)
            elif kind == "total":
                totals, pairs, line = payload
                self._add_totals(totals, pairs)
                last_pairs = None
            elif kind == "text" or kind == "loose":
                line = payload
                if last_pairs and previous == index - 1 and _extends_value(line, last_pairs[0], last_pairs[1]):
                    _append_value(line, last_pairs[0])
                    last_pairs = (last_pairs[0], line)
                    if kind == "loose":
                        text = f"Pág. {line.page}: {line.text}"
                        if text in doc.skipped:
                            doc.skipped.remove(text)
                elif kind == "text":
                    doc._context(line.text)
                    if line.has(_STRONG) and len(line.chunks) > 1 and self.has_rows is False:
                        doc.skipped.append(f"Pág. {line.page}: {line.text}")
            previous = index
        self._settle(False)

    def _mark_report_labels(self, events: list) -> None:
        values: dict[str, set[str]] = defaultdict(set)
        for _, kind, payload in events:
            pairs = payload[0] if kind == "pairs" else payload[1] if kind == "total" else None
            for p in pairs or []:
                values[normalize_text(p.label)].add(p.value)
        self.report = {k for k, v in values.items() if _REPORT_LABEL_RE.fullmatch(k) and len(v) == 1}
        self.report |= {k for k, v in values.items() if v and all(normalize_text(x) in _ALL_VALUES for x in v)}
        # "Ficha de atendimento" acima de cada ficha é um título repetido, não um dado.
        group = normalize_text(DEFAULT_GROUP)
        times = sum(p.label == DEFAULT_GROUP for _, kind, payload in events if kind == "pairs" for p in payload[0])
        self.title = next(iter(values[group])) if times > 1 and len(values[group]) == 1 else None
        self.distinct = {k: len(v) for k, v in values.items()}

    def _add_pairs(self, pairs: list[_Pair]) -> None:
        for p in pairs:
            key = normalize_text(p.label)
            if p.label == DEFAULT_GROUP and p.value == self.title:
                self.doc._context(p.value)
            elif key in self.report:
                self.doc._context(f"{p.label}: {p.value}")
                self.report_pairs.append(p)
            else:
                self.pending.append(_Entry(p))

    def _add_totals(self, totals: list[_Total], pairs: list[_Pair] | None) -> None:
        used = set()
        for t in totals:
            t.group_values = tuple(v for v in self.current.values() if v)
            pair = next(
                (
                    p
                    for p in pairs or []
                    if normalize_text(p.label).startswith(normalize_text(t.label)[:30]) and id(p) not in used
                ),
                None,
            )
            if pair is not None:
                used.add(id(pair))
                self.pending.append(_Entry(pair, t))
            else:
                self.pending.append(_Entry(_Pair(t.label, "", t.page, t.index, 0, 0), t))
        labels = {normalize_text(t.label) for t in totals}
        rest = [
            p
            for p in pairs or []
            if id(p) not in used and normalize_text(p.label) not in labels and not _is_total_text(p.label)
        ]
        self._add_pairs(rest)

    # -- fechamento de blocos -----------------------------------------------------

    def _settle(self, leads_to_row: bool) -> None:
        pending, self.pending = self.pending, []
        if not pending:
            return
        doc = self.doc
        if self.block_rows:
            cut = next(
                (k for k, e in enumerate(pending) if e.total is None and normalize_text(e.pair.label) in self.current),
                None,
            )
            trailing = pending if cut is None else pending[:cut]
            rest = [] if cut is None else pending[cut:]
            if cut is None and leads_to_row:
                # Rótulos novos seguidos de linhas: subgrupo. Totais continuam sendo do bloco anterior.
                first = next((k for k, e in enumerate(pending) if e.total is None), len(pending))
                trailing, rest = pending[:first], pending[first:]
            for e in trailing:
                if e.total is not None:
                    doc.totals.append(e.total)
                else:
                    self._register(e.pair)
                    for r in self.block_rows:
                        r.context.setdefault(normalize_text(e.pair.label), e.pair.value)
            # Rótulos repetidos no topo da página seguinte: o bloco continua.
            while (
                rest
                and self.block_rows[-1].page != rest[0].pair.page
                and rest[0].total is None
                and self.current.get(normalize_text(rest[0].pair.label)) == rest[0].pair.value
                and leads_to_row
            ):
                rest = rest[1:]
            if not rest:
                return
            pending = rest
            self.block_rows = []

        segments: list[list[_Entry]] = [[]]
        seen: set[str] = set()
        for e in pending:
            key = normalize_text(e.pair.label)
            if e.total is None and key in seen:
                segments.append([])
                seen = set()
            if e.total is None:
                seen.add(key)
            segments[-1].append(e)
        for n, segment in enumerate(segments):
            last = n == len(segments) - 1
            self._open(segment)
            if last and leads_to_row:
                doc.totals += [e.total for e in segment if e.total is not None]
                self.labels_per_block.append(sum(e.total is None for e in segment))
            else:
                self._itemless(segment, len(segments))

    def _register(self, pair: _Pair) -> None:
        key = normalize_text(pair.label)
        if key not in self.rank:
            self.rank[key] = len(self.rank)
            self.names[key] = pair.label

    def _open(self, segment: list[_Entry]) -> None:
        """Atualiza os rótulos vigentes; mudar um rótulo apaga os que vêm depois dele."""
        self.blocks += 1
        fresh: set[str] = set()
        for e in segment:
            if e.total is not None:
                continue
            key = normalize_text(e.pair.label)
            self._register(e.pair)
            for other in [k for k in self.current if self.rank[k] > self.rank[key] and k not in fresh]:
                del self.current[other]
            self.current[key] = e.pair.value
            fresh.add(key)

    def _itemless(self, segment: list[_Entry], blocks: int) -> None:
        """Bloco de rótulos sem tabela: vira um registro se tiver dados suficientes."""
        doc = self.doc
        own = [e for e in segment if e.total is None]
        useful = [e for e in own if e.pair.value and not _CLINIC_LABEL_RE.fullmatch(normalize_text(e.pair.label))]
        needed = 2 if blocks > 1 and not self.has_rows else 3
        if len(useful) < needed:
            doc.totals += [e.total for e in segment if e.total is not None]
            if own and self.has_rows and useful:
                doc.skipped.append(
                    f"Pág. {own[0].pair.page}: " + "   ".join(f"{e.pair.label}: {e.pair.value}" for e in own)
                )
            else:
                for e in own:
                    doc._context(f"{e.pair.label}: {e.pair.value}")
                    self._declare_amount(e.pair)
            return
        record = _Record(own[0].pair.page, own[0].pair.index, -1, {}, dict(self.current))
        for e in segment:
            if e.total is not None:
                pair = e.pair
                if not pair.value:
                    pair = _Pair(
                        e.total.label, str(e.total.amount).replace(".", ","), e.total.page, e.total.index, 0, 0
                    )
                self._register(pair)
                record.context[normalize_text(pair.label)] = pair.value
        doc.records.append(record)
        doc.itemless += 1
        self.labels_per_block.append(len(useful))

    def _declare_amount(self, pair: _Pair) -> None:
        """Documento sem registros: "Valor aprovado: R$ 10,00" é um total declarado."""
        numbers = _numbers_in(pair.value)
        if not self.has_rows and len(numbers) == 1 and numbers[0][0] == "valor" and _kind(pair.value) == "money":
            self.doc.totals.append(_Total(pair.label, "valor", numbers[0][1], pair.page, pair.index))


def _extends_value(line: _Line, pairs: list[_Pair], label_line: _Line) -> bool:
    """Segunda linha de um valor longo ("Observação: ...")."""
    if line.page != label_line.page or line.y - label_line.y > 1.6 * line.size or len(line.chunks) > len(pairs):
        return False
    if line.has({"money", "date"}):
        return False
    value_font = label_line.chunks[-1].words[-1].font
    if line.font != value_font or abs(line.size - label_line.size) > 0.6:
        return False
    for c in line.chunks:
        if not any(
            abs(c.x0 - p.value_x) <= 4 or (abs(c.x0 - p.label_x) <= 4 and (not p.value or p.value_x1 - p.label_x > 150))
            for p in pairs
        ):
            return False
    return True


def _append_value(line: _Line, pairs: list[_Pair]) -> None:
    for c in line.chunks:
        p = min(pairs, key=lambda p: min(abs(c.x0 - p.value_x), abs(c.x0 - p.label_x)))
        p.value = _join_pieces([p.value, c.text]) if p.value else c.text
