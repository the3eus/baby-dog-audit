"""Leitor de PDF: cada caso gera um PDF em memória e compara as células lidas, uma a uma.

Todos os nomes são inventados.
"""

from __future__ import annotations

import hashlib
import io
import random
import re
import subprocess
import sys
import time
from decimal import Decimal

import pandas as pd
import pytest
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from babydog_audit.importers import pdf_reader
from babydog_audit.importers.pdf.grid import _join_pieces
from babydog_audit.importers.pdf_reader import (
    PdfCorruptedError,
    PdfNoTableError,
    PdfPasswordError,
    PdfScannedError,
    PdfTooLargeError,
    read_pdf,
)
from babydog_audit.importers.readers import (
    FileReadError,
    RawTable,
    file_type_from_name,
    guess_header_row,
    read_table,
)
from babydog_audit.normalization.text import strip_accents
from tests.pdf_factory import Col, Group, Report, Total, scanned_pdf

NAMES = ["Mariana Souza", "João Conceição", "Inês Brandão", "Otávio Sá", "Lívia Nóbrega", "Fábio Magalhães"]
PETS = ["Thor", "Mel", "Paçoca", "Bidu", "Luna", "Zeca"]
SERVICES = ["Consulta", "Vacina V10", "Banho", "Exame de fezes", "Curativo"]
LONG_SERVICE = "Ultrassonografia abdominal com laudo detalhado e imagens"

COLS = [Col("Data", 70), Col("Animal", 70), Col("Tutor", 120), Col("Serviço", 150), Col("Valor", 80, "r")]


def sample_rows(n: int, seed: int = 1) -> list[list[str]]:
    r = random.Random(seed)
    return [
        [f"{1 + i % 28:02d}/11/2026", r.choice(PETS), r.choice(NAMES), r.choice(SERVICES), brl(r.randint(100, 999999))]
        for i in range(n)
    ]


def brl(cents: int) -> str:
    return f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def read(report: Report) -> RawTable:
    """Lê e confere o que vale para todo PDF: contrato do RawTable e nenhum texto perdido."""
    content = report.pdf()
    table = read_table(content, "relatorio.pdf")
    assert table.file_type == "pdf"
    assert table.sha256 == hashlib.sha256(content).hexdigest()
    assert len(table.pdf.row_pages) == len(table.df)
    assert table.df.columns.is_unique
    assert all(isinstance(v, str) for column in table.df.columns for v in table.df[column])
    assert lost_words(report, table.pdf, table.df) == []
    return table


def rows_of(table: RawTable, names: list[str] | None = None) -> list[list[str]]:
    return table.df[names or list(table.df.columns)].values.tolist()


def _words(text: str) -> list[str]:
    return [w for w in (re.sub(r"[\W_]+", "", p) for p in strip_accents(text).lower().split()) if w]


def lost_words(report: Report, info, df: pd.DataFrame | None = None) -> list[str]:
    """Palavras desenhadas no PDF que não aparecem em nenhuma parte do resultado."""
    out = [
        info.context_text,
        *info.skipped_lines,
        *(f"{t.label} {t.amount:.2f} {t.amount:.0f}" for t in info.declared_totals),
    ]
    if df is not None:
        out += [*df.columns, *(v for column in df.columns for v in df[column])]
    found = [w for text in out for w in _words(text)]
    known, joined = set(found), "".join(found)
    drawn = [op[3] for page in report.ops for op in page if op[0] == "text"] + list(report.page_header)
    return sorted({w for text in drawn for w in _words(text) if w not in known and w not in joined})


def totals(table_or_info) -> list[tuple]:
    info = getattr(table_or_info, "pdf", None) or table_or_info
    return [(t.label, t.kind, str(t.amount), t.is_grand_total, t.column) for t in info.declared_totals]


# ---------------------------------------------------------------------------
# Tabelas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rules", ["none", "full", "horizontal", "vertical", "zebra"])
def test_table_with_and_without_borders(rules):
    rows = sample_rows(12)
    report = Report()
    report.text("Relatório de atendimentos", bold=True, size=13)
    report.text("Período: 01/11/2026 a 30/11/2026")
    report.space()
    report.table(COLS, rows, rules=rules)
    table = read(report)
    assert list(table.df.columns) == ["Data", "Animal", "Tutor", "Serviço", "Valor"]
    assert rows_of(table) == rows
    assert table.pdf.strategy == ("tabela" if rules == "full" else "texto")
    assert table.pdf.context_text == "Relatório de atendimentos\nPeríodo: 01/11/2026 a 30/11/2026"
    assert table.pdf.warnings == [] and table.pdf.skipped_lines == []


@pytest.mark.parametrize("rules", ["none", "full"])
@pytest.mark.parametrize("header", ["every", "first"])
def test_several_pages(rules, header):
    rows = sample_rows(120)
    report = Report(
        page_header=["Clínica Exemplo", "Relatório de vendas"],
        page_footer="Impresso em 28/12/2026 10:32   Página {page} de {pages}",
    )
    report.table(COLS, rows, rules=rules, header=header)
    table = read(report)
    assert rows_of(table) == rows
    pages = table.pdf.row_pages
    assert table.pdf.pages == max(pages) >= 3 and pages[0] == 1 and pages == sorted(pages)
    assert table.pdf.skipped_lines == []


@pytest.mark.parametrize("footer", ["{page}/{pages}", "Página {page} de {pages}", "Pág. {page}", "{page}"])
def test_page_numbers_never_become_rows(footer):
    rows = sample_rows(80)
    report = Report(page_footer=footer)
    report.table(COLS, rows)
    assert rows_of(read(report)) == rows


@pytest.mark.parametrize("valign", ["top", "middle", "bottom"])
@pytest.mark.parametrize("rules", ["none", "full", "horizontal", "zebra"])
def test_wrapped_cells_join_the_right_record(valign, rules):
    r = random.Random(4)
    cols = [Col("Data", 64), Col("Tutor", 80), Col("E-mail", 90), Col("Serviço", 110), Col("Valor", 70, "r")]
    rows = [
        [
            f"{1 + i % 28:02d}/11/2026",
            r.choice(["Inês Sá", "Mariana Conceição Albuquerque de Souza"]),
            f"pessoa{i}.contato@exemplo.com.br",
            r.choice([LONG_SERVICE, "Banho", "Vacina V10"]),
            brl(r.randint(100, 99999)),
        ]
        for i in range(60)
    ]
    report = Report(page_footer="Página {page} de {pages}")
    report.table(cols, rows, rules=rules, valign=valign)
    assert rows_of(read(report)) == rows


def test_record_cut_by_the_page_break():
    rows = [
        [
            f"{1 + i % 28:02d}/11/2026",
            PETS[i % 6],
            NAMES[i % 6],
            LONG_SERVICE + " e retorno em quinze dias",
            brl(1000 + i),
        ]
        for i in range(40)
    ]
    report = Report(page_header=["Clínica Exemplo"], page_footer="Página {page} de {pages}")
    report.table(COLS, rows, keep_rows=False)
    table = read(report)
    assert table.pdf.pages > 1
    assert rows_of(table) == rows


def test_brazilian_formats_stay_as_printed():
    cols = [Col("Data", 100), Col("Descrição", 150), Col("Valor", 90, "r"), Col("Desconto", 80, "r"), Col("%", 50, "r")]
    rows = [
        ["03/11/2026 14:30", "Consulta", "R$ 1.234,56", "0,00", "10%"],
        ["04/11/2026 08:05:10", "Estorno de vacinação", "-10,00", "(10,00)", "0%"],
        ["05/11/26", "Ração úmida", "R$ -10,00", "1.000.000,00", "2,5%"],
        ["06/11/2026", "Coleira", "-R$ 10,00", "R$ 0,50", "100%"],
        ["07/11/2026", "Devolução", "10,00-", "-", "0%"],
    ]
    report = Report()
    report.table(cols, rows)
    assert rows_of(read(report)) == rows


def test_odd_line_inside_the_table_goes_to_skipped_lines():
    rows = sample_rows(6)
    report = Report()
    report.table(COLS, rows[:3])
    report.put(report.margin + 200, report.y + 8, "Valores sujeitos a conferência pela administração da clínica")
    report.y += 30
    report.table(COLS, rows[3:], header="none")
    table = read(report)
    assert rows_of(table) == rows
    assert table.pdf.skipped_lines == ["Pág. 1: Valores sujeitos a conferência pela administração da clínica"]
    assert any("1 linha da área da tabela" in w for w in table.pdf.warnings)


# ---------------------------------------------------------------------------
# Títulos do relatório e cabeçalhos de mais de uma linha
# ---------------------------------------------------------------------------


def _plain_pdf(
    above: list[str],
    step: float = 18,
    size: float = 12,
    header: tuple[tuple[str, ...], ...] = (("Data", "Animal", "Tutor", "Serviço", "Valor"),),
) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    page.setFont("Helvetica", size)
    xs, y = (50, 130, 210, 320, 460), 780.0
    for text in above:
        page.drawString(50, y, text)
        y -= step
    body = (
        ("03/11/2026", "Thor", "Maria Souza", "Consulta", "100,00"),
        ("04/11/2026", "Mel", "João Lima", "Vacina V10", "60,50"),
        ("05/11/2026", "Luna", "Inês Reis", "Banho", "45,00"),
    )
    for row in (*header, *body):
        for x, text in zip(xs, row):
            page.drawString(x, y, text)
        y -= step
    page.save()
    return buffer.getvalue()


@pytest.mark.parametrize("step", [12, 14, 18, 24])
@pytest.mark.parametrize(
    "above",
    [
        ["Central de Saúde - lista"],
        ["Relatório"],
        ["Data"],
        ["Relatório de novembro", "Central de Saúde"],
        ["Central de Saúde - lista", "Período: 01/11/2026 a 30/11/2026"],
        ["Relatório", ""],
        ["Relatório do período de 01/11/2026 a 30/11/2026"],
    ],
)
def test_title_right_above_the_header_is_context(above, step):
    table = read_table(_plain_pdf(above, step, size=min(12, step - 2)), "x.pdf")
    assert list(table.df.columns) == ["Data", "Animal", "Tutor", "Serviço", "Valor"]
    assert len(table.df) == 3
    assert table.pdf.context_text.split("\n") == [t for t in above if t]
    assert table.pdf.skipped_lines == [] and table.pdf.warnings == []


@pytest.mark.parametrize("valign", ["top", "middle", "bottom"])
@pytest.mark.parametrize("rules", ["none", "full", "horizontal"])
@pytest.mark.parametrize("bold", [True, False])
def test_two_line_headers(valign, rules, bold):
    cols = [
        Col("Data do atendimento", 62),
        Col("Nome do animal", 60),
        Col("Veterinário responsável", 80),
        Col("Serviço", 120),
        Col("Valor líquido", 50, "r"),
    ]
    rows = [
        [f"{1 + i:02d}/11/2026", PETS[i % 6], NAMES[i % 6].split()[0], SERVICES[i % 5], brl(1000 + 77 * i)]
        for i in range(10)
    ]
    report = Report()
    report.text("Central de Saúde")
    report.table(cols, rows, rules=rules, valign=valign, bold_header=bold)
    table = read(report)
    assert list(table.df.columns) == [c.title for c in cols]
    assert rows_of(table) == rows
    assert table.pdf.context_text == "Central de Saúde"


def test_title_spanning_some_columns_is_not_lost():
    report = Report()
    report.put(262, 60, "Valores (R$)", bold=True)
    report.y = 72
    report.table(
        [Col("Data", 80), Col("Animal", 80), Col("Bruto", 90, "r"), Col("Líquido", 90, "r")],
        [["03/11/2026", "Thor", "100,00", "90,00"], ["04/11/2026", "Mel", "50,00", "45,00"]],
    )
    table = read(report)
    assert list(table.df.columns) == ["Data", "Animal", "Bruto", "Líquido"]
    assert "Valores (R$)" in table.pdf.context_text


# ---------------------------------------------------------------------------
# Grupos, subtotais e totais
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rules", ["none", "full", "zebra"])
@pytest.mark.parametrize(
    ("titles", "column", "values"),
    [
        (["Cliente: Mariana Souza", "Cliente: João Sá"], "Cliente", ["Mariana Souza", "João Sá"]),
        (["Mariana Souza", "João Sá"], "Grupo", ["Mariana Souza", "João Sá"]),
        (["03/11/2026", "04/11/2026"], "Data", ["03/11/2026", "04/11/2026"]),
    ],
)
def test_grouped_report(rules, titles, column, values):
    cols = [Col("Guia", 60), Col("Animal", 80), Col("Serviço", 150), Col("Qtd", 40, "r"), Col("Valor", 80, "r")]
    groups = [
        [["10001", "Thor", "Consulta", "1", "100,00"], ["10002", "Mel", "Vacina V10", "2", "60,50"]],
        [["10003", "Luna", "Banho", "1", "45,00"]],
    ]
    lines: list = []
    for title, rows, (count, amount) in zip(titles, groups, [("3", "160,50"), ("1", "45,00")]):
        lines += [Group(title), *rows, Total(["Subtotal", "", "", count, amount])]
    lines.append(Total(["Total geral", "", "", "4", "205,50"]))
    report = Report()
    report.table(cols, lines, rules=rules)
    table = read(report)
    assert rows_of(table) == [[*row, value] for value, rows in zip(values, groups) for row in rows]
    assert list(table.df.columns) == [*(c.title for c in cols), column]
    assert table.pdf.context_columns == [column]
    assert totals(table) == [
        ("Subtotal", "quantidade", "3", False, "Qtd"),
        ("Subtotal", "valor", "160.50", False, "Valor"),
        ("Subtotal", "quantidade", "1", False, "Qtd"),
        ("Subtotal", "valor", "45.00", False, "Valor"),
        ("Total geral", "quantidade", "4", True, "Qtd"),
        ("Total geral", "valor", "205.50", True, "Valor"),
    ]
    assert table.pdf.skipped_lines == []


def test_group_that_continues_on_the_next_page():
    rows = [[f"{i:05d}", PETS[i % 6], "Consulta", brl(100 + i)] for i in range(90)]
    report = Report(page_footer="Página {page} de {pages}")
    report.table(
        [Col("Guia", 60), Col("Animal", 90), Col("Serviço", 150), Col("Valor", 80, "r")],
        [Group("Cliente: Mariana Souza"), *rows[:70], Group("Cliente: João Sá"), *rows[70:]],
    )
    table = read(report)
    assert rows_of(table) == [[*r, "Mariana Souza" if i < 70 else "João Sá"] for i, r in enumerate(rows)]


def test_same_total_label_for_groups_and_report():
    report = Report()
    rows = [
        Group("Cliente: Mariana Souza"),
        ["03/11/2026", "Thor", "10,00"],
        Total(["Total", "", "10,00"]),
        Group("Cliente: João Sá"),
        ["04/11/2026", "Mel", "20,00"],
        Total(["Total", "", "20,00"]),
        Total(["Total", "", "30,00"]),
    ]
    report.table([Col("Data", 80), Col("Animal", 80), Col("Valor", 80, "r")], rows)
    table = read(report)
    assert len(table.df) == 2
    assert [(t[2], t[3]) for t in totals(table)] == [("10.00", False), ("20.00", False), ("30.00", True)]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Total de registros: 3", [("quantidade", "3", True)]),
        ("3 registros encontrados", [("quantidade", "3", True)]),
        ("Total: 3 atendimentos - R$ 205,50", [("quantidade", "3", True), ("valor", "205.50", True)]),
        ("Valor total: R$ 1.205,50", [("valor", "1205.50", True)]),
        ("TOTAL GERAL R$ 205,50", [("valor", "205.50", True)]),
        ("Subtotal da página: 205,50", [("valor", "205.50", False)]),
    ],
)
def test_total_lines_below_the_table(line, expected):
    rows = sample_rows(3)
    report = Report()
    report.table(COLS, rows)
    report.space(8)
    report.text(line)
    table = read(report)
    assert rows_of(table) == rows
    assert [(t[1], t[2], t[3]) for t in totals(table)] == expected


def test_words_like_total_inside_a_record_do_not_drop_it():
    rows = [
        ["03/11/2026", "Thor", "Mariana Souza", "Ultrassonografia abdominal total", "100,00"],
        ["04/11/2026", "Total", "João Sá", "Plano total", "50,00"],
        ["05/11/2026", "Mel", "Inês Sá", "Banho", "10,00"],
    ]
    cols = [*COLS[:3], Col("Serviço", 110), Col("Valor", 80, "r")]
    for rules in ("none", "full", "zebra"):
        report = Report()
        report.table(cols, rows, rules=rules)
        table = read(report)
        assert rows_of(table) == rows
        assert totals(table) == []


# ---------------------------------------------------------------------------
# Fichas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pieces", "joined"),
    [
        (["contato257", "@exemplo.", "com.br"], "contato257@exemplo.com.br"),
        (["bia.souza59", "5@exemplo.com.br"], "bia.souza595@exemplo.com.br"),
        (["contato", "257@exemplo.com.br"], "contato257@exemplo.com.br"),
        (["ana@exemplo.co", "m.br"], "ana@exemplo.com.br"),
        (["ana@exemplo.com", ".br"], "ana@exemplo.com.br"),
        (["Inês Sá ana82", "@exemplo.com.br"], "Inês Sá ana82@exemplo.com.br"),
        (["Inês", "ana@exemplo.com.br"], "Inês ana@exemplo.com.br"),
        (["Inês", "ana@exemplo.", "com.br"], "Inês ana@exemplo.com.br"),
        (["ana@exemplo.com.br", "retorno"], "ana@exemplo.com.br retorno"),
        (["ana@exemplo.com.br", "bia@exemplo.com.br"], "ana@exemplo.com.br bia@exemplo.com.br"),
        (["(11) 90000-0000", "ana@exemplo.com.br"], "(11) 90000-0000 ana@exemplo.com.br"),
    ],
)
def test_broken_emails_are_joined_and_other_words_are_not(pieces, joined):
    assert _join_pieces(pieces) == joined


def _drawn(
    pages: list[list[tuple[float, float, str, bool]]], rules: list[tuple[float, float, float, float]] = ()
) -> bytes:
    """PDF com cada texto (x, y a partir do topo, texto, negrito) no lugar pedido; ``rules`` valem para todas as páginas."""
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    for page in pages:
        for x0, y0, x1, y1 in rules:
            c.line(x0, A4[1] - y0, x1, A4[1] - y1)
        for x, y, text, bold in page:
            c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
            c.drawString(x, A4[1] - y, text)
        c.showPage()
    c.save()
    return out.getvalue()


@pytest.mark.parametrize("label", ["total", "Total", "total geral", "soma"])
@pytest.mark.parametrize("step", [10.5, 12, 16])
def test_total_right_below_the_last_row_is_not_a_record(label, step):
    xs = (40, 120, 260, 420)
    page = [(x, 60, t, True) for x, t in zip(xs, ("Data", "Cliente", "Serviço", "Valor"))]
    rows = [[f"0{i + 1}/11/2026", "Inês Brandão", "Consulta", f"R$ 1{i}0,00"] for i in range(6)]
    for i, row in enumerate(rows):
        page += [(x, 60 + step * (i + 1), t, False) for x, t in zip(xs, row)]
    page += [(40, 60 + step * 7, label, False), (420, 60 + step * 7, "R$ 750,00", False)]
    table = read_pdf(_drawn([page]), "x.pdf")
    assert rows_of(table) == rows
    assert totals(table) == [(label, "valor", "750.00", True, "Valor")]


def test_wrapped_total_beside_a_wrapped_value_stays_in_the_record():
    # Colunas estreitas: "abdominal" / "total" e "-R$" / "8.137,72" quebram no mesmo registro.
    xs = (40, 120, 300)
    page = [(x, 60, t, True) for x, t in zip(xs, ("Data", "Serviço", "Valor"))]
    expected = []
    for i in range(6):
        y = 80 + 30 * i
        if i % 2:
            page += [
                (40, y, f"0{i + 1}/11/2026", False),
                (120, y, "Ultrassonografia abdominal", False),
                (300, y, "-R$", False),
                (120, y + 11, "total", False),
                (300, y + 11, f"8.13{i},72", False),
            ]
            expected.append([f"0{i + 1}/11/2026", "Ultrassonografia abdominal total", f"-R$ 8.13{i},72"])
        else:
            page += [(x, y, t, False) for x, t in zip(xs, (f"0{i + 1}/11/2026", "Consulta", "R$ 45,00"))]
            expected.append([f"0{i + 1}/11/2026", "Consulta", "R$ 45,00"])
    table = read_pdf(_drawn([page]), "x.pdf")
    assert rows_of(table) == expected
    assert totals(table) == []


def _footer_pages(footers: list[list[tuple[float, str]]]) -> bytes:
    """Duas páginas de registros, cada uma fechada pela linha de total pedida."""
    xs, pages = (40, 120, 260, 420), []
    for p, footer in enumerate(footers):
        page = [(x, 60, t, True) for x, t in zip(xs, ("Data", "Cliente", "Serviço", "Valor"))]
        for i in range(5):
            row = (f"{10 * p + i + 1:02d}/11/2026", "Inês Brandão", "Consulta", "R$ 75,00")
            page += [(x, 76 + 16 * i, t, False) for x, t in zip(xs, row)]
        pages.append(page + [(x, 76 + 16 * 5, t, True) for x, t in footer])
    return _drawn(pages)


def test_table_footer_repeated_on_every_page_counts_once():
    # É assim que o navegador imprime uma tabela com rodapé.
    table = read_pdf(_footer_pages([[(40, "Total"), (420, "R$ 750,00")]] * 2), "x.pdf")
    assert len(table.df) == 10
    assert totals(table) == [("Total", "valor", "750.00", True, "Valor")]


def test_subtotals_that_happen_to_be_equal_are_all_kept():
    footers = [[(40, "Total de Thor"), (420, "R$ 375,00")], [(40, "Total de Mel"), (420, "R$ 375,00")]]
    table = read_pdf(_footer_pages(footers), "x.pdf")
    assert [(t.label, str(t.amount)) for t in table.pdf.declared_totals] == [
        ("Total de Thor", "375.00"),
        ("Total de Mel", "375.00"),
    ]


def test_bordered_record_cut_by_the_page_break_is_one_record():
    # Data e nome no fim da página 1; hora e sobrenome, dentro da grade, no começo da página 2.
    xs, edges = (44, 124, 264, 424), (40, 120, 260, 420, 540)
    header = [(x, 60, t, True) for x, t in zip(xs, ("Data", "Cliente", "Serviço", "Valor"))]
    first = [("01/11/2026", "Otávio Sá", "Banho", "R$ 80,00"), ("02/11/2026", "Lívia Nóbrega", "Consulta", "R$ 180,00")]
    second = [("14:30", "Magalhães", "", ""), ("03/11/2026", "Inês Brandão", "Curativo", "R$ 45,00")]
    pages = [
        header + [(x, 80 + 20 * i, t, False) for i, row in enumerate(rows) for x, t in zip(xs, row) if t]
        for rows in (first, second)
    ]
    rules = [(40, y, 540, y) for y in (48, 68, 88, 108)] + [(x, 48, x, 108) for x in edges]
    table = read_pdf(_drawn(pages, rules), "x.pdf")
    assert rows_of(table) == [
        list(first[0]),
        ["02/11/2026 14:30", "Lívia Nóbrega Magalhães", "Consulta", "R$ 180,00"],
        list(second[1]),
    ]
    assert table.pdf.row_pages == [1, 1, 2]
    assert table.pdf.skipped_lines == []


@pytest.mark.parametrize("rules", ["none", "horizontal", "vertical", "zebra"])
def test_bottom_aligned_cells_with_a_single_wrapped_one(rules):
    rows = sample_rows(9)
    rows[5][3] = "Ultrassonografia abdominal com laudo total"
    report = Report()
    report.table(COLS, rows, rules=rules, valign="bottom")
    assert rows_of(read(report)) == rows


def _form(report: Report, k: int, per_line: int, items: list[list[str]] | None, rules: str = "none") -> dict[str, str]:
    fields = {
        "Paciente": PETS[k % 6],
        "Tutor": NAMES[k % 6],
        "Data": f"{k + 1:02d}/11/2026",
        "Veterinário": "Dr. Caio Reis",
    }
    if items is None:
        fields |= {"Procedimento": "Consulta clínica", "Valor": brl(10000 + k)}
    report.text("Ficha de atendimento", bold=True, size=12)
    report.pairs(list(fields.items()), per_line=per_line)
    if items is not None:
        report.space(4)
        report.table([Col("Item", 200), Col("Qtd", 40, "r"), Col("Preço", 80, "r")], items, rules=rules)
    report.space(16)
    return fields


@pytest.mark.parametrize("per_line", [1, 2])
@pytest.mark.parametrize("count", [1, 6])
def test_forms_without_items(per_line, count):
    report = Report()
    expected = [list(_form(report, k, per_line, None).values()) for k in range(count)]
    table = read(report)
    names = ["Paciente", "Tutor", "Data", "Veterinário", "Procedimento", "Valor"]
    assert rows_of(table, names) == expected
    assert table.pdf.strategy == "ficha"
    assert table.pdf.context_columns == names


@pytest.mark.parametrize("rules", ["none", "full"])
@pytest.mark.parametrize("count", [1, 5])
def test_forms_with_items_repeat_the_fields(rules, count):
    report = Report()
    expected = []
    for k in range(count):
        items = [["Consulta", "1", "100,00"], ["Vacina V10", "2", "60,50"]][: 1 + k % 2]
        fields = _form(report, k, 2, items, rules)
        expected += [[*item, *fields.values()] for item in items]
    table = read(report)
    assert rows_of(table, ["Item", "Qtd", "Preço", "Paciente", "Tutor", "Data", "Veterinário"]) == expected
    assert table.pdf.context_columns == ["Paciente", "Tutor", "Data", "Veterinário"]
    assert table.pdf.strategy == "ficha"


def test_long_value_continues_on_the_next_line():
    report = Report()
    report.pairs(
        [
            ("Paciente", "Thor"),
            ("Data", "03/11/2026"),
            ("Observação", "retorno às 14:30 combinado com o tutor, que pediu"),
        ]
    )
    offset = report.margin + stringWidth("Observação: ", report.bold, report.size)
    report.put(offset, report.y, "contato por telefone no dia anterior")
    report.space(14)
    report.pairs([("Valor", "R$ 180,00")])
    table = read(report)
    assert table.df.iloc[0].to_dict() == {
        "Paciente": "Thor",
        "Data": "03/11/2026",
        "Observação": "retorno às 14:30 combinado com o tutor, que pediu contato por telefone no dia anterior",
        "Valor": "R$ 180,00",
    }


# ---------------------------------------------------------------------------
# Relatório detalhado de vendas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rules", ["none", "full", "horizontal"])
def test_sale_cells_only_on_the_first_item(rules):
    cols = [
        Col("Data e hora", 84),
        Col("Tutor", 100),
        Col("E-mail", 90),
        Col("Animal", 55),
        Col("Item", 130),
        Col("Qtd", 34, "r"),
        Col("Líquido", 64, "r"),
        Col("Total da venda", 70, "r"),
        Col("Situação", 56),
    ]
    rows = []
    for i in range(12):
        rows.append(
            [
                f"{1 + i:02d}/11/2026 10:{10 + i}",
                NAMES[i % 6],
                f"pessoa{i}.longa@exemplo.com.br" if i % 4 else "",
                PETS[i % 6],
                "Consulta",
                "1",
                "100,00",
                "160,00",
                "Baixado",
            ]
        )
        rows.append(["", "", "", "", LONG_SERVICE, "1", "60,00", "", ""])
    report = Report(pagesize=landscape(A4))
    report.table(cols, rows, rules=rules)
    table = read(report)
    names = [c.title for c in cols]
    assert rows_of(table, names) == rows  # como impresso
    filled = ["Data e hora", "Tutor", "E-mail", "Animal", "Situação"]
    assert table.pdf.filled_columns == {n: f"{n} (preenchido)" for n in filled}
    assert table.pdf.context_columns == [f"{n} (preenchido)" for n in filled]
    for n in filled:
        j = names.index(n)
        assert list(table.df[f"{n} (preenchido)"]) == [rows[i - i % 2][j] for i in range(len(rows))]
    assert any("(preenchido)" in w for w in table.pdf.warnings)


def test_ordinary_blanks_are_not_filled():
    rows = sample_rows(10)
    for i in (2, 3, 7):
        rows[i][2] = ""
    rows[5][1] = ""
    report = Report()
    report.table(COLS, rows)
    table = read(report)
    assert rows_of(table) == rows
    assert table.pdf.filled_columns == {} and table.pdf.context_columns == []


def _sales(
    count: int, *, per_line: int, rules: str, header: str = "every", tail: bool = False, grand: bool = True
) -> tuple[Report, list, list]:
    report = Report(page_header=["Vendas - Detalhado"], page_footer="Página {page} de {pages}")
    cols = [
        Col("Produto ou serviço", 180),
        Col("Qtd", 36, "r"),
        Col("Unitário", 70, "r"),
        Col("Desconto", 70, "r"),
        Col("Líquido", 70, "r"),
    ]
    expected, declared, everything = [], [], 0
    for k in range(count):
        fields = [
            ("Venda", str(2000 + k)),
            ("Data", f"{1 + k % 28:02d}/11/2026 09:{10 + k % 50}"),
            ("Tutor", NAMES[k % 6]),
            ("E-mail", f"pessoa{k}@exemplo.com.br"),
            ("Animal", PETS[k % 6]),
        ]
        end = [("Situação", "Baixado"), ("Pagamento", "Cartão de crédito")] if tail else []
        items = [
            ["Consulta", "1", "100,00", "0,00", "100,00"],
            [LONG_SERVICE, "1", "70,00", "10,00", "60,00"],
            ["Banho", "2", "20,00", "0,00", "40,00"],
        ]
        items = items[: 1 + k % 3]
        amount = [10000, 16000, 20000][k % 3]
        report.pairs(fields, per_line=per_line)
        report.space(4)
        report.table(cols, items, rules=rules, header=header)
        report.space(4)
        report.pairs([("Total da venda", f"R$ {brl(amount)}")])
        if end:
            report.pairs(end, per_line=2)
        report.space(12)
        expected += [[*item, *(v for _, v in fields), *(v for _, v in end)] for item in items]
        declared.append((Decimal(amount) / 100, False))
        everything += amount
    if grand:
        report.pairs([("Total geral", f"R$ {brl(everything)}")])
        declared.append((Decimal(everything) / 100, True))
    return report, expected, declared


@pytest.mark.parametrize("rules", ["none", "full", "zebra"])
@pytest.mark.parametrize(("per_line", "tail"), [(1, False), (2, True), (3, False)])
def test_sale_blocks(rules, per_line, tail):
    report, expected, declared = _sales(14, per_line=per_line, rules=rules, tail=tail)
    table = read(report)
    context = ["Venda", "Data", "Tutor", "E-mail", "Animal", *(["Situação", "Pagamento"] if tail else [])]
    assert table.pdf.pages >= 2
    assert rows_of(table, ["Produto ou serviço", "Qtd", "Unitário", "Desconto", "Líquido", *context]) == expected
    assert table.pdf.context_columns == context
    assert [(t.amount, t.is_grand_total) for t in table.pdf.declared_totals] == declared
    assert table.pdf.skipped_lines == []


@pytest.mark.parametrize("header", ["every", "first"])
def test_sale_block_split_across_two_pages(header):
    report = Report(page_header=["Vendas - Detalhado"], page_footer="Página {page} de {pages}")
    cols = [Col("Item", 200), Col("Qtd", 40, "r"), Col("Líquido", 80, "r")]
    items = [[f"Vacina dose {i}", "1", brl(1000 + i)] for i in range(70)]
    expected = []
    for number, chunk in (("501", items[:5]), ("502", items[5:65]), ("503", items[65:])):
        report.pairs([("Venda", number), ("Data", "03/11/2026")], per_line=2)
        report.table(cols, chunk, header=header)
        report.pairs([("Total da venda", "R$ 10,00")])
        report.space(12)
        expected += [[*item, number, "03/11/2026"] for item in chunk]
    table = read(report)
    assert table.pdf.pages == 2
    assert rows_of(table, ["Item", "Qtd", "Líquido", "Venda", "Data"]) == expected
    assert [t.is_grand_total for t in table.pdf.declared_totals] == [False, False, False]


# ---------------------------------------------------------------------------
# Várias tabelas
# ---------------------------------------------------------------------------


def test_uses_the_table_with_the_records_and_warns_about_the_other():
    rows = sample_rows(8)
    report = Report()
    report.text("Resumo por serviço", bold=True)
    report.table(
        [Col("Serviço", 150), Col("Quantidade", 80, "r"), Col("Soma", 80, "r")],
        [["Consulta", "5", "500,00"], ["Banho", "3", "90,00"], Total(["Total", "8", "590,00"])],
    )
    report.space(20)
    report.text("Atendimentos", bold=True)
    report.table(COLS, rows)
    table = read(report)
    assert rows_of(table, [c.title for c in COLS]) == rows
    assert any("Outra tabela" in w and "Serviço | Quantidade | Soma" in w for w in table.pdf.warnings)
    others = [s for s in table.pdf.skipped_lines if "(outra tabela)" in s]
    assert any("Banho" in s and "90,00" in s for s in others)
    assert totals(table) == []


def test_same_header_in_several_tables_is_one_set_of_records():
    rows = sample_rows(9)
    report = Report()
    for k in range(3):
        report.text(f"Unidade: Loja {k + 1}", bold=True)
        report.table(COLS, rows[3 * k : 3 * k + 3], rules="full")
        report.space(20)
    table = read(report)
    assert rows_of(table) == [[*r, f"Loja {1 + i // 3}"] for i, r in enumerate(rows)]
    assert not any("Outra tabela" in w for w in table.pdf.warnings)


# ---------------------------------------------------------------------------
# Leiautes difíceis
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rules", ["none", "full"])
def test_long_names_beside_narrow_columns_and_blank_cells(rules):
    cols = [
        Col("Nº", 40),
        Col("Tutor", 92),
        Col("Qtd", 28, "r"),
        Col("Bruto", 58, "r"),
        Col("Repasse", 58, "r"),
        Col("Obs.", 60),
    ]
    rows = [
        ["1", "Maria Antônia Albuquerque", "1", "9.999,99", "", ""],
        ["2", "", "12", "10,00", "5,00", "ok"],
        ["3", "Zuleica Quintanilha Sá", "", "1.234,00", "", "ver"],
        ["4", "Inês", "3", "10,00", "123.456,78", ""],
        ["5", "Caio Magalhães", "4", "0,99", "", "ok"],
        ["6", "Otávio", "", "77,10", "7,00", ""],
    ]
    report = Report()
    report.table(cols, rows, rules=rules)
    table = read(report)
    assert list(table.df.columns) == [c.title for c in cols]
    assert rows_of(table) == rows


@pytest.mark.parametrize("rules", ["none", "full"])
def test_table_with_a_single_row(rules):
    rows = sample_rows(1)
    report = Report()
    report.table(COLS, rows, rules=rules)
    assert rows_of(read(report)) == rows


@pytest.mark.parametrize("rotate", [90, 270])
def test_rotated_pages(rotate):
    rows = sample_rows(40)
    report = Report(rotate=rotate, page_footer="Página {page} de {pages}")
    report.table(COLS, rows)
    assert rows_of(read(report)) == rows


def test_header_words_close_together():
    cols = [
        Col("Dt. venda", 46),
        Col("Nº guia", 38),
        Col("Vl. bruto", 44, "r"),
        Col("Vl. líq.", 40, "r"),
        Col("Sit.", 40),
    ]
    rows = [
        [f"{i + 1:02d}/11/2026", str(70000 + i), brl(5000 + 313 * i), brl(4000 + 211 * i), "Pago"] for i in range(15)
    ]
    for apart in (False, True):
        report = Report(size=8, words_apart=apart)
        report.table(cols, rows, pad=2)
        table = read(report)
        assert list(table.df.columns) == [c.title for c in cols]
        assert rows_of(table) == rows


def test_generator_that_places_word_by_word():
    rows = sample_rows(60)
    report = Report(words_apart=True, page_header=["Clínica Exemplo"], page_footer="Página {page} de {pages}")
    report.table(COLS, rows)
    assert rows_of(read(report)) == rows


def test_columns_without_cells_are_kept_only_for_pdf():
    cols = [Col("Data", 80), Col("Animal", 80), Col("Autorização", 80), Col("Valor", 80, "r")]
    rows = [
        ["03/11/2026", "Thor", "", "10,00"],
        ["04/11/2026", "Mel", "", "20,00"],
        ["05/11/2026", "Luna", "", "30,00"],
    ]
    for rules in ("none", "full"):
        report = Report()
        report.table(cols, rows, rules=rules)
        table = read(report)
        assert list(table.df.columns) == ["Data", "Animal", "Autorização", "Valor"]
        assert rows_of(table) == rows

    text = "Data;Animal;Autorização;Valor\n03/11/2026;Thor;;10,00\n04/11/2026;Mel;;20,00\n"
    assert list(read_table(text.encode(), "x.csv").df.columns) == ["Data", "Animal", "Valor"]
    buffer = io.BytesIO()
    pd.DataFrame(rows, columns=[c.title for c in cols]).to_excel(buffer, index=False)
    assert list(read_table(buffer.getvalue(), "x.xlsx").df.columns) == ["Data", "Animal", "Valor"]


def test_repeated_column_titles_become_unique():
    report = Report()
    report.table(
        [Col("Data", 80), Col("Valor", 80, "r"), Col("Valor", 80, "r")],
        [["03/11/2026", "1,00", "2,00"], ["04/11/2026", "3,00", "4,00"]],
    )
    table = read(report)
    assert len(set(table.df.columns)) == 3
    assert rows_of(table) == [["03/11/2026", "1,00", "2,00"], ["04/11/2026", "3,00", "4,00"]]


def test_table_without_a_header():
    rows = sample_rows(5)
    report = Report()
    report.table(COLS, rows, header="none")
    table = read(report)
    assert rows_of(table) == rows
    assert list(table.df.columns) == [f"Coluna {i}" for i in range(1, 6)]
    assert any("não tem linha de títulos" in w for w in table.pdf.warnings)


# ---------------------------------------------------------------------------
# Documentos sem registros e erros
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("as_pair", [True, False])
def test_document_with_only_a_total_is_not_a_record(as_pair):
    report = Report()
    report.text("Central de Saúde", bold=True, size=13)
    report.pairs([("Clínica", "Clínica Exemplo"), ("Período", "01/11/2026 a 30/11/2026")])
    if as_pair:
        report.pairs([("Valor aprovado no mês", "R$ 12.345,67")])
    else:
        report.text("Total aprovado no mês R$ 12.345,67")
    with pytest.raises(PdfNoTableError) as error:
        read_table(report.pdf(), "mes.pdf")
    info = error.value.pdf
    assert [(t.kind, t.amount) for t in info.declared_totals] == [("valor", Decimal("12345.67"))]
    assert "Período: 01/11/2026 a 30/11/2026" in info.context_text and "Central de Saúde" in info.context_text
    assert lost_words(report, info) == []
    assert isinstance(error.value, FileReadError) and "apenas totais" in str(error.value)


def test_header_without_rows_and_plain_letter_have_no_records():
    empty = Report()
    empty.text("Relatório de atendimentos")
    empty.table(COLS, [])
    empty.text("Nenhum registro encontrado")
    letter = Report()
    letter.text("Prezados, segue em anexo o comprovante solicitado.")
    letter.text("Atenciosamente, equipe da clínica.")
    for report in (empty, letter):
        with pytest.raises(PdfNoTableError) as error:
            read_table(report.pdf(), "x.pdf")
        assert error.value.pdf.pages == 1
        assert lost_words(report, error.value.pdf) == []


def test_blank_pdf():
    with pytest.raises(PdfNoTableError, match="em branco"):
        read_table(Report().pdf(), "x.pdf")


def _assert_portuguese(message: str) -> None:
    assert not re.search(r"\b(the|object|is this|really|error|file|root|unexpected|invalid)\b", message, re.I), message


@pytest.mark.parametrize("cut", [30, 400, -200])
def test_damaged_pdf(cut):
    report = Report()
    report.table(COLS, sample_rows(30))
    content = report.pdf()[:cut]
    try:
        table = read_table(content, "x.pdf")
    except FileReadError as exc:
        assert isinstance(exc, PdfCorruptedError)
        assert "corrompido" in str(exc)
        _assert_portuguese(str(exc))
    else:  # o final do arquivo não é essencial: se abrir, tem que vir completo
        assert len(table.df) == 30


def test_damaged_pdf_keeps_the_original_error_as_cause():
    with pytest.raises(PdfCorruptedError) as error:
        read_pdf(b"%PDF-1.4\nlixo", "x.pdf")
    assert (
        str(error.value)
        == "Não foi possível abrir o PDF: o arquivo está corrompido ou incompleto. Gere o relatório de novo no sistema."
    )
    assert error.value.__cause__ is not None


def test_file_that_is_not_a_pdf():
    for content in (b"x", b"Data;Valor\n01/01/2026;10,00", b"PK\x03\x04planilha"):
        with pytest.raises(PdfCorruptedError, match="não é um PDF"):
            read_table(content, "arquivo.pdf")
    with pytest.raises(FileReadError, match="vazio"):
        read_table(b"", "arquivo.pdf")


def test_password():
    report = Report(encrypt="segredo")
    report.table(COLS, sample_rows(3))
    with pytest.raises(PdfPasswordError, match="senha"):
        read_table(report.pdf(), "x.pdf")
    open_report = Report(owner_password="dono")  # só restringe edição: abre sem senha
    open_report.table(COLS, sample_rows(3))
    assert rows_of(read(open_report)) == sample_rows(3)


def test_scanned_pdf():
    with pytest.raises(PdfScannedError) as error:
        read_table(scanned_pdf(2), "x.pdf")
    assert "imagem" in str(error.value) and "OCR" in str(error.value)
    _assert_portuguese(str(error.value))


def test_partly_scanned_pdf_names_the_pages():
    rows = sample_rows(5)
    report = Report()
    report.table(COLS, rows)
    for _ in range(2):
        report.new_page()
        report.image(0, 0, *report.pagesize)
    table = read(report)
    assert rows_of(table) == rows
    assert table.pdf.unreadable_pages == [2, 3]
    assert any("Páginas 2, 3" in w and "NÃO foram lidos" in w for w in table.pdf.warnings)


def test_size_limits(monkeypatch):
    report = Report()
    report.table(COLS, sample_rows(150))
    content = report.pdf()
    monkeypatch.setattr(pdf_reader, "MAX_PAGES", 2)
    with pytest.raises(PdfTooLargeError, match="páginas"):
        read_table(content, "x.pdf")
    monkeypatch.setattr(pdf_reader, "MAX_BYTES", 1000)
    with pytest.raises(PdfTooLargeError, match="MB"):
        read_table(content, "x.pdf")


# ---------------------------------------------------------------------------
# Ligação com readers.py
# ---------------------------------------------------------------------------


def test_dispatch_by_extension():
    assert file_type_from_name("Relatório.PDF") == "pdf"
    report = Report()
    report.table(COLS, sample_rows(3))
    assert rows_of(read_table(report.pdf(), "Relatório.PDF")) == sample_rows(3)
    assert guess_header_row(report.pdf(), "Relatório.PDF") == 0


def test_pdf_library_is_loaded_only_when_needed():
    code = (
        "import sys; from babydog_audit.importers.readers import read_table; "
        "read_table(b'a;b\\n1;2\\n', 'x.csv'); print('pdfplumber' in sys.modules)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=str(pdf_reader.__file__).split("babydog_audit")[0],
    )
    assert out.stdout.strip() == "False"


# ---------------------------------------------------------------------------
# Leiautes sorteados e desempenho
# ---------------------------------------------------------------------------


def _random_report(seed: int) -> tuple[Report, list[str], list[list[str]]]:
    r = random.Random(seed)
    size = r.choice([8, 9, 10])
    makers = {
        "Data": (
            lambda: (
                f"{r.randint(1, 28):02d}/{r.randint(1, 12):02d}/2026"
                + r.choice(["", f" {r.randint(8, 19):02d}:{r.randint(10, 59)}"])
            ),
            66,
            "l",
        ),
        "Animal": (lambda: r.choice(PETS), 62, "l"),
        "Nome do tutor": (
            lambda: " ".join(
                r.sample(["Mariana", "João", "Conceição", "Sá", "Albuquerque", "Nóbrega"], r.randint(1, 4))
            ),
            88,
            "l",
        ),
        "Serviço": (lambda: r.choice([*SERVICES, LONG_SERVICE]), 110, "l"),
        "E-mail": (lambda: f"contato{r.randint(1, 999)}@exemplo.com.br", 96, "l"),
        "Qtd": (lambda: str(r.randint(1, 20)), 34, "r"),
        "Código": (lambda: str(r.randint(10000, 99999)), 48, "l"),
        "Valor": (lambda: r.choice(["", "R$ ", "-"]) + brl(r.randint(100, 999999)), 78, "r"),
    }
    names = ["Data", "Valor", *r.sample([n for n in makers if n not in ("Data", "Valor")], r.randint(1, 6))]
    r.shuffle(names)
    optional = {n for n in names if n not in ("Data", "Valor") and r.random() < 0.3}
    rows = [
        ["" if n in optional and r.random() < 0.3 else makers[n][0]() for n in names]
        for _ in range(r.choice([5, 20, 60]))
    ]
    report = Report(
        pagesize=landscape(A4),
        size=size,
        words_apart=r.random() < 0.2,
        page_header=r.choice([[], ["Clínica Exemplo", "Relatório de vendas"]]),
        page_footer=r.choice(["", "Página {page} de {pages}", "Impresso em 28/12/2026 10:32   Página {page}/{pages}"]),
    )
    for title in r.sample(["Relatório", "Central de Saúde - lista", "Vendas do mês"], r.randint(0, 2)):
        report.text(title, after=size * r.choice([0.3, 0.7, 1.2]))
    report.table(
        [Col(n, makers[n][1] * size / 9 * r.uniform(1, 1.2), makers[n][2]) for n in names],
        rows,
        rules=r.choice(["none", "none", "full", "horizontal", "vertical", "zebra"]),
        valign=r.choice(["top", "middle"]),
        header=r.choice(["every", "first"]),
        pad=r.choice([2, 3, 5]),
        bold_header=r.random() < 0.7,
    )
    return report, names, rows


def test_random_layouts():
    """150 leiautes sorteados: todas as células iguais e nenhuma palavra perdida."""
    wrong = []
    for seed in range(150):
        report, names, rows = _random_report(seed)
        table = read(report)
        if list(table.df.columns) != names or rows_of(table) != rows:
            wrong.append(seed)
    assert wrong == []


def test_speed():
    """Cerca de 30 páginas; 100 páginas com 4.000 linhas levam por volta de 10 segundos."""
    rows = sample_rows(1200)
    report = Report(page_footer="Página {page} de {pages}")
    report.table(COLS, rows)
    start = time.perf_counter()
    table = read(report)
    assert time.perf_counter() - start < 20
    assert table.pdf.pages >= 25
    assert rows_of(table) == rows
