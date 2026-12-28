"""Pontuação de similaridade entre dois registros normalizados."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import Any

from rapidfuzz import fuzz

from babydog_audit.domain.enums import MatchLevel
from babydog_audit.engine.rules import AuditRules, ProcedureEquivalences
from babydog_audit.normalization.missing import is_null


@dataclass
class PairScore:
    score: float
    level: MatchLevel
    components: dict[str, float] = field(default_factory=dict)
    date_diff_days: int = 0


def _blank(v: Any) -> bool:
    return is_null(v) or v == ""


def name_similarity(a: str, b: str) -> float | None:
    """Nomes de pacientes/tutores: ignora ordem das palavras ('Silva Rex' = 'Rex Silva')."""
    if _blank(a) or _blank(b):
        return None
    return float(fuzz.token_sort_ratio(a, b))


def vet_similarity(a: str, b: str) -> float | None:
    """Veterinário: aceita nome parcial ('Ana Lima' x 'Ana Paula Lima')."""
    if _blank(a) or _blank(b):
        return None
    return float(max(fuzz.token_sort_ratio(a, b), fuzz.token_set_ratio(a, b)))


def procedure_similarity(a: str, b: str, equivalences: ProcedureEquivalences) -> float | None:
    if _blank(a) or _blank(b):
        return None
    if equivalences.equivalent(a, b):
        return 100.0
    return float(max(fuzz.token_sort_ratio(a, b), 0.95 * fuzz.token_set_ratio(a, b)))


def date_similarity(a: date, b: date, tolerance_days: int) -> tuple[float | None, int]:
    """Retorna (similaridade, diferença em dias). ``None`` = fora da tolerância."""
    diff = abs((a - b).days)
    if diff > tolerance_days:
        return None, diff
    if diff == 0:
        return 100.0, 0
    return 100.0 - 30.0 * diff / max(tolerance_days, 1), diff


def value_similarity(a: float | None, b: float | None, rules: AuditRules) -> float | None:
    if a is None or b is None or _blank(a) or _blank(b):
        return None
    if rules.value_within_tolerance(a, b):
        return 100.0
    biggest = max(abs(a), abs(b))
    rel = abs(a - b) / biggest if biggest else 1.0
    return max(0.0, 100.0 * (1.0 - rel))


class PairScorer:
    """Pontua pares de registros com as mesmas regras e equivalências.

    Uma conferência avalia centenas de milhares de pares, e os mesmos poucos
    veterinários, procedimentos e valores se repetem o tempo todo: essas
    comparações ficam em memória. Nomes não entram, porque quase não se repetem.
    """

    def __init__(self, rules: AuditRules, equivalences: ProcedureEquivalences) -> None:
        self.rules = rules
        self._vet = lru_cache(maxsize=65536)(vet_similarity)
        self._procedure = lru_cache(maxsize=65536)(lambda a, b: procedure_similarity(a, b, equivalences))
        self._value = lru_cache(maxsize=65536)(lambda a, b: value_similarity(_num(a), _num(b), rules))

    def __call__(self, left: dict[str, Any], right: dict[str, Any]) -> PairScore | None:
        """``None`` se as datas estiverem fora da tolerância."""
        rules = self.rules
        d_sim, diff = date_similarity(left["data"], right["data"], rules.date_tolerance_days)
        if d_sim is None:
            return None

        components: dict[str, float] = {"data": d_sim}
        for key, sim in (
            ("paciente", name_similarity(left.get("paciente_norm"), right.get("paciente_norm"))),
            ("tutor", name_similarity(left.get("tutor_norm"), right.get("tutor_norm"))),
            ("veterinario", self._vet(left.get("veterinario_norm"), right.get("veterinario_norm"))),
            ("procedimento", self._procedure(left.get("procedimento_norm"), right.get("procedimento_norm"))),
            ("valor", self._value(left.get("valor"), right.get("valor"))),
        ):
            if sim is not None:
                components[key] = sim

        total_weight = weighted = 0
        for key, sim in components.items():
            weight = rules.weights.get(key, 0.0)
            total_weight += weight
            weighted += weight * sim
        if total_weight <= 0:
            return None
        score = weighted / total_weight
        return PairScore(round(score, 1), classify_level(score, components, rules), components, diff)


def score_pair(
    left: dict[str, Any], right: dict[str, Any], rules: AuditRules, equivalences: ProcedureEquivalences
) -> PairScore | None:
    """Pontua um único par de registros (ver ``PairScorer``)."""
    return PairScorer(rules, equivalences)(left, right)


def classify_level(score: float, components: dict[str, float], rules: AuditRules) -> MatchLevel:
    paciente = components.get("paciente")
    tutor = components.get("tutor")
    # Identidade = paciente; se o paciente não existir em um dos lados, usa o tutor.
    identidade = paciente if paciente is not None else tutor

    if (
        score >= rules.threshold_forte
        and paciente is not None
        and paciente >= rules.min_paciente_forte
        and tutor is not None
        and tutor >= rules.min_tutor_forte
    ):
        return MatchLevel.FORTE
    if identidade is None:
        return MatchLevel.NENHUMA
    melhor_nome = max(v for v in (paciente, tutor) if v is not None)
    if melhor_nome < rules.min_identidade_candidato:
        return MatchLevel.NENHUMA
    if (
        score >= rules.threshold_provavel
        and identidade >= rules.min_identidade_provavel
        and (tutor is None or tutor >= rules.min_tutor_provavel)
    ):
        return MatchLevel.PROVAVEL
    if score >= rules.threshold_incerta:
        return MatchLevel.INCERTA
    return MatchLevel.NENHUMA


def _num(v: Any) -> float | None:
    if _blank(v):
        return None
    return float(v)
