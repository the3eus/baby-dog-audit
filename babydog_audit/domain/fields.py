"""Campos canônicos do modelo interno.

Importante: estes são os campos DO NOSSO MODELO, não nomes de colunas dos
arquivos do SimplesVet ou da Petlove. Como os arquivos reais ainda não foram
disponibilizados, o usuário associa manualmente cada coluna do arquivo a um
destes campos. Os ``sinonimos`` servem apenas para *sugerir* uma associação,
que sempre precisa ser confirmada na interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

FieldKind = Literal["texto", "data", "valor", "status", "natureza", "id"]


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: FieldKind
    descricao: str
    sinonimos: tuple[str, ...] = field(default_factory=tuple)


CANONICAL_FIELDS: dict[str, FieldSpec] = {
    f.key: f
    for f in (
        FieldSpec(
            "paciente",
            "Nome do paciente",
            "texto",
            "Nome do animal atendido.",
            ("paciente", "pet", "animal", "nome do pet", "nome do animal", "nome paciente", "beneficiario"),
        ),
        FieldSpec(
            "tutor",
            "Nome do tutor",
            "texto",
            "Responsável pelo animal (cliente).",
            (
                "tutor",
                "responsavel",
                "cliente",
                "proprietario",
                "dono",
                "nome do tutor",
                "titular",
                "titular do plano",
                "nome do cliente",
            ),
        ),
        FieldSpec(
            "data",
            "Data",
            "data",
            "Data do atendimento ou do lançamento.",
            (
                "data",
                "data atendimento",
                "data do atendimento",
                "dt",
                "data lancamento",
                "data servico",
                "data da venda",
                "data e hora da venda",
                "data e horario da venda",
                "data hora",
            ),
        ),
        FieldSpec(
            "veterinario",
            "Veterinário",
            "texto",
            "Profissional responsável pelo atendimento.",
            (
                "veterinario",
                "medico veterinario",
                "profissional",
                "medico",
                "vet",
                "responsavel tecnico",
                "usuario comissionado",
            ),
        ),
        FieldSpec(
            "procedimento",
            "Procedimento / serviço",
            "texto",
            "Serviço, procedimento ou descrição do lançamento.",
            ("procedimento", "servico", "descricao", "item", "produto servico", "exame", "produto ou servico", "itens"),
        ),
        FieldSpec(
            "valor",
            "Valor (R$)",
            "valor",
            "Valor monetário do atendimento ou lançamento.",
            (
                "valor",
                "valor total",
                "total",
                "preco",
                "valor r",
                "vlr",
                "valor liquido",
                "valor de repasse",
                "valor do repasse",
                "valor repasse",
                "repasse",
            ),
        ),
        FieldSpec(
            "coparticipacao",
            "Coparticipação (R$)",
            "valor",
            "Parte paga pelo tutor, quando o arquivo a mostra em coluna separada. Evita apontar como erro "
            "uma diferença que é só a divisão entre repasse e coparticipação.",
            (
                "coparticipacao",
                "co participacao",
                "valor coparticipacao",
                "valor da coparticipacao",
                "valor de coparticipacao",
            ),
        ),
        FieldSpec(
            "status",
            "Status",
            "status",
            "Situação do atendimento (realizado, cancelado...).",
            ("status", "situacao", "estado"),
        ),
        FieldSpec(
            "natureza_valor",
            "Natureza do valor",
            "natureza",
            "Tipo da informação financeira (autorizado, ajuste, comissão, recebimento...). "
            "Pode vir de uma coluna ou ser definida para o arquivo inteiro.",
            ("tipo", "tipo lancamento", "natureza", "categoria", "tipo de valor"),
        ),
        FieldSpec(
            "id_externo",
            "Código do registro",
            "id",
            "Identificador do registro no sistema de origem (se existir).",
            ("codigo", "id", "numero", "n atendimento", "protocolo", "guia", "codigo da venda"),
        ),
    )
}

OPERATIONAL_FIELDS = (
    "paciente",
    "tutor",
    "data",
    "veterinario",
    "procedimento",
    "valor",
    "coparticipacao",
    "status",
    "id_externo",
)
