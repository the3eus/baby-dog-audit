"""Normalização do status de atendimento e da natureza de valores financeiros."""

from __future__ import annotations

from typing import Any

from babydog_audit.domain.enums import NaturezaValor, StatusAtendimento
from babydog_audit.normalization.text import normalize_text

_STATUS_KEYWORDS: list[tuple[StatusAtendimento, tuple[str, ...]]] = [
    # A ordem importa: "nao realizado" precisa ser testado antes de "realizado".
    # "Não efetivado" (negado, recusado, não autorizado) também conta como cancelado.
    (
        StatusAtendimento.CANCELADO,
        (
            "cancel",
            "estorn",
            "anulad",
            "nao realizado",
            "desist",
            "no show",
            "faltou",
            "negad",
            "recusad",
            "nao autoriz",
            "nao aprovad",
        ),
    ),
    (StatusAtendimento.GLOSADO, ("glosa",)),
    (StatusAtendimento.ORCAMENTO, ("orcamento",)),
    (StatusAtendimento.PENDENTE, ("pend", "aguard", "em aberto", "em analise", "analise", "em atendimento")),
    (StatusAtendimento.AGENDADO, ("agend", "marcad")),
    (
        StatusAtendimento.REALIZADO,
        (
            "realiz",
            "conclu",
            "finaliz",
            "atendid",
            "efetuad",
            "executad",
            "aprovad",
            "autorizad",
            "pago",
            # SimplesVet: status da venda fala de pagamento (Baixado, Baixa parcial)
            "baixad",
            "baixa parcial",
        ),
    ),
]

_NATUREZA_KEYWORDS: list[tuple[NaturezaValor, tuple[str, ...]]] = [
    (NaturezaValor.COPARTICIPACAO, ("coparticip", "co particip")),
    # "Valor líquido" é o vendido menos o desconto, não dinheiro recebido.
    (NaturezaValor.COBRADO, ("valor liquid", "total liquid", "valor brut")),
    (NaturezaValor.AJUSTE, ("ajuste", "glosa", "estorno", "desconto", "correcao")),
    (NaturezaValor.COMISSAO, ("comiss", "taxa", "tarifa")),
    (NaturezaValor.AUTORIZADO, ("autoriz", "aprovad", "liberad")),
    (NaturezaValor.RECEBIMENTO, ("receb", "repasse", "pagamento", "pago", "credito", "liquid")),
    (NaturezaValor.COBRADO, ("cobr", "fatur", "venda", "servico", "atendimento", "valor total")),
]


def normalize_status(value: Any) -> StatusAtendimento:
    text = normalize_text(value)
    if not text:
        return StatusAtendimento.DESCONHECIDO
    if text == "ok":
        return StatusAtendimento.REALIZADO
    for status, keywords in _STATUS_KEYWORDS:
        if any(k in text for k in keywords):
            return status
    return StatusAtendimento.DESCONHECIDO


def normalize_natureza(value: Any) -> NaturezaValor | None:
    """Interpreta a natureza do valor. ``None`` quando não reconhecida."""
    text = normalize_text(value)
    if not text:
        return None
    upper = text.upper().replace(" ", "_")
    if upper in NaturezaValor.__members__:
        return NaturezaValor[upper]
    for natureza, keywords in _NATUREZA_KEYWORDS:
        if any(k in text for k in keywords):
            return natureza
    return NaturezaValor.OUTRO
