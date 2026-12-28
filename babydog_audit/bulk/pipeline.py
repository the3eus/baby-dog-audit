"""Conferência em massa: dos arquivos enviados até as auditorias gravadas.

Uso, em três passos (a tela mostra o resultado de cada um):

1. ``read_files`` lê os arquivos e ``group_layouts`` separa os layouts já confirmados dos novos;
2. ``prepare_batch`` normaliza, confere os totais, junta os arquivos e compara os períodos;
3. ``run_batch`` executa o motor de conferência e grava tudo em uma única transação.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import pandas as pd

from babydog_audit.bulk.consolidate import PreparedFile, Side, consolidate, in_any, prepare_file
from babydog_audit.bulk.control import ControlResult
from babydog_audit.bulk.files import BulkFile
from babydog_audit.bulk.layout import LayoutConfig
from babydog_audit.bulk.period import Interval, PeriodComparison, compare_periods, intervals_text
from babydog_audit.demo import is_fictitious_filename
from babydog_audit.domain.enums import AuditType, DivergenceType, Source
from babydog_audit.engine import AuditRules, match_records, run_audit
from babydog_audit.engine.matcher import as_date

REPORT_NAMES = {AuditType.OPERACIONAL: "de atendimentos", AuditType.FINANCEIRA: "financeiro"}

Configs = Mapping[tuple[Source, str], LayoutConfig]


@dataclass
class LayoutGroup:
    """Arquivos do mesmo sistema com os mesmos cabeçalhos."""

    source: Source
    signature: str
    files: list[BulkFile]
    config: LayoutConfig | None = None  # None: ainda precisa da confirmação da pessoa

    @property
    def columns(self) -> list[str]:
        return self.files[0].raw.columns

    @property
    def is_new(self) -> bool:
        return self.config is None


@dataclass
class Comparison:
    """Um tipo de auditoria (operacional ou financeira) com os lados disponíveis."""

    audit_type: AuditType
    simplesvet: Side | None
    petlove: Side | None
    periods: PeriodComparison | None = None

    @property
    def has_both(self) -> bool:
        return self.simplesvet is not None and self.petlove is not None

    def can_run(self, limit_to_common_period: bool) -> bool:
        return self.has_both and (bool(self.periods.common) or not limit_to_common_period)

    def outside_common(self) -> dict[Source, int]:
        """Quantos registros de cada lado estão fora do período comum."""
        if not self.has_both:
            return {}
        return {
            side.source: sum(1 for d in _dates(side.records) if d and not in_any(d, self.periods.common))
            for side in (self.simplesvet, self.petlove)
        }


@dataclass
class PreparedBatch:
    files: list[BulkFile]
    prepared: dict[int, PreparedFile]  # posição em ``files`` -> arquivo preparado
    comparisons: list[Comparison]
    pending: list[LayoutGroup] = field(default_factory=list)

    def can_run(self, limit_to_common_period: bool = True) -> bool:
        return not self.pending and any(c.can_run(limit_to_common_period) for c in self.comparisons)

    @property
    def private_sales_default(self) -> bool:
        """Se algum relatório do SimplesVet entrou sem o filtro do plano, ele pode ter particulares."""
        layouts = [f.config for f in self.prepared.values() if f.usable and f.config.source == Source.SIMPLESVET]
        return any(c.plan_filter is None for c in layouts)

    def notices(self, limit_to_common_period: bool = True) -> list[str]:
        """O que impede uma comparação ou merece atenção, em linguagem simples."""
        out = []
        for c in self.comparisons:
            if not c.has_both:
                present = (c.simplesvet or c.petlove).source
                other = Source.PETLOVE if present == Source.SIMPLESVET else Source.SIMPLESVET
                name = REPORT_NAMES[c.audit_type]
                out.append(
                    f"Só há relatório {name} de um lado ({present.label}). Falta o {other.label}, "
                    "então esse tipo não será comparado."
                )
            elif not c.can_run(limit_to_common_period):
                out.append(
                    f"Conferência {c.audit_type.label.lower()}: os períodos dos dois sistemas não se cruzam. "
                    "Envie relatórios do mesmo período."
                )
            for side in filter(None, (c.simplesvet, c.petlove)):
                if side.similar_kept:
                    out.append(
                        f"{side.source.label}: {side.similar_kept} registros quase iguais em arquivos diferentes foram "
                        f"mantidos, porque mudam em: {', '.join(side.similar_fields)}. Eles podem aparecer como "
                        "possível duplicidade."
                    )
        if len({is_fictitious_filename(f.filename) for f in self.files if f.ready}) > 1:
            out.append("Há arquivos fictícios misturados com arquivos reais. O resultado será marcado como fictício.")
        return out


@dataclass
class BatchResult:
    batch_id: int
    audits: dict[AuditType, int]


def group_layouts(files: Iterable[BulkFile], configs: Configs) -> list[LayoutGroup]:
    groups: dict[tuple[Source, str], LayoutGroup] = {}
    for f in files:
        if not f.ready:
            continue
        key = (f.source, f.signature)
        if key not in groups:
            groups[key] = LayoutGroup(f.source, f.signature, [], configs.get(key))
        groups[key].files.append(f)
    return list(groups.values())


def prepare_batch(files: list[BulkFile], configs: Configs) -> PreparedBatch:
    """Prepara tudo o que já tem layout confirmado. Não grava nada."""
    prepared: dict[int, PreparedFile] = {}
    sides: dict[tuple[AuditType, Source], list[int]] = {}
    for i, f in enumerate(files):
        config = configs.get((f.source, f.signature)) if f.ready else None
        if config is None:
            continue
        prepared[i] = prepare_file(f, config)
        if prepared[i].usable:
            sides.setdefault((config.audit_type, f.source), []).append(i)

    comparisons = []
    for audit_type in AuditType:
        built: dict[Source, Side] = {}
        for source in Source:
            positions = sides.get((audit_type, source))
            if positions:
                side = consolidate(source, audit_type, [prepared[i] for i in positions])
                prepared.update(zip(positions, side.files, strict=True))  # com as contagens de descarte
                built[source] = side
        if built:
            sv, pl = built.get(Source.SIMPLESVET), built.get(Source.PETLOVE)
            periods = compare_periods(sv.periods, pl.periods) if sv and pl else None
            comparisons.append(Comparison(audit_type, sv, pl, periods))
    pending = [g for g in group_layouts(files, configs) if g.is_new]
    return PreparedBatch(files, prepared, comparisons, pending)


def run_batch(
    db,
    batch: PreparedBatch,
    rules: AuditRules,
    *,
    limit_to_common_period: bool = True,
    separate_private: bool | None = None,
) -> BatchResult:
    """Grava os registros e executa uma auditoria para cada tipo que tem os dois lados."""
    if separate_private is None:
        separate_private = batch.private_sales_default
    rules = replace(rules, separar_particulares=separate_private)
    ficticio = any(is_fictitious_filename(f.filename) for f in batch.files if f.ready)

    audits: dict[AuditType, int] = {}
    with db.transaction():
        batch_id = db.create_batch(
            {
                "limitar_periodo": limit_to_common_period,
                "separar_particulares": separate_private,
                "avisos": batch.notices(limit_to_common_period),
            },
            [_file_row(f, batch.prepared.get(i)) for i, f in enumerate(batch.files)],
            ficticio=ficticio,
        )
        saved = [
            {
                side.source: db.load_normalized(_save_side(db, batch_id, side, ficticio))
                for side in (comparison.simplesvet, comparison.petlove)
                if side
            }
            for comparison in batch.comparisons
        ]
        # Um paciente é do plano se aparece em QUALQUER relatório da Petlove do lote, de qualquer tipo e data.
        plan_patients = [records[Source.PETLOVE] for records in saved if Source.PETLOVE in records]
        # A operacional por último: é a que o Dashboard e a Conferência abrem como a mais recente.
        for comparison, records in reversed(list(zip(batch.comparisons, saved, strict=True))):
            if comparison.can_run(limit_to_common_period):
                audits[comparison.audit_type] = _audit(
                    db, batch_id, comparison, records, pd.concat(plan_patients), rules, limit_to_common_period
                )
    return BatchResult(batch_id, audits)


def _audit(
    db,
    batch_id: int,
    comparison: Comparison,
    records: dict[Source, pd.DataFrame],
    plan_patients: pd.DataFrame,
    rules: AuditRules,
    limit: bool,
) -> int:
    sv_all, pl_all = records[Source.SIMPLESVET], records[Source.PETLOVE]
    sv, pl = sv_all, pl_all
    if limit:
        sv, pl = _within(sv_all, pl_all, comparison.periods.common, rules, comparison.audit_type)
    result = run_audit(sv, pl, rules, comparison.audit_type, pacientes_petlove=plan_patients)
    _locate_duplicates(result.items, {**_places(sv_all, comparison.simplesvet), **_places(pl_all, comparison.petlove)})

    periods = comparison.periods
    result.summary["lote"] = {
        "arquivos": {s.source.value: len(s.files) for s in (comparison.simplesvet, comparison.petlove)},
        "repetidos": {s.source.value: s.repeated for s in (comparison.simplesvet, comparison.petlove)},
        "fora_do_filtro": {
            s.source.value: sum(f.filtered_out for f in s.files) for s in (comparison.simplesvet, comparison.petlove)
        },
        "trocados_por_glosa": comparison.petlove.replaced_by_glosa,
        "fora_do_periodo": {"SIMPLESVET": len(sv_all) - len(sv), "PETLOVE": len(pl_all) - len(pl)},
        "periodo": {
            "SIMPLESVET": intervals_text(periods.simplesvet),
            "PETLOVE": intervals_text(periods.petlove),
            "comum": intervals_text(periods.common),
            "igual": periods.same,
            "estimado": periods.estimated,
            "limitado": limit,
        },
    }
    outside = [*sv_all.index.difference(sv.index), *pl_all.index.difference(pl.index)]
    sv_id, pl_id = (int(df["importacao_id"].iloc[0]) for df in (sv_all, pl_all))
    return db.save_audit(sv_id, pl_id, rules, result, batch_id=batch_id, out_of_period=outside)


def _within(
    sv: pd.DataFrame, pl: pd.DataFrame, common: list[Interval], rules: AuditRules, audit_type: AuditType
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Registros dentro do período comum.

    Um lançamento do último dia pode ter o par um dia depois, já fora do período. Por isso
    os vizinhos (dentro da tolerância de datas) entram se formarem par com alguém de dentro.
    Registros sem data ficam: o motor já os conta como ignorados.
    """

    def inside(df: pd.DataFrame, slack: int = 0) -> pd.Series:
        wide = [Interval(_shift(i.start, -slack), _shift(i.end, slack)) for i in common]
        return pd.Series([d is None or in_any(d, wide) for d in _dates(df)], index=df.index, dtype=bool)

    sv_in, pl_in = inside(sv), inside(pl)
    sv_near = inside(sv, rules.date_tolerance_days) & ~sv_in
    pl_near = inside(pl, rules.date_tolerance_days) & ~pl_in
    if sv_near.any() or pl_near.any():
        pairs = match_records(sv[sv_in | sv_near], pl[pl_in | pl_near], rules, audit_type).pairs
        for p in pairs:
            if sv_in[p.left_id] != pl_in[p.right_id]:
                sv_in[p.left_id] = pl_in[p.right_id] = True
    return sv[sv_in], pl[pl_in]


def _shift(day, days: int):
    return (pd.Timestamp(day) + pd.Timedelta(days=days)).date()


def _dates(df: pd.DataFrame) -> list:
    return [as_date(v) if pd.notna(v) else None for v in df["data"]]


def _places(loaded: pd.DataFrame, side: Side) -> dict[int, str]:
    """Id do registro -> "arquivo.pdf, pág. 3" (o banco devolve os registros na ordem gravada)."""
    return {
        rid: file + (f", pág. {int(page)}" if pd.notna(page) else "")
        for rid, file, page in zip(loaded.index, side.records["arquivo"], side.records["pagina"], strict=True)
    }


def _locate_duplicates(items: pd.DataFrame, places: dict[int, str]) -> None:
    """Com vários arquivos, "linhas 4 e 57" não basta para achar o registro: diz também onde está."""
    for i in items.index[items["tipo"] == DivergenceType.POSSIVEL_DUPLICIDADE.value]:
        ids = [items.at[i, c] for c in ("registro_sv_id", "registro_pl_id", "registro_relacionado_id")]
        where = dict.fromkeys(places[int(r)] for r in ids if pd.notna(r))
        items.at[i, "detalhe"] += f" Onde está: {' e '.join(where)}."


def _save_side(db, batch_id: int, side: Side, ficticio: bool) -> int:
    names = [f.file.filename for f in side.files]
    shown = ", ".join(names[:2]) + (f" e mais {len(names) - 2}" if len(names) > 2 else "")
    columns = list(dict.fromkeys(c for f in side.files for c in f.raw.columns))
    layouts = [
        {
            "assinatura": sig,
            "arquivos": [f.file.filename for f in side.files if f.config.signature == sig],
            "mapeamento": next(f.config for f in side.files if f.config.signature == sig).mapping.to_dict(),
        }
        for sig in dict.fromkeys(f.config.signature for f in side.files)
    ]
    return db.save_batch_import(
        batch_id,
        side.files[0].config.profile.key,
        filename=shown if len(names) == 1 else f"{len(names)} arquivos ({shown})",
        sha256=hashlib.sha256("".join(sorted(f.file.sha256 for f in side.files)).encode()).hexdigest(),
        columns=columns,
        layouts=layouts,
        raw_rows=side.raw_rows,
        records=side.records,
        ficticio=ficticio,
    )


def file_notes(file: BulkFile, prepared: PreparedFile | None) -> list[str]:
    """Tudo o que a pessoa precisa saber sobre um arquivo, na ordem de importância."""
    notes = [file.message] if file.message else []
    notes += file.warnings
    if prepared:
        notes += prepared.errors
        if prepared.control.message and prepared.control.result != ControlResult.SEM_TOTAL:
            notes.append(prepared.control.message)
        notes += prepared.warnings
        if prepared.replaced_by_glosa:
            notes.append(
                f"{prepared.replaced_by_glosa} registro(s) também estão no extrato de glosa; ficou só o da glosa."
            )
    if file.pdf and file.pdf.unreadable_pages:
        pages = ", ".join(map(str, file.pdf.unreadable_pages))
        notes.append(f"Página(s) sem texto, que não foram lidas: {pages}.")
    if file.pdf and file.pdf.skipped_lines:
        notes.append(f"{len(file.pdf.skipped_lines)} linha(s) do PDF não viraram registro (veja abaixo).")
    return notes


def file_situation(file: BulkFile, prepared: PreparedFile | None) -> str:
    if not file.ready:
        return file.status.label
    if prepared is None:
        return "Aguardando você"
    return "Pronto" if prepared.usable else "Não entrou"


def _file_row(file: BulkFile, prepared: PreparedFile | None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "origem": file.source.value,
        "arquivo": file.filename,
        "hash_sha256": file.sha256,
        "situacao": file_situation(file, prepared),
        "assinatura_layout": file.signature,
        "paginas": file.pdf.pages if file.pdf else None,
        "registros": len(file.raw.df) if file.raw else None,
        "observacoes": " ".join(file_notes(file, prepared)) or None,
        "linhas_puladas_json": file.pdf.skipped_lines if file.pdf else [],
    }
    if prepared:
        control = prepared.control
        row |= {
            "tipo_auditoria": prepared.config.audit_type.value,
            "fora_do_filtro": prepared.filtered_out,
            "repetidos": prepared.repeated,
            "soma_valores": control.total,
            "total_pdf": control.declared_total,
            "quantidade_pdf": control.declared_count,
            "conferencia": control.result.value,
        }
    return row
