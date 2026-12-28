"""Erros de leitura de PDF, com mensagem para o usuário."""

from __future__ import annotations

from babydog_audit.importers.pdf_types import PdfInfo
from babydog_audit.importers.readers import FileReadError


class PdfReadError(FileReadError):
    """Base dos erros de leitura de PDF."""


class PdfScannedError(PdfReadError):
    """O PDF é uma imagem: não há texto para ler."""


class PdfPasswordError(PdfReadError):
    """O PDF exige senha para abrir."""


class PdfCorruptedError(PdfReadError):
    """O arquivo está danificado ou não é um PDF."""


class PdfTooLargeError(PdfReadError):
    """O PDF passa do limite de páginas ou de tamanho."""


class PdfNoTableError(PdfReadError):
    """Há texto, mas nenhuma tabela ou ficha foi reconhecida.

    ``pdf`` traz o que foi lido (totais declarados, texto, metadados) para explicar o caso ao usuário.
    """

    def __init__(self, message: str, pdf: PdfInfo | None = None):
        super().__init__(message)
        self.pdf = pdf
