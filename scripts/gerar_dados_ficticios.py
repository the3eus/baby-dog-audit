"""Gera os arquivos FICTÍCIOS de demonstração em sample_data/.

Uso:  python scripts/gerar_dados_ficticios.py

Os PDFs precisam do reportlab, que só é usado aqui (o sistema não depende dele):
    pip install reportlab
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from babydog_audit.demo import (
    _PL_FINANCEIRO,
    _PL_HISTORICO,
    _SV_ATENDIMENTOS,
    _SV_FINANCEIRO,
    SAMPLE_DIR,
    generate_sample_files,
)
from babydog_audit.normalization.money import format_brl, parse_brl

FICTICIO = "DOCUMENTO FICTÍCIO - dados inventados para demonstração do Baby Dog Audit"

# Casos que só existem nos PDFs.
# (código, data, paciente, tutor, veterinário, serviço, valor, situação)
_SV_EXTRA = [
    # Paciente do plano sem o lançamento na Petlove: divergência, e não "provável particular"
    (
        "SV-1025",
        date(2026, 11, 25),
        "Thor",
        "Mariana Albuquerque",
        "Dra. Helena Prado",
        "Hemograma completo",
        "R$ 95,00",
        "Realizado",
    ),
    # Dezembro: a Petlove ainda não tem relatório deste período
    (
        "SV-1026",
        date(2026, 12, 2),
        "Mel",
        "Patrícia Nogueira",
        "Dra. Helena Prado",
        "Consulta clínica",
        "R$ 180,00",
        "Realizado",
    ),
    ("SV-1027", date(2026, 12, 4), "Pipoca", "Ricardo Menezes", "Dr. Caio Fontes", "Retorno", "R$ 0,00", "Realizado"),
]
# Repasse + coparticipação = valor cobrado no SimplesVet (não é divergência): guia -> (repasse, coparticipação)
_COPARTICIPACAO = {"G-516": (190.00, 30.00)}
# O hemograma da Amora aparece no histórico e também no extrato de glosa: guia -> motivo
_GLOSAS = {"G-503": "Laudo não anexado"}


def _money(value: object) -> str:
    return format_brl(parse_brl(value))


def _sum(values: list[str]) -> str:
    return format_brl(sum((parse_brl(v) for v in values), Decimal(0)))


def _between(rows: list[tuple], start: date, end: date, day: int) -> list[tuple]:
    return [r for r in sorted(rows, key=lambda r: r[day]) if start <= r[day] <= end]


def _br(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def generate_pdfs(directory: Path = SAMPLE_DIR) -> list[Path]:
    paths = []
    sv_headers = ["Código", "Data", "Animal", "Responsável", "Profissional", "Serviço", "Valor", "Situação"]
    sv_rows = _SV_ATENDIMENTOS + _SV_EXTRA
    sv_periods = [
        (date(2026, 11, 1), date(2026, 11, 15)),
        (date(2026, 11, 10), date(2026, 11, 30)),
        (date(2026, 11, 25), date(2026, 12, 5)),
    ]
    for n, (start, end) in enumerate(sv_periods, 1):
        rows = [(c, _br(d), *rest) for c, d, *rest in _between(sv_rows, start, end, 1)]
        paths.append(
            _pdf(
                directory / f"FICTICIO_simplesvet_atendimentos_{n}.pdf",
                "Atendimentos da clínica (exemplo)",
                f"Período: {_br(start)} a {_br(end)}",
                sv_headers,
                rows,
                value=6,
                ruled=True,
            )
        )

    fin = [
        (_br(date.fromisoformat(d)), desc, client, pet, _money(v), kind)
        for d, desc, client, pet, v, kind in _SV_FINANCEIRO
    ]
    paths.append(
        _pdf(
            directory / "FICTICIO_simplesvet_financeiro.pdf",
            "Lançamentos financeiros (exemplo)",
            "Período: 01/11/2026 a 30/11/2026",
            ["Lançamento", "Descrição", "Cliente", "Animal", "Valor", "Categoria"],
            fin,
            value=4,
            ruled=True,
        )
    )

    pl_headers = [
        "Guia",
        "Data Atendimento",
        "Nome do Pet",
        "Tutor",
        "Veterinário",
        "Procedimento",
        "Valor (R$)",
        "Coparticipação (R$)",
        "Status",
    ]
    for n, (start, end) in enumerate(
        [(date(2026, 11, 1), date(2026, 11, 18)), (date(2026, 11, 14), date(2026, 11, 30))], 1
    ):
        rows = []
        for d, pet, tutor, vet, service, value, status, guide in _between(_PL_HISTORICO, start, end, 0):
            paid, shared = _COPARTICIPACAO.get(guide, (value, 0))
            rows.append((guide, _br(d), pet, tutor, vet, service, _money(paid), _money(shared), status))
        paths.append(
            _pdf(
                directory / f"FICTICIO_petlove_historico_{n}.pdf",
                "Histórico do plano (exemplo)",
                f"Atendimentos de {_br(start)} até {_br(end)}",
                pl_headers,
                rows,
                value=6,
                ruled=False,
            )
        )

    glosas = [
        (guide, _br(d), pet, tutor, service, _money(value), _GLOSAS[guide])
        for d, pet, tutor, _, service, value, _, guide in _PL_HISTORICO
        if guide in _GLOSAS
    ]
    paths.append(
        _pdf(
            directory / "FICTICIO_petlove_glosas.pdf",
            "Atendimentos recusados pelo plano (exemplo)",
            "Período: 01/11/2026 a 30/11/2026",
            ["Guia", "Data Atendimento", "Nome do Pet", "Tutor", "Procedimento", "Valor recusado (R$)", "Motivo"],
            glosas,
            value=5,
            ruled=False,
        )
    )

    pl_fin = [(_br(d), pet, tutor, service, _money(v), kind) for d, pet, tutor, service, v, kind in _PL_FINANCEIRO]
    paths.append(
        _pdf(
            directory / "FICTICIO_petlove_financeiro.pdf",
            "Valores do plano (exemplo)",
            "Período: 01/11/2026 a 30/11/2026",
            ["Data", "Pet", "Tutor", "Serviço", "Valor (R$)", "Tipo de valor"],
            pl_fin,
            value=4,
            ruled=False,
        )
    )
    return paths


def _pdf(
    path: Path, title: str, period: str, headers: list[str], rows: list[tuple], *, value: int, ruled: bool
) -> Path:
    """Relatório simples: com linhas desenhadas (``ruled``) ou só com colunas alinhadas."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    # Poucas linhas por página: a demonstração mostra registros vindos de páginas diferentes.
    per_page = 12
    story = [Paragraph(title, styles["Title"]), Paragraph(period, styles["Normal"]), Spacer(1, 5 * mm)]
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (value, 0), (value, -1), "RIGHT"),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
    ]
    if ruled:
        style += [("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]
    widths = _widths(headers, rows)
    for start in range(0, len(rows), per_page):
        data = [headers, *rows[start : start + per_page]]
        story += [Table(data, colWidths=widths, style=TableStyle(style), hAlign="LEFT"), Spacer(1, 4 * mm)]
        if start + per_page < len(rows):
            story.append(PageBreak())
    story += [
        Paragraph(f"Quantidade de registros: {len(rows)}", styles["Normal"]),
        Paragraph(f"Total geral: {_sum([r[value] for r in rows])}", styles["Normal"]),
    ]

    def marks(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(colors.red)
        canvas.drawString(15 * mm, doc.pagesize[1] - 9 * mm, FICTICIO)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(doc.pagesize[0] - 15 * mm, 8 * mm, f"Página {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(
        str(path),
        pagesize=landscape(A4),
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f"FICTÍCIO: {title}",
        author="Baby Dog Audit (demonstração)",
        invariant=1,
    ).build(story, onFirstPage=marks, onLaterPages=marks)
    return path


def _widths(headers: list[str], rows: list[tuple]) -> list[float]:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return [
        max(stringWidth(str(text), "Helvetica-Bold", 8.5) for text in (header, *(r[i] for r in rows))) + 16
        for i, header in enumerate(headers)
    ]


if __name__ == "__main__":
    for path in generate_sample_files() + generate_pdfs():
        print(f"Gerado: {path}")
