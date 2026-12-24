"""Indicative intake scoring is owned by the backend."""

from pathlib import Path

import pytest

from app.methodology.engine import js_round
from app.methodology.indicative import assess_indicative, calculate_risk_v2
from app.methodology.risk_profile import derive_legacy, map_profile_to_scores, resolve_profile

HTML = Path(__file__).resolve().parents[2] / "SYRA_Frontend.html"


def login(client, email, password="JazzDemo-2026"):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


LOW_PROFILE = {
    "rp_host": "On JazzWorld systems in Pakistan",
    "rp_vendor": "We build it in-house",
    "rp_data": "Public or made-up data only",
    "rp_scale": "A handful",
    "rp_role": "Information or drafts only",
    "rp_stakes": "Internal productivity only",
    "rp_who": "Our staff, as a tool they use",
    "rp_reg": "No",
    "rp_act": "Shows output for a person to read",
    "rp_trigger": "A few named people",
    "rp_freq": "Once, or rarely",
    "rp_fallback": "We switch back to manual easily",
    "rp_model": "Fixed rules",
    "rp_human": "Always, a trained person approves",
    "rp_guard": "Built and tested",
    "rp_owner": "Yes, with test evidence",
}

HIGH_PROFILE = {
    "rp_host": "A vendor service abroad, under contract",
    "rp_vendor": "Not realistically",
    "rp_data": "Financial, transaction, location, call-record or CNIC data",
    "rp_scale": "A large share of our customers",
    "rp_share": "A vendor may keep it or train on it",
    "rp_profile": "It profiles people or predicts things about them, like creditworthiness",
    "rp_role": "It decides automatically",
    "rp_stakes": "Access to credit, essential services, jobs or legal rights",
    "rp_who": "Customers",
    "rp_vulnerable": "Yes, noticeably",
    "rp_explain": "No",
    "rp_reg": "It might not be allowed, or could affect our licence",
    "rp_act": "Executes payments, account changes or network settings",
    "rp_trigger": "Customers who log in, or most staff",
    "rp_freq": "Non-stop",
    "rp_fallback": "Essential operations stop",
    "rp_model": "An AI agent that uses tools and acts",
    "rp_human": "No",
    "rp_guard": "None yet",
    "rp_owner": "Not yet",
}


def test_low_profile_maps_and_scores():
    resolved = resolve_profile(LOW_PROFILE)
    assert resolved["complete"] is True
    mapped = map_profile_to_scores(resolved["levels"])
    assert mapped["scores"]["impact"]["peopleData"]["Data Sensitivity"] == 1
    assert mapped["scores"]["impact"]["business"]["Customer / Service Impact"] is None
    assert mapped["intensity"] == {"data": 0.0, "decision": 0.0, "action": 0.0}
    result = assess_indicative(LOW_PROFILE)
    assert result["complete"] is True
    assert result["indicativeRisk"]["tier"] == "Tier 1"
    assert result["indicativeRisk"]["residualRiskScore"] <= 25
    screening = derive_legacy(resolved["answered"])
    assert screening["sensitive"] == "No"
    assert screening["decision"] == "No"
    assert screening["action"] == "No"


def test_high_profile_applies_escalation_floors():
    result = assess_indicative(HIGH_PROFILE)
    assert result["complete"] is True
    floor_ids = {item["id"] for item in result["floors"]}
    assert {"F1", "F2", "F3", "F4", "F5", "F7"} <= floor_ids
    assert result["indicativeRisk"]["finalSeverity"] == "Critical"
    assert result["indicativeRisk"]["tier"] == "Tier 4"
    assert result["indicativeRisk"]["residualRiskScore"] >= 80
    assert {item["id"] for item in result["indicativeRisk"]["escalationRules"]} == floor_ids


def test_html_object_payload_and_floor_raise():
    nested = {
        key: {"answer": value, "notSureYet": False}
        for key, value in LOW_PROFILE.items()
    }
    nested["rp_act"] = {"answer": "Executes payments, account changes or network settings"}
    nested["rp_trigger"] = {"answer": "Customers who log in, or most staff"}
    nested["rp_human"] = {"answer": "Always, a trained person approves"}
    nested["rp_guard"] = {"answer": "Built and tested"}
    nested["rp_owner"] = {"answer": "Yes, with test evidence"}
    result = assess_indicative(nested)
    assert result["complete"] is True
    assert any(item["id"] == "F4" for item in result["floors"])
    assert result["indicativeRisk"]["computedSeverity"] == "Low"
    assert result["result"]["raisedByFloor"] is True
    assert result["indicativeRisk"]["finalSeverity"] == "High"
    assert result["indicativeRisk"]["tier"] == "Tier 3"


def test_not_sure_floor_is_possible_not_applied():
    result = assess_indicative(HIGH_PROFILE, not_sure_yet=["rp_reg"])
    applied = {item["id"] for item in result["floors"]}
    possible = {item["id"] for item in result["possibleEscalations"]}
    assert "F1" not in applied
    assert "F1" in possible


def test_incomplete_profile_lists_missing_visible_questions():
    partial = dict(LOW_PROFILE)
    del partial["rp_data"]
    resolved = resolve_profile(partial)
    assert resolved["complete"] is False
    assert "rp_data" in resolved["missing"]
    assessed = assess_indicative(partial)
    assert assessed["complete"] is False


def test_v2_na_and_worst_three_are_used():
    scores = {
        "impact": {
            "business": {
                "Business Criticality": 5,
                "Customer / Service Impact": None,
                "Decision Consequence": 1,
                "Operational Dependency": 1,
                "Financial Exposure": 1,
                "Resilience / Continuity": 1,
                "Third-Party / Supplier Dependency": 1,
                "Strategic / Sovereignty Dependency": 1,
            },
            "peopleData": {name: 1 for name in [
                "Population Affected",
                "Vulnerable / Higher-Impact Groups",
                "Employee Impact",
                "Customer Impact",
                "Data Sensitivity",
                "Personal Data Exposure",
                "Privacy / Data Protection",
                "Individual Consequence",
                "Human Rights / Wellbeing",
            ]},
            "ai": {name: 1 for name in [
                "Fairness & Non-Discrimination",
                "Safety & Reliability",
                "Transparency & Explainability",
                "Human Oversight & Autonomy",
                "Cybersecurity",
                "Legal & Regulatory",
                "Reputation & Trust",
                "Societal Impact",
            ]},
        },
        "likelihood": {
            "occurrence": {name: 1 for name in [
                "Historical Occurrence",
                "Frequency of Use",
                "Scale of Exposure",
                "Duration / Persistence of Exposure",
                "Change / Volatility",
            ]},
            "feasibility": {name: 1 for name in [
                "Technical Feasibility",
                "Access Required",
                "Skill / Complexity Required",
                "Foreseeable Misuse",
                "Model / Data Susceptibility",
            ]},
        },
        "controls": {name: 3 for name in [
            "Preventive Controls",
            "Detective Controls",
            "Human Oversight Controls",
            "Governance Controls",
            "Control Validation / Testing",
        ]},
    }
    result = calculate_risk_v2(scores, {"data": 0, "decision": 0, "action": 0})
    assert result["complete"] is True
    # Applicable business scores: 5,1,1,1,1,1,1. Mean=11/7; worst three mean=7/3.
    expected = 0.5 * (11 / 7) + 0.5 * (7 / 3)
    assert result["components"]["impact"]["business"] == js_round(expected)


def test_indicative_api_and_submit_overwrite(client):
    from tests.v3_fixtures import SIMPLE_STEP3, complete_assessment

    headers = login(client, "ayesha.khan@jazz.example")
    bank = client.get("/api/v1/methodology/risk-profile", headers=headers)
    assert bank.status_code == 200, bank.text
    assert bank.json()["questionnaireVersion"] == "AIRA-Step3-V1.1"
    assert len(bank.json()["questions"]) == 17

    preview = client.post(
        "/api/v1/methodology/indicative",
        headers=headers,
        json={"answers": SIMPLE_STEP3, "assessment": complete_assessment()},
    )
    assert preview.status_code == 200, preview.text
    score = preview.json()["indicativeRisk"]["residualRiskScore"]
    assert preview.json()["indicativeRisk"]["tier"] == "Tier 1"
    assert preview.json()["methodologyVersion"] == "AIRA-DDA-3.0"

    payload = {
        "referenceId": "SYRA-20261222-IND01",
        "category": "AI By Us",
        "screening": {"data": "Yes", "decision": "Yes", "action": "Yes"},
        "aiSystem": {
            "name": "Credit decision agent",
            "businessOwner": "Ayesha Khan",
            "businessUnit": "Technology",
            "summary": "Automated credit decisions for customers.",
            "description": "An AI agent decides customer credit eligibility and can execute account changes.",
        },
        "conditionalInformation": {
            "data": {"externalProcessing": "Yes"},
            "decision": {"humanReview": "No - AI output can determine the outcome"},
            "action": {"autonomy": "Can take actions automatically across a workflow"},
            "businessValue": {
                "segment": "Consumer-Facing AI",
                "valueDriver": "Revenue Uplift",
                "annualValue": "USD 20,000",
                "investmentCost": "USD 5,000",
                "spendingToDate": "USD 0",
                "hoursSaved": "100",
            },
        },
        "adaptiveQuestionnaire": {"version": "AIRA-Step3-V1.1", "answers": SIMPLE_STEP3},
        "v3Assessment": complete_assessment(),
        "governance": {
            "indicativeRisk": {
                "residualRiskScore": 42,
                "finalSeverity": "Medium",
                "tier": "Tier 2",
            },
        },
    }
    created = client.post("/api/v1/submissions", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    body = created.json()
    stored = body["payload"]["governance"]["indicativeRisk"]
    assert stored["residualRiskScore"] == score
    assert stored["tier"] == "Tier 1"
    assert stored["residualRiskScore"] != 42
    assert body["payload"]["adaptiveQuestionnaire"]["answers"]["C1"] == ["draft"]
    assert body["payload"]["screening"]["data"] == "Yes"


def test_incomplete_profile_is_rejected_on_preview_and_submit(client):
    from tests.v3_fixtures import SIMPLE_STEP3

    headers = login(client, "ayesha.khan@jazz.example")
    preview = client.post(
        "/api/v1/methodology/indicative",
        headers=headers,
        json={"riskProfile": {"rp_role": "draft"}},
    )
    assert preview.status_code == 422, preview.text

    facts_only = client.post(
        "/api/v1/methodology/indicative",
        headers=headers,
        json={"answers": SIMPLE_STEP3},
    )
    assert facts_only.status_code == 200, facts_only.text
    assert facts_only.json()["complete"] is False
    assert facts_only.json()["scoresCalculated"] is False

    payload = {
        "referenceId": "SYRA-20261222-IND02",
        "category": "AI By Us",
        "screening": {"data": "No", "decision": "No", "action": "No"},
        "aiSystem": {
            "name": "Internal FAQ draft helper",
            "businessOwner": "Ayesha Khan",
            "businessUnit": "Technology",
            "summary": "Drafts internal FAQ answers for a small staff team.",
            "description": "A small internal assistant drafts FAQ answers from public product notes.",
        },
        "conditionalInformation": {
            "businessValue": {
                "segment": "Internal Operations",
                "valueDriver": "Productivity",
                "annualValue": "USD 20,000",
                "investmentCost": "USD 5,000",
                "spendingToDate": "USD 0",
                "hoursSaved": "100",
            },
        },
        "adaptiveQuestionnaire": {"answers": SIMPLE_STEP3},
        "governance": {
            "indicativeRisk": {"residualRiskScore": 42, "finalSeverity": "Medium", "tier": "Tier 2"},
        },
    }
    created = client.post("/api/v1/submissions", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["residualRiskScore"] is None
    assert created.json()["payload"]["v3Readiness"]["complete"] is False


GOLDEN = {
    "low": {
        "answers": LOW_PROFILE,
        "assumed": [],
        "residualRiskScore": 5,
        "inherentRiskScore": 5,
        "tier": "Tier 1",
        "finalSeverity": "Low",
        "computedSeverity": "Low",
        "floorIds": [],
        "possibleIds": [],
        "intensity": {"data": 0.0, "decision": 0.0, "action": 0.0},
        "screening": {"sensitive": "No", "decision": "No", "action": "No"},
    },
    "high": {
        "answers": HIGH_PROFILE,
        "assumed": [],
        "residualRiskScore": 89,
        "inherentRiskScore": 89,
        "tier": "Tier 4",
        "finalSeverity": "Critical",
        "computedSeverity": "Critical",
        "floorIds": ["F1", "F2", "F3", "F4", "F5", "F7"],
        "possibleIds": [],
        "intensity": {"data": 1.0, "decision": 1.0, "action": 1.0},
        "screening": {"sensitive": "Yes", "decision": "Yes", "action": "Yes"},
    },
    "high_unsure_reg": {
        "answers": HIGH_PROFILE,
        "assumed": ["rp_reg"],
        "residualRiskScore": 89,
        "inherentRiskScore": 89,
        "tier": "Tier 4",
        "finalSeverity": "Critical",
        "computedSeverity": "Critical",
        "floorIds": ["F2", "F3", "F4", "F5", "F7"],
        "possibleIds": ["F1"],
        "intensity": {"data": 1.0, "decision": 1.0, "action": 1.0},
        "screening": {"sensitive": "Yes", "decision": "Yes", "action": "Yes"},
    },
}


@pytest.mark.parametrize("name", list(GOLDEN))
def test_backend_indicative_goldens(name):
    spec = GOLDEN[name]
    result = assess_indicative(spec["answers"], spec["assumed"])
    assert result["complete"] is True
    assert result["intensity"] == spec["intensity"]
    assert [item["id"] for item in result["floors"]] == spec["floorIds"]
    assert [item["id"] for item in result["possibleEscalations"]] == spec["possibleIds"]
    assert result["indicativeRisk"]["residualRiskScore"] == spec["residualRiskScore"]
    assert result["indicativeRisk"]["inherentRiskScore"] == spec["inherentRiskScore"]
    assert result["indicativeRisk"]["tier"] == spec["tier"]
    assert result["indicativeRisk"]["finalSeverity"] == spec["finalSeverity"]
    assert result["indicativeRisk"]["computedSeverity"] == spec["computedSeverity"]
    assert result["screening"]["sensitive"] == spec["screening"]["sensitive"]
    assert result["screening"]["decision"] == spec["screening"]["decision"]
    assert result["screening"]["action"] == spec["screening"]["action"]


def test_frontend_does_not_own_indicative_scoring():
    html = HTML.read_text(encoding="utf-8")
    for token in (
        "AIRA_ENGINE",
        "calculateRiskV2",
        "function rpScores",
        "function deriveLegacy(",
        "const rpRound",
    ):
        assert token not in html
    assert "/methodology/indicative" in html
    assert "v3Assessment" in html
    assert "/v3_assessment_embed.js" in html
    assert "AIRA-DDA-3.0" in html
    adaptive = Path(__file__).resolve().parents[2].joinpath("adaptive_intake_embed.js").read_text(encoding="utf-8")
    assert "global.SyraV3" in adaptive

