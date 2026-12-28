"""Layout de um relatório: reconhecer, sugerir e reaproveitar a associação de colunas.

Um layout é o conjunto de cabeçalhos do arquivo, por sistema. A pessoa confirma as
colunas uma vez para cada layout; os próximos arquivos iguais entram sozinhos.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace

import pandas as pd

from babydog_audit.domain.enums import AuditType, NaturezaValor, Source, StatusAtendimento
from babydog_audit.importers.mapping import ColumnMapping, guess_audit_type, suggest_mapping
from babydog_audit.importers.profiles import ImportProfile, profiles_for
from babydog_audit.importers.readers import RawTable
from babydog_audit.normalization.status import normalize_natureza
from babydog_audit.normalization.text import is_blank, normalize_header, normalize_text

PLAN_WORD = "petlove"
FILLED_WORD = "preenchido"  # sufixo das cópias criadas pelo leitor de PDF, já normalizado


def header_keys(columns: Iterable[str]) -> dict[str, str]:
    """Cabeçalho normalizado -> nome da coluna no arquivo.

    A chave ignora acentos, maiúsculas e pontuação. Cabeçalhos que ficam iguais
    recebem um número, para que nenhuma coluna desapareça.
    """
    keys: dict[str, str] = {}
    seen: Counter[str] = Counter()
    for col in columns:
        base = normalize_header(col) or str(col).strip().lower()
        seen[base] += 1
        keys[base if seen[base] == 1 else f"{base} #{seen[base]}"] = str(col)
    return keys


def printed_columns(raw: RawTable) -> list[str]:
    """Colunas que estão mesmo no arquivo, sem as cópias "preenchidas" criadas pelo leitor de PDF.

    A cópia só existe quando algum grupo tem mais de uma linha: se contasse, o mesmo
    relatório pareceria um layout novo de um mês para outro.
    """
    copies = set(raw.pdf.filled_columns.values()) if raw.pdf else set()
    return [c for c in raw.columns if c not in copies]


def layout_signature(source: Source, columns: Iterable[str]) -> str:
    """Identificador do layout. A ordem das colunas não importa."""
    text = "\n".join([Source(source).value, *sorted(header_keys(columns))])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def profile_for(source: Source, audit_type: AuditType) -> ImportProfile:
    return profiles_for(source=Source(source), audit_type=AuditType(audit_type))[0]


@dataclass(frozen=True)
class PlanFilter:
    """ "Somente atendimentos do plano": a coluna precisa conter um dos textos."""

    column: str
    terms: tuple[str, ...]

    def mask(self, df: pd.DataFrame) -> pd.Series:
        wanted = [t for t in map(normalize_text, self.terms) if t]
        return df[self.column].map(lambda v: any(t in normalize_text(v) for t in wanted)).astype(bool)


def suggest_columns(raw: RawTable, profile: ImportProfile) -> dict[str, str]:
    """Sugestão de colunas; prefere a cópia "preenchida" quando o PDF só imprime o valor uma vez por grupo."""
    copies = raw.pdf.filled_columns if raw.pdf else {}
    suggestion = suggest_mapping(printed_columns(raw), profile)
    return {field: copies.get(column, column) for field, column in suggestion.items()}


def suggest_audit_type(raw: RawTable) -> tuple[AuditType, str]:
    """Tipo do relatório pelos cabeçalhos e, se eles não bastarem, pelo conteúdo.

    Uma coluna "Tipo" ou "Categoria" cheia de "Repasse", "Comissão", "Ajuste" mostra que
    cada linha é um lançamento financeiro, e não um atendimento.
    """
    guessed, reason = guess_audit_type(raw.columns)
    column = suggest_columns(raw, profile_for(Source.SIMPLESVET, AuditType.FINANCEIRA)).get("natureza_valor")
    if guessed == AuditType.FINANCEIRA or column is None:
        return guessed, reason
    kinds = [normalize_natureza(v) for v in raw.df[column] if not is_blank(v)]
    money = [k for k in kinds if k not in (None, NaturezaValor.OUTRO, NaturezaValor.COBRADO)]
    if kinds and len(money) >= 0.8 * len(kinds):
        return AuditType.FINANCEIRA, f"A coluna '{column}' diz o tipo de cada valor (repasse, comissão...)."
    return guessed, reason


def suggest_plan_filter(df: pd.DataFrame) -> PlanFilter | None:
    """Sugere o filtro só quando uma coluna tem ALGUMAS linhas (não todas) com "petlove"."""
    best: tuple[int, str] | None = None
    for col in df.columns:
        hits = int(PlanFilter(str(col), (PLAN_WORD,)).mask(df).sum())
        if 0 < hits < len(df) and (best is None or hits > best[0]):
            best = (hits, str(col))
    return PlanFilter(best[1], (PLAN_WORD,)) if best else None


@dataclass(frozen=True)
class LayoutConfig:
    """Associação confirmada. Guarda chaves de cabeçalho, não os nomes exatos das colunas."""

    source: Source
    signature: str
    audit_type: AuditType
    headers: tuple[str, ...]
    mapping: ColumnMapping
    plan_filter: PlanFilter | None = None

    @classmethod
    def confirm(
        cls,
        source: Source,
        raw: RawTable,
        audit_type: AuditType,
        mapping: ColumnMapping,
        plan_filter: PlanFilter | None = None,
    ) -> LayoutConfig:
        """Cria a partir dos nomes de coluna como aparecem no arquivo de exemplo."""
        to_key = {col: key for key, col in header_keys(raw.columns).items()}
        return cls(
            source=Source(source),
            signature=layout_signature(source, printed_columns(raw)),
            audit_type=AuditType(audit_type),
            headers=tuple(to_key[c] for c in raw.columns),
            mapping=replace(mapping, columns={f: to_key[c] for f, c in mapping.columns.items()}),
            plan_filter=replace(plan_filter, column=to_key[plan_filter.column]) if plan_filter else None,
        )

    @property
    def profile(self) -> ImportProfile:
        return profile_for(self.source, self.audit_type)

    @property
    def is_glosa(self) -> bool:
        """O arquivo inteiro é o Extrato de glosa da Petlove."""
        return self.mapping.constants.get("status") == StatusAtendimento.GLOSADO.value

    def mapping_for(self, raw: RawTable) -> ColumnMapping:
        """Associação com os nomes de coluna deste arquivo."""
        return replace(self.mapping, columns={f: self._column(raw, k) for f, k in self.mapping.columns.items()})

    def filter_for(self, raw: RawTable) -> PlanFilter | None:
        if not self.plan_filter:
            return None
        return replace(self.plan_filter, column=self._column(raw, self.plan_filter.column))

    def _column(self, raw: RawTable, key: str) -> str:
        """Coluna deste arquivo para uma chave confirmada, incluindo as cópias "preenchidas"."""
        names = header_keys(raw.columns)
        copies = raw.pdf.filled_columns if raw.pdf else {}
        if key not in names:  # confirmou a cópia, mas neste arquivo ela não foi necessária
            return names[next(k for k in names if key.startswith(k) and f"{k} {FILLED_WORD}" == key)]
        copy = copies.get(names[key])
        if copy and next(k for k, c in names.items() if c == copy) not in self.headers:
            return copy  # quando confirmou, a cópia não existia para ser escolhida
        return names[key]


def filter_preview(df: pd.DataFrame, plan_filter: PlanFilter) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Valores que ficam e valores que saem com o filtro, com a quantidade de linhas de cada um."""
    mask = plan_filter.mask(df)
    values = df[plan_filter.column].map(lambda v: "(vazio)" if is_blank(v) else str(v).strip())
    kept, dropped = Counter(values[mask]), Counter(values[~mask])
    return kept.most_common(), dropped.most_common()


def load_layouts(db) -> dict[tuple[Source, str], LayoutConfig]:
    """Layouts já confirmados, indexados por (sistema, assinatura)."""
    out: dict[tuple[Source, str], LayoutConfig] = {}
    for row in db.list_layouts():
        filtro = row["filtro"]
        config = LayoutConfig(
            source=Source(row["origem"]),
            signature=row["assinatura"],
            audit_type=AuditType(row["tipo_auditoria"]),
            headers=tuple(row["colunas"]),
            mapping=ColumnMapping.from_dict(row["mapeamento"]),
            plan_filter=PlanFilter(filtro["coluna"], tuple(filtro["textos"])) if filtro else None,
        )
        out[(config.source, config.signature)] = config
    return out


def save_layout(db, config: LayoutConfig) -> None:
    filtro = config.plan_filter
    db.save_layout(
        config.source,
        config.signature,
        config.audit_type,
        list(config.headers),
        config.mapping.to_dict(),
        {"coluna": filtro.column, "textos": list(filtro.terms)} if filtro else None,
    )
