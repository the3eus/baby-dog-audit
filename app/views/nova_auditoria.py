"""B. Nova auditoria — importação com mapeamento manual de colunas + execução."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.components import fictitious_banner, get_db, no_math, page_header
from app.ui.mapping_form import mapping_fields
from babydog_audit.demo import is_fictitious_filename, load_demo_into_db
from babydog_audit.domain.enums import AuditType, Source
from babydog_audit.engine import run_audit
from babydog_audit.importers import (
    PROFILES,
    FileReadError,
    apply_mapping,
    guess_audit_type,
    profiles_for,
    read_table,
    suggest_mapping,
    validate_mapping,
)
from babydog_audit.importers.readers import ENCODINGS, SEPARATORS, guess_header_row, list_sheets

db = get_db()

page_header(
    "Nova auditoria",
    "1) Importe o relatório de cada sistema e associe as colunas.  2) Execute a conferência.",
)
st.caption("🔒 Os arquivos são lidos e processados somente neste computador.")
b1, b2 = st.columns([3, 1], vertical_alignment="center")
b1.info("Tem vários arquivos, ou PDFs? Use a **Conferência em massa**: envie todos de uma vez e confira com um botão.")
if b2.button("Ir para Conferência em massa", width="stretch"):
    st.switch_page("views/conferencia_massa.py")


@st.cache_data(show_spinner=False, max_entries=8)
def _read(content: bytes, name: str, sep: str, enc: str, sheet: str | None, header_row: int):
    return read_table(content, name, separator=sep, encoding=enc, sheet=sheet, header_row=header_row)


def _reading_options(content: bytes, name: str) -> tuple[str, str, str | None, int, int]:
    """Opções que só existem em CSV e Excel: (separador, codificação, aba, cabeçalho detectado, linha escolhida)."""
    is_csv = name.lower().endswith((".csv", ".txt"))
    with st.expander("Opções de leitura", expanded=False):
        o1, o2, o3 = st.columns(3)
        sep = o1.selectbox("Separador", list(SEPARATORS), format_func=SEPARATORS.get, disabled=not is_csv)
        enc = o2.selectbox(
            "Codificação", ENCODINGS, format_func=lambda e: "Automática" if e == "auto" else e, disabled=not is_csv
        )
        sheet = None
        if not is_csv:
            try:
                sheets = list_sheets(content)
            except Exception:
                sheets = []
            if len(sheets) > 1:
                sheet = st.selectbox("Aba da planilha", sheets)
        guessed = guess_header_row(content, name, separator=sep, encoding=enc, sheet=sheet)
        line = o3.number_input(
            "Linha do cabeçalho",
            min_value=1,
            max_value=50,
            value=guessed + 1,
            key=f"hdr_{name}_{sheet}",
            help="Detectada automaticamente. Ajuste se o relatório tiver linhas de título antes dos nomes das colunas.",
        )
    return sep, enc, sheet, guessed, int(line)


def _run_and_save(audit_type: AuditType, sv_id: int, pl_id: int) -> int:
    rules = db.load_rules()
    result = run_audit(db.load_normalized(sv_id), db.load_normalized(pl_id), rules, audit_type)
    return db.save_audit(sv_id, pl_id, rules, result)


# ======================================================================
# Demonstração
# ======================================================================
with st.expander("🧪 Dados de demonstração (fictícios)", expanded=db.list_audits().empty):
    st.write(
        "Carrega 4 arquivos **fictícios** (SimplesVet e Petlove, operacional e financeiro) com exemplos de "
        "atendimento correspondente, ausente em cada sistema, valor divergente, nome escrito diferente, "
        "duplicidade e cancelamento — e executa as duas auditorias."
    )
    fictitious_banner()
    if st.button("Carregar dados fictícios e executar auditorias", type="primary"):
        with st.spinner("Importando e conferindo..."):
            ids = load_demo_into_db(db)
            fin_id = _run_and_save(AuditType.FINANCEIRA, *ids["FINANCEIRA"])
            op_id = _run_and_save(AuditType.OPERACIONAL, *ids["OPERACIONAL"])
        st.session_state["audit_id"] = op_id
        st.success(f"Auditorias fictícias criadas: operacional nº {op_id} e financeira nº {fin_id}.")
        st.switch_page("views/conferencia.py")

# ======================================================================
# 1) Importação
# ======================================================================
st.subheader("1. Importar arquivo")

c1, c2 = st.columns([1, 2])
source = c1.radio(
    "Origem do arquivo", [Source.SIMPLESVET, Source.PETLOVE], format_func=lambda s: s.label, horizontal=True
)
profiles = profiles_for(source=source)
profile = PROFILES[
    c2.selectbox("Tipo de relatório", [p.key for p in profiles], format_func=lambda k: PROFILES[k].label)
]

uploaded = st.file_uploader(
    "Arquivo PDF, CSV ou Excel (.xlsx)", type=["pdf", "csv", "txt", "xlsx"], key=f"upload_{profile.key}"
)

if uploaded is not None:
    content = uploaded.getvalue()
    sep, enc, sheet, guessed_header, header_line = "auto", "auto", None, 0, 1
    if not uploaded.name.lower().endswith(".pdf"):
        sep, enc, sheet, guessed_header, header_line = _reading_options(content, uploaded.name)
    if guessed_header:
        st.caption(f"ℹ️ Cabeçalho detectado na linha {guessed_header + 1} (as linhas acima foram tratadas como título).")

    try:
        raw = _read(content, uploaded.name, sep, enc, sheet, header_line - 1)
    except FileReadError as exc:
        st.error(f"Não foi possível ler o arquivo: {exc}")
        st.stop()

    info = [f"**{len(raw.df)}** linhas", f"**{len(raw.columns)}** colunas"]
    if raw.pdf:
        info.append(f"**{raw.pdf.pages}** página(s)")
    elif raw.file_type == "csv":
        info += [f"separador `{SEPARATORS.get(raw.separator, raw.separator)}`", f"codificação `{raw.encoding}`"]
    else:
        info.append(f"aba `{raw.sheet}`")
    st.markdown(" · ".join(info))

    guessed, reason = guess_audit_type(raw.columns)
    if guessed != profile.audit_type:
        st.warning(
            f"Os cabeçalhos sugerem um relatório **{guessed.label.lower()}** ({reason}), mas o tipo selecionado é "
            f"**{profile.label}**. Confira o tipo de relatório acima."
        )
    if any(str(c).startswith("Coluna ") for c in raw.columns):
        st.info(
            "Algumas colunas não têm nome. Se o cabeçalho não estiver na primeira linha, ajuste em *Opções de leitura*."
        )

    st.markdown("**Pré-visualização (primeiras 20 linhas, como estão no arquivo)**")
    st.dataframe(raw.df.head(20), width="stretch", hide_index=True)

    # ------------------------------------------------------------ mapeamento
    st.markdown("**Associação de colunas**")
    st.caption(
        "Indique qual coluna do arquivo corresponde a cada campo. Os nomes reais das colunas do SimplesVet e da "
        "Petlove não foram presumidos: as sugestões abaixo vêm de palavras genéricas e **precisam ser conferidas**."
    )
    saved = db.saved_mapping(profile.key)
    suggestion = suggest_mapping(raw.columns, profile)
    defaults: dict[str, str] = {}
    origin: dict[str, str] = {}
    for f in profile.all_fields:
        if saved and saved.columns.get(f) in raw.columns:
            defaults[f], origin[f] = saved.columns[f], "último mapeamento salvo — confira"
        elif f in suggestion:
            defaults[f], origin[f] = suggestion[f], "sugestão automática — confira"

    key_prefix = f"map_{profile.key}_{raw.sha256[:10]}_{raw.header_row}_{raw.sheet}"
    mapping = mapping_fields(
        profile, raw.columns, defaults, origin, key_prefix, date_format=saved.date_format if saved else "auto"
    )

    # ------------------------------------------------------------ validação
    report = validate_mapping(raw.df, profile, mapping)
    if report.errors:
        st.error(
            "**O arquivo ainda não pode ser importado:**\n\n" + "\n".join(f"- {no_math(e)}" for e in report.errors)
        )
    if report.warnings:
        st.warning("**Atenção:**\n\n" + "\n".join(f"- {no_math(w)}" for w in report.warnings))
    if report.ok and not report.warnings:
        st.success("Mapeamento completo.")

    normalized: pd.DataFrame | None = None
    if report.ok:
        normalized = apply_mapping(raw.df, profile, mapping, header_row=-1 if raw.pdf else raw.header_row)
        invalid = int((~normalized["valido"]).sum())
        with st.expander(
            f"Pré-visualização dos dados normalizados ({len(normalized) - invalid} válidos, {invalid} ignorados)"
        ):
            show = normalized[
                [
                    "linha",
                    "paciente",
                    "tutor",
                    "data",
                    "veterinario",
                    "procedimento",
                    "valor",
                    "status",
                    "natureza_valor",
                    "valido",
                    "problemas",
                ]
            ]
            st.dataframe(show.head(50), width="stretch", hide_index=True)

    fict_default = is_fictitious_filename(uploaded.name)
    ficticio = st.checkbox(
        "Estes são dados fictícios (demonstração/teste)", value=fict_default, key=f"{key_prefix}_fict"
    )
    if st.button("Importar arquivo", type="primary", disabled=not report.ok, key=f"{key_prefix}_import"):
        import_id = db.save_import(raw, profile.key, mapping, normalized, ficticio=ficticio)
        st.session_state[f"last_import_{profile.audit_type}_{profile.source}"] = import_id
        st.success(f"Importação nº {import_id} salva ({len(normalized)} linhas, registro original preservado).")

# ======================================================================
# 2) Conferência
# ======================================================================
st.divider()
st.subheader("2. Executar conferência")

audit_type = st.radio(
    "Tipo de auditoria",
    [AuditType.OPERACIONAL, AuditType.FINANCEIRA],
    format_func=lambda a: a.label,
    horizontal=True,
    help="Operacional compara atendimentos. Financeira compara valores, somente entre lançamentos da mesma natureza.",
)
imports = db.list_imports(audit_type)


def _import_picker(col, source: Source):
    subset = imports[imports["origem"] == source.value]
    if subset.empty:
        col.info(f"Nenhuma importação {audit_type.label.lower()} do {source.label} ainda.")
        return None
    rows = subset.to_dict(orient="records")
    ids = [int(r["id"]) for r in rows]
    last = st.session_state.get(f"last_import_{audit_type}_{source}")
    return col.selectbox(
        f"Arquivo {source.label}",
        ids,
        index=ids.index(last) if last in ids else 0,
        format_func=lambda i: next(
            f"nº {r['id']} — {r['arquivo']} — {r['linhas_validas']}/{r['total_linhas']} válidas"
            + (" — FICTÍCIO" if r["ficticio"] else "")
            for r in rows
            if int(r["id"]) == i
        ),
        key=f"pick_{audit_type}_{source}",
    )


p1, p2 = st.columns(2)
sv_id = _import_picker(p1, Source.SIMPLESVET)
pl_id = _import_picker(p2, Source.PETLOVE)

rules = db.load_rules()
st.caption(
    f"Regras atuais: tolerância de datas ±{rules.date_tolerance_days} dia(s) · tolerância de valor "
    f"R$ {rules.value_tolerance_abs:.2f} / {rules.value_tolerance_pct:.1f}% · "
    f"{len(rules.procedure_equivalences)} equivalência(s) de procedimento. Ajuste em *Regras e equivalências*."
)

if st.button("Executar conferência", type="primary", disabled=not (sv_id and pl_id)):
    with st.spinner("Comparando registros..."):
        audit_id = _run_and_save(audit_type, int(sv_id), int(pl_id))
    st.session_state["audit_id"] = audit_id
    st.switch_page("views/conferencia.py")
