from collections import Counter

import pytest

from babydog_audit.demo import load_demo_table
from babydog_audit.domain.enums import AuditType, DivergenceType, MatchLevel, Severity
from babydog_audit.engine import AuditRules, ProcedureEquivalences, find_possible_duplicates, match_records, run_audit
from babydog_audit.engine.scoring import score_pair
from babydog_audit.importers.profiles import ProfileKey
from tests.conftest import make_records

BASE = {
    "paciente": "Thor",
    "tutor": "Mariana Albuquerque",
    "data": "03/11/2026",
    "veterinario": "Dra. Helena Prado",
    "procedimento": "Consulta clínica",
    "valor": "R$ 180,00",
    "status": "Realizado",
}


def rec(**overrides):
    return {**BASE, **overrides}


def tipos(result):
    return Counter(result.items["tipo"])


# ------------------------------------------------------------------ cenários


def test_identical_records_are_strong_match(rules):
    r = run_audit(make_records([rec()]), make_records([rec()], ProfileKey.PL_HISTORICO), rules)
    assert len(r.items) == 1
    item = r.items.iloc[0]
    assert item["tipo"] == DivergenceType.CORRESPONDENTE
    assert item["nivel"] == MatchLevel.FORTE
    assert not item["requer_revisao"]


def test_missing_on_each_side(rules):
    sv = make_records([rec(), rec(paciente="Simba", tutor="Marcos Vieira")])
    pl = make_records([rec(), rec(paciente="Duque", tutor="Henrique Barros")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    t = tipos(r)
    assert t[DivergenceType.CORRESPONDENTE] == 1
    assert t[DivergenceType.AUSENTE_PETLOVE] == 1
    assert t[DivergenceType.AUSENTE_SIMPLESVET] == 1
    ausente = r.items[r.items["tipo"] == DivergenceType.AUSENTE_PETLOVE].iloc[0]
    assert ausente["paciente"] == "Simba" and ausente["requer_revisao"]


def test_value_divergence(rules):
    r = run_audit(
        make_records([rec(valor="R$ 1.850,00")]), make_records([rec(valor=1500.0)], ProfileKey.PL_HISTORICO), rules
    )
    item = r.items.iloc[0]
    assert item["tipo"] == DivergenceType.VALOR_DIVERGENTE
    assert item["valor_simplesvet"] == 1850.0 and item["valor_petlove"] == 1500.0
    assert item["diferenca"] == 350.0


def test_value_tolerance_is_configurable():
    sv = make_records([rec(valor="180,00")])
    pl = make_records([rec(valor="179,50")], ProfileKey.PL_HISTORICO)
    assert run_audit(sv, pl, AuditRules()).items.iloc[0]["tipo"] == DivergenceType.VALOR_DIVERGENTE
    assert run_audit(sv, pl, AuditRules(value_tolerance_abs=1.0)).items.iloc[0]["tipo"] == DivergenceType.CORRESPONDENTE


def test_names_written_differently_still_match(rules):
    sv = make_records([rec(paciente="Paçoca", tutor="José Antônio Pereira", veterinario="Dr. Caio Fontes")])
    pl = make_records(
        [rec(paciente="Pacoca", tutor="Jose Antonio Pereira", veterinario="Caio Fontes")], ProfileKey.PL_HISTORICO
    )
    item = run_audit(sv, pl, rules).items.iloc[0]
    assert item["tipo"] == DivergenceType.CORRESPONDENTE
    assert item["nivel"] == MatchLevel.FORTE


def test_date_tolerance(rules):
    sv = make_records([rec(data="11/11/2026")])
    pl = make_records([rec(data="12/11/2026")], ProfileKey.PL_HISTORICO)
    item = run_audit(sv, pl, rules).items.iloc[0]
    assert item["tipo"] == DivergenceType.CORRESPONDENTE
    assert "1 dia" in item["detalhe"]
    # Com tolerância zero, viram dois registros ausentes
    strict = run_audit(sv, pl, AuditRules(date_tolerance_days=0))
    assert set(strict.items["tipo"]) == {DivergenceType.AUSENTE_PETLOVE, DivergenceType.AUSENTE_SIMPLESVET}


def test_patient_name_alone_is_never_strong(rules):
    """Mesmo paciente e data, mas sem tutor: no máximo 'provável'."""
    sv = make_records([{k: v for k, v in rec().items() if k != "tutor"}])
    pl = make_records([{k: v for k, v in rec().items() if k != "tutor"}], ProfileKey.PL_HISTORICO)
    item = run_audit(sv, pl, rules).items.iloc[0]
    assert item["nivel"] == MatchLevel.PROVAVEL


def test_same_patient_name_different_tutor_is_not_strong(rules):
    sv = make_records([rec(tutor="Mariana Albuquerque")])
    pl = make_records([rec(tutor="Roberto Tavares")], ProfileKey.PL_HISTORICO)
    item = run_audit(sv, pl, rules).items.iloc[0]
    assert item["nivel"] != MatchLevel.FORTE
    assert item["requer_revisao"]


def test_different_animals_same_day_service_and_value_are_not_paired(rules):
    sv = make_records([rec(paciente="Rex", tutor="Paulo Medeiros")])
    pl = make_records([rec(paciente="Duque", tutor="Henrique Barros")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    assert set(r.items["tipo"]) == {DivergenceType.AUSENTE_PETLOVE, DivergenceType.AUSENTE_SIMPLESVET}


def test_cancellation_divergence_and_expected_absence(rules):
    sv = make_records([rec(status="Cancelado"), rec(paciente="Fiona", tutor="Otávio Brandão", status="Cancelado")])
    pl = make_records([rec(status="Concluído")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    by_patient = r.items.set_index("paciente")
    assert by_patient.loc["Thor", "tipo"] == DivergenceType.STATUS_DIVERGENTE
    fiona = by_patient.loc["Fiona"]
    assert fiona["tipo"] == DivergenceType.AUSENTE_PETLOVE
    assert fiona["gravidade"] == "INFO" and not fiona["requer_revisao"]


def test_uncertain_match_requires_human_review(rules):
    sv = make_records([rec(paciente="Pretinha", tutor="Sílvia Ramos", veterinario="Caio Fontes")])
    pl = make_records(
        [rec(paciente="Preta", tutor="Silvia Gomes", procedimento="Consulta", valor=160.0)], ProfileKey.PL_HISTORICO
    )
    item = run_audit(sv, pl, rules).items.iloc[0]
    assert item["nivel"] == MatchLevel.INCERTA
    assert item["tipo"] == DivergenceType.REVISAO_HUMANA
    assert item["requer_revisao"]


# ------------------------------------------------------------------ regra 1:1


def test_one_to_one_never_reuses_a_record(rules):
    """Dois pacientes parecidos do mesmo tutor no mesmo dia: cada um com o seu par."""
    sv = make_records([rec(paciente="Luna", tutor="Beatriz Sampaio"), rec(paciente="Lua", tutor="Beatriz Sampaio")])
    pl = make_records(
        [rec(paciente="Lua", tutor="Beatriz Sampaio"), rec(paciente="Luna", tutor="Beatriz Sampaio")],
        ProfileKey.PL_HISTORICO,
    )
    outcome = match_records(sv, pl, rules)
    assert len(outcome.pairs) == 2
    assert len({p.left_id for p in outcome.pairs}) == 2
    assert len({p.right_id for p in outcome.pairs}) == 2
    for p in outcome.pairs:
        assert sv.loc[p.left_id, "paciente"] == pl.loc[p.right_id, "paciente"]


def test_one_record_cannot_absorb_two_candidates(rules):
    sv = make_records([rec()])
    pl = make_records([rec(), rec(veterinario="Outro Vet")], ProfileKey.PL_HISTORICO)
    outcome = match_records(sv, pl, rules)
    assert len(outcome.pairs) == 1
    assert len(outcome.unmatched_right) == 1


def test_ambiguous_choice_goes_to_review(rules):
    sv = make_records([rec()])
    pl = make_records([rec(valor="181,00"), rec(valor="181,00", id_externo="Z")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    paired = r.items[r.items["registro_sv_id"].notna() & r.items["registro_pl_id"].notna()].iloc[0]
    # A cópia idêntica na Petlove é duplicidade, não ambiguidade
    assert DivergenceType.POSSIVEL_DUPLICIDADE in set(r.items["tipo"])
    assert paired["tipo"] == DivergenceType.VALOR_DIVERGENTE


def test_ambiguity_flag_with_two_distinct_near_candidates(rules):
    sv = make_records([rec(paciente="Thor")])
    pl = make_records(
        [
            rec(paciente="Thor", procedimento="Consulta clínica geral"),
            rec(paciente="Thor", procedimento="Consulta clínica retorno"),
        ],
        ProfileKey.PL_HISTORICO,
    )
    r = run_audit(sv, pl, rules)
    paired = r.items[r.items["registro_sv_id"].notna() & r.items["registro_pl_id"].notna()].iloc[0]
    assert paired["tipo"] == DivergenceType.REVISAO_HUMANA
    assert "Ambíguo" in paired["detalhe"]


# ------------------------------------------------------------------ duplicidades


def test_possible_duplicates_detected_and_not_double_reported(rules):
    sv = make_records([rec(paciente="Rex", tutor="Paulo Medeiros"), rec(paciente="Rex", tutor="Paulo Medeiros")])
    pl = make_records([rec(paciente="Rex", tutor="Paulo Medeiros")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    t = tipos(r)
    assert t[DivergenceType.POSSIVEL_DUPLICIDADE] == 1
    assert t[DivergenceType.CORRESPONDENTE] == 1
    assert t[DivergenceType.AUSENTE_PETLOVE] == 0


def test_cancel_and_relaunch_is_not_duplicate(rules):
    df = make_records([rec(status="Cancelado"), rec(status="Realizado")])
    assert find_possible_duplicates(df, rules) == []


def test_repeated_code_is_duplicate_only_for_same_patient_and_service(rules):
    same = make_records(
        [rec(id_externo="SV-1", valor="100,00"), rec(id_externo="SV-1", valor="120,00", data="09/03/2026")]
    )
    dups = find_possible_duplicates(same, rules)
    assert len(dups) == 1 and "SV-1" in dups[0].reason

    # Uma venda reúne vários itens e até vários animais do mesmo cliente sob o mesmo código
    sale = make_records(
        [
            rec(id_externo="SV-1"),
            rec(id_externo="SV-1", procedimento="Hemograma completo"),
            rec(id_externo="SV-1", paciente="Bidu"),
        ]
    )
    assert find_possible_duplicates(sale, rules) == []


def test_quote_is_not_a_sale(rules):
    sv = make_records([rec(status="Orçamento"), rec(paciente="Fiona", tutor="Otávio Brandão", status="Orçamento")])
    pl = make_records([rec(status="Realizado")], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    by_patient = r.items.set_index("paciente")
    assert by_patient.loc["Fiona", "gravidade"] == Severity.INFO and not by_patient.loc["Fiona", "requer_revisao"]
    paired = r.items[r.items["registro_pl_id"].notna()].iloc[0]
    assert paired["tipo"] == DivergenceType.STATUS_DIVERGENTE and "orçamento" in paired["detalhe"]


def test_private_sales_are_separated_only_when_asked(rules):
    base = rec()
    sv = make_records(
        [
            base,
            rec(paciente="Fiona", tutor="Otávio Brandão"),  # nunca aparece na Petlove
            rec(data="25/03/2026", procedimento="Hemograma completo"),  # paciente do plano, lançamento esquecido
        ]
    )
    pl = make_records([base], ProfileKey.PL_HISTORICO)

    t = tipos(run_audit(sv, pl, rules))
    assert t[DivergenceType.AUSENTE_PETLOVE] == 2 and t[DivergenceType.PROVAVEL_PARTICULAR] == 0

    rules.separar_particulares = True
    r = run_audit(sv, pl, rules)
    t = tipos(r)
    assert t[DivergenceType.PROVAVEL_PARTICULAR] == 1 and t[DivergenceType.AUSENTE_PETLOVE] == 1
    private = r.items[r.items["tipo"] == DivergenceType.PROVAVEL_PARTICULAR].iloc[0]
    assert private["paciente"] == "Fiona" and not private["requer_revisao"]
    assert r.summary["divergencias"] == 1

    # Paciente visto na Petlove fora do período comparado continua sendo do plano
    everyone = make_records(
        [base, rec(paciente="Fiona", tutor="Otávio Brandão", data="01/10/2026")], ProfileKey.PL_HISTORICO
    )
    t = tipos(run_audit(sv, pl, rules, pacientes_petlove=everyone))
    assert t[DivergenceType.PROVAVEL_PARTICULAR] == 0 and t[DivergenceType.AUSENTE_PETLOVE] == 2


@pytest.mark.parametrize(
    ("sv_values", "pl_values", "matches"),
    [
        ({"valor": "180,00"}, {"valor": "150,00", "coparticipacao": "30,00"}, True),  # total x partes
        ({"valor": "30,00"}, {"valor": "150,00", "coparticipacao": "30,00"}, True),  # só o tutor pagou no caixa
        ({"valor": "150,00", "coparticipacao": "30,00"}, {"valor": "180,00"}, True),
        ({"valor": "180,00", "coparticipacao": "30,00"}, {"valor": "150,00"}, True),
        ({"valor": "200,00"}, {"valor": "150,00", "coparticipacao": "30,00"}, False),
        ({"valor": "180,00"}, {"valor": "150,00", "coparticipacao": "0,00"}, False),
        ({"valor": "180,00"}, {"valor": "150,00"}, False),  # sem a coluna não há prova: aponta
    ],
)
def test_split_between_repasse_and_coparticipacao(rules, sv_values, pl_values, matches):
    r = run_audit(make_records([rec(**sv_values)]), make_records([rec(**pl_values)], ProfileKey.PL_HISTORICO), rules)
    item = r.items.iloc[0]
    assert item["tipo"] == (DivergenceType.CORRESPONDENTE if matches else DivergenceType.VALOR_DIVERGENTE)
    assert ("Valores batem" in item["detalhe"]) == matches


def test_denied_by_petlove_is_reported_as_glosado(rules):
    sv = make_records([rec()])
    pl = make_records(
        [rec(status="Glosado", valor="0,00"), rec(paciente="Nina", tutor="Rui Castanho", status="Glosado")],
        ProfileKey.PL_HISTORICO,
    )
    r = run_audit(sv, pl, rules)
    assert tipos(r)[DivergenceType.GLOSADO] == 2 and len(r.items) == 2
    assert r.items["requer_revisao"].all()


def test_missing_exam_explains_possible_reasons(rules):
    r = run_audit(
        make_records([rec(procedimento="Hemograma completo")]),
        make_records([rec(data="25/03/2026")], ProfileKey.PL_HISTORICO),
        rules,
    )
    detail = r.items[r.items["tipo"] == DivergenceType.AUSENTE_PETLOVE].iloc[0]["detalhe"]
    assert "sem laudo" in detail and "Extrato de glosa" in detail


# ------------------------------------------------------------------ regras


def test_procedure_equivalences():
    eq = ProcedureEquivalences(
        [("Consulta clínica", "Atendimento ambulatorial"), ("Atendimento ambulatorial", "Consulta geral")]
    )
    assert eq.equivalent("consulta clinica", "consulta geral")  # transitivo
    assert not eq.equivalent("consulta clinica", "castracao")

    rules = AuditRules(procedure_equivalences=[("Consulta clínica", "Atendimento ambulatorial")])
    sv = make_records([rec()])
    pl = make_records([rec(procedimento="Atendimento ambulatorial")], ProfileKey.PL_HISTORICO)
    left, right = sv.iloc[0].to_dict(), pl.iloc[0].to_dict()
    from babydog_audit.engine.matcher import as_date

    left["data"], right["data"] = as_date(left["data"]), as_date(right["data"])
    assert (
        score_pair(left, right, rules, ProcedureEquivalences(rules.procedure_equivalences)).components["procedimento"]
        == 100
    )


def test_rules_roundtrip():
    rules = AuditRules(date_tolerance_days=3, procedure_equivalences=[("a", "b")], weights={"paciente": 40})
    again = AuditRules.from_dict(rules.to_dict())
    assert again.date_tolerance_days == 3
    assert again.procedure_equivalences == [("a", "b")]
    assert again.weights["paciente"] == 40 and again.weights["tutor"] == 20


def test_invalid_records_are_ignored_and_counted(rules):
    sv = make_records([rec(), rec(paciente="", tutor="")])
    pl = make_records([rec()], ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    assert r.summary["registros_ignorados"] == 1
    assert len(r.items) == 1


# ------------------------------------------------------------------ financeiro


def test_financial_never_compares_different_natures(rules):
    sv = make_records([rec(valor="162,00", natureza_valor="Recebimento")], ProfileKey.SV_FINANCEIRO)
    pl = make_records(
        [rec(valor=180.0, natureza_valor="Valor autorizado"), rec(valor=162.0, natureza_valor="Repasse")],
        ProfileKey.PL_FINANCEIRO,
    )
    r = run_audit(sv, pl, rules, AuditType.FINANCEIRA)
    by_nat = r.items.set_index("natureza_valor")
    assert by_nat.loc["RECEBIMENTO", "tipo"] == DivergenceType.CORRESPONDENTE
    assert by_nat.loc["AUTORIZADO", "tipo"] == DivergenceType.SEM_CONTRAPARTE
    assert DivergenceType.VALOR_DIVERGENTE not in set(r.items["tipo"])


# ------------------------------------------------------------------ dados fictícios


def test_demo_operational_scenarios(rules):
    _, _, sv = load_demo_table(ProfileKey.SV_ATENDIMENTOS)
    _, _, pl = load_demo_table(ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    t = tipos(r)
    assert t[DivergenceType.AUSENTE_PETLOVE] == 3  # Simba, Princesa, Fiona (cancelado)
    assert t[DivergenceType.AUSENTE_SIMPLESVET] == 2  # Duque, Lola
    assert t[DivergenceType.VALOR_DIVERGENTE] == 2  # Max, Belinha
    assert t[DivergenceType.STATUS_DIVERGENTE] == 1  # Chico
    assert t[DivergenceType.POSSIVEL_DUPLICIDADE] == 1  # Rex
    assert t[DivergenceType.REVISAO_HUMANA] == 1  # Pretinha x Preta
    items = r.items.set_index("paciente", drop=False)
    assert items.loc["Tobias", "nivel"] == MatchLevel.PROVAVEL
    assert items.loc["Paçoca", "tipo"] == DivergenceType.CORRESPONDENTE


def test_demo_financial_scenarios(rules):
    _, _, sv = load_demo_table(ProfileKey.SV_FINANCEIRO)
    _, _, pl = load_demo_table(ProfileKey.PL_FINANCEIRO)
    r = run_audit(sv, pl, rules, AuditType.FINANCEIRA)
    t = tipos(r)
    assert t[DivergenceType.VALOR_DIVERGENTE] == 1  # repasse do Max
    assert t[DivergenceType.SEM_CONTRAPARTE] == 3  # 2 autorizados + 1 ajuste
    assert t[DivergenceType.AUSENTE_SIMPLESVET] == 1  # Bidu
    assert t[DivergenceType.AUSENTE_PETLOVE] == 1  # Nina


@pytest.mark.parametrize("n", [300])
def test_performance_reasonable(rules, n):
    rows = [rec(paciente=f"Pet {i}", tutor=f"Tutor {i}", data=f"{(i % 28) + 1:02d}/11/2026") for i in range(n)]
    sv = make_records(rows)
    pl = make_records(rows, ProfileKey.PL_HISTORICO)
    r = run_audit(sv, pl, rules)
    assert r.summary["pares_conciliados"] == n
