"""Exportação do resultado da auditoria para Excel (.xlsx)."""

from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from babydog_audit.domain.enums import DIVERGENCE_COLORS, DivergenceType, MatchLevel, ReviewDecision, Severity

EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("paciente", "Paciente"),
    ("tutor", "Tutor"),
    ("data", "Data"),
    ("veterinario", "Veterinário"),
    ("procedimento", "Serviço"),
    ("valor_simplesvet", "Valor SimplesVet"),
    ("valor_petlove", "Valor Petlove"),
    ("diferenca", "Diferença"),
    ("tipo", "Tipo de divergência"),
    ("nivel", "Nível de correspondência"),
    ("score", "Pontuação"),
    ("gravidade", "Gravidade"),
    ("decisao", "Status da revisão"),
    ("comentario_revisao", "Comentário da revisão"),
    ("paciente_petlove", "Paciente (Petlove)"),
    ("tutor_petlove", "Tutor (Petlove)"),
    ("procedimento_petlove", "Serviço (Petlove)"),
    ("detalhe", "Detalhe"),
]

_MONEY_FMT = '"R$" #,##0.00;[Red]-"R$" #,##0.00'
_HEADER_FILL = PatternFill("solid", fgColor="172033")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_WARN_FILL = PatternFill("solid", fgColor="FACC15")


def build_export_frame(occurrences: pd.DataFrame) -> pd.DataFrame:
    """Converte as ocorrências em uma tabela com rótulos em português."""
    df = occurrences.copy()
    for col, _ in EXPORT_COLUMNS:
        if col not in df.columns:
            df[col] = None
    df["tipo"] = df["tipo"].map(lambda v: DivergenceType(v).label if v else None)
    df["nivel"] = df["nivel"].map(lambda v: MatchLevel(v).label if isinstance(v, str) and v else None)
    df["decisao"] = df["decisao"].map(lambda v: ReviewDecision(v).label if isinstance(v, str) and v else "Pendente")
    df["gravidade"] = df["gravidade"].map(lambda v: Severity(v).label if isinstance(v, str) and v else None)
    df["data"] = df["data"].map(_to_date)
    out = df[[c for c, _ in EXPORT_COLUMNS]].rename(columns=dict(EXPORT_COLUMNS))
    return out


def export_audit_to_excel(occurrences: pd.DataFrame, audit: dict[str, Any]) -> bytes:
    """Gera o arquivo Excel com abas 'Resumo' e 'Ocorrências'."""
    frame = build_export_frame(occurrences)
    wb = Workbook()

    # ---- Resumo
    ws = wb.active
    ws.title = "Resumo"
    resumo = audit.get("resumo", {})
    rows: list[tuple[str, Any]] = []
    if audit.get("ficticio"):
        rows.append(("ATENÇÃO", "DADOS FICTÍCIOS — relatório de demonstração, não usar para decisões."))
    rows += [
        ("Auditoria nº", audit.get("id")),
        ("Data da auditoria", audit.get("criado_em")),
        ("Tipo", "Financeira" if audit.get("tipo") == "FINANCEIRA" else "Operacional"),
        ("Arquivo SimplesVet", audit.get("arquivo_simplesvet")),
        ("Arquivo Petlove", audit.get("arquivo_petlove")),
        ("Registros SimplesVet", resumo.get("registros_simplesvet")),
        ("Registros Petlove", resumo.get("registros_petlove")),
        ("Registros conferidos", resumo.get("registros_conferidos")),
        ("Registros ignorados (dados insuficientes)", resumo.get("registros_ignorados")),
        ("Pares conciliados", resumo.get("pares_conciliados")),
        ("Divergências", resumo.get("divergencias")),
        ("Exigem revisão", resumo.get("requer_revisao")),
        ("", ""),
        ("Ocorrências por tipo", ""),
    ]
    for tipo, qtd in (resumo.get("por_tipo") or {}).items():
        rows.append((f"  {DivergenceType(tipo).label}", qtd))
    for r in rows:
        ws.append(list(r))
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 70
    for cell in ws["A"]:
        cell.font = Font(bold=True)
    if audit.get("ficticio"):
        ws["A1"].fill = _WARN_FILL
        ws["B1"].fill = _WARN_FILL

    # ---- Ocorrências
    wo = wb.create_sheet("Ocorrências")
    wo.append(list(frame.columns))
    for record in frame.itertuples(index=False):
        wo.append([_cell(v) for v in record])

    for cell in wo[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    wo.freeze_panes = "A2"
    wo.auto_filter.ref = wo.dimensions

    headers = list(frame.columns)
    money_cols = [headers.index(h) + 1 for h in ("Valor SimplesVet", "Valor Petlove", "Diferença")]
    date_col = headers.index("Data") + 1
    type_col = headers.index("Tipo de divergência") + 1
    label_to_color = {t.label: c.lstrip("#") for t, c in DIVERGENCE_COLORS.items()}

    for row in wo.iter_rows(min_row=2):
        for idx in money_cols:
            row[idx - 1].number_format = _MONEY_FMT
        row[date_col - 1].number_format = "DD/MM/YYYY"
        color = label_to_color.get(row[type_col - 1].value)
        if color:
            row[type_col - 1].fill = PatternFill("solid", fgColor=color)
            row[type_col - 1].font = Font(bold=True, color="111111")

    widths = {"Detalhe": 80, "Tipo de divergência": 26, "Nível de correspondência": 26}
    for i, h in enumerate(headers, start=1):
        wo.column_dimensions[get_column_letter(i)].width = widths.get(h, max(14, len(h) + 2))

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _to_date(v: Any) -> date | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _cell(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, float) and v != v:
        return None
    if hasattr(v, "item"):
        return v.item()
    return v
