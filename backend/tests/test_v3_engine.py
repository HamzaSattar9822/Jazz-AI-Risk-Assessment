"""AIRA-DDA-3.0 engine tests against the V3.1 workbook rules."""

from app.adaptive.v3_facts import map_step3_to_v3_facts
from app.methodology.v3_engine import calculate_v3, excel_round, get_weight_profile
from app.methodology.v3_workbook import load_v3_workbook, step3_workbook_path, v3_workbook_path
from tests.v3_fixtures import SIMPLE_STEP3, complete_assessment


def test_workbooks_are_the_two_authority_files():
    from openpyxl import load_workbook
    from app.adaptive.engine import load_question_bank

    assert v3_workbook_path().name == "JazzWorld_AIRA_Impact_Likelihood_Control_Scales_V3.1.xlsx"
    assert step3_workbook_path().name == "JazzWorld_AIRA_Step3_Question_Bank_Updated_V1.1.xlsx"
    sheet = load_workbook(step3_workbook_path(), data_only=True)["Question Bank"]
    workbook_ids = [sheet[f"A{row}"].value for row in range(3, 20)]
    assert [q["id"] for q in load_question_bank()["questions"]] == workbook_ids
    assert load_question_bank()["version"] == "AIRA-Step3-V1.1"
    workbook = load_v3_workbook()
    assert workbook["params"]["methodologyVersion"] == "AIRA-DDA-3.0"
    assert workbook["params"]["scoreDenominator"] == 225
    assert workbook["params"]["residualLikelihoodMin"] == 3
    assert len(workbook["impactCriteria"]) == 25
    assert len(workbook["likelihoodCriteria"]) == 10
    assert len(workbook["controlCriteria"]) == 5


def test_step3_does_not_infer_ratings():
    mapped = map_step3_to_v3_facts(SIMPLE_STEP3)
    assert mapped["scoresInferred"] is False
    assert "I01" not in mapped["facts"]
    result = calculate_v3({"answers": SIMPLE_STEP3, "screening": mapped["screening"], "facts": mapped["facts"]})
    assert result["complete"] is False
    assert result["scoresCalculated"] is False
    assert result.get("residualRiskScore") is None


def test_uniform_low_case_matches_workbook_formula():
    result = calculate_v3(complete_assessment())
    assert result["complete"] is True
    # Impact 3, likelihood 3, residual likelihood floored at 3 → score 4, Tier 1.
    assert result["inherentRiskScore"] == 4
    assert result["residualRiskScore"] == 4
    assert result["residualRiskGovernance"]["tier"] == "Tier 1"
    assert result["residualRiskGovernance"]["approval"] == "Self-review"


def test_untested_controls_are_floored_and_do_not_beat_moderate():
    payload = complete_assessment(control=1)
    for control in payload["controls"].values():
        control["status"] = "Implemented; not tested"
    result = calculate_v3(payload)
    assert result["complete"] is True
    assert result["controlEffectiveRatings"]["C01"] == 3
    assert result["controlEffectiveRatings"]["C05"] == 4


def test_legal_impact_five_escalates_to_tier_4():
    payload = complete_assessment(impact=1, likelihood=1, control=1)
    payload["impact"]["I23"] = {
        "rating": 5,
        "source": "Legal review",
        "rationale": "Severe legal consequence.",
    }
    result = calculate_v3(payload)
    assert result["complete"] is True
    assert any(rule["id"] == "F1" and rule["status"] == "Triggered" for rule in result["escalationRules"])
    assert result["finalTierNumber"] == 4
    assert result["residualRiskGovernance"]["approval"] == "Executive AI Council / CXOs"


def test_not_sure_fact_blocks_final_tier():
    payload = complete_assessment()
    payload["facts"]["CH-PUB"] = "Not sure"
    result = calculate_v3(payload)
    assert result["complete"] is False
    assert result["readiness"] == "Needs clarification"
    assert result["scoresCalculated"] is False


def test_excel_round_half_away_from_zero():
    assert excel_round(1.5) == 2
    assert excel_round(2.5) == 3


def test_dda_weights_come_from_workbook():
    none = get_weight_profile({"data": "No", "decision": "No", "action": "No"})
    assert none["controlWeights"]["C01"] == 0.2
    all_yes = get_weight_profile({"data": "Yes", "decision": "Yes", "action": "Yes"})
    assert all_yes["impactPoints"] == [5, 7, 7]
    assert all_yes["likelihoodWeights"]["L02"] == 2
