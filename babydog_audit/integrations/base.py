"""Contratos para integrações futuras — NADA aqui está implementado ainda.

Arquitetura pretendida: toda automação futura (Playwright, n8n, agendamentos)
apenas PRODUZ ARQUIVOS e os entrega ao mesmo importador já usado pela
interface. O motor de auditoria não muda; só ganha novas fontes de arquivo.

    [Playwright SimplesVet] ─┐
    [Playwright Petlove]   ──┼─> ReportFile ─> importers.read_table ─> engine.run_audit
    [Upload manual (hoje)] ──┘                                         │
                                                                       └─> Notifier (e-mail, n8n...)

Regras de segurança que qualquer implementação deve respeitar:
- Somente leitura: nenhuma automação altera dados no SimplesVet ou na Petlove.
- Credenciais nunca vão para o SQLite nem para o repositório. Usar o cofre de
  credenciais do sistema operacional (ex.: biblioteca ``keyring``) ou variáveis
  de ambiente fora do Git, e sessões de navegador salvas fora do repositório.
- Dados de pacientes não saem da máquina, exceto para destinos explicitamente
  configurados pela clínica (ex.: um n8n auto-hospedado).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol, runtime_checkable

from babydog_audit.domain.enums import Source
from babydog_audit.importers.profiles import ProfileKey


@dataclass(frozen=True)
class ReportRequest:
    source: Source
    profile: ProfileKey
    start: date
    end: date


@dataclass(frozen=True)
class ReportFile:
    path: Path
    source: Source
    profile: ProfileKey
    start: date
    end: date


@runtime_checkable
class ReportDownloader(Protocol):
    """Baixa relatórios de um sistema externo e devolve o arquivo local."""

    source: Source

    def download(self, request: ReportRequest, destination: Path) -> ReportFile: ...


@runtime_checkable
class Notifier(Protocol):
    """Envia um resumo de divergências para algum canal."""

    def notify(self, audit_id: int, summary: dict) -> None: ...


class NotImplementedIntegration(NotImplementedError):
    def __init__(self, name: str) -> None:
        super().__init__(
            f"A integração '{name}' ainda não foi implementada. "
            "Nesta versão, importe os relatórios manualmente pela página 'Nova auditoria'."
        )
