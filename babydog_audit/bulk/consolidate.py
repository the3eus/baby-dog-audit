"""Junta os arquivos de um mesmo sistema e tipo em uma única importação."""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import pandas as pd

from babydog_audit.bulk.control import ControlCheck, check_totals
from babydog_audit.bulk.files import BulkFile
from babydog_audit.bulk.layout import LayoutConfig, header_keys
from babydog_audit.bulk.period import Interval, file_period
from babydog_audit.domain.enums import AuditType, Source, StatusAtendimento
from babydog_audit.importers.mapping import apply_mapping, validate_mapping
from babydog_audit.normalization.missing import is_null
from babydog_audit.normalization.text import normalize_text

# Campos que, juntos, dizem que dois registros são o mesmo.
_IDENTITY = [
    "data",
    "paciente_norm",
    "tutor_norm",
    "veterinario_norm",
    "procedimento_norm",
    "valor",
    "coparticipacao",
    "status",
    "status_original",
    "natureza_valor",
    "id_externo",
]
_TIME = re.compile(r"\b(\d{1,2}:\d{2})")


@dataclass
class PreparedFile:
    """Um arquivo com layout confirmado, já normalizado e conferido."""

    file: BulkFile
    config: LayoutConfig
    records: pd.DataFrame  # registros normalizados que ficaram depois do filtro do plano
    raw: pd.DataFrame  # linhas originais correspondentes (mesmo índice)
    control: ControlCheck
    period: Interval | None
    filtered_out: int = 0
    repeated: int = 0  # já estavam em outro arquivo
    replaced_by_glosa: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return not self.errors


@dataclass
class Side:
    """Todos os registros de um sistema para um tipo de auditoria."""

    source: Source
    audit_type: AuditType
    files: list[PreparedFile]
    records: pd.DataFrame  # colunas normalizadas + arquivo + pagina
    raw_rows: list[dict[str, Any]]
    repeated: int = 0
    replaced_by_glosa: int = 0
    similar_kept: int = 0
    similar_fields: list[str] = field(default_factory=list)

    @property
    def periods(self) -> list[Interval]:
        """O Extrato de glosa lista só recusas, então não prova que o período foi coberto."""
        regular = [f for f in self.files if not f.config.is_glosa]
        return [f.period for f in (regular or self.files) if f.period]


def prepare_file(file: BulkFile, config: LayoutConfig) -> PreparedFile:
    raw = file.raw
    mapping = config.mapping_for(raw)
    # PDF: ``linha`` é a posição do registro no arquivo (1, 2, 3...). Planilha: a linha da planilha.
    header_row = -1 if raw.pdf else raw.header_row
    everything = apply_mapping(raw.df, config.profile, mapping, header_row=header_row)
    everything["pagina"] = raw.pdf.row_pages if raw.pdf and len(raw.pdf.row_pages) == len(raw.df) else None

    control = check_totals(raw, mapping, everything)
    plan_filter = config.filter_for(raw)
    keep = plan_filter.mask(raw.df) if plan_filter else pd.Series(True, index=raw.df.index)
    records, rows = everything[keep], raw.df[keep]
    prepared = PreparedFile(
        file=file,
        config=config,
        records=records,
        raw=rows,
        control=control,
        period=file_period(raw.pdf.context_text if raw.pdf else "", everything["data"]),
        filtered_out=int((~keep).sum()),
    )
    if rows.empty:
        prepared.errors.append("Nenhum registro contém o texto do filtro do plano. Reveja o filtro deste layout.")
        return prepared
    report = validate_mapping(rows, config.profile, mapping)
    prepared.errors += [_plain(e) for e in report.errors]
    # Campos não associados já foram avisados na confirmação do layout; aqui, só o que é deste arquivo.
    prepared.warnings += [_plain(w) for w in report.warnings if not w.startswith("Campo recomendado")]
    return prepared


def consolidate(source: Source, audit_type: AuditType, files: list[PreparedFile]) -> Side:
    """Une os registros e descarta o que aparece em mais de um arquivo."""
    keys, plain_keys, extra_names = _identity_keys(files)
    drop, repeated = _repeats_across_files(keys)
    replaced = _covered_by_glosa(files, drop) if source == Source.PETLOVE else {}
    drop |= replaced.keys()

    files = [
        replace(f, repeated=repeated[i], replaced_by_glosa=sum(1 for n, _ in replaced if n == i))
        for i, f in enumerate(files)
    ]
    similar, fields_ = _similar_kept(files, drop, plain_keys, extra_names)
    frames, raw_rows = [], []
    for i, f in enumerate(files):
        keep = [(i, pos) not in drop for pos in range(len(f.records))]
        frames.append(f.records[keep].assign(arquivo=f.file.filename))
        raw_rows += f.raw[keep].to_dict(orient="records")
    # Lista de dicionários: mantém os tipos mesmo quando um arquivo só tem colunas vazias.
    records = pd.DataFrame.from_records(
        [r for frame in frames for r in frame.to_dict(orient="records")], columns=list(frames[0].columns)
    )
    return Side(
        source,
        audit_type,
        files,
        records,
        raw_rows,
        repeated=sum(repeated.values()),
        replaced_by_glosa=len(replaced),
        similar_kept=similar,
        similar_fields=fields_,
    )


Position = tuple[int, int]  # (nº do arquivo, nº da linha dentro dele)


def _identity_keys(files: list[PreparedFile]) -> tuple[dict[Position, tuple], dict[Position, tuple], list[str]]:
    """Chave completa e chave só com os campos associados, para cada registro.

    A chave completa inclui as colunas que não foram associadas mas existem em todos os
    arquivos (ex.: horário, observação): dois atendimentos iguais no resto e diferentes
    nelas não são o mesmo registro. Não contam a numeração das linhas nem os dados do
    cabeçalho do relatório (ex.: "Emitido em"), que mudam de um arquivo para outro.
    """
    headers = []
    for f in files:
        # Onde há cópia "preenchida", a original tem células vazias que mudam com o corte do período.
        originals = set(f.file.pdf.filled_columns) if f.file.pdf else set()
        headers.append({k: c for k, c in header_keys(f.raw.columns).items() if c not in originals})
    mapped = {key for f in files for key in f.config.mapping.columns.values()}
    shared = set.intersection(*(set(h) for h in headers)) - mapped
    extras = sorted(
        k
        for k in shared
        if not _is_row_number([f.raw[h[k]] for f, h in zip(files, headers, strict=True)])
        and not _is_file_label(k, files, headers)
    )

    full: dict[Position, tuple] = {}
    plain: dict[Position, tuple] = {}
    for i, (f, h) in enumerate(zip(files, headers, strict=True)):
        fields_ = [[_hashable(v) for v in f.records[c]] for c in _IDENTITY]
        date_col = f.config.mapping_for(f.file.raw).columns.get("data")
        times = [_time(v) for v in f.raw[date_col]] if date_col else [""] * len(f.raw)
        extra_cols = [[normalize_text(v) for v in f.raw[h[k]]] for k in extras]
        for pos, values in enumerate(zip(*fields_, strict=True)):
            plain[(i, pos)] = values
            full[(i, pos)] = (values, times[pos], tuple(col[pos] for col in extra_cols))
    return full, plain, extras


def _repeats_across_files(keys: dict[Position, tuple]) -> tuple[set[Position], Counter[int]]:
    """Mantém a MAIOR quantidade encontrada em um único arquivo.

    Repetição dentro do mesmo arquivo pode ser um lançamento em dobro de verdade: ela
    continua, para que a conferência a aponte.
    """
    groups: dict[tuple, dict[int, list[Position]]] = defaultdict(lambda: defaultdict(list))
    for position, key in keys.items():
        groups[key][position[0]].append(position)
    drop: set[Position] = set()
    per_file: Counter[int] = Counter()
    for by_file in groups.values():
        if len(by_file) < 2:
            continue
        winner = max(by_file, key=lambda i: (len(by_file[i]), -i))
        for i, positions in by_file.items():
            if i != winner:
                drop.update(positions)
                per_file[i] += len(positions)
    return drop, per_file


def _covered_by_glosa(files: list[PreparedFile], already_dropped: set[Position]) -> dict[Position, Position]:
    """Atendimentos que também estão glosados em outro arquivo: fica só o registro da glosa.

    Cada glosa substitui no máximo um atendimento, porque o mesmo procedimento pode ter
    sido feito duas vezes no dia e só um deles recusado.
    """
    glosados: list[tuple[Position, dict]] = []
    others: dict[tuple, list[tuple[Position, dict]]] = defaultdict(list)
    for i, f in enumerate(files):
        for pos, rec in enumerate(f.records.to_dict(orient="records")):
            if (i, pos) in already_dropped or not rec["valido"] or not rec["paciente_norm"]:
                continue
            if rec["status"] == StatusAtendimento.GLOSADO.value:
                glosados.append(((i, pos), rec))
            else:
                others[(rec["paciente_norm"], rec["data"])].append(((i, pos), rec))
    replaced: dict[Position, Position] = {}
    for position, glosa in glosados:
        options = [
            (other, rec)
            for other, rec in others[(glosa["paciente_norm"], glosa["data"])]
            if other not in replaced
            and other[0] != position[0]
            and _compatible(glosa["tutor_norm"], rec["tutor_norm"])
            and _compatible(glosa["procedimento_norm"], rec["procedimento_norm"])
        ]
        if options:
            same_value = [o for o in options if _hashable(o[1]["valor"]) == _hashable(glosa["valor"])]
            replaced[(same_value or options)[0][0]] = position
    return replaced


def _compatible(a: str, b: str) -> bool:
    return not a or not b or a == b


def _similar_kept(
    files: list[PreparedFile], drop: set[Position], plain: dict[Position, tuple], extras: list[str]
) -> tuple[int, list[str]]:
    """Registros iguais nos campos associados, em arquivos diferentes, que NÃO foram descartados."""
    groups: dict[tuple, list[Position]] = defaultdict(list)
    for position, key in plain.items():
        if position not in drop:
            groups[key].append(position)
    count, names = 0, set()
    for positions in groups.values():
        if len({i for i, _ in positions}) < 2:
            continue
        count += len(positions)
        for key in extras:
            values = {
                normalize_text(files[i].raw[header_keys(files[i].raw.columns)[key]].iloc[pos]) for i, pos in positions
            }
            if len(values) > 1:
                names.add(key)
    return count, sorted(names) or (["horário"] if count else [])


def _is_file_label(key: str, files: list[PreparedFile], headers: list[dict[str, str]]) -> bool:
    """Rótulo do cabeçalho do PDF que vale para o arquivo inteiro, e não para um registro ou grupo."""
    return all(
        f.file.pdf is not None and h[key] in f.file.pdf.context_columns and f.file.raw.df[h[key]].nunique() <= 1
        for f, h in zip(files, headers, strict=True)
    )


def _is_row_number(columns: list[pd.Series]) -> bool:
    """Coluna que só numera as linhas (1, 2, 3...): muda de um relatório para outro."""
    checked = False
    for column in columns:
        texts = [str(v).strip().rstrip(".") for v in column]
        if not all(t.isdigit() for t in texts):
            return False
        numbers = [int(t) for t in texts]
        if any(b - a != 1 for a, b in itertools.pairwise(numbers)):
            return False
        checked = checked or len(numbers) >= 3
    return checked


def _hashable(value: Any) -> Any:
    if is_null(value) or value is pd.NaT:
        return None
    return value


def _time(value: Any) -> str:
    match = _TIME.search(str(value)) if value is not None else None
    return "" if match is None or match.group(1).lstrip("0") in (":00", "") else match.group(1)


def _plain(text: str) -> str:
    return text.replace("**", "")


def in_any(day: date, intervals: list[Interval]) -> bool:
    return any(day in i for i in intervals)
