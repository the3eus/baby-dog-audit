"""ESTRUTURA PREPARADA — relatórios periódicos e notificações de divergências.

Fluxo futuro: agendador (Agendador de Tarefas do Windows / cron / n8n) →
downloaders → importador → ``engine.run_audit`` → ``Database.save_audit`` →
``Notifier.notify`` com o resumo.
"""

from __future__ import annotations

from babydog_audit.integrations.base import NotImplementedIntegration


def run_scheduled_audit(*_args, **_kwargs) -> int:
    raise NotImplementedIntegration("auditoria periódica")
