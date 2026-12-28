"""Orquestra a auditoria: conciliação + duplicidades + classificação das ocorrências."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from rapidfuzz import fuzz, process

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
from babydog_audit.normalization.missing import to_float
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
    DivergenceType.GLOSADO,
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
    *,
    pacientes_petlove: pd.DataFrame | None = None,
) -> AuditResult:
    """Compara os registros normalizados dos dois sistemas.

    Os DataFrames devem estar no formato de ``importers.apply_mapping`` e o
    índice deve identificar cada registro (no app, é o id do SQLite).

    ``pacientes_petlove``: todos os registros da Petlove, inclusive os que ficaram fora do
    período comparado. Serve só para saber se um paciente é do plano (``separar_particulares``).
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
            c
            for c in pair.alternatives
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
    conhecidos_pl = None
    if rules.separar_particulares:
        todos_pl = pl if pacientes_petlove is None else records_from_df(pacientes_petlove)
        conhecidos_pl = _KnownPatients(todos_pl, rules)
    for lid in outcome.unmatched_left:
        if lid in absorbed_sv:
            continue
        items.append(
            _missing_item(
                sv[lid], lid, Source.SIMPLESVET, outcome.best_left.get(lid), pl, audit_type, naturezas_pl, conhecidos_pl
            )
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
    st_s, st_p = _status(s), _status(p)

    if st_s.nao_efetivado != st_p.nao_efetivado and StatusAtendimento.DESCONHECIDO not in (st_s, st_p):
        flags.append(DivergenceType.STATUS_DIVERGENTE)
        quem = _em(Source.SIMPLESVET) if st_s.nao_efetivado else _em(Source.PETLOVE)
        oque = "Consta só como orçamento" if StatusAtendimento.ORCAMENTO in (st_s, st_p) else "Cancelado apenas"
        notes.append(
            f"{oque} {quem} (SimplesVet: {s.get('status_original') or '—'}; "
            f"Petlove: {p.get('status_original') or '—'})."
        )

    if st_p == StatusAtendimento.GLOSADO and not st_s.nao_efetivado:
        flags.append(DivergenceType.GLOSADO)
        notes.append(
            "A Petlove recusou o pagamento. Só existe um recurso por procedimento, com prazo no calendário da Petlove."
        )

    vs, vp = to_float(s.get("valor")), to_float(p.get("valor"))
    diff = round(vs - vp, 2) if vs is not None and vp is not None else None
    if diff is not None and not rules.value_within_tolerance(vs, vp):
        split = _split_explanation(s, p, rules)
        if split:
            notes.append(split)
        elif DivergenceType.GLOSADO not in flags:
            flags.append(DivergenceType.VALOR_DIVERGENTE)
            notes.append(
                f"Valor SimplesVet {format_brl(vs)} x Petlove {format_brl(vp)} (diferença {format_brl(diff)})."
            )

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
    elif tipo in (DivergenceType.STATUS_DIVERGENTE, DivergenceType.VALOR_DIVERGENTE, DivergenceType.GLOSADO):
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


def _split_explanation(s: dict, p: dict, rules: AuditRules) -> str | None:
    """Explica uma diferença que é só a divisão entre repasse e coparticipação.

    O SimplesVet pode registrar o total ou só o que o tutor pagou, e a Petlove só o
    repasse (ver docs/pesquisa/petlove.md). Exige a coluna de coparticipação: sem ela
    não há como provar o motivo, e a diferença continua sendo apontada.
    """
    vs, vp = to_float(s.get("valor")), to_float(p.get("valor"))
    cs, cp = to_float(s.get("coparticipacao")), to_float(p.get("coparticipacao"))
    same = rules.value_within_tolerance
    if cp:
        if same(vs, vp + cp):
            return (
                f"Valores batem: {format_brl(vs)} no SimplesVet = repasse {format_brl(vp)} + "
                f"coparticipação {format_brl(cp)} na Petlove."
            )
        if same(vs, cp):
            return (
                f"Valores batem: o SimplesVet registra só a coparticipação ({format_brl(cp)}); "
                f"o repasse da Petlove é {format_brl(vp)}."
            )
    if cs:
        if same(vs + cs, vp):
            return (
                f"Valores batem: {format_brl(vs)} + coparticipação {format_brl(cs)} no SimplesVet = "
                f"{format_brl(vp)} na Petlove."
            )
        if same(vs - cs, vp):
            return (
                f"Valores batem: {format_brl(vs)} no SimplesVet, menos a coparticipação "
                f"{format_brl(cs)}, = {format_brl(vp)} na Petlove."
            )
    return None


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
        valor = to_float(a.get("valor"))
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
                    f"Possível duplicidade {_em(source)} (linhas {a.get('linha')} e {b.get('linha')}). {dup.reason}"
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
    known_patients: _KnownPatients | None = None,
) -> dict[str, Any]:
    is_sv = source == Source.SIMPLESVET
    other = Source.PETLOVE if is_sv else Source.SIMPLESVET
    status = _status(rec)

    if audit_type == AuditType.FINANCEIRA and rec.get("natureza_valor") not in other_naturezas:
        tipo, gravidade, revisar = DivergenceType.SEM_CONTRAPARTE, Severity.INFO, False
        detail = (
            f"Natureza '{rec.get('natureza_valor')}' não existe no arquivo {_de(other)}; "
            "valores de naturezas diferentes não são comparados."
        )
    elif status.nao_efetivado:
        tipo = DivergenceType.AUSENTE_PETLOVE if is_sv else DivergenceType.AUSENTE_SIMPLESVET
        gravidade, revisar = Severity.INFO, False
        situacao = "Orçamento" if status == StatusAtendimento.ORCAMENTO else "Cancelado"
        detail = f"{situacao} {_em(source)}; a ausência {_em(other)} é esperada."
    elif is_sv and known_patients is not None and not known_patients.has(rec):
        tipo, gravidade, revisar = DivergenceType.PROVAVEL_PARTICULAR, Severity.BAIXA, False
        detail = (
            "O paciente não aparece em nenhum registro da Petlove deste lote: provável atendimento "
            "particular. Se ele tem plano, pode ser um lançamento esquecido."
        )
    else:
        tipo = DivergenceType.AUSENTE_PETLOVE if is_sv else DivergenceType.AUSENTE_SIMPLESVET
        gravidade, revisar = Severity.ALTA, True
        detail = f"Registro {_de(source)} sem correspondência {_em(other)}."
        if status == StatusAtendimento.GLOSADO:
            tipo = DivergenceType.GLOSADO
            detail += " A Petlove recusou o pagamento; só existe um recurso por procedimento."
        if is_sv:
            detail += " " + _petlove_absence_hint(rec)
        else:
            detail += (
                " Uma venda excluída no SimplesVet some da lista sem deixar status de cancelada; "
                "confira em Consultas > Log."
            )

    if best is not None and tipo not in (DivergenceType.SEM_CONTRAPARTE, DivergenceType.PROVAVEL_PARTICULAR):
        near = other_records.get(best[0], {})
        near_date = near.get("data").strftime("%d/%m/%Y") if near.get("data") else "—"
        detail += (
            f" Candidato mais próximo (abaixo do limiar): {near.get('paciente') or '—'} / "
            f"{near.get('tutor') or '—'} em {near_date} — pontuação {best[1]:.0f}."
        )

    valor = to_float(rec.get("valor"))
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
    divergencias = sum(n for t, n in by_type.items() if DivergenceType(t).is_divergence)
    return {
        "tipo_auditoria": audit_type.value,
        "registros_simplesvet": len(sv_df),
        "registros_petlove": len(pl_df),
        "registros_conferidos": len(sv) + len(pl),
        "registros_ignorados": int(len(sv_df) - len(sv) + len(pl_df) - len(pl)),
        "pares_conciliados": len(outcome.pairs),
        "comparacoes_avaliadas": outcome.candidates_evaluated,
        "divergencias": divergencias,
        "requer_revisao": int(items["requer_revisao"].sum()) if not items.empty else 0,
        "por_tipo": {t.value: int(by_type.get(t.value, 0)) for t in DivergenceType},
        "por_nivel": {lvl.value: int(by_level.get(lvl.value, 0)) for lvl in MatchLevel if lvl != MatchLevel.NENHUMA},
    }


_EXAM_WORDS = ("exame", "hemograma", "raio x", "radiograf", "ultrass", "laborat", "bioquim", "citolog", "urin")


def _petlove_absence_hint(rec: dict) -> str:
    """A Petlove tira do histórico o que foi cancelado, glosado ou está sem laudo."""
    reasons = ["não foi lançado", "foi glosado (veja o Extrato de glosa)", "foi cancelado na Petlove"]
    if any(w in (rec.get("procedimento_norm") or "") for w in _EXAM_WORDS):
        reasons.insert(1, "é exame sem laudo anexado")
    return "Motivos possíveis: " + ", ".join(reasons[:-1]) + f" ou {reasons[-1]}."


def _status(rec: dict) -> StatusAtendimento:
    return StatusAtendimento(rec.get("status") or StatusAtendimento.DESCONHECIDO.value)


class _KnownPatients:
    """Responde se um paciente do SimplesVet aparece em algum registro da Petlove."""

    def __init__(self, records: dict[Hashable, dict], rules: AuditRules) -> None:
        self._rules = rules
        self._tutors: dict[str, set[str]] = {}  # paciente -> tutores
        for r in records.values():
            if r.get("paciente_norm"):
                self._tutors.setdefault(r["paciente_norm"], set()).add(r.get("tutor_norm") or "")
        self._names = list(self._tutors)
        self._cache: dict[tuple[str, str], bool] = {}

    def has(self, rec: dict) -> bool:
        key = (rec.get("paciente_norm") or "", rec.get("tutor_norm") or "")
        if key not in self._cache:
            self._cache[key] = self._lookup(*key)
        return self._cache[key]

    def _lookup(self, paciente: str, tutor: str) -> bool:
        if not paciente:
            return True  # sem nome não dá para afirmar que é particular
        for name, _score, _i in process.extract(
            paciente, self._names, scorer=fuzz.token_sort_ratio, score_cutoff=self._rules.min_paciente_forte, limit=None
        ):
            for other in self._tutors[name]:
                if not tutor or not other:
                    return True
                if (
                    max(fuzz.token_sort_ratio(tutor, other), fuzz.token_set_ratio(tutor, other))
                    >= self._rules.min_tutor_provavel
                ):
                    return True
        return False
