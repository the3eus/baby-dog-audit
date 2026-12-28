"""Perfis de importação.

Cada perfil define QUAIS CAMPOS do nosso modelo são necessários, recomendados
ou opcionais para aquele tipo de relatório — nunca os nomes das colunas do
arquivo (esses ainda são desconhecidos e são associados manualmente).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from babydog_audit.domain.enums import AuditType, Source


class ProfileKey(StrEnum):
    SV_ATENDIMENTOS = "SV_ATENDIMENTOS"
    SV_FINANCEIRO = "SV_FINANCEIRO"
    PL_HISTORICO = "PL_HISTORICO"
    PL_FINANCEIRO = "PL_FINANCEIRO"


@dataclass(frozen=True)
class ImportProfile:
    key: ProfileKey
    label: str
    source: Source
    audit_type: AuditType
    obrigatorios: tuple[str, ...]
    recomendados: tuple[str, ...]
    opcionais: tuple[str, ...]
    # Explica por que cada campo importa (mostrado quando estiver faltando).
    motivos: dict[str, str] = field(default_factory=dict)

    @property
    def all_fields(self) -> tuple[str, ...]:
        return self.obrigatorios + self.recomendados + self.opcionais


_MOTIVOS_OPERACIONAIS = {
    "paciente": "É o principal identificador do atendimento; sem ele não há como conciliar.",
    "data": "Limita a busca de correspondências a atendimentos do mesmo período (tolerância de datas).",
    "tutor": "Evita confundir pacientes com o mesmo nome. Sem tutor, nenhuma correspondência pode ser considerada 'forte'.",
    "procedimento": "Diferencia atendimentos diferentes do mesmo paciente no mesmo dia.",
    "veterinario": "Ajuda a confirmar a correspondência quando os nomes estão escritos de forma diferente.",
    "valor": "Necessário para identificar valores divergentes entre os sistemas.",
    "status": "Necessário para identificar cancelamentos registrados em apenas um dos sistemas.",
    "id_externo": "Ajuda a detectar registros duplicados no mesmo arquivo.",
}

_MOTIVOS_FINANCEIROS = {
    **_MOTIVOS_OPERACIONAIS,
    "valor": "A auditoria financeira compara valores; sem eles não há o que conferir.",
    "natureza_valor": (
        "Indica se o valor é autorizado, ajuste, comissão, recebimento etc. "
        "Valores de naturezas diferentes não são comparados entre si. "
        "Se o arquivo inteiro tiver uma única natureza, defina-a manualmente."
    ),
}

PROFILES: dict[ProfileKey, ImportProfile] = {
    ProfileKey.SV_ATENDIMENTOS: ImportProfile(
        key=ProfileKey.SV_ATENDIMENTOS,
        label="SimplesVet — atendimentos",
        source=Source.SIMPLESVET,
        audit_type=AuditType.OPERACIONAL,
        obrigatorios=("paciente", "data"),
        recomendados=("tutor", "procedimento", "veterinario", "valor", "status"),
        opcionais=("coparticipacao", "id_externo"),
        motivos=_MOTIVOS_OPERACIONAIS,
    ),
    ProfileKey.SV_FINANCEIRO: ImportProfile(
        key=ProfileKey.SV_FINANCEIRO,
        label="SimplesVet — lançamentos financeiros",
        source=Source.SIMPLESVET,
        audit_type=AuditType.FINANCEIRA,
        obrigatorios=("data", "valor", "natureza_valor"),
        recomendados=("paciente", "tutor", "procedimento"),
        opcionais=("coparticipacao", "veterinario", "status", "id_externo"),
        motivos=_MOTIVOS_FINANCEIROS,
    ),
    ProfileKey.PL_HISTORICO: ImportProfile(
        key=ProfileKey.PL_HISTORICO,
        label="Petlove — histórico de atendimentos",
        source=Source.PETLOVE,
        audit_type=AuditType.OPERACIONAL,
        obrigatorios=("paciente", "data"),
        recomendados=("tutor", "procedimento", "veterinario", "valor", "status"),
        opcionais=("coparticipacao", "id_externo"),
        motivos=_MOTIVOS_OPERACIONAIS,
    ),
    ProfileKey.PL_FINANCEIRO: ImportProfile(
        key=ProfileKey.PL_FINANCEIRO,
        label="Petlove — relatório financeiro",
        source=Source.PETLOVE,
        audit_type=AuditType.FINANCEIRA,
        obrigatorios=("data", "valor", "natureza_valor"),
        recomendados=("paciente", "tutor", "procedimento"),
        opcionais=("coparticipacao", "veterinario", "status", "id_externo"),
        motivos=_MOTIVOS_FINANCEIROS,
    ),
}


def profiles_for(source: Source | None = None, audit_type: AuditType | None = None) -> list[ImportProfile]:
    return [
        p
        for p in PROFILES.values()
        if (source is None or p.source == source) and (audit_type is None or p.audit_type == audit_type)
    ]
