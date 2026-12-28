"""Enumerações do domínio. Os valores (strings) são persistidos no SQLite."""

from __future__ import annotations

from enum import StrEnum


class Source(StrEnum):
    SIMPLESVET = "SIMPLESVET"
    PETLOVE = "PETLOVE"

    @property
    def label(self) -> str:
        return {"SIMPLESVET": "SimplesVet", "PETLOVE": "Petlove"}[self.value]


class AuditType(StrEnum):
    """Auditoria operacional (atendimentos) e financeira (valores) são separadas."""

    OPERACIONAL = "OPERACIONAL"
    FINANCEIRA = "FINANCEIRA"

    @property
    def label(self) -> str:
        return {"OPERACIONAL": "Operacional", "FINANCEIRA": "Financeira"}[self.value]


class MatchLevel(StrEnum):
    FORTE = "FORTE"
    PROVAVEL = "PROVAVEL"
    INCERTA = "INCERTA"
    NENHUMA = "NENHUMA"

    @property
    def label(self) -> str:
        return {
            "FORTE": "Correspondência forte",
            "PROVAVEL": "Correspondência provável",
            "INCERTA": "Correspondência incerta",
            "NENHUMA": "Nenhuma correspondência",
        }[self.value]


class DivergenceType(StrEnum):
    CORRESPONDENTE = "CORRESPONDENTE"
    AUSENTE_PETLOVE = "AUSENTE_PETLOVE"
    AUSENTE_SIMPLESVET = "AUSENTE_SIMPLESVET"
    VALOR_DIVERGENTE = "VALOR_DIVERGENTE"
    STATUS_DIVERGENTE = "STATUS_DIVERGENTE"
    POSSIVEL_DUPLICIDADE = "POSSIVEL_DUPLICIDADE"
    REVISAO_HUMANA = "REVISAO_HUMANA"
    SEM_CONTRAPARTE = "SEM_CONTRAPARTE"
    # Venda do SimplesVet cujo paciente nunca aparece na Petlove: informativo, não é erro.
    PROVAVEL_PARTICULAR = "PROVAVEL_PARTICULAR"
    GLOSADO = "GLOSADO"  # lançado, mas a Petlove recusou o pagamento

    @property
    def label(self) -> str:
        return DIVERGENCE_LABELS[self]

    @property
    def color(self) -> str:
        return DIVERGENCE_COLORS[self]

    @property
    def is_divergence(self) -> bool:
        return self not in (DivergenceType.CORRESPONDENTE, DivergenceType.PROVAVEL_PARTICULAR)


DIVERGENCE_LABELS: dict[DivergenceType, str] = {
    DivergenceType.CORRESPONDENTE: "Correspondente",
    DivergenceType.AUSENTE_PETLOVE: "Ausente na Petlove",
    DivergenceType.AUSENTE_SIMPLESVET: "Ausente no SimplesVet",
    DivergenceType.VALOR_DIVERGENTE: "Valor divergente",
    DivergenceType.STATUS_DIVERGENTE: "Status divergente",
    DivergenceType.POSSIVEL_DUPLICIDADE: "Possível duplicidade",
    DivergenceType.REVISAO_HUMANA: "Exige revisão humana",
    DivergenceType.SEM_CONTRAPARTE: "Sem contraparte comparável",
    DivergenceType.PROVAVEL_PARTICULAR: "Provável particular",
    DivergenceType.GLOSADO: "Glosado pela Petlove",
}

DIVERGENCE_COLORS: dict[DivergenceType, str] = {
    DivergenceType.CORRESPONDENTE: "#2EBD85",
    DivergenceType.AUSENTE_PETLOVE: "#F59E0B",
    DivergenceType.AUSENTE_SIMPLESVET: "#A78BFA",
    DivergenceType.VALOR_DIVERGENTE: "#EF4444",
    DivergenceType.STATUS_DIVERGENTE: "#EC4899",
    DivergenceType.POSSIVEL_DUPLICIDADE: "#22D3EE",
    DivergenceType.REVISAO_HUMANA: "#FACC15",
    DivergenceType.SEM_CONTRAPARTE: "#94A3B8",
    DivergenceType.PROVAVEL_PARTICULAR: "#64748B",
    DivergenceType.GLOSADO: "#F97316",
}


class Severity(StrEnum):
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAIXA = "BAIXA"
    INFO = "INFO"

    @property
    def label(self) -> str:
        return {"ALTA": "Alta", "MEDIA": "Média", "BAIXA": "Baixa", "INFO": "Informativa"}[self.value]


class ReviewDecision(StrEnum):
    PENDENTE = "PENDENTE"
    ERRO_CONFIRMADO = "ERRO_CONFIRMADO"
    DIVERGENCIA_JUSTIFICADA = "DIVERGENCIA_JUSTIFICADA"
    CORRESPONDENCIA_ENCONTRADA = "CORRESPONDENCIA_ENCONTRADA"
    NECESSITA_INVESTIGACAO = "NECESSITA_INVESTIGACAO"

    @property
    def label(self) -> str:
        return REVIEW_LABELS[self]

    @property
    def is_final(self) -> bool:
        return self not in (ReviewDecision.PENDENTE, ReviewDecision.NECESSITA_INVESTIGACAO)


REVIEW_LABELS: dict[ReviewDecision, str] = {
    ReviewDecision.PENDENTE: "Pendente",
    ReviewDecision.ERRO_CONFIRMADO: "Erro confirmado",
    ReviewDecision.DIVERGENCIA_JUSTIFICADA: "Divergência justificada",
    ReviewDecision.CORRESPONDENCIA_ENCONTRADA: "Correspondência encontrada",
    ReviewDecision.NECESSITA_INVESTIGACAO: "Necessita investigação",
}


class StatusAtendimento(StrEnum):
    REALIZADO = "REALIZADO"
    CANCELADO = "CANCELADO"
    AGENDADO = "AGENDADO"
    PENDENTE = "PENDENTE"
    ORCAMENTO = "ORCAMENTO"  # proposta: não é venda nem atendimento
    GLOSADO = "GLOSADO"  # atendimento feito, pagamento recusado pela Petlove
    DESCONHECIDO = "DESCONHECIDO"

    @property
    def nao_efetivado(self) -> bool:
        """O serviço não chegou a valer: a ausência no outro sistema é esperada."""
        return self in (StatusAtendimento.CANCELADO, StatusAtendimento.ORCAMENTO)


class NaturezaValor(StrEnum):
    """Natureza do valor financeiro.

    Valores de naturezas diferentes NUNCA são comparados entre si: um valor
    autorizado pela Petlove não é a mesma informação que um recebimento,
    um ajuste ou uma comissão.
    """

    COBRADO = "COBRADO"
    AUTORIZADO = "AUTORIZADO"
    COPARTICIPACAO = "COPARTICIPACAO"  # parte paga pelo tutor
    AJUSTE = "AJUSTE"
    COMISSAO = "COMISSAO"
    RECEBIMENTO = "RECEBIMENTO"
    OUTRO = "OUTRO"

    @property
    def label(self) -> str:
        return {
            "COBRADO": "Valor cobrado/faturado",
            "AUTORIZADO": "Valor autorizado para pagamento",
            "COPARTICIPACAO": "Coparticipação (tutor)",
            "AJUSTE": "Ajuste",
            "COMISSAO": "Comissão",
            "RECEBIMENTO": "Repasse / recebimento",
            "OUTRO": "Outro",
        }[self.value]
