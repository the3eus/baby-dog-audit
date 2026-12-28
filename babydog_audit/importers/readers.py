"""Leitura de arquivos CSV, XLSX e PDF com detecção de separador e codificação."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from babydog_audit.importers.pdf_types import PdfInfo

SEPARATORS: dict[str, str] = {
    "auto": "Automático",
    ";": "Ponto e vírgula ( ; )",
    ",": "Vírgula ( , )",
    "\t": "Tabulação",
    "|": "Barra vertical ( | )",
}
ENCODINGS = ["auto", "utf-8-sig", "utf-8", "cp1252", "latin-1"]
_ENCODING_TRY_ORDER = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]


class FileReadError(ValueError):
    pass


@dataclass
class RawTable:
    """Tabela lida do arquivo, sem nenhuma transformação de valores (tudo texto)."""

    df: pd.DataFrame
    filename: str
    file_type: str  # "csv" | "xlsx" | "pdf"
    sha256: str
    separator: str | None = None
    encoding: str | None = None
    sheet: str | None = None
    sheets: list[str] = field(default_factory=list)
    header_row: int = 0
    pdf: PdfInfo | None = None  # preenchido somente quando file_type == "pdf"

    @property
    def columns(self) -> list[str]:
        return [str(c) for c in self.df.columns]


def file_type_from_name(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".csv", ".txt"}:
        return "csv"
    if suffix in {".xlsx", ".xlsm"}:
        return "xlsx"
    if suffix == ".pdf":
        return "pdf"
    raise FileReadError(
        f"Formato não suportado: '{suffix or filename}'. Envie um arquivo .pdf, .csv ou .xlsx."
    )


def list_sheets(content: bytes) -> list[str]:
    wb = load_workbook(io.BytesIO(content), read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def read_table(
    content: bytes,
    filename: str,
    *,
    separator: str = "auto",
    encoding: str = "auto",
    sheet: str | None = None,
    header_row: int = 0,
) -> RawTable:
    """Lê o conteúdo de um arquivo e devolve uma ``RawTable``.

    ``header_row`` é o índice (0 = primeira linha) da linha de cabeçalho. Para
    PDF, as opções de separador, codificação, planilha e cabeçalho não se aplicam.
    """
    if not content:
        raise FileReadError("O arquivo está vazio.")
    file_type = file_type_from_name(filename)
    if file_type == "pdf":
        from babydog_audit.importers.pdf_reader import read_pdf  # importação tardia: evita ciclo

        return read_pdf(content, filename)
    sha = hashlib.sha256(content).hexdigest()

    if file_type == "csv":
        text, used_encoding = _decode(content, encoding)
        sep = detect_separator(text) if separator == "auto" else separator
        try:
            df = pd.read_csv(
                io.StringIO(text),
                sep=sep,
                dtype=str,
                keep_default_na=False,
                header=header_row,
                skip_blank_lines=True,
                engine="python",
            )
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            raise FileReadError(f"Não foi possível ler o CSV: {exc}") from exc
        table = RawTable(df, filename, "csv", sha, separator=sep, encoding=used_encoding, header_row=header_row)
    else:
        try:
            sheets = list_sheets(content)
        except Exception as exc:  # arquivo corrompido ou não-xlsx
            raise FileReadError(f"Não foi possível abrir o Excel: {exc}") from exc
        chosen = sheet if sheet in sheets else sheets[0]
        df = pd.read_excel(
            io.BytesIO(content), sheet_name=chosen, header=header_row, dtype=object, engine="openpyxl"
        )
        table = RawTable(df, filename, "xlsx", sha, sheet=chosen, sheets=sheets, header_row=header_row)

    table.df = _tidy(table.df)
    if table.df.empty:
        raise FileReadError("O arquivo não possui linhas de dados após o cabeçalho.")
    return table


def read_path(path: str | Path, **kwargs) -> RawTable:
    path = Path(path)
    return read_table(path.read_bytes(), path.name, **kwargs)


def guess_header_row(content: bytes, filename: str, *, separator: str = "auto", encoding: str = "auto",
                     sheet: str | None = None, max_rows: int = 15) -> int:
    """Estima a linha do cabeçalho (0 = primeira).

    Relatórios exportados costumam ter linhas de título antes dos nomes das
    colunas. O cabeçalho é a primeira linha com a maioria das células preenchidas.
    """
    if filename.lower().endswith(".pdf"):
        return 0  # o leitor de PDF encontra o cabeçalho sozinho
    try:
        rows = _first_rows(content, filename, separator, encoding, sheet, max_rows)
    except Exception:
        return 0
    counts = [sum(1 for v in row if v is not None and str(v).strip() != "") for row in rows]
    if not counts or max(counts) < 2:
        return 0
    needed = max(2, -(-max(counts) * 6 // 10))  # 60% do maior número de colunas preenchidas
    return next((i for i, c in enumerate(counts) if c >= needed), 0)


def _first_rows(content, filename, separator, encoding, sheet, max_rows) -> list[list]:
    if file_type_from_name(filename) == "csv":
        text, _ = _decode(content, encoding)
        sep = detect_separator(text) if separator == "auto" else separator
        lines = [ln for ln in text.splitlines()[: max_rows * 2] if ln.strip()][:max_rows]
        return list(csv.reader(lines, delimiter=sep))
    wb = load_workbook(io.BytesIO(content), read_only=True)
    try:
        ws = wb[sheet] if sheet in wb.sheetnames else wb[wb.sheetnames[0]]
        return [list(r) for r in ws.iter_rows(max_row=max_rows, values_only=True)]
    finally:
        wb.close()


def detect_separator(text: str) -> str:
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t|").delimiter
    except csv.Error:
        pass
    # Fallback: separador presente no maior número de linhas (ignora títulos sem separador).
    lines = [ln for ln in sample.splitlines() if ln.strip()]
    scores = {sep: (sum(1 for ln in lines if sep in ln), sum(ln.count(sep) for ln in lines))
              for sep in (";", ",", "\t", "|")}
    best = max(scores, key=scores.get)
    return best if scores[best][0] > 0 else ","


def _decode(content: bytes, encoding: str) -> tuple[str, str]:
    order = _ENCODING_TRY_ORDER if encoding == "auto" else [encoding]
    for enc in order:
        try:
            return content.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise FileReadError("Não foi possível identificar a codificação do arquivo (tente UTF-8 ou Windows-1252).")


def _tidy(df: pd.DataFrame, *, keep_empty_columns: bool = False) -> pd.DataFrame:
    """Remove linhas/colunas totalmente vazias e garante nomes de coluna únicos.

    Com ``keep_empty_columns``, uma coluna sem nenhum valor é mantida (nos PDFs, o
    conjunto de títulos identifica o layout do relatório).
    """
    df = df.copy()
    blank = df.apply(lambda col: col.map(lambda v: v is None or (isinstance(v, float) and v != v) or str(v).strip() == ""))
    df = df.loc[~blank.all(axis=1)] if keep_empty_columns else df.loc[~blank.all(axis=1), ~blank.all(axis=0)]

    names: list[str] = []
    seen: dict[str, int] = {}
    for i, col in enumerate(df.columns):
        name = str(col).strip()
        if not name or name.lower().startswith("unnamed:"):
            name = f"Coluna {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        names.append(name)
    df.columns = names
    return df.reset_index(drop=True)
