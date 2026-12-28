"""Componentes reutilizáveis da interface."""

from __future__ import annotations

import html
import json
import re
from typing import Any

import pandas as pd
import streamlit as st

from babydog_audit.domain.enums import (
    DIVERGENCE_COLORS,
    AuditType,
    DivergenceType,
    MatchLevel,
    ReviewDecision,
    Severity,
)
from babydog_audit.normalization.dates import format_date_br
from babydog_audit.normalization.missing import is_null
from babydog_audit.normalization.money import format_brl
from babydog_audit.storage.db import Database

FICTICIO_TEXT = "⚠️ DADOS FICTÍCIOS — demonstração. Nenhum paciente, tutor ou valor aqui é real."


@st.cache_resource
def get_db() -> Database:
    return Database()


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def md(value: Any) -> str:
    """Texto vindo de arquivos dentro de markdown: "Valor (R$)" não pode virar fórmula, nem "_" virar itálico."""
    return re.sub(r"([\\`*_\[\]$~<>|])", r"\\\1", "" if value is None else str(value))


def no_math(text: str) -> str:
    """Para mensagens que já trazem negrito de propósito: só impede que "R$" vire fórmula."""
    return text.replace("$", "\\$")


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f'<div class="bd-header"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>', unsafe_allow_html=True)


def kpi_grid(items: list[tuple[str, Any, str, str | None]]) -> None:
    """items: (rótulo, valor, dica, cor de destaque)."""
    cards = []
    for label, value, hint, color in items:
        accent = f' style="--accent:{color}"' if color else ""
        cards.append(
            f'<div class="bd-kpi"{accent}><div class="label">{esc(label)}</div>'
            f'<div class="value">{esc(value)}</div><div class="hint">{esc(hint)}</div></div>'
        )
    st.markdown(f'<div class="bd-kpis">{"".join(cards)}</div>', unsafe_allow_html=True)


def badge_html(tipo: str, count: int | None = None) -> str:
    t = DivergenceType(tipo)
    color = DIVERGENCE_COLORS[t]
    text = t.label + (f" · {count}" if count is not None else "")
    return (
        f'<span class="bd-badge" style="color:{color};border-color:{color}66;background:{color}1A">{esc(text)}</span>'
    )


def fictitious_banner(show: bool = True) -> None:
    if show:
        st.markdown(f'<div class="bd-ficticio">{esc(FICTICIO_TEXT)}</div>', unsafe_allow_html=True)


def sidebar_brand() -> None:
    with st.sidebar:
        st.markdown(
            '<div class="bd-brand"><div class="logo">🐾</div><div>'
            '<div class="name">Baby Dog Audit</div><div class="sub">SimplesVet × Petlove</div></div></div>',
            unsafe_allow_html=True,
        )

    with st.sidebar:
        st.markdown(
            '<div class="bd-local">🔒 Execução local. Nenhum dado sai deste computador e '
            "nenhuma senha do SimplesVet ou da Petlove é solicitada.</div>",
            unsafe_allow_html=True,
        )
        try:
            if get_db().dashboard_metrics()["ficticios"]:
                st.caption("⚠️ O banco contém importações de dados fictícios (demonstração).")
        except Exception:  # pragma: no cover - nunca derrubar o menu por causa disso
            pass


def audit_label(row: dict[str, Any]) -> str:
    tipo = AuditType(row["tipo"]).label
    fict = " · FICTÍCIO" if row.get("ficticio") else ""
    return f"Auditoria nº {row['id']} — {row['criado_em'][:16]} — {tipo}{fict}"


def audit_selector(key: str) -> dict[str, Any] | None:
    """Seleciona uma auditoria (padrão: a última executada nesta sessão)."""
    audits = get_db().list_audits()
    if audits.empty:
        return None
    rows = audits.to_dict(orient="records")
    ids = [int(r["id"]) for r in rows]
    current = st.session_state.get("audit_id")
    index = ids.index(current) if current in ids else 0
    chosen = st.selectbox(
        "Auditoria",
        ids,
        index=index,
        format_func=lambda i: audit_label(next(r for r in rows if int(r["id"]) == i)),
        key=f"{key}_{st.session_state.get('audit_switch', 0)}",
    )
    st.session_state["audit_id"] = int(chosen)
    return get_db().get_audit(int(chosen))


def switch_audit(audit_id: int) -> None:
    """Troca a auditoria mostrada na página atual. O seletor é recriado para acompanhar a troca."""
    st.session_state["audit_id"] = int(audit_id)
    st.session_state["audit_switch"] = st.session_state.get("audit_switch", 0) + 1
    st.rerun()


def no_audit_message() -> None:
    st.info("Nenhuma conferência feita ainda. Envie os relatórios dos dois sistemas em **Conferência em massa**.")
    if st.button("Ir para Conferência em massa", type="primary"):
        st.switch_page("views/conferencia_massa.py")


# ---------------------------------------------------------------- tabelas

DISPLAY_COLUMNS = {
    "tipo": "Tipo",
    "gravidade": "Gravidade",
    "nivel": "Correspondência",
    "score": "Pontuação",
    "paciente": "Paciente",
    "tutor": "Tutor",
    "data": "Data",
    "veterinario": "Veterinário",
    "procedimento": "Serviço",
    "valor_simplesvet": "Valor SimplesVet",
    "valor_petlove": "Valor Petlove",
    "diferenca": "Diferença",
    "decisao": "Revisão",
    "detalhe": "Detalhe",
}


def _s(value: Any) -> bool:
    """Texto não vazio (valores ausentes do SQLite chegam como None/NaN)."""
    return isinstance(value, str) and value != ""


def occurrences_for_display(occ: pd.DataFrame) -> pd.DataFrame:
    df = occ.copy()
    df["tipo"] = df["tipo"].map(lambda v: DivergenceType(v).label)
    df["gravidade"] = df["gravidade"].map(lambda v: Severity(v).label if _s(v) else "")
    df["nivel"] = df["nivel"].map(
        lambda v: MatchLevel(v).label.replace("Correspondência ", "").capitalize() if _s(v) else "—"
    )
    df["decisao"] = df["decisao"].map(lambda v: ReviewDecision(v).label if _s(v) else "Pendente")
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    # Texto (e não número) para exibir "—" em vez de "None" quando não há par.
    df["score"] = pd.to_numeric(df["score"], errors="coerce").map(lambda v: f"{v:.0f}" if pd.notna(v) else "—")
    for col in ("valor_simplesvet", "valor_petlove", "diferenca"):
        df[col] = df[col].map(lambda v: format_brl(v) if pd.notna(v) else "—")
    for col in ("paciente", "tutor", "veterinario", "procedimento"):
        if col in df:
            df[col] = df[col].map(lambda v: v if _s(v) else "—")
    out = df[list(DISPLAY_COLUMNS)].rename(columns=DISPLAY_COLUMNS)
    out.index = occ["id"].astype(int).values
    out.index.name = "Nº"
    return out


def style_occurrences(df: pd.DataFrame):
    """Cor do texto por tipo de divergência (o rótulo continua escrito: cor nunca é o único sinal)."""
    label_color = {t.label: c for t, c in DIVERGENCE_COLORS.items()}

    def color_type(value: str) -> str:
        c = label_color.get(value)
        return f"color: {c}; font-weight: 600;" if c else ""

    return df.style.map(color_type, subset=["Tipo"])


OCCURRENCE_COLUMN_CONFIG = {
    "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY"),
    "Pontuação": st.column_config.TextColumn("Pontuação", help="Semelhança geral do par (0–100)."),
    "Detalhe": st.column_config.TextColumn("Detalhe", width="large"),
}


def render_record_panel(title: str, record_id: Any, db: Database) -> None:
    """Mostra o registro normalizado + a linha original do arquivo."""
    if is_null(record_id):
        st.markdown(
            f'<div class="bd-panel"><h4>{esc(title)}</h4><span style="color:#8A97B1">'
            "Sem registro correspondente.</span></div>",
            unsafe_allow_html=True,
        )
        return
    raw = db.load_raw_record(int(record_id))
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM registros_normalizados WHERE id = ?", (int(record_id),)).fetchone()
    rec = dict(row) if row else {}
    fields = [
        ("Paciente", rec.get("paciente")),
        ("Tutor", rec.get("tutor")),
        ("Data", format_date_br(rec.get("data"))),
        ("Veterinário", rec.get("veterinario")),
        ("Serviço", rec.get("procedimento")),
        ("Valor", format_brl(rec.get("valor"))),
        ("Status", rec.get("status_original") or rec.get("status")),
        ("Natureza", rec.get("natureza_valor")),
        ("Código", rec.get("id_externo")),
    ]
    if rec.get("coparticipacao") is not None:
        fields.insert(6, ("Coparticipação", format_brl(rec["coparticipacao"])))
    kv = "".join(f'<div class="k">{esc(k)}</div><div>{esc(v if v not in (None, "") else "—")}</div>' for k, v in fields)
    origin = ""
    if raw:
        page = f" · página {raw['pagina']}" if raw["pagina"] else ""
        origin = f"{raw['arquivo']}{page} · {'registro' if page else 'linha'} {raw['linha']}"
    st.markdown(
        f'<div class="bd-panel"><h4>{esc(title)}</h4><div class="bd-kv">{kv}</div>'
        f'<div style="color:#8A97B1;font-size:.75rem;margin-top:.6rem">Origem: {esc(origin)}</div></div>',
        unsafe_allow_html=True,
    )
    if raw:
        with st.expander("Linha original do arquivo"):
            st.json(raw["dados"], expanded=True)


def components_bars(components_json: str | None) -> None:
    comps = json.loads(components_json) if components_json else {}
    if not comps:
        return
    labels = {
        "paciente": "Paciente",
        "tutor": "Tutor",
        "data": "Data",
        "procedimento": "Serviço",
        "veterinario": "Veterinário",
        "valor": "Valor",
    }
    st.caption("Semelhança por campo (0–100)")
    for key in ["paciente", "tutor", "data", "procedimento", "veterinario", "valor"]:
        if key in comps:
            st.progress(min(1.0, comps[key] / 100), text=f"{labels[key]}: {comps[key]:.0f}")
