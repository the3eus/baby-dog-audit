"""Regras configuráveis da auditoria e equivalências de procedimentos."""

from __future__ import annotations

import streamlit as st

from app.ui.components import get_db, page_header
from babydog_audit.engine.rules import DEFAULT_WEIGHTS, AuditRules

db = get_db()
page_header(
    "Regras e equivalências",
    "Ajustes valem para as próximas auditorias. Cada auditoria guarda uma cópia das regras usadas.",
)

rules = db.load_rules()

with st.form("rules_form"):
    st.subheader("Tolerâncias")
    c1, c2, c3 = st.columns(3)
    date_tol = c1.number_input(
        "Tolerância de datas (dias)",
        0,
        60,
        rules.date_tolerance_days,
        help="Registros com datas mais distantes que isso nunca são pareados.",
    )
    val_abs = c2.number_input(
        "Tolerância de valor (R$)", 0.0, 10000.0, float(rules.value_tolerance_abs), step=0.01, format="%.2f"
    )
    val_pct = c3.number_input(
        "Tolerância de valor (%)",
        0.0,
        100.0,
        float(rules.value_tolerance_pct),
        step=0.5,
        help="Vale a maior entre a tolerância em R$ e em %.",
    )

    st.subheader("Níveis de correspondência (pontuação 0–100)")
    l1, l2, l3 = st.columns(3)
    t_forte = l1.number_input("Forte a partir de", 0.0, 100.0, float(rules.threshold_forte))
    t_prov = l2.number_input("Provável a partir de", 0.0, 100.0, float(rules.threshold_provavel))
    t_inc = l3.number_input("Incerta a partir de", 0.0, 100.0, float(rules.threshold_incerta))
    st.caption(
        "Travas fixas de segurança: só há correspondência **forte** com paciente, tutor e data compatíveis; "
        "pacientes **e** tutores muito diferentes nunca são pareados, mesmo com data, serviço e valor iguais."
    )

    st.subheader("Peso de cada campo")
    w = rules.weights
    wc = st.columns(len(DEFAULT_WEIGHTS))
    labels = {
        "paciente": "Paciente",
        "tutor": "Tutor",
        "data": "Data",
        "procedimento": "Procedimento",
        "veterinario": "Veterinário",
        "valor": "Valor",
    }
    weights = {
        k: wc[i].number_input(labels[k], 0.0, 100.0, float(w.get(k, v)))
        for i, (k, v) in enumerate(DEFAULT_WEIGHTS.items())
    }

    s1, s2 = st.columns([1, 4])
    save = s1.form_submit_button("Salvar regras", type="primary")
    reset = s2.form_submit_button("Restaurar padrão")

if save:
    if not (t_forte >= t_prov >= t_inc):
        st.error("Os limiares devem respeitar: Forte ≥ Provável ≥ Incerta.")
    elif sum(weights.values()) <= 0:
        st.error("Pelo menos um peso deve ser maior que zero.")
    else:
        rules.date_tolerance_days = int(date_tol)
        rules.value_tolerance_abs = float(val_abs)
        rules.value_tolerance_pct = float(val_pct)
        rules.threshold_forte, rules.threshold_provavel, rules.threshold_incerta = t_forte, t_prov, t_inc
        rules.weights = weights
        db.save_rules(rules)
        st.success("Regras salvas.")
if reset:
    db.save_rules(AuditRules())
    st.success("Regras restauradas ao padrão.")
    st.rerun()

st.divider()
st.subheader("Equivalências de procedimentos")
st.caption(
    "Informe nomes diferentes que representam o mesmo serviço nos dois sistemas "
    "(ex.: 'Consulta clínica' no SimplesVet = 'Atendimento ambulatorial' na Petlove). A equivalência é transitiva."
)
with st.form("eq_form", clear_on_submit=True):
    e1, e2, e3 = st.columns([3, 3, 1])
    a = e1.text_input("Termo A")
    b = e2.text_input("Termo B")
    e3.write("")
    if e3.form_submit_button("Adicionar", type="primary"):
        try:
            db.add_equivalence(a, b)
            st.success(f"Equivalência adicionada: '{a}' = '{b}'.")
        except ValueError as exc:
            st.error(str(exc))

eqs = db.list_equivalences()
if eqs.empty:
    st.info("Nenhuma equivalência cadastrada.")
else:
    st.dataframe(
        eqs.rename(columns={"id": "Nº", "termo_a": "Termo A", "termo_b": "Termo B", "criado_em": "Criado em"}),
        hide_index=True,
        width="stretch",
    )
    rem = st.selectbox(
        "Remover equivalência",
        [None, *eqs["id"].tolist()],
        format_func=lambda i: (
            "—"
            if i is None
            else f"nº {i}: {eqs.set_index('id').loc[i, 'termo_a']} = {eqs.set_index('id').loc[i, 'termo_b']}"
        ),
    )
    if rem is not None and st.button("Remover"):
        db.delete_equivalence(int(rem))
        st.rerun()
