"""Dados FICTÍCIOS para demonstração e testes.

Todos os nomes de pacientes, tutores e veterinários abaixo são inventados.
Os nomes de colunas também são inventados — servem só para exercitar o
mapeamento manual; NÃO representam o layout real do SimplesVet ou da Petlove.

Cenários cobertos (auditoria operacional):
- atendimento presente nos dois sistemas;
- atendimento ausente na Petlove / ausente no SimplesVet;
- valor diferente;
- nome escrito de maneira diferente (acentos, abreviações, grafia);
- data com 1 dia de diferença;
- possível duplicidade;
- cancelamento (status divergente e cancelado sem contraparte);
- dois pacientes do mesmo tutor no mesmo dia (teste da regra 1:1);
- correspondência incerta (exige revisão humana).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

from babydog_audit.importers.mapping import ColumnMapping, apply_mapping
from babydog_audit.importers.profiles import PROFILES, ProfileKey
from babydog_audit.importers.readers import read_path

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "sample_data"
TITLE = "RELATÓRIO FICTÍCIO — DADOS DE DEMONSTRAÇÃO (Baby Dog Audit)"

# (código, data, paciente, tutor, veterinário, serviço, valor, situação)
_SV_ATENDIMENTOS = [
    (
        "SV-1001",
        date(2026, 11, 3),
        "Thor",
        "Mariana Albuquerque",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1002",
        date(2026, 11, 3),
        "Pipoca",
        "Ricardo Menezes",
        "Dr. Caio Fontes",
        "Vacina V10",
        "R$ 120,00",
        "Realizado",
    ),
    (
        "SV-1003",
        date(2026, 11, 4),
        "Amora",
        "Juliana Castro",
        "Dra. Helena Prado",
        "Hemograma completo",
        "R$ 95,00",
        "Realizado",
    ),
    (
        "SV-1004",
        date(2026, 11, 5),
        "Paçoca",
        "Fernanda Ribeiro",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1005",
        date(2026, 11, 6),
        "Bidu",
        "Roberto Tavares",
        "Dra. Helena Prado",
        "Ultrassonografia abdominal",
        "R$ 250,00",
        "Realizado",
    ),
    ("SV-1006", date(2026, 11, 7), "Mel", "Patrícia Nogueira", "Dra. Helena Prado", "Retorno", "R$ 0,00", "Realizado"),
    ("SV-1007", date(2026, 11, 10), "Fred", "Gustavo Lins", "Dr. Caio Fontes", "Castração", "R$ 650,00", "Realizado"),
    (
        "SV-1008",
        date(2026, 11, 11),
        "Nina",
        "Camila Duarte",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1009",
        date(2026, 11, 12),
        "Zeca",
        "André Moura",
        "Dr. Caio Fontes",
        "Vacina antirrábica",
        "R$ 80,00",
        "Realizado",
    ),
    (
        "SV-1010",
        date(2026, 11, 13),
        "Luna",
        "Beatriz Sampaio",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1011",
        date(2026, 11, 13),
        "Lua",
        "Beatriz Sampaio",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1012",
        date(2026, 11, 14),
        "Pretinha",
        "Sílvia Ramos",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1013",
        date(2026, 11, 17),
        "Bob",
        "Sérgio Antunes",
        "Dr. Caio Fontes",
        "Raio-X tórax",
        "R$ 200,00",
        "Realizado",
    ),
    (
        "SV-1014",
        date(2026, 11, 18),
        "Kiara",
        "Larissa Freitas",
        "Dra. Helena Prado",
        "Hemograma completo",
        "R$ 95,00",
        "Realizado",
    ),
    (
        "SV-1015",
        date(2026, 11, 19),
        "Tobias",
        "José Antônio Pereira",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1016",
        date(2026, 11, 20),
        "Floquinho",
        "Cláudia Martins",
        "Dra. Helena Prado",
        "Consulta dermatológica",
        "R$ 220,00",
        "Realizado",
    ),
    (
        "SV-1017",
        date(2026, 11, 21),
        "Max",
        "Eduardo Rocha",
        "Dr. Caio Fontes",
        "Cirurgia ortopédica",
        "R$ 1.850,00",
        "Realizado",
    ),
    (
        "SV-1018",
        date(2026, 11, 24),
        "Belinha",
        "Renata Lopes",
        "Dra. Helena Prado",
        "Ultrassonografia abdominal",
        "R$ 250,00",
        "Realizado",
    ),
    (
        "SV-1019",
        date(2026, 11, 25),
        "Simba",
        "Marcos Vieira",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1020",
        date(2026, 11, 26),
        "Princesa",
        "Aline Cardoso",
        "Dra. Helena Prado",
        "Exame de fezes",
        "R$ 60,00",
        "Realizado",
    ),
    (
        "SV-1021",
        date(2026, 11, 27),
        "Rex",
        "Paulo Medeiros",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1022",
        date(2026, 11, 27),
        "Rex",
        "Paulo Medeiros",
        "Dr. Caio Fontes",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    (
        "SV-1023",
        date(2026, 11, 28),
        "Chico",
        "Daniela Freire",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Cancelado",
    ),
    ("SV-1024", date(2026, 11, 28), "Fiona", "Otávio Brandão", "Dr. Caio Fontes", "Retorno", "R$ 0,00", "Cancelado"),
]

# (data, pet, tutor, veterinário, procedimento, valor, status, guia)
_PL_HISTORICO = [
    (
        date(2026, 11, 3),
        "Thor",
        "Mariana Albuquerque",
        "Helena Prado",
        "Consulta clínica",
        180.00,
        "Concluído",
        "G-501",
    ),
    (date(2026, 11, 3), "Pipoca", "Ricardo Menezes", "Caio Fontes", "Vacinação V10", 120.00, "Concluído", "G-502"),
    (date(2026, 11, 4), "Amora", "Juliana Castro", "Helena Prado", "Hemograma completo", 95.00, "Concluído", "G-503"),
    (date(2026, 11, 5), "Pacoca", "Fernanda Ribeiro", "Caio Fontes", "Consulta clínica", 180.00, "Concluído", "G-504"),
    (
        date(2026, 11, 6),
        "Bidu",
        "Roberto Tavares",
        "Helena Prado",
        "Ultrassonografia abdominal",
        250.00,
        "Concluído",
        "G-505",
    ),
    (date(2026, 11, 7), "Mel", "Patricia Nogueira", "Helena Prado", "Retorno", 0.00, "Concluído", "G-506"),
    (date(2026, 11, 10), "Fred", "Gustavo Lins", "Caio Fontes", "Castração", 650.00, "Concluído", "G-507"),
    (date(2026, 11, 12), "Nina", "Camila Duarte", "Helena Prado", "Consulta clínica", 180.00, "Concluído", "G-508"),
    (date(2026, 11, 12), "Zeca", "Andre Moura", "Caio Fontes", "Vacina antirrábica", 80.00, "Concluído", "G-509"),
    (date(2026, 11, 13), "Luna", "Beatriz Sampaio", "Helena Prado", "Consulta clínica", 180.00, "Concluído", "G-510"),
    (date(2026, 11, 13), "Lua", "Beatriz Sampaio", "Helena Prado", "Consulta clínica", 180.00, "Concluído", "G-511"),
    (date(2026, 11, 14), "Preta", "Silvia Gomes", "Helena Prado", "Consulta", 160.00, "Concluído", "G-512"),
    (date(2026, 11, 17), "Bob", "Sergio Antunes", "Caio Fontes", "Raio-X tórax", 200.00, "Concluído", "G-513"),
    (date(2026, 11, 18), "Kiara", "Larissa Freitas", "Helena Prado", "Hemograma completo", 95.00, "Concluído", "G-514"),
    (
        date(2026, 11, 19),
        "Tobyas",
        "Jose Antonio Pereira",
        "Caio Fontes",
        "Consulta clínica",
        180.00,
        "Concluído",
        "G-515",
    ),
    (
        date(2026, 11, 20),
        "Floquinho",
        "Claudia M. Martins",
        "Helena Prado",
        "Consulta dermatológica",
        220.00,
        "Concluído",
        "G-516",
    ),
    (date(2026, 11, 21), "Max", "Eduardo Rocha", "Caio Fontes", "Cirurgia ortopédica", 1500.00, "Concluído", "G-517"),
    (
        date(2026, 11, 24),
        "Belinha",
        "Renata Lopes",
        "Helena Prado",
        "Ultrassonografia abdominal",
        230.00,
        "Concluído",
        "G-518",
    ),
    (date(2026, 11, 26), "Duque", "Henrique Barros", "Caio Fontes", "Consulta clínica", 180.00, "Concluído", "G-519"),
    (date(2026, 11, 27), "Lola", "Vanessa Teixeira", "Helena Prado", "Vacinação V10", 120.00, "Concluído", "G-520"),
    (date(2026, 11, 27), "Rex", "Paulo Medeiros", "Caio Fontes", "Consulta clínica", 180.00, "Concluído", "G-521"),
    (date(2026, 11, 28), "Chico", "Daniela Freire", "Helena Prado", "Consulta clínica", 180.00, "Concluído", "G-522"),
]

# (data ISO, descrição, cliente, paciente, valor, categoria)
_SV_FINANCEIRO = [
    ("2026-11-03", "Recebimento Petlove - consulta", "Mariana Albuquerque", "Thor", "162.00", "Recebimento"),
    ("2026-11-03", "Comissão Petlove", "Mariana Albuquerque", "Thor", "18.00", "Comissão"),
    ("2026-11-03", "Recebimento Petlove - vacina", "Ricardo Menezes", "Pipoca", "108.00", "Recebimento"),
    ("2026-11-11", "Recebimento Petlove - consulta", "Camila Duarte", "Nina", "162.00", "Recebimento"),
    ("2026-11-21", "Recebimento Petlove - cirurgia", "Eduardo Rocha", "Max", "1350.00", "Recebimento"),
    ("2026-11-21", "Comissão Petlove", "Eduardo Rocha", "Max", "150.00", "Comissão"),
]

# (data, pet, tutor, serviço, valor, tipo de valor)
_PL_FINANCEIRO = [
    (date(2026, 11, 3), "Thor", "Mariana Albuquerque", "Consulta clínica", 180.00, "Valor autorizado"),
    (date(2026, 11, 3), "Thor", "Mariana Albuquerque", "Consulta clínica", 162.00, "Repasse"),
    (date(2026, 11, 3), "Thor", "Mariana Albuquerque", "Consulta clínica", 18.00, "Comissão"),
    (date(2026, 11, 3), "Pipoca", "Ricardo Menezes", "Vacinação V10", 120.00, "Valor autorizado"),
    (date(2026, 11, 3), "Pipoca", "Ricardo Menezes", "Vacinação V10", 108.00, "Repasse"),
    (date(2026, 11, 6), "Bidu", "Roberto Tavares", "Ultrassonografia abdominal", 225.00, "Repasse"),
    (date(2026, 11, 21), "Max", "Eduardo Rocha", "Cirurgia ortopédica", 1500.00, "Repasse"),
    (date(2026, 11, 21), "Max", "Eduardo Rocha", "Cirurgia ortopédica", 150.00, "Comissão"),
    (date(2026, 11, 21), "Max", "Eduardo Rocha", "Cirurgia ortopédica", -50.00, "Ajuste"),
]


@dataclass(frozen=True)
class DemoFile:
    filename: str
    profile: ProfileKey
    mapping: ColumnMapping
    header_row: int = 0


DEMO_FILES: dict[ProfileKey, DemoFile] = {
    ProfileKey.SV_ATENDIMENTOS: DemoFile(
        "FICTICIO_simplesvet_atendimentos.csv",
        ProfileKey.SV_ATENDIMENTOS,
        ColumnMapping(
            columns={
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
        ),
    ),
    ProfileKey.PL_HISTORICO: DemoFile(
        "FICTICIO_petlove_historico.xlsx",
        ProfileKey.PL_HISTORICO,
        ColumnMapping(
            columns={
                "data": "Data Atendimento",
                "paciente": "Nome do Pet",
                "tutor": "Tutor",
                "veterinario": "Médico Veterinário",
                "procedimento": "Procedimento",
                "valor": "Valor (R$)",
                "status": "Status",
                "id_externo": "Guia",
            },
        ),
        header_row=1,
    ),
    ProfileKey.SV_FINANCEIRO: DemoFile(
        "FICTICIO_simplesvet_financeiro.csv",
        ProfileKey.SV_FINANCEIRO,
        ColumnMapping(
            columns={
                "data": "data_lancamento",
                "procedimento": "descricao",
                "tutor": "cliente",
                "paciente": "paciente",
                "valor": "valor",
                "natureza_valor": "categoria",
            },
            date_format="%Y-%m-%d",
        ),
    ),
    ProfileKey.PL_FINANCEIRO: DemoFile(
        "FICTICIO_petlove_financeiro.xlsx",
        ProfileKey.PL_FINANCEIRO,
        ColumnMapping(
            columns={
                "data": "Data",
                "paciente": "Pet",
                "tutor": "Tutor",
                "procedimento": "Serviço",
                "valor": "Valor",
                "natureza_valor": "Tipo de valor",
            },
        ),
        header_row=1,
    ),
}


def generate_sample_files(directory: Path = SAMPLE_DIR) -> list[Path]:
    """Gera (ou regera) os 4 arquivos fictícios. Saída determinística."""
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    # SimplesVet atendimentos: CSV ';', UTF-8 com BOM, datas DD/MM/AAAA, valores "R$ 1.234,56"
    sv = pd.DataFrame(
        [(c, d.strftime("%d/%m/%Y"), p, t, v, s, val, st) for c, d, p, t, v, s, val, st in _SV_ATENDIMENTOS],
        columns=["Código", "Data", "Animal", "Responsável", "Profissional", "Serviço", "Valor", "Situação"],
    )
    path = directory / DEMO_FILES[ProfileKey.SV_ATENDIMENTOS].filename
    sv.to_csv(path, sep=";", index=False, encoding="utf-8-sig")
    paths.append(path)

    # SimplesVet financeiro: CSV ',', datas ISO, valores com ponto decimal
    svf = pd.DataFrame(
        _SV_FINANCEIRO, columns=["data_lancamento", "descricao", "cliente", "paciente", "valor", "categoria"]
    )
    path = directory / DEMO_FILES[ProfileKey.SV_FINANCEIRO].filename
    svf.to_csv(path, sep=",", index=False, encoding="utf-8")
    paths.append(path)

    # Petlove: XLSX com uma linha de título antes do cabeçalho, datas reais do Excel
    paths.append(
        _write_xlsx(
            directory / DEMO_FILES[ProfileKey.PL_HISTORICO].filename,
            "Atendimentos",
            [
                "Data Atendimento",
                "Nome do Pet",
                "Tutor",
                "Médico Veterinário",
                "Procedimento",
                "Valor (R$)",
                "Status",
                "Guia",
            ],
            _PL_HISTORICO,
        )
    )
    paths.append(
        _write_xlsx(
            directory / DEMO_FILES[ProfileKey.PL_FINANCEIRO].filename,
            "Financeiro",
            ["Data", "Pet", "Tutor", "Serviço", "Valor", "Tipo de valor"],
            _PL_FINANCEIRO,
        )
    )
    return paths


def _write_xlsx(path: Path, sheet: str, headers: list[str], rows: list[tuple]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append([TITLE])
    ws.append(headers)
    for row in rows:
        ws.append(list(row))
    for cell in ws["A"][2:]:
        cell.number_format = "DD/MM/YYYY"
    wb.properties.title = TITLE
    wb.save(path)
    return path


def load_demo_table(profile: ProfileKey, directory: Path = SAMPLE_DIR):
    """Lê e normaliza um arquivo fictício. Retorna (raw, mapping, normalized)."""
    spec = DEMO_FILES[profile]
    path = directory / spec.filename
    if not path.exists():
        generate_sample_files(directory)
    raw = read_path(path, header_row=spec.header_row)
    normalized = apply_mapping(raw.df, PROFILES[profile], spec.mapping, header_row=spec.header_row)
    return raw, spec.mapping, normalized


def load_demo_into_db(db, directory: Path = SAMPLE_DIR) -> dict[str, tuple[int, int]]:
    """Importa os 4 arquivos fictícios no banco (marcados como fictícios)."""
    ids: dict[ProfileKey, int] = {}
    for profile in DEMO_FILES:
        raw, mapping, normalized = load_demo_table(profile, directory)
        ids[profile] = db.save_import(raw, profile, mapping, normalized, ficticio=True)
    return {
        "OPERACIONAL": (ids[ProfileKey.SV_ATENDIMENTOS], ids[ProfileKey.PL_HISTORICO]),
        "FINANCEIRA": (ids[ProfileKey.SV_FINANCEIRO], ids[ProfileKey.PL_FINANCEIRO]),
    }


def is_fictitious_filename(filename: str) -> bool:
    return Path(filename).name.upper().startswith("FICTICIO_")
