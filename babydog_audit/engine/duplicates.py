"""Detecção de possíveis duplicidades dentro de um mesmo arquivo."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Hashable

import pandas as pd
from rapidfuzz import fuzz

from babydog_audit.domain.enums import AuditType, StatusAtendimento
from babydog_audit.engine.matcher import records_from_df
from babydog_audit.engine.rules import AuditRules, ProcedureEquivalences


@dataclass
class DuplicatePair:
    first_id: Hashable
    second_id: Hashable
    reason: str


def find_possible_duplicates(
    df: pd.DataFrame, rules: AuditRules, audit_type: AuditType = AuditType.OPERACIONAL
) -> list[DuplicatePair]:
    """Encontra pares de registros que parecem ser o mesmo lançamento repetido.

    São *possíveis* duplicidades: dois procedimentos iguais no mesmo dia podem
    ser legítimos (ex.: duas aplicações), por isso sempre vão para revisão.
    Um registro cancelado + um relançado não é considerado duplicidade.
    """
    equivalences = ProcedureEquivalences(rules.procedure_equivalences)
    records = records_from_df(df)
    pairs: list[DuplicatePair] = []
    seen: set[tuple[Hashable, Hashable]] = set()

    # 1) Mesmo código de registro repetido
    by_id: dict[str, list[Hashable]] = defaultdict(list)
    for rid, rec in records.items():
        if rec.get("id_externo"):
            by_id[str(rec["id_externo"]).strip()].append(rid)
    for code, ids in by_id.items():
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                key = (ids[i], ids[j])
                seen.add(key)
                pairs.append(DuplicatePair(ids[i], ids[j], f"Mesmo código de registro ({code})."))

    # 2) Mesmo paciente, tutor, data, procedimento e valor
    by_day: dict[tuple, list[Hashable]] = defaultdict(list)
    for rid, rec in records.items():
        nat = rec.get("natureza_valor") if audit_type == AuditType.FINANCEIRA else None
        by_day[(rec["data"], nat)].append(rid)

    for ids in by_day.values():
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = records[ids[i]], records[ids[j]]
                if (ids[i], ids[j]) in seen:
                    continue
                if _is_duplicate(a, b, rules, equivalences):
                    pairs.append(
                        DuplicatePair(ids[i], ids[j], "Mesmo paciente, tutor, data, procedimento e valor.")
                    )
    return pairs


def _is_duplicate(a: dict, b: dict, rules: AuditRules, eq: ProcedureEquivalences) -> bool:
    cancel = StatusAtendimento.CANCELADO.value
    if (a.get("status") == cancel) != (b.get("status") == cancel):
        return False
    ident_a = a.get("paciente_norm") or a.get("tutor_norm")
    ident_b = b.get("paciente_norm") or b.get("tutor_norm")
    if not ident_a or not ident_b or fuzz.token_sort_ratio(ident_a, ident_b) < rules.duplicate_name_min:
        return False
    if a.get("tutor_norm") and b.get("tutor_norm"):
        if fuzz.token_sort_ratio(a["tutor_norm"], b["tutor_norm"]) < rules.duplicate_name_min:
            return False
    pa, pb = a.get("procedimento_norm") or "", b.get("procedimento_norm") or ""
    if pa or pb:
        if not (eq.equivalent(pa, pb) or fuzz.token_sort_ratio(pa, pb) >= rules.duplicate_procedure_min):
            return False
    va, vb = _num(a.get("valor")), _num(b.get("valor"))
    if (va is None) != (vb is None):
        return False
    return rules.value_within_tolerance(va, vb)


def _num(v) -> float | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    return float(v)
