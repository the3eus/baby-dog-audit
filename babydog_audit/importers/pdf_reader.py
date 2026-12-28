"""Leitura de relatórios em PDF (com texto) para uma ``RawTable``.

Os layouts reais do SimplesVet e da Petlove ainda são desconhecidos, então nada
aqui depende de nomes de colunas: as colunas são deduzidas da posição do texto.
Etapas:

1. **Texto**: caracteres -> trechos na ordem em que foram desenhados -> células
   ("chunks") -> linhas visuais. Textos sobrepostos de células vizinhas não se
   misturam, porque cada célula é desenhada separadamente.
2. **Grades**: quando a página tem linhas verticais e horizontais, cada linha da
   grade vira uma única linha visual, já com as quebras de célula resolvidas.
3. **Cabeçalhos**: a linha de títulos logo acima das primeiras linhas com
   data/valor, inclusive com duas linhas ou repetida em cada página.
4. **Colunas**: a posição de cada coluna é aprendida com o corpo da tabela.
5. **Registros**: linhas quebradas são unidas ao registro certo; rótulos de
   grupo viram colunas; totais vão para ``declared_totals``; o que sobra vai
   para ``skipped_lines`` com aviso. Nada é descartado em silêncio.

Tudo é local: nenhum conteúdo do PDF sai do computador. Não há OCR.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import statistics
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Iterator

import pandas as pd
import pdfplumber
from pdfminer.layout import LTChar, LTCurve, LTFigure, LTImage, LTLine, LTRect
from pdfminer.pdfdocument import PDFPasswordIncorrect

from babydog_audit.importers.pdf_types import DeclaredTotal, PdfInfo
from babydog_audit.importers.readers import FileReadError, RawTable, _tidy
from babydog_audit.normalization.money import try_parse_brl
from babydog_audit.normalization.text import normalize_text, strip_accents

MAX_BYTES = 50 * 1024 * 1024
MAX_PAGES = 500
FILLED_SUFFIX = " (preenchido)"
GROUP_SUFFIX = " (grupo)"
DEFAULT_GROUP = "Grupo"


class PdfReadError(FileReadError):
    """Base dos erros de leitura de PDF."""


class PdfScannedError(PdfReadError):
    """O PDF é uma imagem: não há texto para ler."""


class PdfPasswordError(PdfReadError):
    """O PDF exige senha para abrir."""


class PdfCorruptedError(PdfReadError):
    """O arquivo está danificado ou não é um PDF."""


class PdfTooLargeError(PdfReadError):
    """O PDF passa do limite de páginas ou de tamanho."""


class PdfNoTableError(PdfReadError):
    """Há texto, mas nenhuma tabela ou ficha foi reconhecida.

    ``pdf`` traz o que foi lido (totais declarados, texto, metadados) para explicar o caso ao usuário.
    """

    def __init__(self, message: str, pdf: PdfInfo | None = None):
        super().__init__(message)
        self.pdf = pdf


# ---------------------------------------------------------------------------
# Tipos de conteúdo (formatos brasileiros)
# ---------------------------------------------------------------------------

_DATE = r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})"
_TIME = r"\d{1,2}(?::\d{2}(?::\d{2})?h?|h\d{2})"
_NUMBER = r"(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}|\d{1,3}(?:,\d{3})*\.\d{2}"
_DATE_RE = re.compile(rf"{_DATE}(?:(?:\s*[,\-T]\s*|\s+)(?:[àa]s\s+)?{_TIME})?", re.I)
_TIME_RE = re.compile(_TIME, re.I)
_MONEY_RE = re.compile(
    rf"(?:[-+]?\s*(?:R\$\s*)?[-+]?\s*(?:{_NUMBER})\s*-?|\(\s*(?:R\$\s*)?-?(?:{_NUMBER})\s*\)"
    rf"|[-+]?\s*R\$\s*[-+]?\s*\d{{1,3}}(?:\.?\d{{3}})*)",
    re.I,
)
_INT_RE = re.compile(r"-?\d{1,3}(?:\.\d{3})+|-?\d{1,18}")
_CODE_RE = re.compile(r"#?[A-Z]{0,5}[-./]?\d{2,}(?:[-./]\d+)*", re.I)
_PERCENT_RE = re.compile(r"-?\d+(?:[.,]\d+)?\s*%")
_DASH_RE = re.compile(r"[-–—_.*]{1,3}")
_CURRENCY_ONLY_RE = re.compile(r"[-+(]?\s*R\$", re.I)
_EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_WEEKDAY = r"(?:segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo)(?:-feira)?"
_MONTHS = r"(?:janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
_LONE_DATE_RE = re.compile(
    rf"(?:{_WEEKDAY}\s*[,\-–]?\s*)?(?:{_DATE}|\d{{1,2}}º?\s+de\s+{_MONTHS}(?:\s+de\s+\d{{4}})?)(?:\s*[,\-–(]?\s*{_WEEKDAY}\)?)?",
    re.I,
)


def _kind(text: str) -> str:
    """Tipo do conteúdo de uma célula: date, money, currency, time, int, code, percent, dash ou text."""
    if text[:1].isalpha() and not any(c.isdigit() for c in text) and not text.startswith(("R$", "r$")):
        return "text"
    if _DATE_RE.fullmatch(text):
        return "date"
    if _MONEY_RE.fullmatch(text):
        return "money"
    if _TIME_RE.fullmatch(text):
        return "time"
    if _INT_RE.fullmatch(text):
        return "int"
    if _PERCENT_RE.fullmatch(text):
        return "percent"
    if _DASH_RE.fullmatch(text):
        return "dash"
    if _CURRENCY_ONLY_RE.fullmatch(text):
        return "currency"
    if _CODE_RE.fullmatch(text):
        return "code"
    return "text"


_STRONG = {"date", "money"}
_TYPED = {"date", "money", "int", "code", "percent", "time"}


# ---------------------------------------------------------------------------
# Texto da página: caracteres -> trechos -> células -> linhas
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Word:
    text: str
    x0: float
    x1: float
    font: str
    # Ligação com a palavra anterior da mesma célula: "" (primeira), "+" (colada),
    # " " (espaço escrito no PDF) ou "~" (só há um vão do tamanho de um espaço).
    join: str = ""


@dataclass(slots=True)
class _Chunk:
    """Um pedaço de texto contínuo, em geral uma célula."""

    words: list[_Word]
    text: str = ""
    kind: str = "text"
    x0: float = 0.0
    x1: float = 0.0
    bounds: tuple[float, float] | None = None  # linhas verticais à esquerda e à direita

    def refresh(self) -> _Chunk:
        parts = []
        for i, w in enumerate(self.words):
            parts.append(("" if i == 0 or w.join == "+" else " ") + w.text)
        self.text = unicodedata.normalize("NFC", "".join(parts)).strip()
        self.kind = _kind(self.text)
        self.x0 = min(w.x0 for w in self.words)
        self.x1 = max(w.x1 for w in self.words)
        return self

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass(slots=True)
class _Line:
    page: int
    y: float  # linha de base, de cima para baixo
    size: float
    chunks: list[_Chunk]
    font: str = ""
    atomic: bool = False  # linha de grade: já é um registro completo
    band: tuple[float, float] | None = None  # faixa horizontal entre linhas/fundos desenhados
    rowspans: set[int] = field(default_factory=set)  # índices de chunks que cobrem várias linhas
    pos: int = 0  # posição na página (0 = primeira linha)
    pos_end: int = 0  # posição contada a partir do fim
    index: int = 0  # posição no documento

    @property
    def text(self) -> str:
        return "   ".join(c.text for c in self.chunks)

    @property
    def x0(self) -> float:
        return self.chunks[0].x0

    @property
    def x1(self) -> float:
        return max(c.x1 for c in self.chunks)

    def has(self, kinds: set[str]) -> bool:
        return any(c.kind in kinds for c in self.chunks)


@dataclass(slots=True)
class _Run:
    """Caracteres consecutivos desenhados lado a lado."""

    font: str
    size: float
    base: float
    x0: float
    x1: float
    chars: list[tuple[str, float, float]]


@dataclass
class _Page:
    number: int
    width: float
    height: float
    runs: list[_Run] = field(default_factory=list)
    vrules: list[tuple[float, float, float]] = field(default_factory=list)  # x, topo, base
    hrules: list[tuple[float, float, float]] = field(default_factory=list)  # y, x0, x1
    fills: list[tuple[float, float, float]] = field(default_factory=list)  # bordas de fundos: y, x0, x1
    image_area: float = 0.0
    chars: int = 0
    bad_chars: int = 0
    shapes: int = 0
    dropped_rotated: int = 0


_JOIN_GAP = 0.17  # em: até aqui é a mesma palavra
_SPACE_GAP = 0.48  # em: até aqui pode ser só um espaço
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "\u00ad": "-"})


def _iter_layout(objs: Iterable) -> Iterator:
    for obj in objs:
        if isinstance(obj, LTFigure):
            yield from _iter_layout(obj)
        else:
            yield obj


def _rotation_of(chars: list[LTChar]) -> int:
    """Direção predominante do texto (0, 90, 180 ou 270), para páginas desenhadas de lado."""
    votes: Counter[int] = Counter()
    for ch in chars:
        a, b = ch.matrix[0], ch.matrix[1]
        votes[(0 if a >= 0 else 180) if abs(a) >= abs(b) else (90 if b > 0 else 270)] += 1
    return votes.most_common(1)[0][0] if votes else 0


def _read_page(layout, number: int) -> _Page:
    width, height = float(layout.width), float(layout.height)
    objs = list(_iter_layout(layout))
    chars = [o for o in objs if isinstance(o, LTChar)]
    rotation = _rotation_of(chars)

    # Converte para coordenadas com origem no canto superior esquerdo, no sentido da leitura.
    if rotation == 90:
        point = lambda x, y: (y, x)  # noqa: E731
        width, height = height, width
    elif rotation == 270:
        point = lambda x, y, h=height, w=width: (h - y, w - x)  # noqa: E731
        width, height = height, width
    elif rotation == 180:
        point = lambda x, y, w=width: (w - x, y)  # noqa: E731
    else:
        point = lambda x, y, h=height: (x, h - y)  # noqa: E731

    page = _Page(number, width, height)
    page.runs = _build_runs(chars, point, rotation, page)
    for o in objs:
        if isinstance(o, LTImage):
            page.image_area += abs(o.width * o.height)
        elif isinstance(o, (LTRect, LTLine, LTCurve)):
            page.shapes += 1
            (xa, ya), (xb, yb) = point(o.x0, o.y0), point(o.x1, o.y1)
            _add_shape(page, o, min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb))
    return page


def _add_shape(page: _Page, obj, x0: float, top: float, x1: float, bottom: float) -> None:
    w, h = x1 - x0, bottom - top
    if w <= 2.5 and h <= 2.5:
        return
    if w <= 2.5:
        page.vrules.append(((x0 + x1) / 2, top, bottom))
    elif h <= 2.5:
        page.hrules.append(((top + bottom) / 2, x0, x1))
    elif isinstance(obj, LTRect):
        if w > 0.93 * page.width and h > 0.5 * page.height:
            return  # fundo da página
        if obj.stroke:
            page.vrules += [(x0, top, bottom), (x1, top, bottom)]
            page.hrules += [(top, x0, x1), (bottom, x0, x1)]
        else:
            page.fills += [(top, x0, x1), (bottom, x0, x1)]


def _build_runs(chars: list[LTChar], point, rotation: int, page: _Page) -> list[_Run]:
    runs: list[_Run] = []
    cur: _Run | None = None
    for ch in chars:
        text = ch.get_text()
        a, b = ch.matrix[0], ch.matrix[1]
        direction = (0 if a >= 0 else 180) if abs(a) >= abs(b) else (90 if b > 0 else 270)
        if direction != rotation:
            if text.strip():
                page.dropped_rotated += 1  # marca-d'água ou texto na lateral
            cur = None
            continue
        if text.startswith("(cid:") or "\ufffd" in text or (text and unicodedata.category(text[0]) in {"Co", "Cn"}):
            page.bad_chars += 1
        text = text.translate(_LIGATURES)
        if text.isspace() or text in {"\u200b", "\ufeff", ""}:
            text = " " if text.isspace() else ""
        if not text:
            continue
        (xa, _ya), (xb, _yb) = point(ch.x0, ch.y0), point(ch.x1, ch.y1)
        x0, x1 = min(xa, xb), max(xa, xb)
        base = point(ch.matrix[4], ch.matrix[5])[1]
        size = max(ch.size if rotation in (0, 180) else ch.width, 1.0)
        if text != " ":
            page.chars += 1
        font = ch.fontname if isinstance(ch.fontname, str) else str(ch.fontname)
        if cur is not None and (font == cur.font or text == " " or unicodedata.combining(text[0])):
            gap = x0 - cur.x1
            combining = unicodedata.combining(text[0])
            limit = (0.35 if text == " " or cur.chars[-1][0] == " " else _JOIN_GAP) * cur.size
            if abs(base - cur.base) <= 0.12 * cur.size and (-0.25 * cur.size <= gap <= limit or combining):
                cur.chars.append((text, x0, x1))
                if not combining:
                    cur.x1 = max(cur.x1, x1)
                continue
        cur = _Run(font, size, base, x0, x1, [(text, x0, x1)])
        runs.append(cur)
    return runs


@dataclass(slots=True)
class _Segment:
    words: list[_Word]
    base: float
    size: float
    lead: bool  # começa com espaço escrito
    trail: bool  # termina com espaço escrito


def _segments(run: _Run) -> list[_Segment]:
    """Divide um trecho em palavras; dois ou mais espaços seguidos separam colunas."""
    segments: list[_Segment] = []
    words: list[_Word] = []
    spaces = 0
    lead = False
    buf: list[tuple[str, float, float]] = []

    def flush() -> None:
        nonlocal spaces, words, lead
        if not buf:
            return
        word = _Word("".join(c[0] for c in buf), buf[0][1], max(c[2] for c in buf), run.font)
        if words and spaces >= 2:
            segments.append(_Segment(words, run.base, run.size, lead, False))
            words, lead = [], False
        elif not words and not segments:
            lead = spaces > 0
        word.join = " " if words else ""
        words.append(word)
        buf.clear()
        spaces = 0

    for item in run.chars:
        if item[0] == " ":
            flush()
            spaces += 1
        else:
            buf.append(item)
    flush()
    if words:
        segments.append(_Segment(words, run.base, run.size, lead, spaces > 0))
    if len(segments) > 1:  # relatório de largura fixa: um único espaço também pode separar colunas
        for seg in segments:
            for w in seg.words[1:]:
                w.join = "~"
    return segments


def _space_width(pages: list[_Page]) -> tuple[float, float] | None:
    """Faixa (em "em") dos vãos que são espaços entre palavras.

    ``None`` quando o PDF escreve os espaços (o normal): aí qualquer vão sem espaço
    escrito separa células. Alguns geradores posicionam palavra por palavra; nesse
    caso o vão mais comum é o do espaço, e vãos diferentes dele separam colunas.
    """
    written = 0
    gaps: Counter[float] = Counter()
    for page in pages:
        prev: _Run | None = None
        for run in page.runs:
            body = "".join(c[0] for c in run.chars)
            written += len(re.findall(r"\S \S", body)) + (body.endswith(" ") and len(body) > 1)
            if prev is not None and abs(prev.base - run.base) < 1:
                gap = (run.x0 - prev.x1) / run.size
                if _JOIN_GAP < gap < _SPACE_GAP:
                    gaps[round(gap * 50) / 50] += 1
            prev = run
    # O espaço das fontes comuns fica entre 0,2 e 0,36 em; vãos maiores são distância entre colunas.
    gaps = Counter({g: n for g, n in gaps.items() if g <= 0.37})
    total = sum(gaps.values())
    if written > 0 and written >= 0.25 * total:
        return None
    if total < 8:
        return (_JOIN_GAP, 0.36)
    usual = max(gaps, key=lambda g: (gaps[g] + gaps.get(round(g - 0.02, 2), 0) + gaps.get(round(g + 0.02, 2), 0), -g))
    return (usual - 0.06, usual + 0.06)


def _page_lines(page: _Page, space: tuple[float, float] | None) -> list[_Line]:
    segments = [s for run in page.runs for s in _segments(run)]
    segments.sort(key=lambda s: (s.base, s.words[0].x0))
    rows: list[list[_Segment]] = []
    for seg in segments:
        if rows and seg.base - rows[-1][0].base <= max(1.6, 0.3 * min(seg.size, rows[-1][0].size)):
            rows[-1].append(seg)
        else:
            rows.append([seg])

    lines = []
    for row in rows:
        row.sort(key=lambda s: s.words[0].x0)
        chunks = _merge_segments(row, space)
        if not chunks:
            continue
        sizes = Counter(round(s.size, 1) for s in row for _ in s.words)
        fonts = Counter(w.font for c in chunks for w in c.words)
        lines.append(
            _Line(page.number, statistics.median(s.base for s in row), sizes.most_common(1)[0][0], chunks,
                  font=fonts.most_common(1)[0][0])
        )
    return lines


def _merge_segments(row: list[_Segment], space: tuple[float, float] | None) -> list[_Chunk]:
    chunks: list[_Chunk] = []
    prev: _Segment | None = None
    for seg in row:
        first = seg.words[0]
        if chunks and prev is not None:
            last = chunks[-1]
            em = min(seg.size, prev.size)
            gap = first.x0 - prev.words[-1].x1
            same = " ".join(w.text for w in seg.words) == " ".join(w.text for w in prev.words)
            if same and abs(first.x0 - prev.words[0].x0) < 0.12 * em:
                continue  # negrito simulado: o mesmo texto desenhado duas vezes
            join = None
            if -0.17 * em <= gap <= _JOIN_GAP * em and not (prev.trail or seg.lead):
                join = "+"
            elif (prev.trail or seg.lead) and -0.17 * em <= gap <= 0.7 * em:
                join = " "
            elif space is not None and space[0] * em <= gap <= space[1] * em:
                join = "~"
            if join:
                first.join = join
                last.words.extend(seg.words)
                prev = seg
                continue
        chunks.append(_Chunk(list(seg.words)))
        prev = seg

    out: list[_Chunk] = []
    for chunk in chunks:
        chunk.refresh()
        if not chunk.text:
            continue
        # "R$" desenhado longe do número (formato contábil) pertence ao número.
        if out and _CURRENCY_ONLY_RE.fullmatch(out[-1].text) and (
            (chunk.kind == "money" and "R$" not in chunk.text) or (chunk.kind in {"int", "dash"} and chunk.x0 - out[-1].x1 < 1.2 * row[0].size)
        ):
            chunk.words[0].join = " "
            out[-1].words.extend(chunk.words)
            out[-1].refresh()
            continue
        out.append(chunk)
    return out


# ---------------------------------------------------------------------------
# Linhas desenhadas: grades e faixas
# ---------------------------------------------------------------------------


class _Rules:
    """Linhas retas agrupadas por posição, para achar a mais próxima que cobre um ponto."""

    def __init__(self, segments: Iterable[tuple[float, float, float]], tolerance: float = 1.6):
        self.positions: list[float] = []
        self.spans: list[list[list[float]]] = []
        for pos, a, b in sorted(segments):
            if self.positions and pos - self.positions[-1] <= tolerance:
                self.spans[-1].append([a, b])
            else:
                self.positions.append(pos)
                self.spans.append([[a, b]])
        for i, spans in enumerate(self.spans):
            spans.sort()
            merged = [spans[0]]
            for a, b in spans[1:]:
                if a <= merged[-1][1] + 3:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            self.spans[i] = merged

    def around(self, pos: float, at: float) -> tuple[float | None, float | None]:
        """Posições das linhas antes e depois de ``pos`` que passam por ``at``."""
        k = bisect_right(self.positions, pos)
        before = next((self.positions[i] for i in range(k - 1, -1, -1) if self._covers(i, at)), None)
        after = next((self.positions[i] for i in range(k, len(self.positions)) if self._covers(i, at)), None)
        return before, after

    def _covers(self, i: int, at: float) -> bool:
        return any(a - 1 <= at <= b + 1 for a, b in self.spans[i])

    def wide(self, x0: float, x1: float, share: float = 0.6) -> list[float]:
        """Posições das linhas que cobrem pelo menos ``share`` do intervalo."""
        width = max(x1 - x0, 1)
        out = []
        for pos, spans in zip(self.positions, self.spans):
            if sum(max(0.0, min(b, x1) - max(a, x0)) for a, b in spans) >= share * width:
                out.append(pos)
        return out


_EMAIL_DONE_RE = re.compile(r"\.(?:br|com|net|org)$", re.I)
_EMAIL_START_RE = re.compile(r"(?=.*[a-z])[a-z0-9._+\-]*[\d._+\-][a-z0-9._+\-]*")


def _splits_email(last: str, following: list[str]) -> bool:
    """A quebra entre ``last`` e a próxima linha caiu no meio de um e-mail (cortado em duas ou mais partes)?"""
    if _EMAIL_RE.fullmatch(last):
        first = following[0].split(" ")[0]
        whole = _EMAIL_DONE_RE.search(last) and not first.startswith(".")
        return not whole and not first[:1].isupper() and "@" not in first and bool(_EMAIL_RE.fullmatch(last + first))
    rest = ""
    for piece in following[:4]:
        words = piece.split(" ")
        rest += words[0]
        if _EMAIL_RE.fullmatch(last + rest):
            if last.count("@") + rest.count("@") != 1:
                return False
            # "João" / "ana@exemplo.com.br" são duas coisas; "bia.souza59" / "5@exemplo.com.br", uma só.
            return not _EMAIL_RE.fullmatch(rest) or bool(_EMAIL_START_RE.fullmatch(last)) \
                or (last.isalpha() and last.islower() and not rest[0].isalpha())
        if len(words) > 1:
            return False
    return False


def _join_pieces(pieces: list[str]) -> str:
    """Une as linhas de uma célula quebrada com um espaço, sem partir e-mails, datas, valores e hifens."""
    out = pieces[0]
    for i, piece in enumerate(pieces[1:], 1):
        last, first = out.split(" ")[-1], piece.split(" ")[0]
        glued = last + first
        if re.search(r"\w-$", out) and piece[:1].isalnum():
            out += piece
        elif _splits_email(last, pieces[i:]):
            out += piece
        elif last[-1:] in "0123456789,./" and first[:1] in "0123456789,./" and _kind(last) not in _STRONG \
                and _kind(glued) in _STRONG:
            out += piece
        else:
            out += " " + piece
    return out


def _apply_rules(page: _Page, lines: list[_Line]) -> list[_Line]:
    """Usa as linhas desenhadas: junta grades completas em linhas prontas e marca as faixas."""
    if not lines:
        return lines
    if page.vrules:
        vertical = _Rules(page.vrules)
        for line in lines:
            mid = line.y - 0.3 * line.size
            line.chunks = [c for chunk in line.chunks for c in _split_at_rules(chunk, vertical, mid)]
            for chunk in line.chunks:
                left, right = vertical.around(chunk.words[0].x0 + min(2.0, line.size / 4), mid)
                if left is not None and right is not None:
                    chunk.bounds = (left, right)
        if page.hrules or page.fills:
            lines = _grid_rows(lines, _Rules(page.hrules + page.fills))
    if page.hrules or page.fills:
        rules = _Rules(page.hrules + page.fills)
        cache: dict[tuple[int, int], list[float]] = {}
        for line in lines:
            if line.atomic:
                continue
            key = (round(line.x0 / 10), round(line.x1 / 10))
            if key not in cache:
                cache[key] = rules.wide(line.x0, line.x1)
            ys = cache[key]
            k = bisect_right(ys, line.y - 0.3 * line.size)
            line.band = (ys[k - 1] if k else -1.0, ys[k] if k < len(ys) else page.height + 1)
    return lines


def _split_at_rules(chunk: _Chunk, vertical: _Rules, mid: float) -> list[_Chunk]:
    if len(chunk.words) < 2 or not any(w.join in "~+" for w in chunk.words[1:]):
        return [chunk]
    groups: list[list[_Word]] = [[chunk.words[0]]]
    for word in chunk.words[1:]:
        before, _ = vertical.around(word.x0 + 1, mid)
        if word.join in "~+" and before is not None and groups[-1][-1].x1 - 1 <= before:
            word.join = ""
            groups.append([word])
        else:
            groups[-1].append(word)
    return [chunk] if len(groups) == 1 else [_Chunk(g).refresh() for g in groups]


def _grid_rows(lines: list[_Line], horizontal: _Rules) -> list[_Line]:
    cells: dict[tuple[float, float, float, float], list[tuple[_Line, _Chunk]]] = defaultdict(list)
    for line in lines:
        mid = line.y - 0.3 * line.size
        for chunk in line.chunks:
            if chunk.bounds is None:
                continue
            top, bottom = horizontal.around(mid, chunk.words[0].x0 + min(2.0, line.size / 4))
            if top is not None and bottom is not None:
                cells[(top, bottom, *chunk.bounds)].append((line, chunk))
    if not cells:
        return lines

    # Linhas da grade = faixas formadas pelas células mais baixas que não contêm outras faixas.
    bands = sorted({(k[0], k[1]) for k in cells}, key=lambda b: (b[1] - b[0], b[0]))
    base: list[tuple[float, float]] = []
    for band in bands:
        if not any(b[0] >= band[0] - 2 and b[1] <= band[1] + 2 for b in base):
            base.append(band)
    base.sort()

    used: set[int] = set()
    grid_lines: list[_Line] = []
    for top, bottom in base:
        own = {k: v for k, v in cells.items() if abs(k[0] - top) <= 2 and abs(k[1] - bottom) <= 2}
        if not _is_grid_row(own):
            continue
        chunks, spans, sizes, fonts = [], set(), [], Counter()
        for key, members in sorted(cells.items(), key=lambda kv: kv[0][2]):
            in_row = key in own
            starts_here = not in_row and abs(key[0] - top) <= 2 and key[1] > bottom + 2 and len(own) >= 1
            if not in_row and not starts_here:
                continue
            chunk = _cell_chunk(members, (key[2], key[3]))
            if starts_here:
                spans.add(len(chunks))
            chunks.append(chunk)
            for line, c in members:
                used.add(id(c))
                sizes.append(line.size)
                fonts[line.font] += 1
        first = min(line.y for members in own.values() for line, _ in members)
        grid_lines.append(
            _Line(lines[0].page, first, statistics.median(sizes), chunks, fonts.most_common(1)[0][0],
                  atomic=True, band=(top, bottom), rowspans=spans)
        )
    if not grid_lines:
        return lines
    rest = []
    for line in lines:
        line.chunks = [c for c in line.chunks if id(c) not in used]
        if line.chunks:
            rest.append(line)
    return sorted(rest + grid_lines, key=lambda ln: ln.y)


def _is_grid_row(cells: dict) -> bool:
    """Falso para molduras em volta de várias linhas (sem linha horizontal entre os registros)."""
    for members in cells.values():
        kinds = Counter(c.kind for _, c in members)
        ys = {round(line.y) for line, c in members if c.kind in _STRONG or _starts_with_label(c.text)}
        if len(ys) >= 2 and (kinds["date"] >= 2 or kinds["money"] >= 2 or not kinds.keys() & _STRONG):
            return False
        if len({round(line.y) for line, _ in members}) != len(members) and len(members) > 3:
            return False  # várias colunas dentro da mesma moldura
    if len(cells) >= 2:
        return True
    # Uma única célula: título/grupo que ocupa a largura toda, se for uma linha só.
    members = next(iter(cells.values()), [])
    return len(members) == 1


def _cell_chunk(members: list[tuple[_Line, _Chunk]], bounds: tuple[float, float]) -> _Chunk:
    by_line: dict[int, list[_Chunk]] = defaultdict(list)
    for line, chunk in sorted(members, key=lambda m: (m[0].y, m[1].x0)):
        by_line[id(line)].append(chunk)
    pieces = [" ".join(c.text for c in parts) for parts in by_line.values()]
    text = _join_pieces(pieces)
    chunks = [c for _, c in members]
    words = [w for c in chunks for w in c.words]
    return _Chunk(words, text, _kind(text), min(c.x0 for c in chunks), max(c.x1 for c in chunks), bounds)


# ---------------------------------------------------------------------------
# Rótulos ("Rótulo: valor"), totais e ruído de página
# ---------------------------------------------------------------------------

_LABEL_START_RE = re.compile(r"[^\W\d_][^:\n]{0,38}?\s*:(?=\s|$|[^\d/\s])|[^\W\d_][^:\n]{0,38}?\s*:(?=\d)")
_CONNECTORS = {"de", "do", "da", "dos", "das", "por", "em", "no", "na", "e", "nº", "n°"}
_TOTAL_RE = re.compile(r"(?:sub ?tota(?:l|is)|tota(?:l|is)|soma|somatorio)\b")
_COUNT_NOUNS = (
    "registro", "linha", "lancamento", "atendimento", "iten", "procedimento", "servico", "venda", "resultado",
    "ocorrencia", "movimento", "guia",
)
_COUNT_RE = re.compile(
    rf"(?:(?:qtde?|quantidade|numero|n[ºo°]?)\.? (?:total )?(?:de |d[oa]s )?)?(?:{'|'.join(_COUNT_NOUNS)})s"
    r"(?: (?:encontrad|listad|exibid|no periodo|no relatorio)\w*)?"
)
_COUNT_AFTER_RE = re.compile(rf"(\d[\d.]*) (?:{'|'.join(_COUNT_NOUNS)})\w*(?: \w+){{0,3}}")
_GRAND_RE = re.compile(r"\b(?:geral|gerais|final|relatorio|periodo|global)\b")
_SUB_RE = re.compile(r"\b(?:sub ?tota(?:l|is)|pagina|parcial|parciais|acumulad\w*|transport\w*|anterior|grupo)\b")
_PAGE_RE = re.compile(
    r"(?:p[aá]g(?:ina|\.)?|page|folha|fl\.)\s*:?\s*(?:n[ºo°]\.?\s*)?\d+(?:\s*(?:de|/|of|-)\s*\d+)?", re.I
)
_PAGE_SHORT_RE = re.compile(r"-?\s*(\d{1,4})(?:\s*(?:/|de|of)\s*(\d{1,4}))?\s*-?")
_STAMP_RE = re.compile(
    r"(?:emitid|impress|gerad|exportad|extra[ií]d|atualizad)[oa]\s*(?:em|por|às|as|no dia|:|\d)|emiss[ãa]o\s*:?\s*\d", re.I
)
_URL_RE = re.compile(r"(?:https?://|www\.|file://|about:)\S+", re.I)
# Rótulos do relatório inteiro (não de um registro).
_REPORT_LABEL_RE = re.compile(
    r"(?:periodo|data (?:inicial|final|inicio|fim|de inicio|de fim)|intervalo|de|ate|filtros?|pag(?:ina)?|folha|relatorio"
    r"|(?:data|hora|data e hora)(?: d[ae])? (?:emissao|impressao|geracao)|emissao|emitido.*|impresso.*|gerado.*"
    r"|ordena.*|agrupa.*|ordem)"
)
_CLINIC_LABEL_RE = re.compile(
    r"(?:cnpj|cpf cnpj|inscricao.*|endereco|telefones?|tel|fone|celular|whatsapp|e ?mail|site|cep|cidade|bairro"
    r"|clinica|empresa|unidade|filial|razao social|nome fantasia)"
)
_ALL_VALUES = {"todos", "todas", "todos os registros", "tudo"}


@dataclass(slots=True)
class _Pair:
    label: str
    value: str
    page: int
    index: int  # linha do documento
    label_x: float
    value_x: float
    value_x1: float = 0.0


def _starts_with_label(text: str) -> bool:
    m = _LABEL_START_RE.match(text)
    return bool(m) and "//" not in text[m.end() - 1 : m.end() + 2] and not _TIME_RE.match(text)


def _label_positions(chunk: _Chunk) -> list[tuple[int, int]]:
    """Intervalos (início, fim) de cada rótulo dentro da célula; vazio se não começa com rótulo."""
    text = chunk.text
    m = _LABEL_START_RE.match(text)
    if not m or not _starts_with_label(text) or len(m.group().split()) > 6:
        return []
    out = [(0, m.end())]
    for colon in re.finditer(r":(?=\s|$)", text):
        if colon.start() < m.end():
            continue
        before = text[out[-1][1] : colon.start()].rstrip()
        words = before.split(" ")
        if not words or not words[-1] or words[-1][0].isdigit():
            continue
        take = 1
        while take < min(len(words), 5) and (words[-take].lower() in _CONNECTORS or words[-take - 1].lower() in _CONNECTORS):
            take += 1
        label = " ".join(words[-take:])
        while label.split(" ")[0].lower() in _CONNECTORS and " " in label:
            label = label.split(" ", 1)[1]
        if not label[0].isupper():
            continue
        start = colon.start() - (len(text[: colon.start()]) - len(text[: colon.start()].rstrip())) - len(label)
        start = _label_start_by_font(chunk, start)
        if start < out[-1][1]:
            continue
        out.append((start, colon.end()))
    return out


def _label_start_by_font(chunk: _Chunk, start: int) -> int:
    """Rótulo de várias palavras: se o rótulo está em negrito, começa onde a fonte muda."""
    offset, spans = 0, []
    for i, w in enumerate(chunk.words):
        if i and w.join != "+":
            offset += 1
        spans.append((offset, w.font))
        offset += len(w.text)
    k = max((i for i, (o, _) in enumerate(spans) if o <= start), default=0)
    font = spans[k][1]
    first = k
    while first > 0 and spans[first - 1][1] == font:
        first -= 1
    return spans[first][0] if first > 0 else start


def _x_at(chunk: _Chunk, position: int) -> float:
    """Onde começa, na página, a palavra que está em ``position`` no texto da célula."""
    offset = 0
    for i, w in enumerate(chunk.words):
        if i and w.join != "+":
            offset += 1
        if offset >= position:
            return w.x0
        offset += len(w.text)
    return chunk.x1


def _parse_pairs(line: _Line) -> list[_Pair] | None:
    """Lê "Rótulo: valor" (um ou vários por linha). ``None`` se a linha não é de rótulos."""
    pairs: list[_Pair] = []
    for chunk in line.chunks:
        spots = _label_positions(chunk)
        if not spots:
            if not pairs:
                return None
            last = pairs[-1]
            if chunk.kind == "date" and last.value:
                pairs.append(_Pair("Data", chunk.text, line.page, line.index, chunk.x0, chunk.x0, value_x1=chunk.x1))
                continue
            if not last.value:
                last.value_x = chunk.x0
            last.value = f"{last.value} {chunk.text}".strip()
            last.value_x1 = chunk.x1
            continue
        for i, (start, end) in enumerate(spots):
            stop = spots[i + 1][0] if i + 1 < len(spots) else len(chunk.text)
            label = chunk.text[start : end - 1].strip()
            value = chunk.text[end:stop].strip()
            pairs.append(
                _Pair(label, value, line.page, line.index, _x_at(chunk, start), _x_at(chunk, end + 1), value_x1=chunk.x1)
            )
    return pairs or None


def _numbers_in(text: str) -> list[tuple[str, Decimal]]:
    """Números de um texto: ("valor", 540.00) ou ("quantidade", 3)."""
    out: list[tuple[str, Decimal]] = []
    pattern = rf"{_DATE}|\(\s*(?:R\$\s*)?-?(?:{_NUMBER})\s*\)|[-+]?\s*(?:R\$\s*)?-?\s*(?:{_NUMBER})-?(?!\d)|[-+]?\s*R\$\s*-?\s*\d[\d.]*|(?<![\w,.])\d[\d.]*(?![\w,]|\.\d)"
    for m in re.finditer(pattern, text, re.I):
        token = m.group().strip()
        if _DATE_RE.fullmatch(token) or text[m.end() : m.end() + 1] == "%" or text[m.end() : m.end() + 2] == " %":
            continue
        if _INT_RE.fullmatch(token):
            out.append(("quantidade", Decimal(token.replace(".", ""))))
            continue
        amount, error = try_parse_brl(token.rstrip("."))
        if error is None and amount is not None:
            out.append(("valor", amount))
    return out


@dataclass
class _Total:
    label: str
    kind: str
    amount: Decimal
    page: int
    index: int
    column: int | None = None  # coluna do modelo ativo
    region: int | None = None
    group_values: tuple[str, ...] = ()
    is_count: bool = False
    chunk: _Chunk | None = None


def _is_total_text(text: str) -> bool:
    norm = normalize_text(text)
    if _TOTAL_RE.match(norm):
        return True
    m = re.search(r"\b(?:sub ?)?tota(?:l|is)\b", norm)
    if not m:
        return False
    head = norm[: m.start()].split()
    if all(w in {"valor", "valores", "qtd", "qtde", "quantidade", "numero", "n", "no", "saldo", "resumo"} for w in head):
        return True
    return bool(re.search(r"[-–:]\s*(?:sub ?)?tota(?:l|is)\b[^:]*:?\s*$", text, re.I))


def _is_count_text(text: str) -> bool:
    """"40 registros", "Registros: 40", "Quantidade de atendimentos"."""
    norm = normalize_text(text)
    norm = re.sub(r"^(?:mostrando|exibindo|listando)\s.*\bde (\d)", r"\1", norm)
    bare = re.sub(r"\s*\d[\d ]*$", "", norm)
    return bool(_COUNT_AFTER_RE.fullmatch(norm) or (bare and _COUNT_RE.fullmatch(bare)))


def _parse_total_line(line: _Line) -> list[_Total] | None:
    """Reconhece linhas de total; ``None`` quando a linha pode ser um registro."""
    texts = [c for c in line.chunks if c.kind == "text" or c.kind == "code"]
    if not texts:
        return None
    totalish = [c for c in texts if _is_total_text(c.text)]
    counts = [c for c in texts if _is_count_text(c.text)]
    if not totalish and not (counts and counts[0] is line.chunks[0]):
        return None
    known = totalish + counts
    for c in texts:
        norm = normalize_text(c.text)
        if c in known or norm in {"r", "registros", "itens", "qtd", "quantidade", "valor", "geral"} or _starts_with_label(c.text):
            continue
        return None  # há outro texto na linha: é um registro com a palavra "total"
    if any(c.kind == "date" for c in line.chunks) and line.chunks[0] not in known:
        return None

    totals: list[_Total] = []
    label = ""
    for chunk in line.chunks:
        numbers = _numbers_in(chunk.text)
        if chunk.kind == "text" and (chunk in known or _starts_with_label(chunk.text)):
            text = re.sub(r"\s*:?\s*$", "", _strip_numbers(chunk.text))
            pieces = _split_total_text(chunk.text) if len(numbers) > 1 and chunk in known else None
            if pieces:
                for part_label, (kind, amount), is_count in pieces:
                    totals.append(_Total(part_label, kind, amount, line.page, line.index, is_count=is_count))
                label = pieces[0][0]
                continue
            label = text or chunk.text
            if chunk not in known and numbers:
                continue  # "Desconto: 20,00" ao lado do total: tratado como rótulo comum
            for kind, amount in numbers:
                totals.append(_Total(label, kind, amount, line.page, line.index, is_count=_is_count_text(chunk.text)))
        elif numbers and chunk.kind in {"money", "int"}:
            totals.append(_Total(label or line.chunks[0].text, *numbers[0], line.page, line.index, chunk=chunk))
    for t in totals:
        t.is_count = t.is_count or (t.kind == "quantidade" and any(n in normalize_text(t.label) for n in _COUNT_NOUNS))
    return totals


def _strip_numbers(text: str) -> str:
    out = re.sub(rf"\(?\s*[-+]?\s*(?:R\$\s*)?-?\(?(?:{_NUMBER})\)?-?\s*\)?", " ", text, flags=re.I)
    out = re.sub(r"(?<![\w/.])\(?\d[\d.]*\)?(?![\w/])", " ", out)
    return re.sub(r"\s+", " ", out).strip(" -–|")


def _split_total_text(text: str) -> list[tuple[str, tuple[str, Decimal], bool]]:
    """"Total: 40 registros - R$ 5.400,00" -> quantidade e valor, com o mesmo rótulo."""
    label = re.split(r"[:\d(]|R\$", text, maxsplit=1)[0].strip(" -–") or text
    out = []
    for m in re.finditer(rf"(\(?[-+]?\s*(?:R\$\s*)?-?(?:{_NUMBER})\)?|(?<![\w,.])\d[\d.]*(?![\w,]))\s*([^\d(R|]*)", text):
        numbers = _numbers_in(m.group(1))
        if numbers:
            count = numbers[0][0] == "quantidade" and any(n in normalize_text(m.group(2) + " " + label) for n in _COUNT_NOUNS)
            out.append((label, numbers[0], count))
    return out


# ---------------------------------------------------------------------------
# Modelo de colunas: aprende onde fica cada coluna a partir do corpo
# ---------------------------------------------------------------------------


@dataclass
class _Col:
    name: str
    hx0: float
    hx1: float
    bounds: tuple[float, float] | None = None
    left: float = 0.0
    right: float = 0.0
    mid: float = 0.0
    zone: tuple[float, float] = (0.0, 0.0)
    align: str = ""  # "l", "r", "c" ou "" (indefinido)
    kind: str = "text"
    seen: int = 0
    width: float = 0.0  # maior largura observada de uma linha de texto
    words: list[_Word] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.left, self.right, self.mid = self.hx0, self.hx1, (self.hx0 + self.hx1) / 2
        self.zone = (self.hx0, self.hx1)


_Cells = list[tuple[int, _Chunk]]


class _Model:
    """Associa os pedaços de texto de uma linha às colunas, preservando a ordem."""

    def __init__(self, cols: list[_Col]):
        self.cols = cols

    # -- ajuste -------------------------------------------------------------

    def fit(self, rows: list[_Line]) -> None:
        rows = [r for r in rows if len(r.chunks) >= 2] or rows
        if not rows:
            return
        self._match_body_columns(rows)
        n = len(self.cols)
        full = [r for r in rows if len(r.chunks) == n]
        if full:
            self._learn([list(enumerate(r.chunks)) for r in full if self._plausible(r)])
        for _ in range(3):
            self._learn([self.assign(r)[0] for r in rows])

    def _plausible(self, row: _Line) -> bool:
        gaps = [max(c.hx0 - ch.x1, ch.x0 - c.hx1, 0) for c, ch in zip(self.cols, row.chunks)]
        return sum(gaps) / len(gaps) < 45

    def _match_body_columns(self, rows: list[_Line]) -> None:
        """Compara as colunas do corpo com as do cabeçalho: separa títulos colados e cria as sem título."""
        counts = Counter(len(r.chunks) for r in rows)
        n = len(self.cols)
        wide = {k: v for k, v in counts.items() if k > n}
        if not wide or sum(wide.values()) < max(1, 0.25 * len(rows)):
            return
        m = max(wide, key=lambda k: (wide[k], k))
        body = []
        for j in range(m):
            cells = [r.chunks[j] for r in rows if len(r.chunks) == m]
            body.append(_Col("", statistics.median(c.x0 for c in cells), statistics.median(c.x1 for c in cells),
                             bounds=cells[0].bounds))
        # 1) títulos com várias palavras que cobrem mais de uma coluna do corpo
        cols: list[_Col] = []
        for col in self.cols:
            under = [b for b in body if self._owner(b) is col]
            if len(under) >= 2 and len(col.words) >= 2:
                cols.extend(_split_header(col, under[: len(col.words)]))
            else:
                cols.append(col)
        self.cols = cols
        # 2) colunas do corpo sem nenhum título por perto
        if len(self.cols) < m:
            taken = self._pair_up(body)
            for j, b in enumerate(body):
                if j not in taken and not any(c.hx0 - 2 <= b.mid <= c.hx1 + 2 for c in self.cols):
                    self.cols.append(_Col("", b.hx0, b.hx1, bounds=b.bounds))
            self.cols.sort(key=lambda c: c.hx0)

    def _owner(self, b: _Col) -> _Col:
        def distance(c: _Col) -> tuple[float, float]:
            overlap = min(b.hx1, c.hx1) - max(b.hx0, c.hx0)
            return (max(-overlap, 0), abs(b.mid - (c.hx0 + c.hx1) / 2))

        return min(self.cols, key=distance)

    def _pair_up(self, body: list[_Col]) -> set[int]:
        """Pares (coluna do corpo, título) em ordem, com o menor deslocamento total."""
        n, m = len(self.cols), len(body)
        inf = float("inf")
        best = [[inf] * (n + 1) for _ in range(m + 1)]
        back: dict[tuple[int, int], str] = {}
        best[0] = [0.0] * (n + 1)
        for i in range(1, m + 1):
            best[i][0] = best[i - 1][0] + 60
            back[i, 0] = "skip"
            for j in range(1, n + 1):
                b, c = body[i - 1], self.cols[j - 1]
                gap = max(c.hx0 - b.hx1, b.hx0 - c.hx1, 0)
                cost = gap + 0.3 * min(abs(b.hx0 - c.hx0), abs(b.hx1 - c.hx1), abs(b.mid - (c.hx0 + c.hx1) / 2))
                options = [(best[i - 1][j - 1] + cost, "pair"), (best[i - 1][j] + 60, "skip"), (best[i][j - 1] + 1, "blank")]
                best[i][j], back[i, j] = min(options)
        taken, i, j = set(), m, n
        while i > 0:
            step = back[i, j]
            if step == "pair":
                taken.add(i - 1)
                i, j = i - 1, j - 1
            elif step == "skip":
                i -= 1
            else:
                j -= 1
        return taken

    def _learn(self, rows: list[_Cells]) -> None:
        cells: dict[int, list[_Chunk]] = defaultdict(list)
        for row in rows:
            single = Counter(j for j, _ in row)
            for j, chunk in row:
                if single[j] == 1:
                    cells[j].append(chunk)
        for j, col in enumerate(self.cols):
            found = cells.get(j)
            if not found:
                continue
            lefts, rights = [c.x0 for c in found], [c.x1 for c in found]
            mids = [c.center for c in found]
            col.seen = len(found)
            col.left, col.right, col.mid = map(statistics.median, (lefts, rights, mids))
            col.width = max(b - a for a, b in zip(lefts, rights))
            spread = {"l": _spread(lefts, col.left), "r": _spread(rights, col.right), "c": _spread(mids, col.mid)}
            name = min(spread, key=lambda k: (round(spread[k], 1), "lrc".index(k)))
            distinct = len({round(b - a) for a, b in zip(lefts, rights)}) > 1
            col.align = name if len(found) >= 3 and distinct and spread[name] <= 2.5 else ""
            order = sorted(range(len(found)), key=lambda i: rights[i] - lefts[i])
            typical = found[order[len(order) // 2]]
            col.zone = (min(col.hx0, typical.x0, col.left), max(col.hx1, typical.x1))
            kinds = Counter(c.kind for c in found if c.kind not in {"dash", "currency"})
            if kinds["date"] >= 0.8 * kinds["time"]:
                del kinds["time"]  # "03/11/2026" e "14:30" em linhas separadas da mesma célula
            if kinds:
                kind, count = kinds.most_common(1)[0]
                col.kind = kind if count >= 0.7 * sum(kinds.values()) else "text"
            limits = Counter(c.bounds for c in found if c.bounds)
            if limits and col.bounds is None:
                bounds, count = limits.most_common(1)[0]
                if count >= 0.6 * len(found):
                    col.bounds = bounds

    # -- associação ----------------------------------------------------------

    def _cost(self, chunk: _Chunk, col: _Col) -> float:
        if chunk.bounds and col.bounds:
            middle = (chunk.bounds[0] + chunk.bounds[1]) / 2
            if col.bounds[0] - 1 <= middle <= col.bounds[1] + 1:
                return 0.0
        dl, dr, dc = abs(chunk.x0 - col.left), abs(chunk.x1 - col.right), abs(chunk.center - col.mid)
        shift = {"l": dl, "r": dr, "c": dc}.get(col.align, min(dl, dr, dc))
        gap = max(col.zone[0] - chunk.x1, chunk.x0 - col.zone[1], 0)
        cost = min(shift, 40.0) + 1.5 * min(gap, 60.0)
        if gap and not col.align:
            # Sem amostras suficientes: número alinhado à direita fica depois do título; texto, antes.
            if chunk.kind in {"money", "int", "percent"}:
                cost += 25 if chunk.x1 < col.zone[0] else 0
            elif chunk.x0 > col.zone[1]:
                cost += 10
        if col.seen >= 2 and chunk.kind not in {col.kind, "dash", "currency"} and (chunk.kind, col.kind) != ("time", "date"):
            if col.kind in _STRONG or (chunk.kind in _STRONG and col.kind != "text"):
                cost += 12
            elif chunk.kind in _STRONG:
                cost += 5
        return cost

    def assign(self, line: _Line) -> tuple[_Cells, float]:
        """Devolve as células e o pior custo (deslocamento em pontos) da linha."""
        chunks = line.chunks
        cells, worst, total = self._align(chunks)
        if len(chunks) < len(self.cols):
            for candidate in self._splits(chunks, {j for j, _ in cells}):
                cells2, worst2, total2 = self._align(candidate)
                if total2 <= total + 3 and len({j for j, _ in cells2}) > len({j for j, _ in cells}):
                    cells, worst, total, chunks = cells2, worst2, total2, candidate
        return cells, worst

    def _align(self, chunks: list[_Chunk]) -> tuple[_Cells, float, float]:
        n, m = len(self.cols), len(chunks)
        costs = [[self._cost(ch, col) for col in self.cols] for ch in chunks]
        if m == 1:
            j = min(range(n), key=costs[0].__getitem__)
            return [(j, chunks[0])], costs[0][j], costs[0][j]
        inf = float("inf")
        # best[i][j]: menor custo com os chunks 0..i e o chunk i na coluna j
        best = [costs[0][:]]
        back: list[list[int]] = []
        for i in range(1, m):
            row, prev_of = [inf] * n, [0] * n
            low, low_j = inf, 0
            together = _same_cell_cost(chunks[i - 1], chunks[i])
            for j in range(n):
                same = best[i - 1][j] + together + (20 if self.cols[j].kind in _STRONG else 0)
                if low <= same:
                    row[j], prev_of[j] = low + costs[i][j], low_j
                else:
                    row[j], prev_of[j] = same + costs[i][j], j
                if best[i - 1][j] < low:
                    low, low_j = best[i - 1][j], j
            best.append(row)
            back.append(prev_of)
        j = min(range(n), key=best[-1].__getitem__)
        total = best[-1][j]
        order = [j]
        for prev_of in reversed(back):
            order.append(prev_of[order[-1]])
        order.reverse()
        return [(j, ch) for j, ch in zip(order, chunks)], max(costs[i][j] for i, j in enumerate(order)), total

    def _splits(self, chunks: list[_Chunk], used: set[int]) -> Iterator[list[_Chunk]]:
        """Separa células encostadas quando uma palavra começa (ou termina) exatamente em outra coluna."""
        for i, chunk in enumerate(chunks):
            for k in range(1, len(chunk.words)):
                if chunk.words[k].join not in "~+":
                    continue
                x0, x1 = chunk.words[k].x0, chunk.words[k - 1].x1
                for j, col in enumerate(self.cols):
                    if j in used or col.seen == 0:
                        continue
                    starts = col.align in ("l", "") and abs(x0 - col.left) <= 1.3
                    ends = col.align == "r" and (abs(chunk.x1 - col.right) <= 1.3 or abs(x1 - col.right) <= 1.3)
                    if starts or ends:
                        left = _Chunk(chunk.words[:k], bounds=chunk.bounds).refresh()
                        right = _Chunk(chunk.words[k:], bounds=chunk.bounds).refresh()
                        yield chunks[:i] + [left, right] + chunks[i + 1 :]
                        break


def _same_cell_cost(a: _Chunk, b: _Chunk) -> float:
    """Quão improvável é que dois textos vizinhos sejam a mesma célula."""
    if a.bounds and a.bounds == b.bounds:
        return 0.0
    em = max(b.x1 - b.x0, 1) / max(len(b.text), 1) * 2
    cost = 4 + 14 * max((b.x0 - a.x1) / em - 0.6, 0)
    if a.kind != "currency" and (a.kind, b.kind) != ("date", "time") and (a.kind in _STRONG or b.kind in _STRONG):
        cost += 40
    return min(cost, 90.0)


def _spread(values: list[float], center: float) -> float:
    """Desvio mediano: tolera algumas células fora do lugar."""
    ordered = sorted(abs(v - center) for v in values)
    return ordered[int(0.7 * (len(ordered) - 1))]


def _split_header(col: _Col, under: list[_Col]) -> list[_Col]:
    """Divide um título de várias palavras entre as colunas do corpo que ficam embaixo dele."""
    words, k = col.words, len(under)

    def distance(group: list[_Word], b: _Col) -> float:
        x0, x1 = group[0].x0, group[-1].x1
        return min(abs(x0 - b.hx0), abs(x1 - b.hx1), abs((x0 + x1) / 2 - b.mid))

    best: dict[tuple[int, int], tuple[float, list[int]]] = {(0, 0): (0.0, [])}
    for g in range(1, k + 1):
        for end in range(g, len(words) - (k - g) + 1):
            options = [
                (best[g - 1, start][0] + distance(words[start:end], under[g - 1]), best[g - 1, start][1] + [start])
                for start in range(g - 1, end)
                if (g - 1, start) in best
            ]
            if options:
                best[g, end] = min(options)
    starts = best[k, len(words)][1] + [len(words)]
    out = []
    for a, b in zip(starts, starts[1:]):
        chunk = _Chunk(words[a:b]).refresh()
        out.append(_Col(chunk.text, chunk.x0, chunk.x1, words=words[a:b]))
    return out


# ---------------------------------------------------------------------------
# Cabeçalhos
# ---------------------------------------------------------------------------


@dataclass
class _Header:
    cols: list[_Col]
    raw: list[str]  # texto normalizado de cada linha do cabeçalho
    first: int  # índice da primeira linha no documento
    count: int  # quantas linhas ocupa
    loose: list[str] = field(default_factory=list)  # títulos que cobrem várias colunas

    @property
    def signature(self) -> tuple[str, ...]:
        return tuple(normalize_text(c.name) for c in self.cols)


@dataclass
class _Region:
    """Trecho de tabela: do cabeçalho até o próximo cabeçalho."""

    header: _Header | None
    start: int  # primeira linha depois do cabeçalho
    end: int = 0
    table: int = 0
    model: _Model | None = None


def _row_like(line: _Line) -> bool:
    if len(line.chunks) < 2 or not line.has(_TYPED):
        return False
    if not line.has(_STRONG) and sum(c.kind in _TYPED for c in line.chunks) * 4 < len(line.chunks):
        return False
    return _parse_pairs(line) is None and _parse_total_line(line) is None


def _header_like(line: _Line) -> bool:
    if len(line.chunks) < 2 or line.has(_TYPED - {"code"}):
        return False
    if any(len(c.text) > 45 for c in line.chunks) or not any(c.kind == "text" for c in line.chunks):
        return False
    return _parse_pairs(line) is None and _parse_total_line_strict(line) is None


def _parse_total_line_strict(line: _Line) -> list[_Total] | None:
    """Um cabeçalho pode ter a palavra "Total"; só é linha de total se trouxer números."""
    totals = _parse_total_line(line)
    return totals or None


def _raw(line: _Line) -> str:
    return "|".join(normalize_text(c.text) for c in line.chunks)


def _find_headers(lines: list[_Line], noise: set[int]) -> tuple[dict[int, _Header], list[bool]]:
    row_like = [i not in noise and _row_like(ln) for i, ln in enumerate(lines)]
    for i, ln in enumerate(lines[:-1]):
        # Células centralizadas: data e valor podem estar em meias linhas separadas, uma célula em cada.
        nxt = lines[i + 1]
        if nxt.page == ln.page and nxt.y - ln.y < 0.95 * ln.size and not row_like[i] and not row_like[i + 1] \
                and ln.has(_STRONG) and nxt.has(_STRONG) and i not in noise and len(ln.chunks) + len(nxt.chunks) >= 2 \
                and _parse_pairs(ln) is None and _parse_total_line(nxt) is None:
            row_like[i] = True
    found: dict[int, _Header] = {}
    known: dict[str, _Header] = {}
    consumed: set[int] = set()
    last_row: int | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        text = _raw(line)
        if text in known and not row_like[i]:
            model = known[text]
            if all(i + k < len(lines) and _raw(lines[i + k]) == raw for k, raw in enumerate(model.raw)):
                header = _build_header(lines[i : i + len(model.raw)], i)
                found[i] = header
                consumed.update(range(i, i + header.count))
                i += header.count
                last_row = i - 1
                continue
        if row_like[i]:
            header = _header_above(lines, i, noise, consumed, row_like, last_row)
            if header is not None:
                found[header.first] = header
                known[header.raw[0]] = header
                consumed.update(range(header.first, header.first + header.count))
            last_row = i
        i += 1
    if not found and not any(row_like):
        header = _text_only_header(lines, noise)
        if header is not None:
            found[header.first] = header
            for k in range(header.first + header.count, len(lines)):
                row_like[k] = k not in noise and len(lines[k].chunks) >= max(2, len(header.cols) // 2) and _parse_pairs(lines[k]) is None \
                    and _parse_total_line_strict(lines[k]) is None
                if _raw(lines[k]) == header.raw[0] and header.count == 1:
                    row_like[k] = False
                    found[k] = _build_header([lines[k]], k)
    return found, row_like


def _header_above(lines, r, noise, consumed, row_like, last_row) -> _Header | None:
    row = lines[r]
    if last_row in consumed:
        return None  # primeira linha logo abaixo de um cabeçalho repetido
    stack: list[int] = []
    below = row
    for k in range(r - 1, max(-1, r - 9), -1):
        ln = lines[k]
        if k in noise:
            continue
        if ln.page != row.page or row_like[k] or k in consumed:
            break
        if below.y - ln.y > 5 * max(ln.size, below.size) or _parse_total_line_strict(ln):
            break
        if _parse_pairs(ln):
            below = ln  # grupo ("Cliente: Fulano") entre o cabeçalho e as linhas
            continue
        stack.append(k)
        below = ln
    candidates = [k for k in stack if _header_like(lines[k])]
    if not candidates:
        return None
    n = len(row.chunks)

    def score(k: int) -> tuple:
        ln = lines[k]
        overlap = sum(any(min(h.x1, c.x1) - max(h.x0, c.x0) > -12 for c in row.chunks) for h in ln.chunks)
        style = ln.font != row.font or ln.size > row.size + 0.4 or ln.atomic
        return (overlap + (1.5 if style else 0), -k)  # empate: a linha mais alta

    best = max(candidates, key=score)
    head = lines[best]
    style = head.font != row.font
    tight = 0 < row.y - head.y < 0.95 * row.size
    if tight and not style:
        return None  # parte de cima de uma célula centralizada na vertical
    if last_row is not None:
        # Já existe uma tabela em andamento: só aceita com evidência forte.
        barrier = len(stack) > 1 or lines[last_row].page != row.page or any(k not in stack for k in range(last_row + 1, r))
        enough = len(head.chunks) >= max(2, 0.6 * n)
        if not enough or not (style or (barrier and len(head.chunks) >= 3)):
            return None
        if not style and _looks_like_wrap(head, row, lines[last_row]):
            return None
    elif len(head.chunks) < max(2, 0.34 * n):
        return None

    # Cabeçalho de duas ou mais linhas: vizinhas bem próximas, com a mesma fonte.
    pitch = 1e9
    if r + 1 < len(lines) and row_like[r + 1] and lines[r + 1].page == row.page and lines[r + 1].y - row.y >= row.size \
            and len(lines[r + 1].chunks) >= 0.7 * len(row.chunks):
        pitch = lines[r + 1].y - row.y
    group = [best]
    for step in (-1, 1):
        k = best + step
        while k in stack:
            ln, near = lines[k], lines[group[0] if step < 0 else group[-1]]
            if ln.font != head.font or ln.atomic or head.atomic or ln.size > head.size + 0.6:
                break
            if any(c.kind in _TYPED or len(c.text) > 30 for c in ln.chunks):
                break
            last = max(k, group[-1])
            if not _same_header(ln, near, head, min(pitch, lines[last + 1].y - lines[last].y)):
                break
            group = [k, *group] if step < 0 else [*group, k]
            k += step
    return _build_header([lines[g] for g in group], group[0])


def _same_header(line: _Line, near: _Line, head: _Line, pitch: float) -> bool:
    """``line`` é outra linha do cabeçalho, e não um título do relatório ou de um grupo?

    Títulos quebrados ficam mais juntos do que as linhas da tabela, ou só foram
    quebrados porque a palavra seguinte não caberia na coluna. Um título de
    relatório com o mesmo espaçamento das linhas não atende a nenhum dos dois.
    """
    gap = abs(line.y - near.y)
    if gap < 0.95 * line.size:
        return True  # meia linha de distância: células centralizadas na vertical
    tight = gap < 0.9 * pitch
    if gap > 1.5 * line.size or (gap > 1.35 * line.size and not tight) or line.band != head.band:
        return False
    wraps, under = 0, []
    for c in line.chunks:
        over = [o for o in head.chunks if min(c.x1, o.x1) - max(c.x0, o.x0) > 1]
        beside = [o for o in near.chunks if min(c.x1, o.x1) - max(c.x0, o.x0) > 1] or over
        under.append(over)
        if len(over) <= 1 and len(beside) == 1:
            upper, lower = (c, beside[0]) if line.y < near.y else (beside[0], c)
            wraps += _needs_wrap(upper, lower, head, line.size)
    if len(line.chunks) >= 2:
        return tight or 2 * wraps >= len(line.chunks)
    chunk, over = line.chunks[0], under[0]
    capitals = sum(c.text[:1].isupper() for c in head.chunks) > 0.5 * len(head.chunks)
    upper, lower = (chunk, over[0] if over else None) if line.y < near.y else (over[0] if over else None, chunk)
    goes_on = bool(over) and (capitals and lower.text[:1].islower()) + bool(_OPEN_END_RE.search(upper.text))
    if chunk.x0 <= head.chunks[0].x1:
        # Na primeira coluna, um título curto ("Relatório" sobre "Data") também pareceria quebrado:
        # o texto precisa continuar ("Data do" / "atendimento").
        return wraps + goes_on + tight >= 2
    if len(over) == 1 and goes_on == 2:
        return True
    if wraps:
        return True
    if len(over) >= 2:  # título que cobre algumas colunas ("Valores" sobre "Bruto" e "Líquido")
        return tight
    if not tight:
        return False
    # Acima, no centro da tabela, é um título do relatório.
    return not over or line.y > near.y or abs(chunk.center - (head.x0 + head.x1) / 2) >= 3


_OPEN_END_RE = re.compile(r"(?:\b(?:d[eoa]s?|e|por|para|em|n[oa]|com|[ao])|[-/(.])$", re.I)


def _needs_wrap(upper: _Chunk, lower: _Chunk, head: _Line, size: float) -> bool:
    """A primeira palavra de baixo não caberia ao lado do texto de cima, na mesma coluna."""
    x0, x1 = min(upper.x0, lower.x0), max(upper.x1, lower.x1)
    rooms = [o.x0 - x0 for o in head.chunks if o.x0 >= x1 - 1][:1] + [x1 - o.x1 for o in head.chunks if o.x1 <= x0 + 1][-1:]
    word = lower.words[0]
    needed = upper.x1 - upper.x0 + 0.25 * size + word.x1 - word.x0
    return bool(rooms) and needed >= 0.93 * min(rooms)


def _looks_like_wrap(head: _Line, row: _Line, previous: _Line) -> bool:
    """Linha de texto no meio da tabela, mais perto de um registro do que um cabeçalho ficaria."""
    near = min(abs(row.y - head.y), abs(head.y - previous.y) if previous.page == head.page else 1e9)
    return near < 1.35 * row.size


def _build_header(group: list[_Line], first: int) -> _Header:
    """Une as linhas do cabeçalho por sobreposição horizontal."""
    chunks = [(ln.y, c) for ln in group for c in ln.chunks]
    loose: list[str] = []
    if len(group) > 1:
        widest = max(group, key=lambda ln: len(ln.chunks))
        kept = []
        for y, c in chunks:
            others = [o for oy, o in chunks if oy != y and min(c.x1, o.x1) - max(c.x0, o.x0) > 1]
            rows = Counter(oy for oy, o in chunks if o in others)
            if any(v >= 2 for v in rows.values()) and c not in widest.chunks:
                loose.append(c.text)  # título que cobre várias colunas
            else:
                kept.append((y, c))
        chunks = kept
    clusters: list[list[tuple[float, _Chunk]]] = []
    for y, c in sorted(chunks, key=lambda t: (t[1].x0, t[0])):
        for cluster in clusters:
            cx0, cx1 = min(o.x0 for _, o in cluster), max(o.x1 for _, o in cluster)
            overlap = min(c.x1, cx1) - max(c.x0, cx0)
            if overlap > 0.3 * min(c.x1 - c.x0, cx1 - cx0) and all(oy != y for oy, _ in cluster):
                cluster.append((y, c))
                break
        else:
            clusters.append([(y, c)])
    cols = []
    for cluster in clusters:
        cluster.sort(key=lambda t: t[0])
        words = [w for _, c in cluster for w in c.words]
        cols.append(
            _Col(_join_pieces([c.text for _, c in cluster]), min(c.x0 for _, c in cluster), max(c.x1 for _, c in cluster),
                 bounds=cluster[0][1].bounds, words=words if len(cluster) == 1 else [])
        )
    cols.sort(key=lambda c: c.hx0)
    return _Header(cols, [_raw(ln) for ln in group], first, len(group), loose)


def _text_only_header(lines: list[_Line], noise: set[int]) -> _Header | None:
    """Tabela sem datas, valores ou números: procura linhas seguidas com as mesmas colunas."""
    for i, line in enumerate(lines[:-1]):
        if i in noise or not _header_like(line):
            continue
        nxt = next((k for k in range(i + 1, len(lines)) if k not in noise), None)
        if nxt is None or lines[nxt].page != line.page or len(lines[nxt].chunks) != len(line.chunks) or not _header_like(lines[nxt]):
            continue
        if all(min(abs(a.x0 - b.x0), abs(a.x1 - b.x1), abs(a.center - b.center)) < 6 for a, b in zip(line.chunks, lines[nxt].chunks)):
            return _build_header([line], i)
    return None


# ---------------------------------------------------------------------------
# Ruído de página (cabeçalho/rodapé repetidos, numeração, data de impressão)
# ---------------------------------------------------------------------------


def _strip_page_numbers(lines: list[_Line], total_pages: int) -> tuple[list[_Line], list[str]]:
    """Tira "Página 1 de 5" das linhas; o resto da linha continua valendo."""
    removed, out = [], []
    for line in lines:
        edge = line.pos <= 2 or line.pos_end <= 3
        keep = []
        for chunk in line.chunks:
            text = chunk.text
            is_page = bool(_PAGE_RE.fullmatch(text))
            if not is_page and edge:
                m = _PAGE_SHORT_RE.fullmatch(text)
                alone = len(line.chunks) == 1 or bool(line.chunks[0].kind == "text" and _URL_RE.match(line.chunks[0].text))
                if m and int(m.group(1)) == line.page and (int(m.group(2)) == total_pages if m.group(2) else alone and line.pos_end == 0):
                    is_page = alone or (line.pos_end == 0 or line.pos == 0) and not line.has({"money"})
            (removed if is_page else keep).append(chunk.text if is_page else chunk)
        if keep:
            line.chunks = keep
            out.append(line)
    return out, removed


def _stamp_lines(lines: list[_Line]) -> set[int]:
    """Endereço da página (navegador) e "Impresso em ..."."""
    noise = set()
    for i, ln in enumerate(lines):
        first = ln.chunks[0].text
        edge = ln.pos < 8 or ln.pos_end < 5
        if (edge and _URL_RE.match(first)) or (_STAMP_RE.match(first) and not ln.has({"money"})):
            noise.add(i)
    return noise


def _repeated_lines(lines: list[_Line], header_lines: set[int]) -> set[int]:
    """Cabeçalho e rodapé de página: a mesma linha, na mesma altura, no topo ou no fim de várias páginas."""
    where: dict[str, list[tuple[int, float]]] = defaultdict(list)
    pages: dict[int, list[int]] = defaultdict(list)
    for i, ln in enumerate(lines):
        pages[ln.page].append(i)
        where[_raw(ln)].append((ln.page, ln.y))

    def repeated(ln: _Line) -> bool:
        if ln.has({"money"}) or (ln.has({"date"}) and len(ln.chunks) > 2):
            return False
        pairs = _parse_pairs(ln)
        if pairs and not all(_REPORT_LABEL_RE.fullmatch(normalize_text(p.label)) for p in pairs):
            return False
        same = {page for page, y in where[_raw(ln)] if abs(y - ln.y) <= 2.5}
        return len(same) >= max(2, 0.6 * (len(pages) - 1))

    noise: set[int] = set()
    for members in pages.values():
        top: list[int] = []
        for i in members[:8]:
            if i in header_lines or not repeated(lines[i]):
                break
            top.append(i)
        # Sem cabeçalho de tabela logo abaixo, exige um espaço que separe do primeiro registro.
        while top and top[-1] + 1 not in header_lines and top[-1] != members[-1]:
            line, below = lines[top[-1]], lines[top[-1] + 1]
            if below.y - line.y > 1.7 * below.size or abs(line.size - below.size) > 0.6:
                break
            top.pop()
        noise.update(top)
        bottom: list[int] = []
        for i in reversed(members[-5:]):
            if i in header_lines or i in noise or not repeated(lines[i]):
                break
            bottom.append(i)
        # O rodapé fica afastado da tabela; uma última linha de registro, não.
        while bottom:
            line = lines[bottom[-1]]
            above = lines[line.index - 1] if line.index > members[0] else None
            if above is None or line.y - above.y > 1.7 * above.size or abs(line.size - above.size) > 0.6:
                break
            bottom.pop()
        noise.update(bottom)
    return noise


# ---------------------------------------------------------------------------
# Documento: percorre as linhas e monta os registros
# ---------------------------------------------------------------------------


@dataclass
class _Record:
    page: int
    index: int
    table: int
    cells: dict[int, str]
    context: dict[str, str] = field(default_factory=dict)
    spans: set[int] = field(default_factory=set)  # colunas mescladas com as linhas de baixo


@dataclass
class _Body:
    """Linha do corpo da tabela já associada às colunas."""

    line: _Line
    cells: _Cells
    anchor: bool
    strong: set[int]  # colunas-chave preenchidas nesta linha


class _Document:
    def __init__(self, lines: list[_Line], pages: int):
        self.lines = lines
        self.pages = pages
        self.warnings: list[str] = []
        self.skipped: list[str] = []
        self.context_lines: list[str] = []
        self.totals: list[_Total] = []
        self.records: list[_Record] = []
        self.tables: dict[tuple[str, ...], int] = {}
        self.headers: list[list[str]] = []  # nomes das colunas de cada tabela
        self.regions: list[_Region] = []
        self.itemless = 0
        self.pair_lines: set[int] = set()  # linhas de "Rótulo: valor"

    # -- preparação -----------------------------------------------------------

    def run(self) -> None:
        for i, ln in enumerate(self.lines):
            ln.index = i
        self.noise = _stamp_lines(self.lines)
        headers, self.row_like = _find_headers(self.lines, self.noise)
        self.header_lines = {k for h in headers.values() for k in range(h.first, h.first + h.count)}
        self.noise |= _repeated_lines(self.lines, self.header_lines)
        for header in headers.values():
            for text in header.loose:
                self._context(text)
        self._make_regions(headers)
        self._find_chains()
        self._fit_models()
        self._walk()

    def _make_regions(self, headers: dict[int, _Header]) -> None:
        starts = sorted(headers)
        first_header = starts[0] if starts else len(self.lines)
        early = [i for i in range(first_header) if self.row_like[i] and i not in self.noise]
        if len(early) >= 2:  # linhas de tabela sem nenhum título acima
            self.regions.append(_Region(None, early[0], first_header))
        for n, s in enumerate(starts):
            end = starts[n + 1] if n + 1 < len(starts) else len(self.lines)
            self.regions.append(_Region(headers[s], s + headers[s].count, end))

    def _fit_models(self) -> None:
        """Um modelo por cabeçalho + posição: tabelas repetidas podem ter larguras diferentes."""
        groups: list[tuple[tuple, list[float], list[_Region]]] = []
        for region in self.regions:
            if region.header is None:
                groups.append((("",), [], [region]))
                continue
            xs = [x for c in region.header.cols for x in (c.hx0, c.hx1)]
            for sig, other, members in groups:
                if sig == region.header.signature and len(other) == len(xs) and all(abs(a - b) <= 2 for a, b in zip(xs, other)):
                    members.append(region)
                    break
            else:
                groups.append((region.header.signature, xs, [region]))
        for _sig, _xs, members in groups:
            rows = [self._whole_row(i, r) for r in members for i in range(r.start, r.end) if self.row_like[i] and i not in self.noise]
            head = members[0].header
            if head is None:
                cols = _cols_from_body(rows)
            else:
                cols = [_Col(c.name, c.hx0, c.hx1, c.bounds, words=c.words) for c in head.cols]
            model = _Model(cols)
            model.fit(rows)
            for r in members:
                r.model = model
        # Partes com o mesmo cabeçalho formam uma única tabela.
        by_header: dict[tuple[str, ...], int] = {}
        for region in self.regions:
            names = [c.name or f"Coluna {i + 1}" for i, c in enumerate(region.model.cols)]
            key = region.header.signature if region.header else ("",)
            if key not in by_header or len(self.headers[by_header[key]]) != len(names):
                by_header[key] = len(self.headers)
                self.headers.append(names)
            region.table = by_header[key]
        self._mark_wrapped_totals()
        self._find_row_bands()

    def _whole_row(self, i: int, region: _Region) -> _Line:
        """Linha com as células que só aparecem nas linhas vizinhas do mesmo registro (textos quebrados)."""
        line = self.lines[i]
        if line.atomic:
            return line
        chunks = list(line.chunks)
        for step in (-1, 1):
            k, near = i + step, line
            while region.start <= k < region.end and not self.row_like[k] and k not in self.noise:
                other = self.lines[k]
                if other.page != line.page or abs(other.y - near.y) > 1.45 * line.size or other.band != line.band \
                        or other.font != line.font or _parse_pairs(other) or _parse_total_line_strict(other):
                    break
                for c in other.chunks:
                    if not any(min(c.x1, o.x1) - max(c.x0, o.x0) > -2 for o in chunks):
                        chunks.append(c)
                k, near = k + step, other
        if len(chunks) == len(line.chunks):
            return line
        return _Line(line.page, line.y, line.size, sorted(chunks, key=lambda c: c.x0), line.font)

    _first_cell_titles: bool | None = None

    def _mark_wrapped_totals(self) -> None:
        """"Ultrassonografia abdominal" / "total  26/11/2026  R$ 294,54": a segunda linha é a do registro."""
        for i, line in enumerate(self.lines):
            if not self.row_like[i] and i not in self.noise and line.has(_STRONG) and len(line.chunks) >= 2 \
                    and _parse_total_line_strict(line) and self._wrapped_total(line) and not self.lines[i - 1].has(_STRONG):
                self.row_like[i] = True

    def _find_row_bands(self) -> None:
        """Faixas desenhadas (bordas ou fundo alternado) que contêm exatamente um registro cada."""
        self.row_bands: set[tuple[int, tuple[float, float]]] = set()
        per_table: dict[int, dict[tuple, Counter]] = defaultdict(lambda: defaultdict(Counter))
        without: Counter = Counter()
        shared: set[tuple] = set()  # faixas em que há também uma linha de total
        for region in self.regions:
            for i in range(region.start, region.end):
                line = self.lines[i]
                if line.band is not None and i not in self.noise and not line.atomic and _parse_total_line_strict(line) \
                        and not self._wrapped_total(line):
                    shared.add((line.page, line.band))
                if not self.row_like[i] or i in self.noise or line.atomic:
                    continue
                if line.band is None:
                    without[region.table] += 1
                    continue
                cells, _ = region.model.assign(line)
                kinds = {j for j, c in cells if c.kind in _TYPED and c.kind == region.model.cols[j].kind}
                per_table[region.table][line.page, line.band].update(kinds or {-1})
        for table, bands in per_table.items():
            single = [b for b, count in bands.items() if max(count.values()) == 1]
            if len(single) >= 0.95 * len(bands) and without[table] <= 0.05 * len(bands):
                self.row_bands.update(b for b in single if b not in shared)

    def _find_chains(self) -> None:
        """Linhas ligadas, sem espaço extra, a uma linha de registro logo abaixo."""
        n = len(self.lines)
        self.chain = [False] * (n + 1)
        for i in range(n - 2, -1, -1):
            a, b = self.lines[i], self.lines[i + 1]
            if a.page == b.page and b.y - a.y < 1.45 * max(a.size, b.size) and i + 1 not in self.noise \
                    and i + 1 not in self.header_lines:
                self.chain[i] = self.row_like[i + 1] or (
                    self.chain[i + 1] and _parse_pairs(b) is None
                    and (_parse_total_line_strict(b) is None or self._wrapped_total(b)))

    def _in_row_band(self, line: _Line) -> bool:
        return line.band is not None and (line.page, line.band) in self.row_bands

    # -- classificação das linhas ----------------------------------------------

    def _walk(self) -> None:
        self.block = _Blocks(self)
        region_at = {}
        for k, region in enumerate(self.regions):
            for i in range(region.start, region.end):
                region_at[i] = k
        first = self.regions[0].start if self.regions else len(self.lines)
        if self.regions and self.regions[0].header:
            first = self.regions[0].header.first
        run: list[_Body] = []
        run_region: int | None = None
        self.modes = {}
        runs: list[tuple[int, list[_Body]]] = []
        events: list[tuple[int, str, object]] = []

        def close_run() -> None:
            nonlocal run
            if run:
                runs.append((run_region, run))
            run = []

        for i, line in enumerate(self.lines):
            if i in self.noise:
                self._context(line.text)
                continue
            if i in self.header_lines:
                if region_at.get(i - 1) is not None and i - 1 not in self.header_lines:
                    # Cabeçalho repetido no topo da página não separa uma célula que continua.
                    if not (line.pos <= 8 and run and run[-1].line.page != line.page):
                        close_run()
                continue
            k = region_at.get(i)
            if k is None or (k is not None and i < first):
                self._outside(line, events)
                continue
            if k != run_region:
                if run and not self._same_table(run_region, k):
                    close_run()
                elif run and run[-1].line.page == line.page:
                    close_run()
                run_region = k
            body = self._classify(line, self.regions[k], run, events)
            if body is None:
                if events and events[-1][0] == i:
                    close_run()
                continue
            run.append(body)
        close_run()

        for k, bodies in runs:
            self.modes.setdefault(self.regions[k].table, []).append((k, bodies))
        for table, members in self.modes.items():
            self._assemble(table, members, events)
        events.sort(key=lambda e: e[0])
        self._first_group(events)
        self.pair_lines = {index for index, kind, _ in events if kind == "pairs"}
        self._trailing_text(events)
        self.block.resolve(events)

    def _first_group(self, events: list) -> None:
        """O título do primeiro grupo fica acima da primeira tabela, onde se parece com texto solto."""
        groups = [payload[1] for _, kind, payload in events if kind == "pairs" and payload[0][0].label == DEFAULT_GROUP]
        if not groups or not self.regions or self.regions[0].header is None:
            return
        k = self.regions[0].header.first - 1
        while k in self.noise:
            k -= 1
        for n, (index, kind, line) in enumerate(events):
            if index == k and kind == "text" and len(line.chunks) == 1 and any(
                g.font == line.font and abs(g.size - line.size) < 0.3 and abs(g.x0 - line.x0) < 2 for g in groups
            ):
                c = line.chunks[0]
                pair = _Pair(DEFAULT_GROUP, c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)
                events[n] = (index, "pairs", ([pair], line))

    def _same_table(self, a: int | None, b: int) -> bool:
        return a is not None and self.regions[a].table == self.regions[b].table

    def _outside(self, line: _Line, events: list) -> None:
        """Linha antes da primeira tabela (ou documento sem tabela)."""
        totals = _parse_total_line_strict(line)
        pairs = _parse_pairs(line)
        if totals:
            events.append((line.index, "total", (totals, pairs, line)))
        elif pairs:
            events.append((line.index, "pairs", (pairs, line)))
        elif len(line.chunks) == 1 and _LONE_DATE_RE.fullmatch(line.chunks[0].text) and self.regions:
            events.append((line.index, "pairs", ([self._date_pair(line)], line)))
        else:
            events.append((line.index, "text", line))

    def _date_pair(self, line: _Line) -> _Pair:
        c = line.chunks[0]
        m = re.search(_DATE, c.text)
        return _Pair("Data", m.group() if m else c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)

    def _classify(self, line: _Line, region: _Region, run: list[_Body], events: list) -> _Body | None:
        i, model = line.index, region.model
        totals = None if self._wrapped_total(line) else _parse_total_line(line)
        cells, worst = model.assign(line)
        by_col: dict[int, list[_Chunk]] = defaultdict(list)
        for j, c in cells:
            by_col[j].append(c)
        strong = {j for j, cs in by_col.items() if model.cols[j].kind in _STRONG and any(c.kind == model.cols[j].kind for c in cs)}
        weak = {j for j, cs in by_col.items() if model.cols[j].kind in {"int", "code", "percent"} and any(c.kind in _TYPED for c in cs)}
        date_hit = any(model.cols[j].kind == "date" for j in strong)

        if totals is not None and not date_hit:
            if totals:
                for t in totals:
                    t.column = self._total_column(t, cells, model)
                events.append((i, "total", (totals, _parse_pairs(line), line)))
                return None
            following = self._next_line(i)
            if following is not None and _only_numbers(following) and not self.row_like_fit(following, region):
                below, _ = model.assign(following)
                for c in following.chunks:
                    for kind, amount in _numbers_in(c.text):
                        t = _Total(line.chunks[0].text.rstrip(" :"), kind, amount, line.page, i, chunk=c)
                        t.column = self._total_column(t, below, model)
                        totals.append(t)
                self.noise.add(following.index)
                events.append((i, "total", (totals, None, line)))
                return None

        if self._extends_total_label(line, events):
            return None
        pairs = _parse_pairs(line)
        if pairs and not (strong and len(by_col) >= max(2, 0.5 * len(model.cols)) and not line.chunks[0].text.endswith(":")):
            if not self._continues(line, cells, worst, run, model, only_middle=True):
                events.append((i, "pairs", (pairs, line)))
                return None
        if ((strong or weak) and len(by_col) >= 2 or (strong and self.row_like[i])) and worst <= 45:
            return _Body(line, cells, True, strong or weak)
        if len(line.chunks) == 1 and _LONE_DATE_RE.fullmatch(line.chunks[0].text) and not self._tight(line, run, 0.95) \
                and not self._time_below(line):
            if not self._continues(line, cells, worst, run, model, only_middle=True):
                events.append((i, "pairs", ([self._date_pair(line)], line)))
                return None
        if len(line.chunks) == 1 and line.chunks[0].kind in _TYPED and strong and not self._tight(line, run, 1.45):
            events.append((i, "loose", line))
            return None
        if worst <= 45 and (line.atomic or self._continues(line, cells, worst, run, model)):
            filled = len(by_col)
            anchor = line.atomic and (filled >= 2 or len(model.cols) == 1) or (
                not line.atomic and filled >= 2 and filled >= 0.5 * len(model.cols) and not self._wraps(cells, run, model))
            if line.atomic and filled == 1 and not line.chunks[0].bounds:
                anchor = False
            if line.atomic and not anchor:
                if self._cut_cell(line, cells, run, model):
                    return _Body(line, cells, False, set())
                return self._group_or_loose(line, cells, region, events, run)
            if anchor and line.atomic and self._page_break_piece(line, cells, run, model):
                anchor = False
            return _Body(line, cells, anchor, strong or weak)
        if len(by_col) >= 2 and len(by_col) >= 0.5 * len(model.cols) and worst <= 45:
            return _Body(line, cells, True, strong or weak)
        return self._group_or_loose(line, cells, region, events, run)

    def _wrapped_total(self, line: _Line) -> bool:
        """"Ultrassonografia abdominal" / "total": a palavra é o resto de uma célula, não uma linha de total."""
        first = next((c for c in line.chunks if c.kind == "text"), None)
        if first is None or not first.text[:1].islower() or line.index == 0:
            return False
        above = self.lines[line.index - 1]
        half_value = any(_CURRENCY_ONLY_RE.fullmatch(c.text) for c in above.chunks)  # "R$" em cima, número embaixo
        if above.has(_STRONG) and line.has(_STRONG) and not half_value:
            return False  # "total  R$ 750,00" logo abaixo de um registro completo é mesmo um total
        return above.page == line.page and line.y - above.y < 1.45 * line.size and above.font == line.font and any(
            min(c.x1, first.x1) - max(c.x0, first.x0) > 0 for c in above.chunks
        )

    def _extends_total_label(self, line: _Line, events: list) -> bool:
        """Segunda linha de um rótulo de total ("Total do" / "cliente")."""
        if not events or events[-1][1] != "total" or len(line.chunks) != 1 or line.has(_TYPED):
            return False
        totals, _, above = events[-1][2]
        first = above.chunks[0]
        if above.page != line.page or line.index - above.index > 2 or line.y - above.y > 1.45 * line.size \
                or line.font != above.font or abs(line.x0 - first.x0) > 2 or first.x1 - first.x0 > 160:
            return False
        for t in totals:
            if t.label and first.text.startswith(t.label):
                t.label = f"{t.label} {line.text}"
        events[-1] = (events[-1][0], "total", (totals, None, above))
        self.noise.add(line.index)
        return True

    def row_like_fit(self, line: _Line, region: _Region) -> bool:
        cells, worst = region.model.assign(line)
        return len({j for j, _ in cells}) >= 0.5 * len(region.model.cols) and any(c.kind == "date" for _, c in cells)

    def _cut_cell(self, line: _Line, cells: _Cells, run: list[_Body], model: _Model) -> bool:
        """Grade com uma célula só, na largura da coluna, no topo da página: fim de um registro da página anterior."""
        if not run or run[-1].line.page == line.page:
            return False
        if any(j == 0 for j, _ in cells) and not self._time_of(cells, run) \
                and (self._titles_in_first_cell() or not self._filled_above(cells, run)):
            return False
        return all(
            c.bounds and model.cols[j].bounds and abs(c.bounds[0] - model.cols[j].bounds[0]) < 3
            and abs(c.bounds[1] - model.cols[j].bounds[1]) < 3 for j, c in cells
        )

    def _page_break_piece(self, line, cells, run, model) -> bool:
        """Resto de uma linha da grade cortada pela quebra de página."""
        if not run or run[-1].line.page == line.page:
            return False
        keys = {j for j, c in enumerate(model.cols) if c.kind in _STRONG}
        mine = {j for j, _ in cells}
        if self._time_of(cells, run):  # "10/04/2026" no fim de uma página e "18:52" no começo da outra
            return not any(c.kind in _STRONG for _, c in cells) and self._filled_above(cells, run)
        return bool(keys) and not mine & keys and len(mine) < 0.5 * len(model.cols)

    @staticmethod
    def _filled_above(cells: _Cells, run: list[_Body]) -> bool:
        """Todas as colunas desta linha têm texto no último registro lido."""
        start = next((k for k in range(len(run) - 1, -1, -1) if run[k].anchor), 0)
        return {j for j, _ in cells} <= {j for b in run[start:] for j, _ in b.cells}

    @staticmethod
    def _time_of(cells: _Cells, run: list[_Body]) -> bool:
        """Há uma hora solta na coluna em que o último registro tem uma data sem hora."""
        start = next((k for k in range(len(run) - 1, -1, -1) if run[k].anchor), 0)
        dates = {j for b in run[start:] for j, c in b.cells if c.kind == "date" and _LONE_DATE_RE.fullmatch(c.text)}
        return any(c.kind == "time" and j in dates for j, c in cells)

    def _titles_in_first_cell(self) -> bool:
        """O relatório usa linhas só com a primeira célula preenchida como título de grupo?"""
        if self._first_cell_titles is None:
            first = next((i for i, row in enumerate(self.row_like) if row), 0)
            self._first_cell_titles = any(
                ln.atomic and len(ln.chunks) == 1 and i > 0 and self.lines[i - 1].page == ln.page
                and (self.row_like[i - 1] or (i < first and i - 1 in self.header_lines)) and self._leads_to_rows(i)
                for i, ln in enumerate(self.lines)
            )
        return self._first_cell_titles

    def _group_or_loose(self, line, cells, region, events, run) -> None:
        """Linha de um texto só: título de grupo, se vier antes de registros; senão, sobra."""
        follows = self._leads_to_rows(line.index)
        if len(line.chunks) == 1 and line.chunks[0].kind in {"text", "code"} and follows and len(line.text) <= 120:
            c = line.chunks[0]
            left = min(col.zone[0] for col in region.model.cols)
            if c.x0 <= left + 4 * line.size or line.atomic:
                pair = _Pair(DEFAULT_GROUP, c.text, line.page, line.index, c.x0, c.x0, value_x1=c.x1)
                events.append((line.index, "pairs", ([pair], line)))
                return None
        events.append((line.index, "loose", line))
        return None

    def _next_line(self, i: int) -> _Line | None:
        for k in range(i + 1, min(i + 6, len(self.lines))):
            if k not in self.noise and k not in self.header_lines:
                return self.lines[k]
        return None

    def _leads_to_rows(self, i: int) -> bool:
        for k in range(i + 1, min(i + 9, len(self.lines))):
            if k in self.noise:
                continue
            if k in self.header_lines or self.row_like[k]:
                return True
            if _parse_total_line_strict(self.lines[k]):
                return False
        return False

    def _neighbors(self, line: _Line) -> tuple[float, float]:
        """Distância até a linha de cima e até a de baixo, na mesma página."""
        before = after = 1e9
        if line.index > 0:
            up = self.lines[line.index - 1]
            if up.page == line.page:
                before = line.y - up.y
        if line.index + 1 < len(self.lines):
            down = self.lines[line.index + 1]
            if down.page == line.page:
                after = down.y - line.y
        return before, after

    def _tight(self, line: _Line, run: list[_Body], factor: float) -> bool:
        before, after = self._neighbors(line)
        return min(before if run else 1e9, after) < factor * line.size

    def _continues(self, line, cells, worst, run, model, only_middle: bool = False) -> bool:
        """A linha é continuação de uma célula quebrada (e não um título ou registro novo)?"""
        before, after = self._neighbors(line)
        size = line.size
        same_band = self._in_row_band(line)
        if same_band and (not only_middle or line.x0 > model.cols[0].zone[1]) and self._linked_in_band(line):
            return True
        near_row = (run and before < 0.95 * size) or (after < 0.95 * size and self._is_body_next(line))
        if near_row:
            return True
        if only_middle:
            return False
        for j, c in cells:
            kind = model.cols[j].kind
            if kind in _STRONG and c.kind == "text" and not (kind == "money" and _CURRENCY_ONLY_RE.fullmatch(c.text)):
                return False
        if worst > 8 and any(c.x1 > model.cols[j].right + 40 for j, c in cells):
            return False
        page_start = bool(run) and run[-1].line.page != line.page
        if not run and not (after < 1.45 * size and self._is_body_next(line)):
            return False
        if not page_start and min(before, after if self._is_body_next(line) else 1e9) > 1.55 * size:
            return False
        reference = run[-1].line if run else next((self.lines[k] for k in range(line.index + 1, len(self.lines)) if self.row_like[k]), line)
        fonts = {w.font for c in reference.chunks for w in c.words}
        if line.font not in fonts or abs(line.size - reference.size) > 1.2:
            return False
        first_only = all(j == 0 for j, _ in cells)
        if first_only and run and before <= after:
            return self._wraps(cells, run, model)
        return True

    def _linked_in_band(self, line: _Line) -> bool:
        """As linhas de um registro são seguidas; uma linha afastada na mesma faixa é um título de grupo."""
        near = [
            abs(other.y - line.y) / (1.6 if other.font == line.font else 1.3)
            for other in (self.lines[k] for k in (line.index - 1, line.index + 1) if 0 <= k < len(self.lines))
            if (other.page, other.band) == (line.page, line.band)
        ]
        return not near or min(near) <= line.size

    def _time_below(self, line: _Line) -> bool:
        """"03/11/2026" com "14:30" logo embaixo, na mesma coluna: uma célula de duas linhas."""
        if line.index + 1 >= len(self.lines):
            return False
        below = self.lines[line.index + 1]
        return below.page == line.page and below.y - line.y < 1.45 * line.size and any(
            c.kind == "date" and _LONE_DATE_RE.fullmatch(c.text) and o.kind == "time" and min(o.x1, c.x1) > max(o.x0, c.x0)
            for c in line.chunks for o in below.chunks
        )

    def _is_body_next(self, line: _Line) -> bool:
        return self.chain[line.index]

    def _wraps(self, cells: _Cells, run: list[_Body], model: _Model) -> bool:
        """A quebra é plausível: a primeira palavra não caberia na linha de cima da mesma coluna?"""
        good = bad = 0
        for j, c in cells:
            above = None
            for body in reversed(run[-6:]):
                above = next((o for k, o in body.cells if k == j), None)
                if above is not None or body.anchor:
                    break
            if above is None:
                bad += 1
                continue
            first = c.words[0]
            needed = (above.x1 - above.x0) + 0.25 * run[-1].line.size + (first.x1 - first.x0)
            if needed >= 0.93 * model.cols[j].width or above.text[-1:] in "-/,(":
                good += 1
            else:
                bad += 1
        return good > bad

    @staticmethod
    def _total_column(total: _Total, cells: _Cells, model: _Model) -> int | None:
        for j, c in cells:
            if c is total.chunk:
                kind = model.cols[j].kind
                if (total.kind == "valor" and kind == "money") or (total.kind == "quantidade" and kind == "int"):
                    return j
        return None

    # -- montagem dos registros --------------------------------------------------

    def _assemble(self, table: int, members: list[tuple[int, list[_Body]]], events: list) -> None:
        bodies = [b for _, run in members for b in run]
        loose = [b for b in bodies if not b.line.atomic]
        banded = sum(self._in_row_band(b.line) for b in loose)
        if banded >= 0.8 * len(loose):
            for k, run in members:
                self._emit_groups(k, self._group_by_band(run, _hole_size(bodies)), events)
            return
        self._keep_primary_anchors(bodies)
        hole = _hole_size(bodies)
        best = None
        for mode in ("top", "middle", "bottom"):
            groups, cost, doubtful = [], 0.0, []
            for k, run in members:
                g, c, d = _group_lines(run, mode, hole)
                groups.append((k, g))
                cost += c + _TIE * sum(_height(record) for record in g)  # no empate, as linhas mais próximas
                doubtful += d
            if best is None or cost < best[0] - 1e-6:
                best = (cost, groups, doubtful)
        for k, groups in best[1]:
            self._emit_groups(k, groups, events)
        if best[2]:
            pages = sorted({b.line.page for b in best[2]})
            n = len(best[2])
            self.warnings.append(
                f"{n} registro{'s' if n != 1 else ''} com células de várias linhas em posição ambígua "
                f"({_page_list(pages).lower()}): confira se cada texto ficou no registro certo."
            )

    def _keep_primary_anchors(self, bodies: list[_Body]) -> None:
        """Data em uma linha e valor meia linha abaixo, nunca juntos, são pedaços do mesmo registro.

        A coluna-chave mais presente define os registros; as outras linhas com data ou
        valor só abrem um registro próprio se não completarem o vizinho.
        """
        anchored = Counter(j for b in bodies if b.anchor for j in b.strong)
        if not anchored:
            return
        seen = Counter(j for b in bodies if not b.line.atomic for j in b.strong) or anchored
        key = min(seen, key=lambda j: (-seen[j], -anchored[j], j))
        for b in bodies:
            if key in b.strong and not b.line.atomic:
                b.anchor = True  # a chave sozinha na sua linha também marca um registro
        for a, b in zip(bodies, bodies[1:]):
            if a.anchor and b.anchor and not a.line.atomic and self._time_below(a.line):
                (a if len(b.strong) > len(a.strong) else b).anchor = False
        main = [i for i, b in enumerate(bodies) if b.anchor and key in b.strong]
        for i, b in enumerate(bodies):
            if not b.anchor or key in b.strong or b.line.atomic:
                continue
            # Linhas a menos de uma altura de letra uma da outra não podem ser registros diferentes.
            if any(0 <= m < len(bodies) and bodies[m].line.page == b.line.page
                   and abs(bodies[m].line.y - b.line.y) < 0.95 * b.line.size for m in (i - 1, i + 1)):
                b.anchor = False
                continue
            k = bisect_right(main, i)
            for m in main[max(k - 1, 0) : k + 1]:
                other = bodies[m]
                if other.line.page != b.line.page:
                    continue
                distance = abs(other.line.y - b.line.y) / min(b.line.size, other.line.size)
                if distance < 0.95 or (distance < 1.45 and b.strong and not b.strong & other.strong):
                    b.anchor = False

    def _group_by_band(self, bodies: list[_Body], hole: float) -> list[list[_Body]]:
        groups: list[list[_Body]] = []
        for b in bodies:
            previous = groups[-1][-1] if groups else None
            if previous and not b.line.atomic and (b.line.page, b.line.band) == (previous.line.page, previous.line.band) \
                    and not (b.strong & {j for o in groups[-1] for j in o.strong}) and b.line.y - previous.line.y <= hole:
                groups[-1].append(b)
            elif previous and not b.strong and previous.line.page != b.line.page and not (b.line.atomic and b.anchor) \
                    and self._apart_below(b.line, hole):
                groups[-1].append(b)  # célula cortada pela quebra de página
            else:
                groups.append([b])
        return groups

    def _apart_below(self, line: _Line, hole: float) -> bool:
        """Entre esta linha e o próximo registro há um espaço maior que uma entrelinha."""
        for a, b in zip(self.lines[line.index :], self.lines[line.index + 1 :]):
            if b.page != line.page or b.y - a.y > hole or b.band != line.band:
                return True
            if self.row_like[b.index]:
                return False
        return True

    def _emit_groups(self, region: int, groups: list[list[_Body]], events: list) -> None:
        model = self.regions[region].model
        for group in groups:
            filled = {j for b in group for j, _ in b.cells}
            anchor = next((b for b in group if b.anchor), None)
            if anchor is None and len(filled) < 2 and len(model.cols) > 1:
                for b in group:
                    self._group_or_loose(b.line, b.cells, self.regions[region], events, [])
                continue
            cells: dict[int, str] = {}
            pieces: dict[int, list[str]] = defaultdict(list)
            spans: set[int] = set()
            for b in group:
                here: dict[int, list[_Chunk]] = defaultdict(list)
                for n, (j, c) in enumerate(b.cells):
                    here[j].append(c)
                    if n in b.line.rowspans:
                        spans.add(j)
                for j, parts in here.items():
                    pieces[j].append(_join_same_line(parts))
            for j, parts in pieces.items():
                cells[j] = _join_pieces(parts)
            lead = anchor or group[0]
            self.records.append(_Record(lead.line.page, lead.line.index, self.regions[region].table, cells, spans=spans))

    # -- textos fora da tabela -----------------------------------------------------

    def _context(self, text: str) -> None:
        if text and text not in self.context_lines[-40:]:
            self.context_lines.append(text)

    def _trailing_text(self, events: list) -> None:
        """Texto sem dados depois da última linha é rodapé; no meio da tabela, é sobra."""
        rows = sorted(r.index for r in self.records)
        for index, kind, payload in events:
            if kind == "text":
                continue
            if kind == "loose":
                line: _Line = payload
                after = bisect_right(rows, index)
                next_header = any(h > index for h in self.header_lines)
                if (after == len(rows) or (next_header and not self._rows_before_header(index, rows))) and not line.has(_STRONG):
                    self._context(line.text)
                else:
                    self.skipped.append(f"Pág. {line.page}: {line.text}")

    def _rows_before_header(self, index: int, rows: list[int]) -> bool:
        header = min((h for h in self.header_lines if h > index), default=len(self.lines))
        k = bisect_right(rows, index)
        return k < len(rows) and rows[k] < header


def _join_same_line(parts: list[_Chunk]) -> str:
    out = parts[0].text
    for a, b in zip(parts, parts[1:]):
        out += ("" if b.words[0].join == "+" or 0 <= b.x0 - a.x1 < 0.8 else " ") + b.text
    return out


def _only_numbers(line: _Line) -> bool:
    return all(c.kind in {"money", "int"} for c in line.chunks)


def _cols_from_body(rows: list[_Line]) -> list[_Col]:
    counts = Counter(len(r.chunks) for r in rows)
    m = max(counts, key=lambda k: (counts[k], k))
    model_rows = [r for r in rows if len(r.chunks) == m]
    return [
        _Col("", statistics.median(r.chunks[j].x0 for r in model_rows), statistics.median(r.chunks[j].x1 for r in model_rows))
        for j in range(m)
    ]


def _hole_size(bodies: list[_Body]) -> float:
    """Distância entre linhas que já não é entrelinha: acima dela, começa outro registro."""
    last: dict[int, _Line] = {}
    steps: list[float] = []
    size = statistics.median(b.line.size for b in bodies) if bodies else 10.0
    for b in bodies:
        for j, _ in b.cells:
            above = last.get(j)
            if above is not None and above.page == b.line.page and b.line.y - above.y >= 0.95 * size:
                steps.append(b.line.y - above.y)
            last[j] = b.line
    if not steps:
        return 1.6 * size
    steps.sort()
    leading = steps[min(len(steps) // 100 + 1, len(steps) - 1)]  # a menor, sem contar um caso isolado
    return min(1.25 * leading, 1.6 * size) if leading < 1.6 * size else 1.6 * size


def _group_lines(bodies: list[_Body], mode: str, hole: float) -> tuple[list[list[_Body]], float, list[_Body]]:
    """Junta as continuações ao registro certo, supondo células alinhadas no topo, no meio ou na base.

    Devolve os grupos, o custo (quantas células contrariam o alinhamento) e os registros duvidosos.
    """
    anchors = [i for i, b in enumerate(bodies) if b.anchor]
    if not anchors:
        return [bodies], 0.5, []
    gaps = [list(range(a + 1, b)) for a, b in zip([-1, *anchors], [*anchors, len(bodies)])]
    orphans: list[int] = []
    if mode == "top":
        orphans, cuts = gaps[0], [0, *(len(g) for g in gaps[1:])]
        gaps[0] = []
    elif mode == "bottom":
        orphans, cuts = gaps[-1], [0] * len(gaps)
        gaps[-1] = []
    else:
        cuts = _best_cuts(bodies, anchors, gaps, hole)
    groups, doubtful, cost = [], [], 0.6 * len(orphans)
    for n, a in enumerate(anchors):
        members = [*gaps[n][cuts[n] :], a, *gaps[n + 1][: cuts[n + 1]]]
        wrong = _misaligned(bodies, members, mode) + _holes(bodies, members, hole)
        if wrong:
            cost += wrong
            doubtful.append(bodies[a])
        groups.append(members)
    if orphans:
        groups += [[i] for i in orphans]
        groups.sort(key=lambda g: g[0])
    return [[bodies[i] for i in g] for g in groups], cost, doubtful


def _best_cuts(bodies: list[_Body], anchors: list[int], gaps: list[list[int]], hole: float) -> list[int]:
    """Para cada intervalo entre registros, quantas linhas ficam com o registro de cima (células centralizadas)."""
    best: dict[int, tuple[float, list[int]]] = {0: (0.0, [0])}  # tudo antes do 1º registro é dele
    for n, a in enumerate(anchors):
        above, below = gaps[n], gaps[n + 1]
        last = n == len(anchors) - 1
        following: dict[int, tuple[float, list[int]]] = {}
        for cut in [len(below)] if last else range(len(below) + 1):
            options = []
            for start, (cost, path) in best.items():
                members = [*above[start:], a, *below[:cut]]
                extra = 2.0 * _holes(bodies, members, hole)
                if any(bodies[i].line.page != bodies[a].line.page for i in members):
                    extra += 2  # cortado pela quebra de página: o alinhamento não diz nada
                else:
                    extra += _misaligned(bodies, members, "middle")
                options.append((cost + extra, path))
            cost, path = min(options, key=lambda o: o[0])
            if below and not last:  # em caso de empate, corta no maior espaço
                seq = [a, *below, anchors[n + 1]]
                up, down = bodies[seq[cut]].line, bodies[seq[cut + 1]].line
                cost -= 0.004 * min(down.y - up.y if up.page == down.page else 50.0, 50.0)
            following[cut] = (cost, [*path, cut])
        best = following
    return min(best.values(), key=lambda o: o[0])[1]


_TIE = 1e-5


def _height(record: list[_Body]) -> float:
    """Altura ocupada pelo registro, em alturas de letra."""
    lines = [b.line for b in record]
    return sum((b.y - a.y) / b.size if a.page == b.page else 3.0 for a, b in zip(lines, lines[1:]))


def _holes(bodies: list[_Body], members: list[int], hole: float) -> int:
    """Espaços maiores que uma entrelinha dentro do registro: sinal de que são registros diferentes."""
    lines = [bodies[i].line for i in members]
    return sum(a.page == b.page and b.y - a.y > hole for a, b in zip(lines, lines[1:]))


def _misaligned(bodies: list[_Body], members: list[int], mode: str) -> float:
    """Quantas células do registro não começam (topo), centralizam (meio) ou terminam (base) juntas."""
    if len(members) == 1:
        return 0.0
    page = bodies[members[0]].line.page
    ys: dict[int, list[float]] = defaultdict(list)
    for i in members:
        line = bodies[i].line
        if line.page == page:
            for j, _ in bodies[i].cells:
                ys[j].append(line.y)
    if len(ys) < 2:
        return 0.0
    points = {
        "top": [min(v) for v in ys.values()],
        "bottom": [max(v) for v in ys.values()],
        "middle": [(min(v) + max(v)) / 2 for v in ys.values()],
    }[mode]
    size = bodies[members[0]].line.size
    target = min(points) if mode == "top" else max(points) if mode == "bottom" else statistics.median(points)
    return float(sum(abs(p - target) > 0.3 * size for p in points))


# ---------------------------------------------------------------------------
# Blocos: rótulos que valem para as linhas abaixo (grupos e fichas)
# ---------------------------------------------------------------------------


@dataclass
class _Entry:
    pair: _Pair
    total: _Total | None = None


class _Blocks:
    """Liga os rótulos aos registros e transforma fichas sem tabela em registros."""

    def __init__(self, doc: _Document):
        self.doc = doc
        self.rank: dict[str, int] = {}
        self.names: dict[str, str] = {}
        self.current: dict[str, str] = {}
        self.block_rows: list[_Record] = []
        self.pending: list[_Entry] = []
        self.blocks = 0
        self.labels_per_block: list[int] = []
        self.report_pairs: list[_Pair] = []

    def resolve(self, events: list[tuple[int, str, object]]) -> None:
        doc = self.doc
        self._mark_report_labels(events)
        stream = [(i, 0, kind, payload) for i, kind, payload in events] + [(r.index, 1, "row", r) for r in doc.records]
        stream.sort(key=lambda e: (e[0], e[1]))
        self.has_rows = bool(doc.records)
        last_pairs: tuple[list[_Pair], _Line] | None = None
        previous = -1
        for index, _, kind, payload in stream:
            if kind == "row":
                self._settle(True)
                payload.context = dict(self.current)
                self.block_rows.append(payload)
                last_pairs = None
            elif kind == "pairs":
                pairs, line = payload
                self._add_pairs(pairs)
                last_pairs = (pairs, line)
            elif kind == "total":
                totals, pairs, line = payload
                self._add_totals(totals, pairs)
                last_pairs = None
            elif kind == "text" or kind == "loose":
                line = payload
                if last_pairs and previous == index - 1 and _extends_value(line, last_pairs[0], last_pairs[1]):
                    _append_value(line, last_pairs[0])
                    last_pairs = (last_pairs[0], line)
                    if kind == "loose":
                        text = f"Pág. {line.page}: {line.text}"
                        if text in doc.skipped:
                            doc.skipped.remove(text)
                elif kind == "text":
                    doc._context(line.text)
                    if line.has(_STRONG) and len(line.chunks) > 1 and self.has_rows is False:
                        doc.skipped.append(f"Pág. {line.page}: {line.text}")
            previous = index
        self._settle(False)

    def _mark_report_labels(self, events: list) -> None:
        values: dict[str, set[str]] = defaultdict(set)
        for _, kind, payload in events:
            pairs = payload[0] if kind == "pairs" else payload[1] if kind == "total" else None
            for p in pairs or []:
                values[normalize_text(p.label)].add(p.value)
        self.report = {k for k, v in values.items() if _REPORT_LABEL_RE.fullmatch(k) and len(v) == 1}
        self.report |= {k for k, v in values.items() if v and all(normalize_text(x) in _ALL_VALUES for x in v)}
        # "Ficha de atendimento" acima de cada ficha é um título repetido, não um dado.
        group = normalize_text(DEFAULT_GROUP)
        times = sum(p.label == DEFAULT_GROUP for _, kind, payload in events if kind == "pairs" for p in payload[0])
        self.title = next(iter(values[group])) if times > 1 and len(values[group]) == 1 else None
        self.distinct = {k: len(v) for k, v in values.items()}

    def _add_pairs(self, pairs: list[_Pair]) -> None:
        for p in pairs:
            key = normalize_text(p.label)
            if p.label == DEFAULT_GROUP and p.value == self.title:
                self.doc._context(p.value)
            elif key in self.report:
                self.doc._context(f"{p.label}: {p.value}")
                self.report_pairs.append(p)
            else:
                self.pending.append(_Entry(p))

    def _add_totals(self, totals: list[_Total], pairs: list[_Pair] | None) -> None:
        used = set()
        for t in totals:
            t.group_values = tuple(v for v in self.current.values() if v)
            pair = next((p for p in pairs or [] if normalize_text(p.label).startswith(normalize_text(t.label)[:30]) and id(p) not in used), None)
            if pair is not None:
                used.add(id(pair))
                self.pending.append(_Entry(pair, t))
            else:
                self.pending.append(_Entry(_Pair(t.label, "", t.page, t.index, 0, 0), t))
        labels = {normalize_text(t.label) for t in totals}
        rest = [p for p in pairs or [] if id(p) not in used and normalize_text(p.label) not in labels and not _is_total_text(p.label)]
        self._add_pairs(rest)

    # -- fechamento de blocos -----------------------------------------------------

    def _settle(self, leads_to_row: bool) -> None:
        pending, self.pending = self.pending, []
        if not pending:
            return
        doc = self.doc
        if self.block_rows:
            cut = next((k for k, e in enumerate(pending) if e.total is None and normalize_text(e.pair.label) in self.current), None)
            trailing = pending if cut is None else pending[:cut]
            rest = [] if cut is None else pending[cut:]
            if cut is None and leads_to_row:
                # Rótulos novos seguidos de linhas: subgrupo. Totais continuam sendo do bloco anterior.
                first = next((k for k, e in enumerate(pending) if e.total is None), len(pending))
                trailing, rest = pending[:first], pending[first:]
            for e in trailing:
                if e.total is not None:
                    doc.totals.append(e.total)
                else:
                    self._register(e.pair)
                    for r in self.block_rows:
                        r.context.setdefault(normalize_text(e.pair.label), e.pair.value)
            # Rótulos repetidos no topo da página seguinte: o bloco continua.
            while rest and self.block_rows[-1].page != rest[0].pair.page and rest[0].total is None \
                    and self.current.get(normalize_text(rest[0].pair.label)) == rest[0].pair.value and leads_to_row:
                rest = rest[1:]
            if not rest:
                return
            pending = rest
            self.block_rows = []

        segments: list[list[_Entry]] = [[]]
        seen: set[str] = set()
        for e in pending:
            key = normalize_text(e.pair.label)
            if e.total is None and key in seen:
                segments.append([])
                seen = set()
            if e.total is None:
                seen.add(key)
            segments[-1].append(e)
        for n, segment in enumerate(segments):
            last = n == len(segments) - 1
            self._open(segment)
            if last and leads_to_row:
                doc.totals += [e.total for e in segment if e.total is not None]
                self.labels_per_block.append(sum(e.total is None for e in segment))
            else:
                self._itemless(segment, len(segments))

    def _register(self, pair: _Pair) -> None:
        key = normalize_text(pair.label)
        if key not in self.rank:
            self.rank[key] = len(self.rank)
            self.names[key] = pair.label

    def _open(self, segment: list[_Entry]) -> None:
        """Atualiza os rótulos vigentes; mudar um rótulo apaga os que vêm depois dele."""
        self.blocks += 1
        fresh: set[str] = set()
        for e in segment:
            if e.total is not None:
                continue
            key = normalize_text(e.pair.label)
            self._register(e.pair)
            for other in [k for k in self.current if self.rank[k] > self.rank[key] and k not in fresh]:
                del self.current[other]
            self.current[key] = e.pair.value
            fresh.add(key)

    def _itemless(self, segment: list[_Entry], blocks: int) -> None:
        """Bloco de rótulos sem tabela: vira um registro se tiver dados suficientes."""
        doc = self.doc
        own = [e for e in segment if e.total is None]
        useful = [e for e in own if e.pair.value and not _CLINIC_LABEL_RE.fullmatch(normalize_text(e.pair.label))]
        needed = 2 if blocks > 1 and not self.has_rows else 3
        if len(useful) < needed:
            doc.totals += [e.total for e in segment if e.total is not None]
            if own and self.has_rows and useful:
                doc.skipped.append(f"Pág. {own[0].pair.page}: " + "   ".join(f"{e.pair.label}: {e.pair.value}" for e in own))
            else:
                for e in own:
                    doc._context(f"{e.pair.label}: {e.pair.value}")
                    self._declare_amount(e.pair)
            return
        record = _Record(own[0].pair.page, own[0].pair.index, -1, {}, dict(self.current))
        for e in segment:
            if e.total is not None:
                pair = e.pair
                if not pair.value:
                    pair = _Pair(e.total.label, str(e.total.amount).replace(".", ","), e.total.page, e.total.index, 0, 0)
                self._register(pair)
                record.context[normalize_text(pair.label)] = pair.value
        doc.records.append(record)
        doc.itemless += 1
        self.labels_per_block.append(len(useful))

    def _declare_amount(self, pair: _Pair) -> None:
        """Documento sem registros: "Valor aprovado: R$ 10,00" é um total declarado."""
        numbers = _numbers_in(pair.value)
        if not self.has_rows and len(numbers) == 1 and numbers[0][0] == "valor" and _kind(pair.value) == "money":
            self.doc.totals.append(_Total(pair.label, "valor", numbers[0][1], pair.page, pair.index))


def _extends_value(line: _Line, pairs: list[_Pair], label_line: _Line) -> bool:
    """Segunda linha de um valor longo ("Observação: ...")."""
    if line.page != label_line.page or line.y - label_line.y > 1.6 * line.size or len(line.chunks) > len(pairs):
        return False
    if line.has({"money", "date"}):
        return False
    value_font = label_line.chunks[-1].words[-1].font
    if line.font != value_font or abs(line.size - label_line.size) > 0.6:
        return False
    for c in line.chunks:
        if not any(abs(c.x0 - p.value_x) <= 4 or (abs(c.x0 - p.label_x) <= 4 and (not p.value or p.value_x1 - p.label_x > 150)) for p in pairs):
            return False
    return True


def _append_value(line: _Line, pairs: list[_Pair]) -> None:
    for c in line.chunks:
        p = min(pairs, key=lambda p: min(abs(c.x0 - p.value_x), abs(c.x0 - p.label_x)))
        p.value = _join_pieces([p.value, c.text]) if p.value else c.text


# ---------------------------------------------------------------------------
# Entrada pública
# ---------------------------------------------------------------------------


def read_pdf(content: bytes, filename: str) -> RawTable:
    """Lê um PDF com texto e devolve os registros como impressos (tudo texto).

    Levanta uma subclasse de ``FileReadError`` com mensagem em português quando
    o arquivo não pode ser lido. ``PdfNoTableError`` traz o ``PdfInfo`` em ``exc.pdf``.
    """
    if not content:
        raise FileReadError("O arquivo está vazio.")
    if len(content) > MAX_BYTES:
        raise PdfTooLargeError(
            f"O PDF tem {len(content) / 1024 / 1024:.0f} MB; o limite é {MAX_BYTES // 1024 // 1024} MB. "
            "Exporte um período menor."
        )
    if b"%PDF-" not in content[:1024]:
        raise PdfCorruptedError("O arquivo não é um PDF válido (o conteúdo não começa como um PDF).")

    pages, metadata = _load_pages(content)
    total_pages = len(pages)
    unreadable = _unreadable_pages(pages)
    warnings: list[str] = []
    if unreadable:
        if len(unreadable) == sum(1 for p in pages if p.chars or p.image_area or p.shapes):
            if any(p.bad_chars for p in pages):
                raise PdfScannedError(
                    "O texto deste PDF não pode ser interpretado (as fontes não informam quais são as letras). "
                    "Gere o PDF novamente pelo sistema, com 'Imprimir > Salvar como PDF', ou exporte em CSV/XLSX."
                )
            raise PdfScannedError(
                "Este PDF é uma imagem (digitalização ou foto) e não tem texto para ler. Este programa não faz OCR: "
                "exporte o relatório em PDF direto do sistema ou use 'Imprimir > Salvar como PDF'."
            )
        warnings.append(
            f"{_page_list(unreadable)} sem texto legível (imagem digitalizada): os registros dessas páginas NÃO foram lidos."
        )
    if not any(p.chars for p in pages):
        raise PdfNoTableError("O PDF está em branco.", PdfInfo(pages=total_pages, strategy="texto", metadata=metadata))
    overlaid = [p.number for p in pages if p.number not in unreadable and p.image_area > 0.8 * p.width * p.height]
    if overlaid:
        warnings.append(
            f"{_page_list(overlaid)} com uma imagem de página inteira atrás do texto. Se for uma digitalização com OCR, "
            "confira os valores: o texto pode conter erros de reconhecimento."
        )
    rotated = [p.number for p in pages if p.dropped_rotated > 3]
    if rotated:
        warnings.append(f"{_page_list(rotated)}: texto em outra direção (marca-d'água ou lateral) foi ignorado.")

    space = _space_width(pages)
    lines: list[_Line] = []
    page_marks: list[str] = []
    has_grid = False
    for page in pages:
        page_lines = _apply_rules(page, _page_lines(page, space))
        has_grid = has_grid or any(ln.atomic for ln in page_lines)
        for i, ln in enumerate(page_lines):
            ln.pos, ln.pos_end = i, len(page_lines) - 1 - i
        page_lines, removed = _strip_page_numbers(page_lines, total_pages)
        page_marks += removed
        lines += page_lines
        page.runs = []

    doc = _Document(lines, total_pages)
    doc.warnings = warnings
    doc.run()
    info = PdfInfo(pages=total_pages, strategy="texto", metadata=metadata, unreadable_pages=unreadable)
    try:
        df = _build_frame(doc, info, has_grid)
    finally:
        info.context_text = _context_text(doc)
        info.skipped_lines = doc.skipped
        info.warnings = doc.warnings
    return RawTable(df, filename, "pdf", hashlib.sha256(content).hexdigest(), pdf=info)


def _load_pages(content: bytes) -> tuple[list[_Page], dict[str, str]]:
    quiet = logging.getLogger("pdfminer")
    level = quiet.level
    quiet.setLevel(logging.ERROR)
    try:
        try:
            pdf = pdfplumber.open(io.BytesIO(content))
        except Exception as exc:
            if _is_password_error(exc):
                raise PdfPasswordError(
                    "O PDF está protegido por senha. Abra-o com a senha, use 'Imprimir > Salvar como PDF' e envie a cópia sem senha."
                ) from exc
            raise PdfCorruptedError(
                "Não foi possível abrir o PDF: o arquivo está corrompido ou incompleto. Gere o relatório de novo no sistema."
            ) from exc
        with pdf:
            try:
                count = len(pdf.pages)
            except Exception as exc:
                raise PdfCorruptedError(
                    "Não foi possível ler as páginas do PDF: o arquivo está corrompido ou incompleto. Gere o relatório de novo no sistema."
                ) from exc
            if count == 0:
                raise PdfCorruptedError("O PDF não tem nenhuma página (arquivo corrompido ou incompleto).")
            if count > MAX_PAGES:
                raise PdfTooLargeError(f"O PDF tem {count} páginas; o limite é {MAX_PAGES}. Exporte um período menor.")
            pages = []
            for number, page in enumerate(pdf.pages, start=1):
                try:
                    pages.append(_read_page(page.layout, number))
                except Exception as exc:
                    raise PdfCorruptedError(
                        f"Não foi possível ler a página {number} do PDF: o arquivo está corrompido. Gere o relatório de novo no sistema."
                    ) from exc
                page.close()
            metadata = {str(k): str(v) for k, v in (pdf.metadata or {}).items() if isinstance(v, (str, int, float)) and str(v).strip()}
        return pages, metadata
    finally:
        quiet.setLevel(level)


def _is_password_error(exc: BaseException) -> bool:
    seen: list[BaseException] = [exc, *[a for a in exc.args if isinstance(a, BaseException)]]
    if exc.__cause__ or exc.__context__:
        seen.append(exc.__cause__ or exc.__context__)
    return any(isinstance(e, PDFPasswordIncorrect) or "password" in type(e).__name__.lower() for e in seen)


def _unreadable_pages(pages: list[_Page]) -> list[int]:
    out = []
    for p in pages:
        scanned = p.image_area > 0.4 * p.width * p.height and p.chars < 40
        outlined = p.chars == 0 and p.shapes > 200  # texto convertido em desenho
        garbled = p.chars and p.bad_chars > 0.3 * p.chars
        if scanned or outlined or garbled:
            out.append(p.number)
    return out


def _page_list(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"Página {numbers[0]}"
    shown = ", ".join(str(n) for n in numbers[:15])
    return f"Páginas {shown}" + (f" e mais {len(numbers) - 15}" if len(numbers) > 15 else "")


def _build_frame(doc: _Document, info: PdfInfo, has_grid: bool) -> pd.DataFrame:
    blocks = doc.block
    records = sorted(doc.records, key=lambda r: r.index)
    chosen = _choose_table(doc, records)
    rows = [r for r in records if r.table == chosen or (r.table == -1 and chosen is not None)] if chosen is not None else records
    if not rows:
        info.declared_totals = _finish_totals(doc, [], chosen, [])
        info.strategy = "ficha" if blocks.report_pairs or info.declared_totals else "texto"
        _recover_lost_text(doc, info, [], [], [])
        raise _no_records(doc, info)

    # Nomes das colunas da tabela, únicos.
    names: list[str] = []
    for name in doc.headers[chosen] if chosen is not None and chosen >= 0 else []:
        base, k = name, 2
        while name in names:
            name, k = f"{base} ({k})", k + 1
        names.append(name)
    if chosen is not None and chosen >= 0 and all(re.fullmatch(r"Coluna \d+", n) for n in names):
        doc.warnings.append("A tabela não tem linha de títulos: as colunas foram numeradas (Coluna 1, Coluna 2...).")

    is_ficha = doc.itemless > 0 and doc.itemless >= 0.5 * len(rows) or (
        bool(blocks.labels_per_block) and statistics.median(blocks.labels_per_block) >= 3 and blocks.blocks >= 1
    )
    keys = [k for k in blocks.names if any(k in r.context for r in rows)]
    if not is_ficha:  # dados da clínica no topo do relatório não são dados do registro
        for k in [k for k in keys if _CLINIC_LABEL_RE.fullmatch(k) and len({r.context.get(k, "") for r in rows}) == 1]:
            keys.remove(k)
            doc._context(f"{blocks.names[k]}: {rows[0].context.get(k, '')}")
    context_names: dict[str, str] = {}
    for k in keys:
        name = blocks.names[k]
        if normalize_text(name) in {normalize_text(n) for n in names}:
            name += GROUP_SUFFIX
        base, n = name, 2
        while name in names or name in context_names.values():
            name, n = f"{base} ({n})", n + 1
        context_names[k] = name

    data = []
    for r in rows:
        row = {name: r.cells.get(j, "") for j, name in enumerate(names)}
        row.update({context_names[k]: r.context.get(k, "") for k in keys})
        data.append(row)
    df = pd.DataFrame(data, columns=[*names, *context_names.values()], dtype=object)

    if names and len(rows) <= 2 and not has_grid and any(not r.cells.get(j) for r in rows if r.table >= 0 for j in range(len(names))):
        doc.warnings.append(
            "Tabela com poucas linhas, sem bordas e com células em branco: confira se cada valor ficou na coluna certa."
        )
    filled = _fill_down(df, rows, names, len(names))
    if filled:
        doc.warnings.append(
            f"Colunas impressas só na primeira linha de cada grupo: {', '.join(filled)}. Elas foram mantidas como no PDF; "
            f"as cópias terminadas em '{FILLED_SUFFIX.strip()}' trazem o valor repetido em todas as linhas do grupo."
        )
    df = _tidy(df, keep_empty_columns=True)
    info.row_pages = [r.page for r in rows]
    info.context_columns = [c for c in df.columns if c in {*context_names.values(), *filled.values()}]
    info.filled_columns = filled
    info.strategy = "ficha" if is_ficha else "tabela" if has_grid else "texto"
    info.declared_totals = _finish_totals(doc, rows, chosen, names)
    others = _left_out_tables(doc, records, rows, chosen)
    _recover_lost_text(doc, info, rows, df.columns, others)
    _report_leftovers(doc, rows, chosen)
    doc.skipped += others
    return df


def _choose_table(doc: _Document, records: list[_Record]) -> int | None:
    """A tabela dos registros: mais linhas, de preferência com data e várias colunas."""
    counts = Counter(r.table for r in records if r.table >= 0)
    if not counts:
        return None
    dated: Counter = Counter()
    money: Counter = Counter()
    for r in records:
        if r.table >= 0:
            values = [*r.cells.values(), *r.context.values()]
            dated[r.table] += any(_kind(v) == "date" for v in values)
            money[r.table] += any(_kind(v) == "money" for v in r.cells.values())

    def score(t: int) -> float:
        n = counts[t]
        width = len(doc.headers[t])
        return n * (1 + 0.25 * min(width, 8)) * (1 + 1.5 * dated[t] / n) * (1 + 0.5 * money[t] / n)

    return max(counts, key=lambda t: (score(t), -t))


def _no_records(doc: _Document, info: PdfInfo) -> PdfNoTableError:
    grand = [t for t in info.declared_totals if t.kind == "valor"]
    message = "Nenhuma tabela ou registro de atendimento foi encontrado neste PDF."
    if grand:
        message += " Ele traz apenas totais, sem a lista de atendimentos: use o relatório detalhado, com uma linha por atendimento."
    else:
        message += " Verifique se é o relatório detalhado, com uma linha por atendimento."
    return PdfNoTableError(message, info)


def _context_text(doc: _Document) -> str:
    return "\n".join(doc.context_lines[:400])


def _left_out_tables(doc: _Document, records: list[_Record], rows: list[_Record], chosen: int | None) -> list[str]:
    """Avisa sobre as tabelas não usadas e devolve as linhas delas, para nada sumir."""
    kept = {id(r) for r in rows}
    left: dict[int, list[_Record]] = defaultdict(list)
    for r in records:
        if id(r) not in kept:
            left[r.table].append(r)
    out: list[str] = []
    for table, members in left.items():
        head = " | ".join(doc.headers[table])
        doc.warnings.append(
            f"Outra tabela do PDF foi deixada de fora ({len(members)} linha{'s' if len(members) != 1 else ''}, "
            f"{_page_list(sorted({r.page for r in members})).lower()}): {head}."
        )
    context = set(doc.context_lines)
    for region in doc.regions:
        if region.table not in left:
            continue
        start = region.header.first if region.header else region.start
        for line in doc.lines[start : region.end]:
            text = f"Pág. {line.page}: {line.text}"
            if line.index not in doc.noise and line.index not in doc.pair_lines and text not in doc.skipped and line.text not in context:
                out.append(f"Pág. {line.page} (outra tabela): {line.text}")
    return out


def _text_keys(text: str) -> list[str]:
    """Palavras só com letras e números, sem acento, para comparar o PDF com o resultado."""
    return [k for k in (re.sub(r"[\W_]+", "", w) for w in strip_accents(text).lower().split()) if k]


def _recover_lost_text(doc: _Document, info: PdfInfo, rows: list[_Record], columns: Iterable[str], others: list[str]) -> None:
    """Rede de segurança: todo texto do PDF precisa estar no resultado.

    O que não estiver em nenhuma célula, título, total, contexto ou linha ignorada
    entra nas linhas ignoradas. A numeração das páginas não conta.
    """
    amounts = [f"{t.amount:.2f} {t.amount:.0f}" for t in info.declared_totals]
    general = "\n".join([_context_text(doc), *doc.skipped, *others, *columns, *amounts, *(t.label for t in info.declared_totals)])
    words = set(_text_keys(general))
    joined = "".join(_text_keys(general))
    by_page: dict[int, list[str]] = defaultdict(list)
    for r in rows:
        for value in [*r.cells.values(), *r.context.values()]:
            for page in (r.page - 1, r.page, r.page + 1):
                by_page[page].append(value)
    kept = {id(r) for r in rows}
    page = None
    for line in doc.lines:
        if line.page != page:
            page = line.page
            here = set(_text_keys(" ".join(by_page[page])))
            here_joined = "".join(_text_keys(" ".join(by_page[page])))
        lost = [
            c.text for c in line.chunks
            if any(k not in words and k not in here and k not in here_joined and k not in joined for k in _text_keys(c.text))
        ]
        if not lost:
            continue
        following = min((r for r in doc.records if r.index > line.index), key=lambda r: r.index, default=None)
        if following is not None and id(following) not in kept:
            others.insert(0, f"Pág. {line.page} (outra tabela): {'   '.join(lost)}")
        else:
            doc.skipped.append(f"Pág. {line.page}: {'   '.join(lost)}")


def _report_leftovers(doc: _Document, rows: list[_Record], chosen: int | None) -> None:
    if doc.skipped:
        n = len(doc.skipped)
        doc.warnings.append(
            f"{n} linha{'s' if n != 1 else ''} da área da tabela não "
            f"{'viraram registros' if n != 1 else 'virou registro'}. Confira em 'linhas ignoradas'."
        )
    if chosen is not None and doc.itemless and any(r.table >= 0 for r in rows):
        doc.warnings.append(
            f"{doc.itemless} bloco{'s' if doc.itemless != 1 else ''} sem tabela de itens "
            f"{'viraram' if doc.itemless != 1 else 'virou'} um registro só com os rótulos."
        )


def _fill_down(df: pd.DataFrame, rows: list[_Record], names: list[str], width: int) -> dict[str, str]:
    """Colunas impressas só na primeira linha de cada grupo ganham uma cópia preenchida.

    Reconhece o padrão quando a primeira coluna (ou a de data) e pelo menos mais
    uma ficam em branco juntas, enquanto as demais continuam preenchidas.
    """
    if len(df) < 2 or not width:
        return {}
    blank = {n: [str(v).strip() == "" for v in df[n]] for n in names}
    usable = [n for n in names if not all(blank[n])]
    spanned = {names[j] for r in rows for j in r.spans if j < len(names)}
    group: list[str] = []
    lead = None
    dates = [n for n in usable if sum(_kind(str(v)) == "date" for v in df[n]) >= 0.8 * (len(df) - sum(blank[n]))]
    candidates = usable[:1] + [n for n in usable[1:] if n in dates]
    for n in candidates:
        b = blank[n]
        if not any(b) or b[0]:
            continue
        together = [o for o in usable if all(x or not y for x, y in zip(blank[o], b))]
        others = [o for o in usable if o not in together]
        items = [i for i, x in enumerate(b) if x]
        steady = [o for o in others if sum(blank[o][i] for i in items) <= 0.2 * len(items)]
        # Linha com data própria é um registro com dados faltando, não o segundo item de uma venda.
        if dates:
            enough = len(together) >= 2 and any(o in dates for o in together)
        else:
            same = [o for o in together if blank[o] == b]
            enough = len(together) >= 3 or (len(same) >= 2 and len(items) >= 3)
        if (enough or n in spanned) and steady and len(steady) >= 0.5 * len(others):
            lead, group = n, together
            break
    if lead is None and spanned:
        lead = next((n for n in usable if n in spanned and not blank[n][0]), None)
        group = [n for n in usable if n in spanned]
    if lead is None:
        return {}
    out: dict[str, str] = {}
    for n in group:
        values = [str(v) for v in df[n] if str(v).strip()]
        if sum(_kind(v) == "money" for v in values) > 0.5 * len(values):
            continue  # repetir um valor em cada item multiplicaria o total da venda
        target, k = f"{n}{FILLED_SUFFIX}", 2
        while target in df.columns:
            target, k = f"{n}{FILLED_SUFFIX} ({k})", k + 1
        values, current, context = [], "", None
        for i, value in enumerate(df[n]):
            if not blank[lead][i] or rows[i].context != context:
                current, context = value, rows[i].context
            values.append(current)
        df[target] = values
        out[n] = target
    return out


def _without_repeated(totals: list[_Total], rows: list[_Record]) -> list[_Total]:
    """O navegador repete o rodapé da tabela no fim de cada página: o mesmo total conta uma vez só.

    Só vale quando a linha inteira é igual, tem valor em dinheiro e fecha todas as
    páginas com registros. Dois subtotais que coincidem não são repetição.
    """
    last_row = {r.page: r.index for r in sorted(rows, key=lambda r: r.index)}
    if len(last_row) < 2:
        return totals
    lines: dict[int, list[_Total]] = defaultdict(list)
    for t in totals:
        lines[t.index].append(t)
    places: dict[tuple, list[int]] = defaultdict(list)
    for index, items in lines.items():
        if any(t.kind == "valor" and t.amount for t in items) and index > last_row.get(items[0].page, index):
            places[tuple((normalize_text(t.label), t.kind, t.amount, t.column) for t in items)].append(index)
    drop: set[int] = set()
    for same in places.values():
        pages = [lines[i][0].page for i in same]
        if len(set(pages)) == len(pages) and set(pages) >= set(last_row):
            drop.update(sorted(same)[:-1])
    return [t for t in totals if t.index not in drop]


def _finish_totals(doc: _Document, rows: list[_Record], chosen: int | None, names: list[str]) -> list[DeclaredTotal]:
    """Decide quais totais valem para o relatório inteiro."""
    totals = sorted(doc.totals, key=lambda t: t.index)
    kept: list[_Total] = []
    for t in totals:
        region = next((r for r in reversed(doc.regions) if r.start <= t.index < r.end), None)
        if region is not None and chosen is not None and chosen >= 0 and region.table != chosen:
            continue  # total de uma tabela que ficou de fora (já avisado)
        kept.append(t)
    kept = _without_repeated(kept, rows)
    positions = sorted(r.index for r in rows)

    def template(t: _Total) -> str:
        label = normalize_text(t.label)
        for value in t.group_values:
            label = label.replace(normalize_text(value), "").strip() if normalize_text(value) else label
        return re.sub(r"\d+", "#", label).strip(" :-")

    seen: dict[str, set[int]] = defaultdict(set)
    for t in kept:
        seen[template(t)].add(bisect_right(positions, t.index))
    explicit = {t.kind for t in kept if _GRAND_RE.search(normalize_text(t.label)) and not _SUB_RE.search(normalize_text(t.label))}
    out = []
    for n, t in enumerate(kept):
        norm = normalize_text(t.label)
        done = bisect_right(positions, t.index)  # registros impressos antes deste total
        value = next((v for v in t.group_values if normalize_text(v) and normalize_text(v) in norm), None)
        if _SUB_RE.search(norm):
            grand = False
        elif _GRAND_RE.search(norm):
            grand = True
        elif t.kind in explicit:
            grand = False  # o PDF diz qual é o total geral; este é de um grupo ou de uma venda
        elif value is not None:
            grand = not rows or len({tuple(r.context.items()) for r in rows}) == 1
        elif 0 < done < len(positions):
            grand = False  # ainda há registros depois
        elif len(seen[template(t)]) > 1:
            # Mesmo rótulo dos subtotais: só é geral se vier logo depois de outro total, sem linhas no meio.
            stacked = any(o.index < t.index and bisect_right(positions, o.index) == done and template(o) == template(t)
                          for o in kept[:n])
            grand = stacked and done == len(positions)
        else:
            grand = True
        if t.kind == "quantidade" and t.column is None and not t.is_count and not _TOTAL_RE.match(norm):
            grand = False
        if t.kind == "quantidade" and re.search(r"\btotal d[eoa]s? (?!" + "|".join(_COUNT_NOUNS) + "|geral|periodo|relatorio)", norm):
            grand = False  # "Total de clientes: 12" não conta registros
        column = names[t.column] if t.column is not None and t.column < len(names) else ""
        out.append(DeclaredTotal(t.label, t.kind, t.amount, t.page, grand, column))
    return out
