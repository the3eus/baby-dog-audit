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
from collections.abc import Hashable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pandas as pd

from babydog_audit.domain.enums import AuditType, MatchLevel
from babydog_audit.engine.rules import AuditRules, ProcedureEquivalences
from babydog_audit.engine.scoring import PairScore, PairScorer
from babydog_audit.normalization.missing import is_null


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
    if is_null(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def records_from_df(df: pd.DataFrame) -> dict[Hashable, dict[str, Any]]:
    """Registros válidos e com data, indexados pelo índice do DataFrame."""
    out: dict[Hashable, dict[str, Any]] = {}
    for rid, rec in zip(df.index, df.to_dict(orient="records"), strict=True):
        if not bool(rec.get("valido", True)):
            continue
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
    score = PairScorer(rules, ProcedureEquivalences(rules.procedure_equivalences))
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
                ps = score(lrec, right[rid])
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

    # Só interessam as opções de registros que ficaram sem par. Agrupá-las antes evita
    # percorrer a lista inteira de candidatos para cada par (custo quadrático).
    # ``rank`` preserva a ordem da lista de candidatos.
    options_left: dict[Hashable, list[tuple[int, Candidate]]] = defaultdict(list)
    options_right: dict[Hashable, list[tuple[int, Candidate]]] = defaultdict(list)
    for rank, cand in enumerate(candidates):
        if cand.right_id in free_right:
            options_left[cand.left_id].append((rank, cand))
        if cand.left_id in free_left:
            options_right[cand.right_id].append((rank, cand))

    for pair in pairs:
        floor = pair.score.score - rules.ambiguity_margin
        near = options_left.get(pair.left_id, []) + options_right.get(pair.right_id, [])
        near.sort(key=lambda option: option[0])
        pair.alternatives = [c for _, c in near if c.score.score >= floor]
        pair.ambiguous = bool(pair.alternatives)

    return MatchOutcome(pairs, unmatched_left, unmatched_right, best_left, best_right, evaluated)
