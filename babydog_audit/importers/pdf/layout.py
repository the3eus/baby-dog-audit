"""Texto da página: caracteres -> trechos -> células -> linhas."""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from pdfminer.layout import LTChar, LTCurve, LTFigure, LTImage, LTLine, LTRect

from babydog_audit.importers.pdf.kinds import _CURRENCY_ONLY_RE, _kind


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
            _Line(
                page.number,
                statistics.median(s.base for s in row),
                sizes.most_common(1)[0][0],
                chunks,
                font=fonts.most_common(1)[0][0],
            )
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
        if (
            out
            and _CURRENCY_ONLY_RE.fullmatch(out[-1].text)
            and (
                (chunk.kind == "money" and "R$" not in chunk.text)
                or (chunk.kind in {"int", "dash"} and chunk.x0 - out[-1].x1 < 1.2 * row[0].size)
            )
        ):
            chunk.words[0].join = " "
            out[-1].words.extend(chunk.words)
            out[-1].refresh()
            continue
        out.append(chunk)
    return out
