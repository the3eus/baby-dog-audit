"""Conferência em massa — muitos arquivos de cada sistema, um botão, um resultado."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.batch import intervals_note, records_word
from app.ui.components import fictitious_banner, get_db, md, no_math, page_header
from app.ui.mapping_form import mapping_fields
from babydog_audit.bulk import (
    ControlResult,
    LayoutConfig,
    LayoutGroup,
    PlanFilter,
    PreparedBatch,
    group_layouts,
    load_layouts,
    prepare_batch,
    read_files,
    run_batch,
    save_layout,
    suggest_plan_filter,
)
from babydog_audit.bulk.demo import run_pdf_demo
from babydog_audit.bulk.layout import filter_preview, header_keys, profile_for, suggest_audit_type, suggest_columns
from babydog_audit.bulk.pipeline import file_notes, file_situation
from babydog_audit.demo import is_fictitious_filename
from babydog_audit.domain.enums import AuditType, Source, StatusAtendimento
from babydog_audit.domain.fields import CANONICAL_FIELDS
from babydog_audit.importers import ColumnMapping, validate_mapping
from babydog_audit.normalization.money import format_brl

FILE_TYPES = ["pdf", "xlsx", "csv"]
NO_FILTER = "— sem filtro —"
CONTROL_ICON = {
    ControlResult.CONFERE: "✅",
    ControlResult.NAO_CONFERE: "❌",
    ControlResult.SEM_TOTAL: "➖",
    ControlResult.NAO_VERIFICADO: "➖",
}

db = get_db()
state = st.session_state
state.setdefault("bulk_reads", {})  # leituras já feitas, por conteúdo do arquivo
state.setdefault("bulk_upload_id", 0)  # muda para esvaziar as caixas de envio
state.setdefault("bulk_editing", set())  # layouts confirmados que a pessoa pediu para corrigir

page_header(
    "Conferência em massa (PDF)",
    "Envie todos os relatórios dos dois sistemas de uma vez. O resto é um botão.",
)


def _open_result(result) -> None:
    state["audit_id"] = result.audits.get(AuditType.OPERACIONAL) or next(iter(result.audits.values()))
    st.switch_page("views/conferencia.py")


# ======================================================================
# Demonstração
# ======================================================================
with st.expander("🧪 Ver uma demonstração com PDFs fictícios", expanded=db.list_audits().empty):
    st.write(
        "Confere vários PDFs **inventados** de cada sistema, com períodos que se repetem, lançamentos que faltam de "
        "cada lado, valor diferente, nome escrito de outro jeito, duplicidade, cancelamento e glosa."
    )
    fictitious_banner()
    if st.button("Conferir os PDFs fictícios", key="bulk_demo"):
        with st.spinner("Lendo e conferindo os PDFs fictícios..."):
            result = run_pdf_demo(db)
        _open_result(result)

# ======================================================================
# 1) Arquivos
# ======================================================================
st.subheader("1. Envie os arquivos")
st.caption("🔒 Tudo é lido neste computador. PDF, Excel (.xlsx) ou CSV. Pode misturar meses e tipos de relatório.")
boxes = st.columns(2)
uploads = {
    source: [
        (f.name, f.getvalue())
        for f in box.file_uploader(
            f"PDFs do {source.label}" if source == Source.SIMPLESVET else f"PDFs da {source.label}",
            type=FILE_TYPES,
            accept_multiple_files=True,
            key=f"bulk_{source}_{state['bulk_upload_id']}",
        )
    ]
    for source, box in zip((Source.SIMPLESVET, Source.PETLOVE), boxes, strict=True)
}
if not any(uploads.values()):
    st.info("Escolha os arquivos acima. Pode selecionar vários de uma vez.")
    st.stop()

configs = load_layouts(db)
with st.status("Lendo os arquivos...", expanded=False) as reading:
    files = read_files(
        uploads[Source.SIMPLESVET],
        uploads[Source.PETLOVE],
        known=configs.values(),
        cache=state["bulk_reads"],
        progress=lambda done, total, name: reading.update(label=f"Lendo {done} de {total}: {name}" if name else None),
    )
    reading.update(label=f"{len(files)} arquivo(s) verificados", state="complete")

to_confirm = {k: c for k, c in configs.items() if k not in state["bulk_editing"]}


def _prepare() -> PreparedBatch:
    """Refaz a preparação só quando os arquivos ou as associações mudam, não a cada clique."""
    key = repr([(f.source, f.sha256, f.filename, f.status) for f in files]) + repr(
        sorted(map(repr, to_confirm.values()))
    )
    if state.get("bulk_prepared_key") != key:
        with st.spinner("Preparando os registros..."):
            state["bulk_prepared"] = prepare_batch(files, to_confirm)
        state["bulk_prepared_key"] = key
    return state["bulk_prepared"]


batch = _prepare()


def _files_table() -> pd.DataFrame:
    rows = []
    for i, f in enumerate(files):
        p = batch.prepared.get(i)
        control = p.control if p else None
        rows.append(
            {
                "Sistema": f.source.label,
                "Arquivo": f.filename,
                "Situação": {"Pronto": "✅ ", "Não entrou": "❌ ", "Só traz o total": "❌ "}.get(
                    file_situation(f, p), "➖ "
                )
                + file_situation(f, p),
                "Total do PDF": f"{CONTROL_ICON[control.result]} {control.result.label}" if control else "—",
                "Registros": str(len(f.raw.df)) if f.raw else "—",
                "Soma lida": format_brl(control.total) if control and control.total is not None else "—",
                "Total impresso": format_brl(control.declared_total)
                if control and control.declared_total is not None
                else "—",
                "Já em outro arquivo": str(p.repeated) if p else "—",
                "Fora do filtro": str(p.filtered_out) if p else "—",
                "Observações": " ".join(file_notes(f, p)),
            }
        )
    return pd.DataFrame(rows)


table = _files_table()
if not any(p.filtered_out for p in batch.prepared.values()):
    table = table.drop(columns="Fora do filtro")  # só ocupa espaço quando nenhum filtro tirou linhas
st.dataframe(
    table,
    hide_index=True,
    width="stretch",
    height=38 + 35 * min(len(table), 25),
    column_config={
        "Arquivo": st.column_config.TextColumn(width=290),
        "Observações": st.column_config.TextColumn(width="large"),
        "Soma lida": st.column_config.TextColumn(width=110),
        "Total impresso": st.column_config.TextColumn(width=110),
        "Total do PDF": st.column_config.TextColumn(
            width=130,
            help="Compara o que foi lido com os totais impressos no próprio PDF. Se confere, nenhuma linha se perdeu.",
        ),
        "Já em outro arquivo": st.column_config.TextColumn(
            help="Registros iguais aos de outro arquivo do mesmo sistema. Foram contados uma vez só."
        ),
    },
)

wrong = [
    (f, batch.prepared[i].control)
    for i, f in enumerate(files)
    if i in batch.prepared and batch.prepared[i].control.result == ControlResult.NAO_CONFERE
]
if wrong:
    st.error(
        "**O total não confere.** A leitura pode ter perdido ou repetido linhas nestes arquivos:\n\n"
        + "\n".join(f"- **{md(f.filename)}**: {md(c.message)}" for f, c in wrong)
    )
for f in files:
    if f.message and not f.ready and f.status != "REPETIDO":
        st.error(f"**{md(f.filename)}**: {md(f.message)}")
    for warning in f.warnings:
        st.warning(f"**{md(f.filename)}**: {md(warning)}")
skipped = [(f.filename, line) for f in files if f.pdf for line in f.pdf.skipped_lines]
if skipped:
    with st.expander(f"Linhas dos PDFs que não viraram registro ({len(skipped)})"):
        st.caption("Costumam ser títulos e rodapés. Confira se não há nenhum atendimento aqui.")
        st.dataframe(pd.DataFrame(skipped, columns=["Arquivo", "Linha"]), hide_index=True, width="stretch")


# ======================================================================
# 2) Layouts novos
# ======================================================================
def _plan_filter_field(
    group: LayoutGroup, df: pd.DataFrame, current: LayoutConfig | None, key: str
) -> PlanFilter | None:
    if current:
        saved = current.filter_for(group.files[0].raw)
    else:
        saved = suggest_plan_filter(df)
    st.markdown("**Somente atendimentos do plano (opcional)**")
    st.caption(
        "O relatório do SimplesVet costuma trazer também os clientes particulares. Se uma coluna mostra o convênio, "
        "a forma de pagamento ou a categoria, use-a para ficar só com os atendimentos do plano."
        if group.source == Source.SIMPLESVET
        else "Use só se este relatório misturar atendimentos do plano com outros."
    )
    c1, c2 = st.columns([1, 2])
    options = [NO_FILTER, *df.columns]
    column = c1.selectbox("Coluna", options, index=options.index(saved.column) if saved else 0, key=f"{key}_fcol")
    if column == NO_FILTER:
        return None
    text = c2.text_input(
        "Precisa conter (separe por vírgula)", value=", ".join(saved.terms) if saved else "Petlove", key=f"{key}_fterms"
    )
    terms = tuple(t.strip() for t in text.split(",") if t.strip())
    if not terms:
        st.warning("Escreva pelo menos um texto, ou escolha “sem filtro”.")
        return None
    plan_filter = PlanFilter(column, terms)
    kept, dropped = filter_preview(df, plan_filter)

    def values(items: list[tuple[str, int]]) -> str:
        shown = ", ".join(f"{md(v)} ({n})" for v, n in items[:6])
        return shown + (f" e mais {len(items) - 6} valores" if len(items) > 6 else "") or "nenhum"

    st.markdown(
        f"Ficam **{sum(n for _, n in kept)}**: {values(kept)}  \nSaem **{sum(n for _, n in dropped)}**: {values(dropped)}"
    )
    return plan_filter


def _confirm_layout(group: LayoutGroup) -> None:
    current = configs.get((group.source, group.signature))  # só existe quando é uma correção
    sample = max(group.files, key=lambda f: len(f.raw.df))
    raw = sample.raw
    key = f"bulk_{group.source}_{group.signature[:12]}"
    with st.container(border=True):
        names = ", ".join(f.filename for f in group.files[:4]) + (
            f" e mais {len(group.files) - 4}" if len(group.files) > 4 else ""
        )
        st.markdown(f"**{group.source.label}: {len(group.files)} arquivo(s) com este formato**  \n{md(names)}")
        st.dataframe(raw.df.head(5), hide_index=True, width="stretch")

        guessed, reason = suggest_audit_type(raw)
        types = list(AuditType)
        c1, c2 = st.columns(2)
        audit_type = c1.radio(
            "Tipo de relatório",
            types,
            index=types.index(current.audit_type if current else guessed),
            format_func=lambda t: {"OPERACIONAL": "Atendimentos", "FINANCEIRA": "Financeiro"}[t.value],
            horizontal=True,
            key=f"{key}_type",
        )
        c1.caption(f"↳ sugestão, confira. {md(reason)}")
        glosa = group.source == Source.PETLOVE and c2.checkbox(
            "Este é o Extrato de glosa (tudo nele foi recusado pela Petlove)",
            value=bool(current and current.is_glosa),
            key=f"{key}_glosa",
        )

        profile = profile_for(group.source, audit_type)
        if current and current.audit_type == audit_type:
            existing = current.mapping_for(raw)
            defaults, origin = existing.columns, dict.fromkeys(existing.columns, "confirmado antes")
            constants, date_format = existing.constants, existing.date_format
        else:
            defaults = suggest_columns(raw, profile)
            origin, constants, date_format = dict.fromkeys(defaults, "sugestão, confira"), {}, "auto"
        mapping = mapping_fields(
            profile,
            raw.columns,
            defaults,
            origin,
            f"{key}_{audit_type}",
            constants=constants,
            date_format=date_format,
            hidden=("status",) if glosa else (),
        )
        if glosa:
            mapping = ColumnMapping(
                {f: c for f, c in mapping.columns.items() if f != "status"},
                {**mapping.constants, "status": StatusAtendimento.GLOSADO.value},
                mapping.date_format,
            )
        plan_filter = _plan_filter_field(group, raw.df, current, key)

        report = validate_mapping(raw.df, profile, mapping)
        if report.errors:
            st.error("**Falta resolver:**\n\n" + "\n".join(f"- {no_math(e)}" for e in report.errors))
        if report.warnings:
            with st.expander(f"Pontos de atenção ({len(report.warnings)})"):
                st.markdown("\n".join(f"- {no_math(w)}" for w in report.warnings))
        if st.button("Confirmar este formato", type="primary", disabled=not report.ok, key=f"{key}_ok"):
            save_layout(db, LayoutConfig.confirm(group.source, raw, audit_type, mapping, plan_filter))
            state["bulk_editing"].discard((group.source, group.signature))
            st.rerun()


if batch.pending:
    st.subheader("2. Confirme os formatos novos")
    st.caption(
        "É a primeira vez que estes formatos aparecem. Diga o que é cada coluna. **Só é preciso fazer isso uma vez**: "
        "os próximos arquivos iguais entram sozinhos. As sugestões vêm de palavras genéricas, então confira."
    )
    if len(batch.pending) > 1:
        st.markdown(f"Faltam **{len(batch.pending)}** formatos. Um de cada vez:")
    _confirm_layout(batch.pending[0])

confirmed = [g for g in group_layouts(files, to_confirm) if not g.is_new]
if confirmed:
    with st.expander(f"Formatos já confirmados ({len(confirmed)})"):
        for g in confirmed:
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            shown = {k: c for k, c in header_keys(g.columns).items()}
            pairs = ", ".join(
                f"{md(CANONICAL_FIELDS[field].label)}: **{md(shown.get(k, k))}**"
                for field, k in g.config.mapping.columns.items()
            )
            extra = " · Extrato de glosa" if g.config.is_glosa else ""
            if g.config.plan_filter:
                extra += f" · só linhas com “{md(', '.join(g.config.plan_filter.terms))}”"
            c1.markdown(
                f"**{g.source.label}, {g.config.audit_type.label.lower()}** ({len(g.files)} arquivo(s)){extra}  \n{pairs}"
            )
            if c2.button("Corrigir", key=f"edit_{g.source}_{g.signature[:12]}", width="stretch"):
                state["bulk_editing"].add((g.source, g.signature))
                st.rerun()

# ======================================================================
# 3) Conferir
# ======================================================================
st.subheader("3. Confira" if batch.pending else "2. Confira")
limit = True
# Com formatos por confirmar, os períodos ainda estão incompletos e o aviso confundiria.
comparable = [] if batch.pending else [c for c in batch.comparisons if c.has_both]
for comparison in comparable:
    kind = comparison.audit_type.label
    periods = comparison.periods
    if periods.same:
        st.caption(f"{kind}: os dois sistemas cobrem {intervals_note(periods)}.")
    else:
        out = comparison.outside_common()
        st.warning(
            f"**{kind}: os períodos são diferentes.** {intervals_note(periods)} "
            f"Fora do período comum: {records_word(out[Source.SIMPLESVET])} do SimplesVet e "
            f"{records_word(out[Source.PETLOVE])} da Petlove."
        )
if any(not c.periods.same for c in comparable):
    limit = st.toggle(
        "Conferir só o período que os dois sistemas têm em comum",
        value=True,
        key="bulk_limit",
        help="Desligado, tudo o que estiver fora do período comum aparece como ausente no outro sistema.",
    )
separate_private = False
if comparable:
    default = batch.private_sales_default
    separate_private = st.toggle(
        "O PDF do SimplesVet inclui atendimentos particulares",
        value=default,
        key=f"bulk_private_{default}",
        help="Pacientes que não aparecem em nenhum arquivo da Petlove ficam separados como “provável particular”, "
        "em vez de virarem divergência. Vale só para esta conferência.",
    )
for notice in [] if batch.pending else batch.notices(limit):
    st.info(md(notice))
if any(is_fictitious_filename(f.filename) for f in files):
    fictitious_banner()

ready = batch.can_run(limit)
if not ready:
    if batch.pending:
        reason = "Confirme os formatos acima para liberar o botão."
    elif not all(uploads.values()):
        missing = "da Petlove" if uploads[Source.SIMPLESVET] else "do SimplesVet"
        reason = f"Envie também os arquivos {missing}."
    else:
        reason = "Ainda não há relatórios do mesmo tipo nos dois sistemas."
    st.caption(reason)
b1, b2 = st.columns([3, 1])
if b1.button("Conferir tudo", type="primary", disabled=not ready, width="stretch", key="bulk_run"):
    with st.spinner("Comparando os registros..."):
        result = run_batch(db, batch, db.load_rules(), limit_to_common_period=limit, separate_private=separate_private)
    state["bulk_upload_id"] += 1
    for name in ("bulk_reads", "bulk_prepared", "bulk_prepared_key"):
        state.pop(name, None)
    _open_result(result)
if b2.button("Limpar arquivos", width="stretch", key="bulk_clear"):
    state["bulk_upload_id"] += 1
    state["bulk_reads"] = {}
    st.rerun()
