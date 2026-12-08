"""Orquestra a auditoria: conciliação + duplicidades + classificação das ocorrências."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Hashable

import pandas as pd

from babydog_audit.domain.enums import (
    AuditType,
    DivergenceType,
    MatchLevel,
    Severity,
    Source,
    StatusAtendimento,
)
from babydog_audit.engine.duplicates import DuplicatePair, find_possible_duplicates
from babydog_audit.engine.matcher import MatchedPair, match_records, records_from_df
from babydog_audit.engine.rules import AuditRules
from babydog_audit.normalization.money import format_brl

OCCURRENCE_COLUMNS = [
    "tipo",
    "nivel",
    "score",
    "gravidade",
    "requer_revisao",
    "registro_sv_id",
    "registro_pl_id",
    "registro_relacionado_id",
    "paciente",
    "tutor",
    "data",
    "veterinario",
    "procedimento",
    "paciente_petlove",
    "tutor_petlove",
    "procedimento_petlove",
    "valor_simplesvet",
    "valor_petlove",
    "diferenca",
    "status_simplesvet",
    "status_petlove",
    "natureza_valor",
    "detalhe",
    "componentes",
]

# Se a correspondência é incerta/ambígua, primeiro é preciso confirmar que é o
# mesmo atendimento; só depois faz sentido afirmar divergência de valor/status.
_PRIORITY = [
    DivergenceType.REVISAO_HUMANA,
    DivergenceType.STATUS_DIVERGENTE,
    DivergenceType.VALOR_DIVERGENTE,
    DivergenceType.CORRESPONDENTE,
]


def _em(source: Source) -> str:
    """Preposição correta: 'no SimplesVet', 'na Petlove'."""
    return "no SimplesVet" if source == Source.SIMPLESVET else "na Petlove"


def _de(source: Source) -> str:
    """'do SimplesVet', 'da Petlove'."""
    return "do SimplesVet" if source == Source.SIMPLESVET else "da Petlove"

_COMPONENT_LABELS = {
    "paciente": "paciente",
    "tutor": "tutor",
    "data": "data",
    "procedimento": "procedimento",
    "veterinario": "veterinário",
    "valor": "valor",
}


@dataclass
class AuditResult:
    audit_type: AuditType
    items: pd.DataFrame
    summary: dict[str, Any] = field(default_factory=dict)


def run_audit(
    simplesvet_df: pd.DataFrame,
    petlove_df: pd.DataFrame,
    rules: AuditRules | None = None,
    audit_type: AuditType = AuditType.OPERACIONAL,
) -> AuditResult:
    """Compara os registros normalizados dos dois sistemas.

    Os DataFrames devem estar no formato de ``importers.apply_mapping`` e o
    índice deve identificar cada registro (no app, é o id do SQLite).
    """
    rules = rules or AuditRules()
    sv = records_from_df(simplesvet_df)
    pl = records_from_df(petlove_df)

    outcome = match_records(simplesvet_df, petlove_df, rules, audit_type)
    dup_sv = find_possible_duplicates(simplesvet_df, rules, audit_type)
    dup_pl = find_possible_duplicates(petlove_df, rules, audit_type)

    matched_sv = {p.left_id for p in outcome.pairs}
    matched_pl = {p.right_id for p in outcome.pairs}
    items: list[dict[str, Any]] = []

    # 1) Pares conciliados. Uma "alternativa" que é apenas a cópia duplicada do
    #    registro já pareado não torna o par ambíguo (a duplicidade é reportada à parte).
    dup_keys = {frozenset((d.first_id, d.second_id)) for d in dup_sv + dup_pl}
    for pair in outcome.pairs:
        pair.alternatives = [
            c for c in pair.alternatives
            if frozenset((c.left_id, pair.left_id)) not in dup_keys
            and frozenset((c.right_id, pair.right_id)) not in dup_keys
        ]
        pair.ambiguous = bool(pair.alternatives)
        items.append(_classify_pair(pair, sv[pair.left_id], pl[pair.right_id], rules))

    # 2) Possíveis duplicidades (registros extras não viram "ausente")
    absorbed_sv = _duplicate_items(dup_sv, sv, Source.SIMPLESVET, matched_sv, items)
    absorbed_pl = _duplicate_items(dup_pl, pl, Source.PETLOVE, matched_pl, items)

    # 3) Registros sem correspondência
    naturezas_sv = {r.get("natureza_valor") for r in sv.values()}
    naturezas_pl = {r.get("natureza_valor") for r in pl.values()}
    for lid in outcome.unmatched_left:
        if lid in absorbed_sv:
            continue
        items.append(
            _missing_item(sv[lid], lid, Source.SIMPLESVET, outcome.best_left.get(lid), pl, audit_type, naturezas_pl)
        )
    for rid in outcome.unmatched_right:
        if rid in absorbed_pl:
            continue
        items.append(
            _missing_item(pl[rid], rid, Source.PETLOVE, outcome.best_right.get(rid), sv, audit_type, naturezas_sv)
        )

    df = pd.DataFrame.from_records(items, columns=OCCURRENCE_COLUMNS)
    if not df.empty:
        df = df.sort_values(["data", "paciente"], na_position="last", kind="stable").reset_index(drop=True)

    summary = _summary(simplesvet_df, petlove_df, sv, pl, outcome, df, audit_type)
    return AuditResult(audit_type, df, summary)


# ---------------------------------------------------------------------------


def _classify_pair(pair: MatchedPair, s: dict, p: dict, rules: AuditRules) -> dict[str, Any]:
    flags: list[DivergenceType] = []
    notes: list[str] = []
    cancel = StatusAtendimento.CANCELADO.value
    unknown = StatusAtendimento.DESCONHECIDO.value

    if s.get("status") != p.get("status") and cancel in (s.get("status"), p.get("status")):
        other = p.get("status") if s.get("status") == cancel else s.get("status")
        if other != unknown:
            flags.append(DivergenceType.STATUS_DIVERGENTE)
            quem = _em(Source.SIMPLESVET) if s.get("status") == cancel else _em(Source.PETLOVE)
            notes.append(f"Cancelado apenas {quem} (SimplesVet: {s.get('status_original') or '—'}; "
                         f"Petlove: {p.get('status_original') or '—'}).")

    vs, vp = _num(s.get("valor")), _num(p.get("valor"))
    diff = round(vs - vp, 2) if vs is not None and vp is not None else None
    if diff is not None and not rules.value_within_tolerance(vs, vp):
        flags.append(DivergenceType.VALOR_DIVERGENTE)
        notes.append(f"Valor SimplesVet {format_brl(vs)} x Petlove {format_brl(vp)} (diferença {format_brl(diff)}).")

    level = pair.score.level
    if level == MatchLevel.INCERTA:
        flags.append(DivergenceType.REVISAO_HUMANA)
        notes.append("Correspondência incerta: confirme se é o mesmo atendimento.")
    if pair.ambiguous:
        flags.append(DivergenceType.REVISAO_HUMANA)
        notes.append(f"Ambíguo: há {len(pair.alternatives)} outra(s) opção(ões) com pontuação próxima sem par.")

    tipo = next((t for t in _PRIORITY if t in flags), DivergenceType.CORRESPONDENTE)
    if tipo == DivergenceType.CORRESPONDENTE:
        gravidade = Severity.INFO
    elif tipo in (DivergenceType.STATUS_DIVERGENTE, DivergenceType.VALOR_DIVERGENTE):
        gravidade = Severity.ALTA
    else:
        gravidade = Severity.MEDIA

    diffs_text = _difference_notes(s, p, pair)
    detail = " ".join(notes + diffs_text) or "Registros correspondentes."

    return {
        "tipo": tipo.value,
        "nivel": level.value,
        "score": pair.score.score,
        "gravidade": gravidade.value,
        "requer_revisao": tipo != DivergenceType.CORRESPONDENTE,
        "registro_sv_id": pair.left_id,
        "registro_pl_id": pair.right_id,
        "registro_relacionado_id": None,
        "paciente": s.get("paciente"),
        "tutor": s.get("tutor"),
        "data": s.get("data"),
        "veterinario": s.get("veterinario"),
        "procedimento": s.get("procedimento"),
        "paciente_petlove": p.get("paciente"),
        "tutor_petlove": p.get("tutor"),
        "procedimento_petlove": p.get("procedimento"),
        "valor_simplesvet": vs,
        "valor_petlove": vp,
        "diferenca": diff,
        "status_simplesvet": s.get("status"),
        "status_petlove": p.get("status"),
        "natureza_valor": s.get("natureza_valor"),
        "detalhe": detail,
        "componentes": {k: round(v, 1) for k, v in pair.score.components.items()},
    }


def _difference_notes(s: dict, p: dict, pair: MatchedPair) -> list[str]:
    out = []
    comps = pair.score.components
    if comps.get("paciente", 100) < 100:
        out.append(f"Paciente escrito diferente: '{s.get('paciente')}' x '{p.get('paciente')}'.")
    if comps.get("tutor", 100) < 100:
        out.append(f"Tutor escrito diferente: '{s.get('tutor')}' x '{p.get('tutor')}'.")
    if pair.score.date_diff_days:
        out.append(f"Datas diferentes em {pair.score.date_diff_days} dia(s).")
    if comps.get("procedimento", 100) < 90:
        out.append(f"Procedimento: '{s.get('procedimento')}' x '{p.get('procedimento')}'.")
    return out


def _duplicate_items(
    dups: list[DuplicatePair],
    records: dict[Hashable, dict],
    source: Source,
    matched: set[Hashable],
    items: list[dict[str, Any]],
) -> set[Hashable]:
    """Gera ocorrências de duplicidade e devolve os ids 'absorvidos'.

    Um registro duplicado que ficou sem par não é reportado também como
    ausente: a ocorrência de duplicidade já cobre o caso.
    """
    absorbed: set[Hashable] = set()
    for dup in dups:
        a, b = records.get(dup.first_id), records.get(dup.second_id)
        if a is None or b is None:
            continue
        for rid, partner in ((dup.first_id, dup.second_id), (dup.second_id, dup.first_id)):
            if rid not in matched and partner in matched:
                absorbed.add(rid)
        is_sv = source == Source.SIMPLESVET
        valor = _num(a.get("valor"))
        items.append(
            {
                "tipo": DivergenceType.POSSIVEL_DUPLICIDADE.value,
                "nivel": None,
                "score": None,
                "gravidade": Severity.MEDIA.value,
                "requer_revisao": True,
                "registro_sv_id": dup.first_id if is_sv else None,
                "registro_pl_id": None if is_sv else dup.first_id,
                "registro_relacionado_id": dup.second_id,
                "paciente": a.get("paciente"),
                "tutor": a.get("tutor"),
                "data": a.get("data"),
                "veterinario": a.get("veterinario"),
                "procedimento": a.get("procedimento"),
                "paciente_petlove": None,
                "tutor_petlove": None,
                "procedimento_petlove": None,
                "valor_simplesvet": valor if is_sv else None,
                "valor_petlove": None if is_sv else valor,
                "diferenca": None,
                "status_simplesvet": a.get("status") if is_sv else None,
                "status_petlove": None if is_sv else a.get("status"),
                "natureza_valor": a.get("natureza_valor"),
                "detalhe": (
                    f"Possível duplicidade {_em(source)} (linhas {a.get('linha')} e {b.get('linha')}). "
                    f"{dup.reason}"
                ),
                "componentes": {},
            }
        )
    return absorbed


def _missing_item(
    rec: dict,
    rid: Hashable,
    source: Source,
    best: tuple[Hashable, float] | None,
    other_records: dict[Hashable, dict],
    audit_type: AuditType,
    other_naturezas: set,
) -> dict[str, Any]:
    is_sv = source == Source.SIMPLESVET
    other = Source.PETLOVE if is_sv else Source.SIMPLESVET
    cancelled = rec.get("status") == StatusAtendimento.CANCELADO.value

    if audit_type == AuditType.FINANCEIRA and rec.get("natureza_valor") not in other_naturezas:
        tipo, gravidade, revisar = DivergenceType.SEM_CONTRAPARTE, Severity.INFO, False
        detail = (f"Natureza '{rec.get('natureza_valor')}' não existe no arquivo {_de(other)}; "
                  "valores de naturezas diferentes não são comparados.")
    elif cancelled:
        tipo = DivergenceType.AUSENTE_PETLOVE if is_sv else DivergenceType.AUSENTE_SIMPLESVET
        gravidade, revisar = Severity.INFO, False
        detail = f"Cancelado {_em(source)}; a ausência {_em(other)} é esperada."
    else:
        tipo = DivergenceType.AUSENTE_PETLOVE if is_sv else DivergenceType.AUSENTE_SIMPLESVET
        gravidade, revisar = Severity.ALTA, True
        detail = f"Registro {_de(source)} sem correspondência {_em(other)}."

    if best is not None and tipo != DivergenceType.SEM_CONTRAPARTE:
        near = other_records.get(best[0], {})
        near_date = near.get("data").strftime("%d/%m/%Y") if near.get("data") else "—"
        detail += (f" Candidato mais próximo (abaixo do limiar): {near.get('paciente') or '—'} / "
                   f"{near.get('tutor') or '—'} em {near_date} — pontuação {best[1]:.0f}.")

    valor = _num(rec.get("valor"))
    return {
        "tipo": tipo.value,
        "nivel": MatchLevel.NENHUMA.value,
        "score": None,
        "gravidade": gravidade.value,
        "requer_revisao": revisar,
        "registro_sv_id": rid if is_sv else None,
        "registro_pl_id": None if is_sv else rid,
        "registro_relacionado_id": None,
        "paciente": rec.get("paciente"),
        "tutor": rec.get("tutor"),
        "data": rec.get("data"),
        "veterinario": rec.get("veterinario"),
        "procedimento": rec.get("procedimento"),
        "paciente_petlove": None,
        "tutor_petlove": None,
        "procedimento_petlove": None,
        "valor_simplesvet": valor if is_sv else None,
        "valor_petlove": None if is_sv else valor,
        "diferenca": None,
        "status_simplesvet": rec.get("status") if is_sv else None,
        "status_petlove": None if is_sv else rec.get("status"),
        "natureza_valor": rec.get("natureza_valor"),
        "detalhe": detail,
        "componentes": {},
    }


def _summary(sv_df, pl_df, sv, pl, outcome, items: pd.DataFrame, audit_type: AuditType) -> dict[str, Any]:
    by_type = Counter(items["tipo"]) if not items.empty else Counter()
    by_level = Counter(p.score.level.value for p in outcome.pairs)
    divergencias = int(
        (items["tipo"] != DivergenceType.CORRESPONDENTE.value).sum() if not items.empty else 0
    )
    return {
        "tipo_auditoria": audit_type.value,
        "registros_simplesvet": int(len(sv_df)),
        "registros_petlove": int(len(pl_df)),
        "registros_conferidos": len(sv) + len(pl),
        "registros_ignorados": int(len(sv_df) - len(sv) + len(pl_df) - len(pl)),
        "pares_conciliados": len(outcome.pairs),
        "comparacoes_avaliadas": outcome.candidates_evaluated,
        "divergencias": divergencias,
        "requer_revisao": int(items["requer_revisao"].sum()) if not items.empty else 0,
        "por_tipo": {t.value: int(by_type.get(t.value, 0)) for t in DivergenceType},
        "por_nivel": {lvl.value: int(by_level.get(lvl.value, 0)) for lvl in MatchLevel if lvl != MatchLevel.NENHUMA},
    }


def _num(v: Any) -> float | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    return float(v)
