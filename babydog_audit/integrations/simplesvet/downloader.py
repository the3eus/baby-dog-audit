"""ESTRUTURA PREPARADA — download automatizado de relatórios do SimplesVet.

Plano de implementação (fase futura):
1. Playwright (Chromium) com sessão persistente salva FORA do repositório
   (ex.: %APPDATA%/BabyDogAudit/sessions), login feito manualmente pela
   recepção na primeira execução — o sistema não pede nem guarda senha.
2. Navegar até os relatórios de atendimentos / financeiro, aplicar o período
   e baixar o arquivo para ``data/downloads/simplesvet``.
3. Devolver um ``ReportFile`` para o importador existente.
Somente leitura: nenhum clique em botões que alterem dados.
"""

from __future__ import annotations

from pathlib import Path

from babydog_audit.domain.enums import Source
from babydog_audit.integrations.base import NotImplementedIntegration, ReportFile, ReportRequest


class SimplesVetDownloader:
    source = Source.SIMPLESVET

    def download(self, request: ReportRequest, destination: Path) -> ReportFile:
        raise NotImplementedIntegration("SimplesVet (Playwright)")
