"""Conciliação 1:1 entre registros do SimplesVet (esquerda) e da Petlove (direita).

Algoritmo:
1. Bloqueio por data: só compara registros dentro da tolerância de dias
   (e, na auditoria financeira, somente da mesma natureza de valor).
2. Pontua cada par candidato (ver ``scoring.py``).
3. Atribuição gulosa pelo maior score: cada registro participa de NO MÁXIMO
   um par. Assim, o mesmo registro nunca é associado automaticamente a
   vários registros diferentes.
4. Marca como ambíguo o par cuja alternativa quase tão boa ficou sem par.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Hashable

import pandas as pd

from babydog_audit.domain.enums import AuditType, MatchLevel
from babydog_audit.engine.rules import AuditRules, ProcedureEquivalences
from babydog_audit.engine.scoring import PairScore, score_pair


@dataclass
class Candidate:
    left_id: Hashable
    right_id: Hashable
    score: PairScore


@dataclass
class MatchedPair:
    left_id: Hashable
    right_id: Hashable
    score: PairScore
    ambiguous: bool = False
    alternatives: list[Candidate] = field(default_factory=list)


@dataclass
class MatchOutcome:
    pairs: list[MatchedPair]
    unmatched_left: list[Hashable]
    unmatched_right: list[Hashable]
    # Melhor candidato encontrado (mesmo abaixo do limiar) — ajuda na revisão.
    best_left: dict[Hashable, tuple[Hashable, float]]
    best_right: dict[Hashable, tuple[Hashable, float]]
    candidates_evaluated: int = 0


def as_date(value: Any) -> date | None:
    if value is None or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def records_from_df(df: pd.DataFrame) -> dict[Hashable, dict[str, Any]]:
    """Registros válidos e com data, indexados pelo índice do DataFrame."""
    out: dict[Hashable, dict[str, Any]] = {}
    for rid, row in df.iterrows():
        if "valido" in row and not bool(row["valido"]):
            continue
        rec = row.to_dict()
        rec["data"] = as_date(rec.get("data"))
        if rec["data"] is None:
            continue
        out[rid] = rec
    return out


def match_records(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    rules: AuditRules,
    audit_type: AuditType = AuditType.OPERACIONAL,
) -> MatchOutcome:
    equivalences = ProcedureEquivalences(rules.procedure_equivalences)
    left = records_from_df(left_df)
    right = records_from_df(right_df)
    financial = audit_type == AuditType.FINANCEIRA

    index: dict[tuple[date, Any], list[Hashable]] = defaultdict(list)
    for rid, rec in right.items():
        index[(rec["data"], rec.get("natureza_valor") if financial else None)].append(rid)

    candidates: list[Candidate] = []
    best_left: dict[Hashable, tuple[Hashable, float]] = {}
    best_right: dict[Hashable, tuple[Hashable, float]] = {}
    evaluated = 0
    tol = max(0, int(rules.date_tolerance_days))

    for lid, lrec in left.items():
        key_extra = lrec.get("natureza_valor") if financial else None
        for delta in range(-tol, tol + 1):
            for rid in index.get((lrec["data"] + timedelta(days=delta), key_extra), ()):
                ps = score_pair(lrec, right[rid], rules, equivalences)
                evaluated += 1
                if ps is None:
                    continue
                if lid not in best_left or ps.score > best_left[lid][1]:
                    best_left[lid] = (rid, ps.score)
                if rid not in best_right or ps.score > best_right[rid][1]:
                    best_right[rid] = (lid, ps.score)
                if ps.level != MatchLevel.NENHUMA:
                    candidates.append(Candidate(lid, rid, ps))

    candidates.sort(key=lambda c: (-c.score.score, c.score.date_diff_days, str(c.left_id), str(c.right_id)))

    used_left: set[Hashable] = set()
    used_right: set[Hashable] = set()
    pairs: list[MatchedPair] = []
    for cand in candidates:
        if cand.left_id in used_left or cand.right_id in used_right:
            continue
        used_left.add(cand.left_id)
        used_right.add(cand.right_id)
        pairs.append(MatchedPair(cand.left_id, cand.right_id, cand.score))

    unmatched_left = [lid for lid in left if lid not in used_left]
    unmatched_right = [rid for rid in right if rid not in used_right]
    free_left, free_right = set(unmatched_left), set(unmatched_right)

    for pair in pairs:
        floor = pair.score.score - rules.ambiguity_margin
        pair.alternatives = [
            c
            for c in candidates
            if c.score.score >= floor
            and (
                (c.left_id == pair.left_id and c.right_id in free_right)
                or (c.right_id == pair.right_id and c.left_id in free_left)
            )
        ]
        pair.ambiguous = bool(pair.alternatives)

    return MatchOutcome(pairs, unmatched_left, unmatched_right, best_left, best_right, evaluated)
