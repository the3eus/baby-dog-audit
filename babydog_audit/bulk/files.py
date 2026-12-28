"""Leitura de vários arquivos de uma vez. Um arquivo com problema nunca interrompe os outros."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, MutableMapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from babydog_audit.bulk.layout import LayoutConfig, layout_signature, printed_columns
from babydog_audit.domain.enums import Source
from babydog_audit.importers import readers
from babydog_audit.importers.pdf_types import PdfInfo
from babydog_audit.importers.readers import FileReadError, RawTable, guess_header_row, list_sheets
from babydog_audit.normalization.money import format_brl
from babydog_audit.normalization.text import strip_accents

Upload = tuple[str, bytes]  # (nome do arquivo, conteúdo)
Progress = Callable[[int, int, str], None]  # (feitos, total, nome do arquivo)


class FileStatus(StrEnum):
    LIDO = "LIDO"
    REPETIDO = "REPETIDO"
    SO_TOTAL = "SO_TOTAL"
    ERRO = "ERRO"

    @property
    def label(self) -> str:
        return {"LIDO": "Lido", "REPETIDO": "Repetido", "SO_TOTAL": "Só traz o total", "ERRO": "Não entrou"}[self.value]


@dataclass
class BulkFile:
    source: Source
    filename: str
    sha256: str
    status: FileStatus
    message: str = ""
    raw: RawTable | None = None
    signature: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def pdf(self) -> PdfInfo | None:
        return self.raw.pdf if self.raw else None

    @property
    def ready(self) -> bool:
        return self.status == FileStatus.LIDO


# Resultado de uma leitura: a tabela, ou o erro com o que foi possível saber do PDF.
ReadCache = MutableMapping[str, RawTable | FileReadError]

ONLY_TOTAL_HELP = (
    "Este PDF traz só o total do mês{total}, sem a lista de atendimentos. Envie o arquivo de "
    "\"baixar relatório financeiro\" (Excel) ou um PDF da tela Histórico de Atendimentos."
)


def read_files(
    simplesvet: Iterable[Upload],
    petlove: Iterable[Upload],
    *,
    known: Iterable[LayoutConfig] = (),
    cache: ReadCache | None = None,
    progress: Progress | None = None,
) -> list[BulkFile]:
    """Lê todos os arquivos. ``cache`` (por conteúdo) evita reler o que já foi lido."""
    uploads = [(Source.SIMPLESVET, n, c) for n, c in simplesvet] + [(Source.PETLOVE, n, c) for n, c in petlove]
    known = list(known)
    cache = {} if cache is None else cache
    files: list[BulkFile] = []
    first: dict[str, BulkFile] = {}

    for i, (source, name, content) in enumerate(uploads):
        if progress:
            progress(i, len(uploads), name)
        sha = hashlib.sha256(content).hexdigest()
        if sha in first:
            files.append(_repeated(source, name, sha, first[sha]))
            continue
        file = _read_one(source, name, content, sha, cache)
        first[sha] = file
        if file.ready:
            file.warnings += _wrong_system(file, known)
        files.append(file)
    if progress:
        progress(len(uploads), len(uploads), "")
    return files


def _read_one(source: Source, name: str, content: bytes, sha: str, cache: ReadCache) -> BulkFile:
    key = f"{sha}:{name.rsplit('.', 1)[-1].lower()}"
    if key not in cache:
        try:
            cache[key] = _read(content, name)
        except FileReadError as exc:
            cache[key] = exc
        except Exception as exc:  # noqa: BLE001 - um arquivo ruim não pode derrubar o lote
            cache[key] = FileReadError(f"Erro inesperado na leitura ({type(exc).__name__}: {exc}).")
    result = cache[key]

    if isinstance(result, FileReadError):
        total = _only_total(source, result)
        if total:
            return BulkFile(source, name, sha, FileStatus.SO_TOTAL, total)
        return BulkFile(source, name, sha, FileStatus.ERRO, str(result))
    raw = replace(result, filename=name)
    warnings = list(raw.pdf.warnings) if raw.pdf else []
    if len(raw.sheets) > 1:
        warnings.append(f"A planilha tem {len(raw.sheets)} abas; só a aba '{raw.sheet}' foi lida.")
    return BulkFile(source, name, sha, FileStatus.LIDO, raw=raw,
                    signature=layout_signature(source, printed_columns(raw)), warnings=warnings)


def _read(content: bytes, name: str) -> RawTable:
    if name.lower().endswith(".pdf"):
        return readers.read_table(content, name)
    sheet = list_sheets(content)[0] if name.lower().endswith((".xlsx", ".xlsm")) else None
    return readers.read_table(content, name, sheet=sheet, header_row=guess_header_row(content, name, sheet=sheet))


def _repeated(source: Source, name: str, sha: str, first: BulkFile) -> BulkFile:
    if first.source == source:
        message = f"É o mesmo arquivo que '{first.filename}'. Foi contado uma vez só."
        return BulkFile(source, name, sha, FileStatus.REPETIDO, message)
    # Mesmo arquivo nos dois sistemas: comparar com ele mesmo daria tudo certo por engano.
    message = "O mesmo arquivo foi enviado nas duas caixas. Deixe-o só na caixa do sistema de onde ele saiu."
    first.status, first.message = FileStatus.ERRO, message
    return BulkFile(source, name, sha, FileStatus.ERRO, message)


def _only_total(source: Source, error: FileReadError) -> str | None:
    """PDF da Petlove que abre bem, mas só traz o valor total do mês."""
    info: PdfInfo | None = getattr(error, "pdf", None)
    if source != Source.PETLOVE or info is None or not info.declared_totals:
        return None
    values = [t for t in info.declared_totals if t.kind == "valor"]
    best = next((t for t in values if t.is_grand_total), values[0] if values else None)
    return ONLY_TOTAL_HELP.format(total=f" ({format_brl(best.amount)})" if best else "")


# ------------------------------------------------------------------ sistema de origem

_SIMPLESVET_MARK = re.compile(r"\bsimples[\s.\-_]?vet\b")
_PETLOVE_MARK = re.compile(
    r"central[\s\-]de[\s\-]saude|\bcentral petlove\b|10\.?864\.?846/?0033-?00|20\.?001\.?161/?0001-?07"
)


def guess_source(info: PdfInfo) -> Source | None:
    """Sistema de origem pelo texto e pelos metadados do PDF.

    A palavra "Petlove" sozinha não prova nada: relatórios do SimplesVet também a
    trazem (ex.: "Repasse Petlove"). Por isso só valem marcas do portal da Petlove, e
    só quando não há marca do SimplesVet.
    """
    text = strip_accents(" ".join([info.context_text, *map(str, info.metadata.values())])).lower()
    if _SIMPLESVET_MARK.search(text):
        return Source.SIMPLESVET
    return Source.PETLOVE if _PETLOVE_MARK.search(text) else None


def _wrong_system(file: BulkFile, known: list[LayoutConfig]) -> list[str]:
    other = Source.PETLOVE if file.source == Source.SIMPLESVET else Source.SIMPLESVET
    tip = f"Confira se ele está na caixa certa ({file.source.label})."
    if file.pdf and guess_source(file.pdf) == other:
        return [f"O texto do PDF indica que ele é do sistema {other.label}. {tip}"]
    known_keys = {(c.source, c.signature) for c in known}
    if (
        (file.source, file.signature) not in known_keys
        and (other, layout_signature(other, printed_columns(file.raw))) in known_keys
    ):
        return [f"Este layout já foi confirmado como {other.label}. {tip}"]
    return []
