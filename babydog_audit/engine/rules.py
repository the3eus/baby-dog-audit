"""Regras configuráveis da auditoria (tolerâncias, pesos, limiares, equivalências)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from babydog_audit.normalization.text import normalize_text

DEFAULT_WEIGHTS: dict[str, float] = {
    "paciente": 25.0,
    "tutor": 20.0,
    "data": 20.0,
    "procedimento": 15.0,
    "veterinario": 10.0,
    "valor": 10.0,
}


@dataclass
class AuditRules:
    # Tolerâncias
    date_tolerance_days: int = 1
    value_tolerance_abs: float = 0.01
    value_tolerance_pct: float = 0.0

    # Pesos da pontuação (0–100 por campo, média ponderada dos campos disponíveis)
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))

    # Limiares dos níveis de correspondência
    threshold_forte: float = 85.0
    threshold_provavel: float = 70.0
    threshold_incerta: float = 50.0

    # Travas: nome do paciente sozinho nunca garante correspondência forte
    min_paciente_forte: float = 85.0
    min_tutor_forte: float = 80.0
    min_identidade_provavel: float = 70.0
    min_tutor_provavel: float = 80.0
    # Abaixo disso (no paciente E no tutor) o par é descartado, mesmo que data,
    # serviço e valor coincidam: evita parear animais diferentes do mesmo dia.
    min_identidade_candidato: float = 60.0

    # Se a 2ª melhor opção ficar a menos de X pontos e sobrar sem par, exige revisão.
    ambiguity_margin: float = 5.0

    # O relatório de vendas do SimplesVet traz também clientes sem plano. Quando ligado,
    # uma venda sem par cujo paciente nunca aparece na Petlove vira "provável particular"
    # (informativo) em vez de "ausente na Petlove". Deixe desligado se o arquivo do
    # SimplesVet já contém somente atendimentos do plano.
    separar_particulares: bool = False

    # Possíveis duplicidades (dentro do mesmo arquivo)
    duplicate_name_min: float = 92.0
    duplicate_procedure_min: float = 90.0

    # Equivalências de procedimentos: pares de termos considerados o mesmo serviço
    procedure_equivalences: list[tuple[str, str]] = field(default_factory=list)

    def value_within_tolerance(self, a: float | None, b: float | None) -> bool:
        if a is None or b is None:
            return True
        diff = abs(a - b)
        allowed = max(self.value_tolerance_abs, self.value_tolerance_pct / 100.0 * max(abs(a), abs(b)))
        return diff <= allowed + 1e-9

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["procedure_equivalences"] = [list(p) for p in self.procedure_equivalences]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AuditRules:
        if not data:
            return cls()
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        kwargs = {k: v for k, v in data.items() if k in known}
        if "weights" in kwargs:
            kwargs["weights"] = {**DEFAULT_WEIGHTS, **{k: float(v) for k, v in kwargs["weights"].items()}}
        if "procedure_equivalences" in kwargs:
            kwargs["procedure_equivalences"] = [tuple(p) for p in kwargs["procedure_equivalences"]]
        return cls(**kwargs)


class ProcedureEquivalences:
    """Agrupa termos equivalentes (união transitiva: A=B e B=C ⇒ A=C)."""

    def __init__(self, pairs: list[tuple[str, str]] | None = None) -> None:
        self._parent: dict[str, str] = {}
        for a, b in pairs or []:
            self.add(a, b)

    def _find(self, term: str) -> str:
        self._parent.setdefault(term, term)
        while self._parent[term] != term:
            self._parent[term] = self._parent[self._parent[term]]
            term = self._parent[term]
        return term

    def add(self, a: str, b: str) -> None:
        na, nb = normalize_text(a), normalize_text(b)
        if na and nb:
            ra, rb = self._find(na), self._find(nb)
            if ra != rb:
                self._parent[rb] = ra

    def canonical(self, normalized_term: str) -> str:
        if normalized_term in self._parent:
            return self._find(normalized_term)
        return normalized_term

    def equivalent(self, a_norm: str, b_norm: str) -> bool:
        return bool(a_norm) and bool(b_norm) and self.canonical(a_norm) == self.canonical(b_norm)
