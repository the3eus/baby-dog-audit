"""ESTRUTURA PREPARADA — integração com n8n.

Ideia: um n8n auto-hospedado na rede da clínica dispara a auditoria
periódica (ex.: CLI ``python -m babydog_audit.cli``, a criar) e recebe apenas
o RESUMO (contagens), nunca a lista de pacientes, salvo decisão explícita.
"""

from __future__ import annotations

from babydog_audit.integrations.base import NotImplementedIntegration


class N8nNotifier:
    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url

    def notify(self, audit_id: int, summary: dict) -> None:
        raise NotImplementedIntegration("n8n (webhook)")
