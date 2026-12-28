"""PDFs FICTÍCIOS da conferência em massa.

Os arquivos são gerados por ``scripts/gerar_dados_ficticios.py`` e ficam versionados em
``sample_data/``. Nomes, valores, colunas e aparência são inventados: NÃO representam o
layout real do SimplesVet nem da Petlove.
"""

from __future__ import annotations

from pathlib import Path

from babydog_audit.bulk.files import BulkFile, Upload, read_files
from babydog_audit.bulk.layout import LayoutConfig
from babydog_audit.bulk.pipeline import BatchResult, prepare_batch, run_batch
from babydog_audit.demo import SAMPLE_DIR
from babydog_audit.domain.enums import AuditType, Source, StatusAtendimento
from babydog_audit.importers.mapping import ColumnMapping

_OP, _FIN = AuditType.OPERACIONAL, AuditType.FINANCEIRA

# Associação de colunas de cada layout inventado
_SV_ATENDIMENTOS = ColumnMapping(
    {
        "id_externo": "Código",
        "data": "Data",
        "paciente": "Animal",
        "tutor": "Responsável",
        "veterinario": "Profissional",
        "procedimento": "Serviço",
        "valor": "Valor",
        "status": "Situação",
    },
    date_format="%d/%m/%Y",
)
_SV_FINANCEIRO = ColumnMapping(
    {
        "data": "Lançamento",
        "procedimento": "Descrição",
        "tutor": "Cliente",
        "paciente": "Animal",
        "valor": "Valor",
        "natureza_valor": "Categoria",
    },
    date_format="%d/%m/%Y",
)
_PL_HISTORICO = ColumnMapping(
    {
        "id_externo": "Guia",
        "data": "Data Atendimento",
        "paciente": "Nome do Pet",
        "tutor": "Tutor",
        "veterinario": "Veterinário",
        "procedimento": "Procedimento",
        "valor": "Valor (R$)",
        "coparticipacao": "Coparticipação (R$)",
        "status": "Status",
    },
    date_format="%d/%m/%Y",
)
_PL_GLOSA = ColumnMapping(
    {
        "id_externo": "Guia",
        "data": "Data Atendimento",
        "paciente": "Nome do Pet",
        "tutor": "Tutor",
        "procedimento": "Procedimento",
        "valor": "Valor recusado (R$)",
    },
    {"status": StatusAtendimento.GLOSADO.value},
    "%d/%m/%Y",
)
_PL_FINANCEIRO = ColumnMapping(
    {
        "data": "Data",
        "paciente": "Pet",
        "tutor": "Tutor",
        "procedimento": "Serviço",
        "valor": "Valor (R$)",
        "natureza_valor": "Tipo de valor",
    },
    date_format="%d/%m/%Y",
)

DEMO_PDFS: list[tuple[str, Source, AuditType, ColumnMapping]] = [
    ("FICTICIO_simplesvet_atendimentos_1.pdf", Source.SIMPLESVET, _OP, _SV_ATENDIMENTOS),
    ("FICTICIO_simplesvet_atendimentos_2.pdf", Source.SIMPLESVET, _OP, _SV_ATENDIMENTOS),
    ("FICTICIO_simplesvet_atendimentos_3.pdf", Source.SIMPLESVET, _OP, _SV_ATENDIMENTOS),
    ("FICTICIO_simplesvet_financeiro.pdf", Source.SIMPLESVET, _FIN, _SV_FINANCEIRO),
    ("FICTICIO_petlove_historico_1.pdf", Source.PETLOVE, _OP, _PL_HISTORICO),
    ("FICTICIO_petlove_historico_2.pdf", Source.PETLOVE, _OP, _PL_HISTORICO),
    ("FICTICIO_petlove_glosas.pdf", Source.PETLOVE, _OP, _PL_GLOSA),
    ("FICTICIO_petlove_financeiro.pdf", Source.PETLOVE, _FIN, _PL_FINANCEIRO),
]


def demo_uploads(directory: Path = SAMPLE_DIR) -> dict[Source, list[Upload]]:
    uploads: dict[Source, list[Upload]] = {source: [] for source in Source}
    for name, source, _, _ in DEMO_PDFS:
        uploads[source].append((name, (directory / name).read_bytes()))
    return uploads


def demo_layouts(files: list[BulkFile]) -> dict[tuple[Source, str], LayoutConfig]:
    """Layouts da demonstração. Não são gravados: nada fictício entra nos layouts confirmados."""
    specs = {name: (audit_type, mapping) for name, _, audit_type, mapping in DEMO_PDFS}
    return {
        (f.source, f.signature): LayoutConfig.confirm(f.source, f.raw, *specs[f.filename]) for f in files if f.ready
    }


def run_pdf_demo(db, directory: Path = SAMPLE_DIR) -> BatchResult:
    """Lê os PDFs fictícios e executa a conferência em massa completa, como a tela faz."""
    uploads = demo_uploads(directory)
    files = read_files(uploads[Source.SIMPLESVET], uploads[Source.PETLOVE])
    return run_batch(db, prepare_batch(files, demo_layouts(files)), db.load_rules())
