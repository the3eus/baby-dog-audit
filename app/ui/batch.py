"""Resumo da conferência em massa, mostrado junto do resultado."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.components import md, switch_audit
from babydog_audit.bulk.control import ControlResult
from babydog_audit.bulk.period import PeriodComparison, intervals_text
from babydog_audit.domain.enums import AuditType
from babydog_audit.export import batch_files_frame, out_of_period_frame
from babydog_audit.storage.db import Database


def records_word(n: int) -> str:
    return "1 registro" if n == 1 else f"{n} registros"


def intervals_note(periods: PeriodComparison) -> str:
    guess = " (pelas datas dos registros, porque o arquivo não informa o período)" if periods.estimated else ""
    if periods.same:
        return intervals_text(periods.common) + guess
    return (
        f"SimplesVet: {intervals_text(periods.simplesvet)}. Petlove: {intervals_text(periods.petlove)}. "
        f"Em comum: {intervals_text(periods.common)}{guess}."
    )


def batch_summary(audit: dict[str, Any], db: Database) -> None:
    """O que entrou, o que ficou de fora e por quê. Nada some sem a pessoa saber."""
    info = audit["resumo"].get("lote")
    if not info:
        return
    batch = db.get_batch(int(audit["lote_id"]))
    files = batch["arquivos"]
    wrong = files[
        (files["conferencia"] == ControlResult.NAO_CONFERE.value) & (files["tipo_auditoria"] == audit["tipo"])
    ]
    if not wrong.empty:
        st.error("**O total não confere** em: " + ", ".join(map(md, wrong["arquivo"])) + ". Veja os arquivos abaixo.")

    repeated, out, filtered = info["repetidos"], info["fora_do_periodo"], info["fora_do_filtro"]
    lines = [
        f"Período conferido: **{info['periodo']['comum']}**"
        if info["periodo"]["limitado"]
        else "Todos os registros foram conferidos, mesmo fora do período comum"
    ]
    if sum(repeated.values()):
        lines.append(
            f"**{sum(repeated.values())}** registros estavam em mais de um arquivo e contaram uma vez só "
            f"(SimplesVet {repeated['SIMPLESVET']}, Petlove {repeated['PETLOVE']})"
        )
    if info["trocados_por_glosa"]:
        lines.append(
            f"**{info['trocados_por_glosa']}** atendimento(s) da Petlove também estavam no extrato de glosa "
            "e contam só como glosados"
        )
    if sum(filtered.values()):
        lines.append(f"**{sum(filtered.values())}** linhas ficaram fora pelo filtro do plano")
    if sum(out.values()):
        lines.append(
            f"**{sum(out.values())}** registros ficaram fora do período comum "
            f"(SimplesVet {out['SIMPLESVET']}, Petlove {out['PETLOVE']})"
        )
    st.markdown("\n".join(f"- {line}" for line in lines))
    for notice in batch["resumo"].get("avisos", []):
        st.info(md(notice))

    other = {t: i for t, i in batch["auditorias"].items() if i != audit["id"]}
    for kind, audit_id in other.items():
        if st.button(f"Ver também a conferência {AuditType(kind).label.lower()}", key=f"other_{audit_id}"):
            switch_audit(audit_id)

    with st.expander(f"Arquivos deste lote ({len(files)})"):
        st.dataframe(batch_files_frame(files), hide_index=True, width="stretch")
        skipped = [
            (r["arquivo"], line)
            for r in files.to_dict(orient="records")
            for line in json.loads(r["linhas_puladas_json"] or "[]")
        ]
        if skipped:
            st.caption("Linhas dos PDFs que não viraram registro:")
            st.dataframe(pd.DataFrame(skipped, columns=["Arquivo", "Linha"]), hide_index=True, width="stretch")
    if sum(out.values()):
        with st.expander(f"Registros fora do período comum ({sum(out.values())})"):
            st.dataframe(out_of_period_frame(db.load_out_of_period(audit["id"])), hide_index=True, width="stretch")
