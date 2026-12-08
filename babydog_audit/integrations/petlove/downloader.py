"""ESTRUTURA PREPARADA — download automatizado da Central de Saúde Petlove.

Mesmo desenho do downloader do SimplesVet: Playwright, sessão persistente
fora do repositório, sem armazenar senha, somente leitura, arquivo entregue
ao importador existente (perfis PL_HISTORICO e PL_FINANCEIRO).
"""

from __future__ import annotations

from pathlib import Path

from babydog_audit.domain.enums import Source
from babydog_audit.integrations.base import NotImplementedIntegration, ReportFile, ReportRequest


class PetloveDownloader:
    source = Source.PETLOVE

    def download(self, request: ReportRequest, destination: Path) -> ReportFile:
        raise NotImplementedIntegration("Central Petlove (Playwright)")
