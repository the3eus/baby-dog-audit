"""Rótulos ("Rótulo: valor") e linhas de total."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from babydog_audit.importers.pdf.kinds import _DATE, _DATE_RE, _INT_RE, _NUMBER, _TIME_RE
from babydog_audit.normalization.money import try_parse_brl
from babydog_audit.normalization.text import normalize_text

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.layout import _Chunk, _Line


_LABEL_START_RE = re.compile(r"[^\W\d_][^:\n]{0,38}?\s*:(?=\s|$|[^\d/\s])|[^\W\d_][^:\n]{0,38}?\s*:(?=\d)")

_CONNECTORS = {"de", "do", "da", "dos", "das", "por", "em", "no", "na", "e", "nº", "n°"}

_TOTAL_RE = re.compile(r"(?:sub ?tota(?:l|is)|tota(?:l|is)|soma|somatorio)\b")

_COUNT_NOUNS = (
    "registro",
    "linha",
    "lancamento",
    "atendimento",
    "iten",
    "procedimento",
    "servico",
    "venda",
    "resultado",
    "ocorrencia",
    "movimento",
    "guia",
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
    r"(?:emitid|impress|gerad|exportad|extra[ií]d|atualizad)[oa]\s*(?:em|por|às|as|no dia|:|\d)|emiss[ãa]o\s*:?\s*\d",
    re.I,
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
        while take < min(len(words), 5) and (
            words[-take].lower() in _CONNECTORS or words[-take - 1].lower() in _CONNECTORS
        ):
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
                _Pair(
                    label, value, line.page, line.index, _x_at(chunk, start), _x_at(chunk, end + 1), value_x1=chunk.x1
                )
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
    if all(
        w in {"valor", "valores", "qtd", "qtde", "quantidade", "numero", "n", "no", "saldo", "resumo"} for w in head
    ):
        return True
    return bool(re.search(r"[-–:]\s*(?:sub ?)?tota(?:l|is)\b[^:]*:?\s*$", text, re.I))


def _is_count_text(text: str) -> bool:
    """ "40 registros", "Registros: 40", "Quantidade de atendimentos"."""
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
        if (
            c in known
            or norm in {"r", "registros", "itens", "qtd", "quantidade", "valor", "geral"}
            or _starts_with_label(c.text)
        ):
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
    """ "Total: 40 registros - R$ 5.400,00" -> quantidade e valor, com o mesmo rótulo."""
    label = re.split(r"[:\d(]|R\$", text, maxsplit=1)[0].strip(" -–") or text
    out = []
    for m in re.finditer(
        rf"(\(?[-+]?\s*(?:R\$\s*)?-?(?:{_NUMBER})\)?|(?<![\w,.])\d[\d.]*(?![\w,]))\s*([^\d(R|]*)", text
    ):
        numbers = _numbers_in(m.group(1))
        if numbers:
            count = numbers[0][0] == "quantidade" and any(
                n in normalize_text(m.group(2) + " " + label) for n in _COUNT_NOUNS
            )
            out.append((label, numbers[0], count))
    return out
