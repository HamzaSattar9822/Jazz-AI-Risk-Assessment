"""Adaptive Step-3 questionnaire: branching, unresolved rules, screening bridge."""

from app.adaptive.engine import derive_screening, evaluate_answers, followup_ids


def test_simple_case_hides_most_followups():
    answers = {
        "C1": ["draft"],
        "C2": ["public"],
        "C3": "named",
        "C4": ["internal"],
        "C5": "draft",
        "C6": {"roles": ["internalBuild", "internalHost"], "location": "pakistan"},
        "C7": "minor",
        "C8": "no",
    }
    assert followup_ids(answers) == []
    result = evaluate_answers(answers)
    assert result["scoresCalculated"] is False
    assert result["visibleFollowups"] == []
    assert result["screeningBridge"]["screening"] == {
        "data": "No",
        "decision": "No",
        "action": "No",
    }


def test_complex_case_shows_all_followups():
    answers = {
        "C1": ["advise", "decide", "act"],
        "C2": ["personal", "financial", "sensitive", "secrets", "cti"],
        "C3": "public",
        "C4": ["customers", "employees", "vulnerable", "money", "essential"],
        "C5": "autonomous",
        "C6": {"roles": ["vendorBuild", "vendorHost", "externalAI"], "location": "overseas"},
        "C7": "critical",
        "C8": "yes",
        "F7": {"channels": ["web", "api"], "internet": "yes"},
    }
    shown = followup_ids(answers)
    assert set(shown) == {f"F{i}" for i in range(1, 10)}


def test_hidden_followup_answers_are_cleared():
    answers = {
        "C1": ["draft"],
        "C2": ["public"],
        "C3": "named",
        "C4": ["internal"],
        "C5": "draft",
        "C6": {"roles": ["internalBuild", "internalHost"], "location": "pakistan"},
        "C7": "minor",
        "C8": "no",
        "F1": "yes",
        "F3_country": "UK",
    }
    result = evaluate_answers(answers)
    assert "F1" not in result["answers"]
    assert "F3_country" not in result["answers"]


def test_not_sure_does_not_become_no():
    answers = {
        "C1": ["unknown"],
        "C2": ["unknown"],
        "C3": "unknown",
        "C4": ["unknown"],
        "C5": "unknown",
        "C6": {"roles": ["unknown"], "location": "unknown"},
        "C7": "unknown",
        "C8": "unknown",
    }
    screening = derive_screening(answers)["screening"]
    assert screening["data"] == "Not sure"
    assert screening["decision"] == "Not sure"
    assert screening["action"] == "Not sure"
    quality = evaluate_answers(answers)["quality"]
    assert "C1" in quality["unknownKeys"] or quality["unknownKeys"]
    assert quality["intakeComplete"] is False


def test_personal_data_triggers_f1():
    answers = {"C2": ["personal"], "C1": ["draft"], "C5": "draft", "C3": "named", "C4": ["internal"], "C7": "minor"}
    assert "F1" in followup_ids(answers)
