"""Período coberto por cada sistema e o período comum entre eles."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from babydog_audit.normalization.dates import DateParseError, format_date_br, parse_date

_RANGE = re.compile(
    r"(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?\s*(?:a|à|e|até|ate|-|–|—)\s*"
    r"(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})",
    flags=re.IGNORECASE,
)
# O período impresso precisa conter quase todos os registros; senão é outra coisa (ex.: data de emissão).
_MIN_INSIDE = 0.9
# Períodos deduzidos das datas dos registros são imprecisos nas pontas (fim de semana, feriado).
ESTIMATE_SLACK_DAYS = 3
ESTIMATE_GAP_DAYS = 7


@dataclass(frozen=True)
class Interval:
    start: date
    end: date
    estimated: bool = False  # deduzido das datas dos registros, porque o arquivo não informa

    def __contains__(self, day: date) -> bool:
        return self.start <= day <= self.end

    def text(self) -> str:
        return f"{format_date_br(self.start)} a {format_date_br(self.end)}"


def file_period(context_text: str, dates: Iterable[date]) -> Interval | None:
    """Período de um arquivo: o impresso no PDF ou, na falta dele, o das datas dos registros."""
    days = sorted(d for d in dates if d is not None)
    printed: list[Interval] = []
    for a, b in _RANGE.findall(context_text or ""):
        try:
            start, end = parse_date(a), parse_date(b)
        except DateParseError:
            continue
        if start and end and start <= end:
            printed.append(Interval(start, end))
    if days:
        printed = [p for p in printed if sum(d in p for d in days) >= _MIN_INSIDE * len(days)]
    if printed:
        return min(printed, key=lambda p: p.end - p.start)
    return Interval(days[0], days[-1], estimated=True) if days else None


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    """Une períodos vizinhos ou sobrepostos; os buracos entre arquivos continuam visíveis."""
    out: list[Interval] = []
    for item in sorted(intervals, key=lambda i: (i.start, i.estimated, i.end)):
        if out:
            last = out[-1]
            if item.end <= last.end:
                continue  # já está dentro do anterior
            gap = ESTIMATE_GAP_DAYS if last.estimated or item.estimated else 1
            if item.start <= last.end + timedelta(days=gap):
                out[-1] = Interval(last.start, item.end, last.estimated or item.estimated)
                continue
        out.append(item)
    return out


def intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    """Dias cobertos pelos dois lados.

    Se as datas são estimadas e as pontas quase coincidem, vale a ponta mais larga: é
    melhor mostrar um lançamento a mais do que esconder um que falta no primeiro ou no
    último dia.
    """
    out = []
    for x in a:
        for y in b:
            if max(x.start, y.start) > min(x.end, y.end):
                continue
            estimated = x.estimated or y.estimated
            start = (min if estimated and _close(x.start, y.start) else max)(x.start, y.start)
            end = (max if estimated and _close(x.end, y.end) else min)(x.end, y.end)
            out.append(Interval(start, end, estimated))
    return sorted(out, key=lambda i: i.start)


def _close(a: date, b: date) -> bool:
    return abs((a - b).days) <= ESTIMATE_SLACK_DAYS


@dataclass(frozen=True)
class PeriodComparison:
    simplesvet: list[Interval]
    petlove: list[Interval]
    common: list[Interval]
    same: bool

    @property
    def estimated(self) -> bool:
        return any(i.estimated for i in self.simplesvet + self.petlove)


def compare_periods(simplesvet: Iterable[Interval], petlove: Iterable[Interval]) -> PeriodComparison:
    sv, pl = merge(simplesvet), merge(petlove)
    common = intersect(sv, pl)

    def covered(side: list[Interval]) -> bool:
        return all(any(c.start <= i.start and i.end <= c.end for c in common) for i in side)

    return PeriodComparison(sv, pl, common, same=covered(sv) and covered(pl))


def intervals_text(intervals: list[Interval]) -> str:
    return " e ".join(i.text() for i in intervals) or "—"
