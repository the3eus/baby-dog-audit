"""Associação de colunas: a mesma parte da tela em "Nova auditoria" e "Conferência em massa"."""

from __future__ import annotations

import streamlit as st

from babydog_audit.domain.enums import NaturezaValor
from babydog_audit.domain.fields import CANONICAL_FIELDS
from babydog_audit.importers import ColumnMapping, ImportProfile
from babydog_audit.normalization.dates import DATE_FORMATS

NOT_MAPPED = "— não usar —"


def mapping_fields(
    profile: ImportProfile,
    columns: list[str],
    defaults: dict[str, str],
    origin: dict[str, str],
    key_prefix: str,
    *,
    constants: dict[str, str] | None = None,
    date_format: str = "auto",
    hidden: tuple[str, ...] = (),
) -> ColumnMapping:
    """Desenha os campos do perfil e devolve a associação escolhida.

    ``defaults``: campo -> coluna já selecionada; ``origin``: de onde veio cada uma.
    """
    options = [NOT_MAPPED, *columns]
    chosen: dict[str, str] = {}
    fixed: dict[str, str] = {}
    initial = constants or {}
    groups = [
        ("Obrigatórios", profile.obrigatorios),
        ("Recomendados", profile.recomendados),
        ("Opcionais", profile.opcionais),
    ]
    for title, fields in groups:
        fields = [f for f in fields if f not in hidden]
        if not fields:
            continue
        st.markdown(f"*{title}*")
        cols = st.columns(3)
        for i, f in enumerate(fields):
            spec = CANONICAL_FIELDS[f]
            label = spec.label + (" *" if f in profile.obrigatorios else "")
            index = options.index(defaults[f]) if defaults.get(f) in options else 0
            with cols[i % 3]:
                if f == "natureza_valor":
                    modes = ["Coluna do arquivo", "Mesmo valor para o arquivo inteiro"]
                    mode = st.radio(
                        label,
                        modes,
                        index=1 if initial.get(f) else 0,
                        key=f"{key_prefix}_{f}_mode",
                        help=spec.descricao,
                    )
                    if mode == modes[0]:
                        column = st.selectbox(
                            "Coluna da natureza",
                            options,
                            index=index,
                            key=f"{key_prefix}_{f}",
                            label_visibility="collapsed",
                        )
                        if column != NOT_MAPPED:
                            chosen[f] = column
                    else:
                        values = [n.value for n in NaturezaValor]
                        fixed[f] = st.selectbox(
                            "Natureza",
                            values,
                            index=values.index(initial[f]) if initial.get(f) in values else 0,
                            format_func=lambda v: NaturezaValor(v).label,
                            key=f"{key_prefix}_{f}_const",
                            label_visibility="collapsed",
                        )
                    continue
                column = st.selectbox(label, options, index=index, key=f"{key_prefix}_{f}", help=spec.descricao)
                if column != NOT_MAPPED:
                    chosen[f] = column
                    if origin.get(f) and column == defaults.get(f):
                        st.caption(f"↳ {origin[f]}")

    formats = list(DATE_FORMATS)
    chosen_format = st.selectbox(
        "Formato das datas",
        formats,
        format_func=DATE_FORMATS.get,
        index=formats.index(date_format) if date_format in formats else 0,
        key=f"{key_prefix}_datefmt",
    )
    return ColumnMapping(columns=chosen, constants=fixed, date_format=chosen_format)
