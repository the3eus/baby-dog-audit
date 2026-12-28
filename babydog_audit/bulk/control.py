"""Prova de leitura: compara o que foi extraído com os totais impressos no próprio PDF."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

import pandas as pd

from babydog_audit.domain.enums import StatusAtendimento
from babydog_audit.importers.mapping import ColumnMapping
from babydog_audit.importers.pdf_types import DeclaredTotal
from babydog_audit.importers.readers import RawTable
from babydog_audit.normalization.money import format_brl, try_parse_brl


class ControlResult(StrEnum):
    CONFERE = "CONFERE"
    NAO_CONFERE = "NAO_CONFERE"
    SEM_TOTAL = "SEM_TOTAL"
    NAO_VERIFICADO = "NAO_VERIFICADO"  # há total no PDF, mas falta a coluna para comparar

    @property
    def label(self) -> str:
        return {
            "CONFERE": "Confere",
            "NAO_CONFERE": "Não confere",
            "SEM_TOTAL": "Sem total no PDF",
            "NAO_VERIFICADO": "Não verificado",
        }[self.value]


@dataclass(frozen=True)
class ControlCheck:
    result: ControlResult
    message: str
    count: int
    total: Decimal | None = None  # soma da coluna de valor
    declared_total: Decimal | None = None
    declared_count: int | None = None

    @property
    def difference(self) -> Decimal | None:
        """Extraído menos impresso."""
        if self.total is None or self.declared_total is None:
            return None
        return self.total - self.declared_total


def check_totals(raw: RawTable, mapping: ColumnMapping, normalized: pd.DataFrame) -> ControlCheck:
    """Confere soma e quantidade de TODAS as linhas lidas, antes de filtros e descartes."""
    count = len(raw.df)
    if raw.pdf is None:
        return ControlCheck(ControlResult.SEM_TOTAL, "Excel e CSV não trazem total impresso para conferir.", count)

    value_column = mapping.columns.get("valor")
    sums = {str(c): _sum(raw.df[c]) for c in raw.df.columns}
    total, unread = sums[value_column] if value_column else (None, 0)
    failures: list[str] = []
    notes: list[str] = []
    checked = unchecked = value_unchecked = False
    declared_total: Decimal | None = None
    declared_count: int | None = None

    for kind, column, amounts, grand in _groups(raw.pdf.declared_totals):
        if kind == "quantidade":
            # Alinhado a uma coluna é a soma dela (ex.: "Qtd"); solto, é o número de registros.
            read = sums[column][0] if column in sums else Decimal(count)
            closest = _closest(amounts, read)
            if not grand and closest not in (read, count):
                # Contagens parciais podem ser de outra coisa ("Total de clientes: 12"): mostra, mas não acusa.
                unchecked = True
                notes.append(f"O PDF traz contagens parciais que somam {closest:f}; registros lidos: {count}.")
                continue
            checked = True
            if column not in sums:
                declared_count = int(closest)
            if closest != read and closest != count:
                what = f"Soma da coluna '{column}'" if column in sums else "Registros lidos"
                failures.append(f"{what}: {read:f}. O PDF informa {closest:f}.")
            continue

        target = column if column in sums else value_column
        if target is None:
            unchecked = value_unchecked = True
            continue
        read = sums[target][0]
        closest = _closest(amounts, read)
        checked = True
        if closest != read and column not in sums:
            # Total solto na página: pode ser o de outra coluna (ex.: valor bruto).
            other = next((c for c, (s, bad) in sums.items() if c != target and s and not bad and s in amounts), None)
            if other:
                notes.append(f"O total impresso é o da coluna '{other}', e bate com ela.")
                continue
        if target == value_column:
            declared_total = closest
        if closest != read:
            label = "Soma lida" if target == value_column else f"Soma da coluna '{target}'"
            failures.append(
                f"{label} {format_brl(read)}, total no PDF {format_brl(closest)} "
                f"(diferença {format_brl(read - closest)})."
                + (_cancelled_hint(normalized, read - closest) if target == value_column else "")
            )

    if unread:
        notes.append(f"{unread} valor(es) da coluna '{value_column}' não foram reconhecidos e ficaram fora da soma.")
    if value_unchecked:
        notes.append("O total em reais não foi conferido, porque nenhuma coluna de valor foi associada.")
    if failures:
        result = ControlResult.NAO_CONFERE
    elif checked:
        result = ControlResult.CONFERE
    elif unchecked:
        result = ControlResult.NAO_VERIFICADO
    else:
        result = ControlResult.SEM_TOTAL
        notes.append("O PDF não traz total, então não há como provar que nenhuma linha se perdeu.")
    return ControlCheck(result, " ".join(failures + notes), count, total, declared_total, declared_count)


def _groups(totals: list[DeclaredTotal]) -> list[tuple[str, str, list[Decimal], bool]]:
    """(tipo, coluna, valores aceitos, é total geral?): totais gerais ou, na falta deles, a soma dos subtotais."""
    grouped: dict[tuple[str, str], list[DeclaredTotal]] = {}
    for t in totals:
        grouped.setdefault((t.kind, t.column), []).append(t)
    out = []
    for (kind, column), items in grouped.items():
        grand = [t.amount for t in items if t.is_grand_total]
        out.append((kind, column, grand or [sum((t.amount for t in items), Decimal(0))], bool(grand)))
    return out


def _closest(amounts: list[Decimal], read: Decimal) -> Decimal:
    return min(amounts, key=lambda amount: abs(read - amount))


def _sum(column: pd.Series) -> tuple[Decimal, int]:
    total, unread = Decimal(0), 0
    for value in column:
        amount, error = try_parse_brl(value)
        if error:
            unread += 1
        elif amount is not None:
            total += amount
    return total, unread


def _cancelled_hint(normalized: pd.DataFrame, difference: Decimal) -> str:
    void = normalized["status"].map(lambda s: StatusAtendimento(s).nao_efetivado)
    amount = sum((Decimal(str(v)) for v in normalized.loc[void, "valor"].dropna()), Decimal(0))
    if amount and amount == difference:
        return " A diferença é igual à soma dos cancelados e orçamentos: o total do PDF pode não incluí-los."
    return ""
