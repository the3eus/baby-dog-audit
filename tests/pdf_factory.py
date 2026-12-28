"""Gera PDFs em memória para os testes do leitor (reportlab, só para testes).

``Report`` é um pequeno motor de relatórios: quebra textos na largura da coluna,
muda de página, repete cabeçalho e desenha (ou não) as linhas da tabela.
Todos os nomes usados nos testes são inventados.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

__all__ = ["A4", "Col", "Group", "Report", "Total", "landscape", "scanned_pdf"]


@dataclass
class Col:
    title: str
    width: float
    align: str = "l"  # l, r, c
    title_align: str | None = None


@dataclass
class Group:
    """Linha de grupo dentro da tabela (texto livre, a partir da margem)."""

    text: str
    bold: bool = True


@dataclass
class Total:
    """Linha de total: células nas posições das colunas."""

    cells: list[str]
    bold: bool = True


@dataclass
class Report:
    pagesize: tuple[float, float] = A4
    margin: float = 36
    font: str = "Helvetica"
    size: float = 9
    page_header: list[str] = field(default_factory=list)
    page_footer: str = ""  # aceita {page} e {pages}
    words_apart: bool = False  # desenha palavra por palavra, sem espaços no PDF
    rotate: int = 0
    encrypt: str | None = None
    owner_password: str | None = None
    title: str = ""

    def __post_init__(self) -> None:
        self.ops: list[list[tuple]] = [[]]
        self.top = 0.0
        self.y = self._start()

    # -- posicionamento ---------------------------------------------------------

    @property
    def bold(self) -> str:
        return {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[self.font]

    def _start(self) -> float:
        return self.margin + self.size + (self.size + 4) * len(self.page_header) + (8 if self.page_header else 0)

    def _limit(self) -> float:
        return self.pagesize[1] - self.margin - (self.size + 8 if self.page_footer else 0)

    def new_page(self) -> None:
        self.ops.append([])
        self.y = self._start()

    def put(
        self, x: float, y: float, text: str, *, bold: bool = False, size: float | None = None, align: str = "l"
    ) -> None:
        """Texto na posição exata (y de cima para baixo, na linha de base)."""
        self.ops[-1].append(("text", x, y, text, self.bold if bold else self.font, size or self.size, align))

    def rule(self, x0: float, y0: float, x1: float, y1: float, width: float = 0.5) -> None:
        self.ops[-1].append(("line", x0, y0, x1, y1, width))

    def fill(self, x: float, y: float, w: float, h: float, gray: float = 0.93) -> None:
        self.ops[-1].append(("fill", x, y, w, h, gray))

    def image(self, x: float, y: float, w: float, h: float) -> None:
        self.ops[-1].append(("image", x, y, w, h))

    # -- blocos -------------------------------------------------------------------

    def text(
        self, text: str, *, bold: bool = False, size: float | None = None, after: float = 5, x: float | None = None
    ) -> None:
        size = size or self.size
        if self.y > self._limit():
            self.new_page()
        self.put(self.margin if x is None else x, self.y, text, bold=bold, size=size)
        self.y += size + after

    def pairs(
        self,
        pairs: list[tuple[str, str]],
        *,
        per_line: int = 1,
        width: float = 170,
        bold_labels: bool = True,
        after: float = 4,
    ) -> None:
        for start in range(0, len(pairs), per_line):
            if self.y > self._limit():
                self.new_page()
            end = 0.0
            for k, (label, value) in enumerate(pairs[start : start + per_line]):
                x = max(self.margin + k * width, end + 12)  # um valor longo empurra o rótulo seguinte
                self.put(x, self.y, f"{label}: ", bold=bold_labels)
                offset = stringWidth(f"{label}: ", self.bold if bold_labels else self.font, self.size)
                self.put(x + offset, self.y, value)
                end = x + offset + stringWidth(value, self.font, self.size)
            self.y += self.size + after

    def space(self, height: float = 10) -> None:
        self.y += height

    def wrap(self, text: str, width: float, font: str | None = None) -> list[str]:
        """Quebra por palavras; e-mails e números maiores que a coluna são cortados no meio."""
        font = font or self.font
        lines: list[str] = []
        for word in text.split(" "):
            if lines and stringWidth(f"{lines[-1]} {word}", font, self.size) <= width:
                lines[-1] += f" {word}"
                continue
            while stringWidth(word, font, self.size) > width and len(word) > 1 and ("@" in word or word[0].isdigit()):
                k = len(word)
                while k > 1 and stringWidth(word[:k], font, self.size) > width:
                    k -= 1
                lines.append(word[:k])
                word = word[k:]
            lines.append(word)
        return lines or [""]

    def table(
        self,
        cols: list[Col],
        rows: list,
        *,
        rules: str = "none",  # none, full, horizontal, vertical, zebra
        valign: str = "top",  # top, middle, bottom
        header: str = "every",  # every (repete por página), first, none
        pad: float = 3,
        leading: float | None = None,
        clip: bool = True,  # False: não quebra; o texto invade a coluna vizinha
        row_gap: float = 0,
        header_rule: bool = False,
        bold_header: bool = True,
        x: float | None = None,
        keep_rows: bool = True,  # False: um registro de várias linhas pode ser cortado pela quebra de página
    ) -> None:
        leading = leading or self.size * 1.2
        left = self.margin if x is None else x
        xs = [left]
        for c in cols:
            xs.append(xs[-1] + c.width)

        def split(cell: str, col: Col, font: str) -> list[str]:
            return self.wrap(cell, col.width - 2 * pad, font) if clip else [cell]

        def draw_row(cells: list[str], *, bold: bool, head: bool = False, shade: bool = False) -> None:
            draw_parts(
                [split(str(c), col, self.bold if bold else self.font) if c else [] for c, col in zip(cells, cols)],
                bold=bold,
                head=head,
                shade=shade,
            )

        def draw_parts(parts: list[list[str]], *, bold: bool = False, head: bool = False, shade: bool = False) -> None:
            count = max([len(p) for p in parts] + [1])
            height = count * leading + 2 * pad + row_gap
            top = self.y - self.size
            if shade:
                self.fill(left, top, xs[-1] - left, height)
            start_y = self.y
            for j, (piece, col) in enumerate(zip(parts, cols)):
                shift = {"top": 0, "middle": (count - len(piece)) / 2, "bottom": count - len(piece)}[valign]
                align = (col.title_align or col.align) if head else col.align
                for k, line in enumerate(piece):
                    y = start_y + pad + (k + shift) * leading
                    px = {"l": xs[j] + pad, "r": xs[j + 1] - pad, "c": (xs[j] + xs[j + 1]) / 2}[align]
                    self.put(px, y, line, bold=bold, align=align)
            if rules in ("full", "horizontal") or (head and header_rule):
                self.rule(left, top + height, xs[-1], top + height)
                if head and rules != "none":
                    self.rule(left, top, xs[-1], top)
            if rules in ("full", "vertical"):
                for px in xs:
                    self.rule(px, top, px, top + height)
            self.y += height

        def height_of(cells: list[str], bold: bool) -> float:
            font = self.bold if bold else self.font
            count = max([len(split(str(c), col, font)) for c, col in zip(cells, cols) if c] + [1])
            return count * leading + 2 * pad + row_gap

        def break_page() -> None:
            self.new_page()
            if rules == "full":
                self.rule(left, self.y - self.size, xs[-1], self.y - self.size)
            if header == "every":
                draw_row(titles, bold=bold_header, head=True)

        titles = [c.title for c in cols]
        if header != "none":
            if self.y - self.size + height_of(titles, bold_header) > self._limit():
                self.new_page()
            draw_row(titles, bold=bold_header, head=True)
        for n, row in enumerate(rows):
            cells = row.cells if isinstance(row, Total) else row
            need = leading + 2 * pad if isinstance(row, Group) else height_of(cells, isinstance(row, Total))
            if self.y - self.size + need > self._limit():
                room = int((self._limit() - self.y + self.size - 2 * pad) // leading)
                if not keep_rows and room >= 1 and isinstance(row, list):
                    parts = [split(str(c), col, self.font) if c else [] for c, col in zip(cells, cols)]
                    draw_parts([p[:room] for p in parts])
                    break_page()
                    draw_parts([p[room:] for p in parts])
                    continue
                break_page()
            if isinstance(row, Group):
                top = self.y - self.size
                self.put(left + pad, self.y + pad, row.text, bold=row.bold)
                height = leading + 2 * pad
                if rules in ("full", "horizontal"):
                    self.rule(left, top + height, xs[-1], top + height)
                if rules == "full":
                    self.rule(left, top, left, top + height)
                    self.rule(xs[-1], top, xs[-1], top + height)
                self.y += height
            else:
                draw_row(cells, bold=isinstance(row, Total) and row.bold, shade=rules == "zebra" and n % 2 == 1)

    # -- saída ------------------------------------------------------------------------

    def pdf(self) -> bytes:
        buf = io.BytesIO()
        encrypt = None
        if self.encrypt or self.owner_password:
            encrypt = StandardEncryption(self.encrypt or "", ownerPassword=self.owner_password or "dono", strength=128)
        _width, height = self.pagesize
        c = canvas.Canvas(buf, pagesize=self.pagesize, encrypt=encrypt, invariant=1)
        if self.title:
            c.setTitle(self.title)
        total = len(self.ops)
        for number, ops in enumerate(self.ops, start=1):
            if self.rotate:
                c.setPageRotation(self.rotate)
            for k, text in enumerate(self.page_header):
                self._draw_text(
                    c, height, self.margin, self.margin + k * (self.size + 4), text, self.font, self.size, "l"
                )
            if self.page_footer:
                text = self.page_footer.format(page=number, pages=total)
                self._draw_text(c, height, self.margin, height - self.margin + 4, text, self.font, self.size - 1, "l")
            for op in ops:
                if op[0] == "fill":
                    _, x, y, w, h, gray = op
                    c.setFillGray(gray)
                    c.rect(x, height - y - h, w, h, stroke=0, fill=1)
                    c.setFillGray(0)
            for op in ops:
                if op[0] == "text":
                    _, x, y, text, font, size, align = op
                    self._draw_text(c, height, x, y, text, font, size, align)
                elif op[0] == "line":
                    _, x0, y0, x1, y1, w = op
                    c.setLineWidth(w)
                    c.line(x0, height - y0, x1, height - y1)
                elif op[0] == "image":
                    _, x, y, w, h = op
                    c.drawImage(_gray_image(), x, height - y - h, w, h)
            c.showPage()
        c.save()
        return buf.getvalue()

    def _draw_text(self, c, height: float, x: float, y: float, text: str, font: str, size: float, align: str) -> None:
        c.setFont(font, size)
        width = stringWidth(text, font, size)
        x = {"l": x, "r": x - width, "c": x - width / 2}[align]
        if not self.words_apart:
            c.drawString(x, height - y, text)
            return
        for word in text.split(" "):
            if word:
                c.drawString(x, height - y, word)
            x += stringWidth(word + " ", font, size)


def _gray_image():
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    return ImageReader(Image.new("L", (60, 80), 200))


def scanned_pdf(pages: int = 1) -> bytes:
    """PDF só com imagem, como o de um scanner."""
    report = Report()
    for n in range(pages):
        if n:
            report.new_page()
        report.image(0, 0, *report.pagesize)
    return report.pdf()
