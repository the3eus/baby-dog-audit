"""Monta a tabela final (DataFrame) e confere que nenhum texto se perdeu."""

from __future__ import annotations

import re
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING

import pandas as pd

from babydog_audit.importers.pdf.errors import PdfNoTableError
from babydog_audit.importers.pdf.kinds import _kind, _page_list
from babydog_audit.importers.pdf.labels import _CLINIC_LABEL_RE, _COUNT_NOUNS, _GRAND_RE, _SUB_RE, _TOTAL_RE
from babydog_audit.importers.pdf_types import DeclaredTotal, PdfInfo
from babydog_audit.importers.readers import _tidy
from babydog_audit.normalization.text import normalize_text, strip_accents

if TYPE_CHECKING:
    from babydog_audit.importers.pdf.document import _Document
    from babydog_audit.importers.pdf.labels import _Total
    from babydog_audit.importers.pdf.records import _Record


FILLED_SUFFIX = " (preenchido)"

GROUP_SUFFIX = " (grupo)"


def _build_frame(doc: _Document, info: PdfInfo, has_grid: bool) -> pd.DataFrame:
    blocks = doc.block
    records = sorted(doc.records, key=lambda r: r.index)
    chosen = _choose_table(doc, records)
    rows = (
        [r for r in records if r.table == chosen or (r.table == -1 and chosen is not None)]
        if chosen is not None
        else records
    )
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

    is_ficha = (doc.itemless > 0 and doc.itemless >= 0.5 * len(rows)) or (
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

    if (
        names
        and len(rows) <= 2
        and not has_grid
        and any(not r.cells.get(j) for r in rows if r.table >= 0 for j in range(len(names)))
    ):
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
            if (
                line.index not in doc.noise
                and line.index not in doc.pair_lines
                and text not in doc.skipped
                and line.text not in context
            ):
                out.append(f"Pág. {line.page} (outra tabela): {line.text}")
    return out


def _text_keys(text: str) -> list[str]:
    """Palavras só com letras e números, sem acento, para comparar o PDF com o resultado."""
    return [k for k in (re.sub(r"[\W_]+", "", w) for w in strip_accents(text).lower().split()) if k]


def _recover_lost_text(
    doc: _Document, info: PdfInfo, rows: list[_Record], columns: Iterable[str], others: list[str]
) -> None:
    """Rede de segurança: todo texto do PDF precisa estar no resultado.

    O que não estiver em nenhuma célula, título, total, contexto ou linha ignorada
    entra nas linhas ignoradas. A numeração das páginas não conta.
    """
    amounts = [f"{t.amount:.2f} {t.amount:.0f}" for t in info.declared_totals]
    general = "\n".join(
        [_context_text(doc), *doc.skipped, *others, *columns, *amounts, *(t.label for t in info.declared_totals)]
    )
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
            c.text
            for c in line.chunks
            if any(
                k not in words and k not in here and k not in here_joined and k not in joined
                for k in _text_keys(c.text)
            )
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
    explicit = {
        t.kind
        for t in kept
        if _GRAND_RE.search(normalize_text(t.label)) and not _SUB_RE.search(normalize_text(t.label))
    }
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
            stacked = any(
                o.index < t.index and bisect_right(positions, o.index) == done and template(o) == template(t)
                for o in kept[:n]
            )
            grand = stacked and done == len(positions)
        else:
            grand = True
        if t.kind == "quantidade" and t.column is None and not t.is_count and not _TOTAL_RE.match(norm):
            grand = False
        if t.kind == "quantidade" and re.search(
            r"\btotal d[eoa]s? (?!" + "|".join(_COUNT_NOUNS) + "|geral|periodo|relatorio)", norm
        ):
            grand = False  # "Total de clientes: 12" não conta registros
        column = names[t.column] if t.column is not None and t.column < len(names) else ""
        out.append(DeclaredTotal(t.label, t.kind, t.amount, t.page, grand, column))
    return out
