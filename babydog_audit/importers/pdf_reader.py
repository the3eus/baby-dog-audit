"""Leitura de relatórios em PDF (com texto) para uma ``RawTable``.

Os layouts reais do SimplesVet e da Petlove ainda são desconhecidos, então nada
aqui depende de nomes de colunas: as colunas são deduzidas da posição do texto.
Etapas:

1. **Texto**: caracteres -> trechos na ordem em que foram desenhados -> células
   ("chunks") -> linhas visuais. Textos sobrepostos de células vizinhas não se
   misturam, porque cada célula é desenhada separadamente.
2. **Grades**: quando a página tem linhas verticais e horizontais, cada linha da
   grade vira uma única linha visual, já com as quebras de célula resolvidas.
3. **Cabeçalhos**: a linha de títulos logo acima das primeiras linhas com
   data/valor, inclusive com duas linhas ou repetida em cada página.
4. **Colunas**: a posição de cada coluna é aprendida com o corpo da tabela.
5. **Registros**: linhas quebradas são unidas ao registro certo; rótulos de
   grupo viram colunas; totais vão para ``declared_totals``; o que sobra vai
   para ``skipped_lines`` com aviso. Nada é descartado em silêncio.

Tudo é local: nenhum conteúdo do PDF sai do computador. Não há OCR.
"""

from __future__ import annotations

import hashlib
import io
import logging
from typing import TYPE_CHECKING

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from babydog_audit.importers.pdf.document import _Document
from babydog_audit.importers.pdf.errors import (
    PdfCorruptedError,
    PdfNoTableError,
    PdfPasswordError,
    PdfScannedError,
    PdfTooLargeError,
)
from babydog_audit.importers.pdf.frame import _build_frame, _context_text
from babydog_audit.importers.pdf.grid import _apply_rules
from babydog_audit.importers.pdf.kinds import _page_list
from babydog_audit.importers.pdf.layout import _page_lines, _read_page, _space_width
from babydog_audit.importers.pdf.noise import _strip_page_numbers
from babydog_audit.importers.pdf_types import PdfInfo
from babydog_audit.importers.readers import FileReadError, RawTable

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Line, _Page

MAX_BYTES = 50 * 1024 * 1024

MAX_PAGES = 500


def read_pdf(content: bytes, filename: str) -> RawTable:
    """Lê um PDF com texto e devolve os registros como impressos (tudo texto).

    Levanta uma subclasse de ``FileReadError`` com mensagem em português quando
    o arquivo não pode ser lido. ``PdfNoTableError`` traz o ``PdfInfo`` em ``exc.pdf``.
    """
    if not content:
        raise FileReadError("O arquivo está vazio.")
    if len(content) > MAX_BYTES:
        raise PdfTooLargeError(
            f"O PDF tem {len(content) / 1024 / 1024:.0f} MB; o limite é {MAX_BYTES // 1024 // 1024} MB. "
            "Exporte um período menor."
        )
    if b"%PDF-" not in content[:1024]:
        raise PdfCorruptedError("O arquivo não é um PDF válido (o conteúdo não começa como um PDF).")

    pages, metadata = _load_pages(content)
    total_pages = len(pages)
    unreadable = _unreadable_pages(pages)
    warnings: list[str] = []
    if unreadable:
        if len(unreadable) == sum(1 for p in pages if p.chars or p.image_area or p.shapes):
            if any(p.bad_chars for p in pages):
                raise PdfScannedError(
                    "O texto deste PDF não pode ser interpretado (as fontes não informam quais são as letras). "
                    "Gere o PDF novamente pelo sistema, com 'Imprimir > Salvar como PDF', ou exporte em CSV/XLSX."
                )
            raise PdfScannedError(
                "Este PDF é uma imagem (digitalização ou foto) e não tem texto para ler. Este programa não faz OCR: "
                "exporte o relatório em PDF direto do sistema ou use 'Imprimir > Salvar como PDF'."
            )
        warnings.append(
            f"{_page_list(unreadable)} sem texto legível (imagem digitalizada): os registros dessas páginas NÃO foram lidos."
        )
    if not any(p.chars for p in pages):
        raise PdfNoTableError("O PDF está em branco.", PdfInfo(pages=total_pages, strategy="texto", metadata=metadata))
    overlaid = [p.number for p in pages if p.number not in unreadable and p.image_area > 0.8 * p.width * p.height]
    if overlaid:
        warnings.append(
            f"{_page_list(overlaid)} com uma imagem de página inteira atrás do texto. Se for uma digitalização com OCR, "
            "confira os valores: o texto pode conter erros de reconhecimento."
        )
    rotated = [p.number for p in pages if p.dropped_rotated > 3]
    if rotated:
        warnings.append(f"{_page_list(rotated)}: texto em outra direção (marca-d'água ou lateral) foi ignorado.")

    space = _space_width(pages)
    lines: list[_Line] = []
    has_grid = False
    for page in pages:
        page_lines = _apply_rules(page, _page_lines(page, space))
        has_grid = has_grid or any(ln.atomic for ln in page_lines)
        for i, ln in enumerate(page_lines):
            ln.pos, ln.pos_end = i, len(page_lines) - 1 - i
        page_lines = _strip_page_numbers(page_lines, total_pages)
        lines += page_lines
        page.runs = []

    doc = _Document(lines, total_pages)
    doc.warnings = warnings
    doc.run()
    info = PdfInfo(pages=total_pages, strategy="texto", metadata=metadata, unreadable_pages=unreadable)
    try:
        df = _build_frame(doc, info, has_grid)
    finally:
        info.context_text = _context_text(doc)
        info.skipped_lines = doc.skipped
        info.warnings = doc.warnings
    return RawTable(df, filename, "pdf", hashlib.sha256(content).hexdigest(), pdf=info)


def _load_pages(content: bytes) -> tuple[list[_Page], dict[str, str]]:
    quiet = logging.getLogger("pdfminer")
    level = quiet.level
    quiet.setLevel(logging.ERROR)
    try:
        try:
            pdf = pdfplumber.open(io.BytesIO(content))
        except Exception as exc:
            if _is_password_error(exc):
                raise PdfPasswordError(
                    "O PDF está protegido por senha. Abra-o com a senha, use 'Imprimir > Salvar como PDF' e envie a cópia sem senha."
                ) from exc
            raise PdfCorruptedError(
                "Não foi possível abrir o PDF: o arquivo está corrompido ou incompleto. Gere o relatório de novo no sistema."
            ) from exc
        with pdf:
            try:
                count = len(pdf.pages)
            except Exception as exc:
                raise PdfCorruptedError(
                    "Não foi possível ler as páginas do PDF: o arquivo está corrompido ou incompleto. Gere o relatório de novo no sistema."
                ) from exc
            if count == 0:
                raise PdfCorruptedError("O PDF não tem nenhuma página (arquivo corrompido ou incompleto).")
            if count > MAX_PAGES:
                raise PdfTooLargeError(f"O PDF tem {count} páginas; o limite é {MAX_PAGES}. Exporte um período menor.")
            pages = []
            for number, page in enumerate(pdf.pages, start=1):
                try:
                    pages.append(_read_page(page.layout, number))
                except Exception as exc:
                    raise PdfCorruptedError(
                        f"Não foi possível ler a página {number} do PDF: o arquivo está corrompido. Gere o relatório de novo no sistema."
                    ) from exc
                page.close()
            metadata = {
                str(k): str(v)
                for k, v in (pdf.metadata or {}).items()
                if isinstance(v, (str, int, float)) and str(v).strip()
            }
        return pages, metadata
    finally:
        quiet.setLevel(level)


def _is_password_error(exc: BaseException) -> bool:
    seen: list[BaseException] = [exc, *[a for a in exc.args if isinstance(a, BaseException)]]
    if exc.__cause__ or exc.__context__:
        seen.append(exc.__cause__ or exc.__context__)
    return any(isinstance(e, PDFPasswordIncorrect) or "password" in type(e).__name__.lower() for e in seen)


def _unreadable_pages(pages: list[_Page]) -> list[int]:
    out = []
    for p in pages:
        scanned = p.image_area > 0.4 * p.width * p.height and p.chars < 40
        outlined = p.chars == 0 and p.shapes > 200  # texto convertido em desenho
        garbled = p.chars and p.bad_chars > 0.3 * p.chars
        if scanned or outlined or garbled:
            out.append(p.number)
    return out
