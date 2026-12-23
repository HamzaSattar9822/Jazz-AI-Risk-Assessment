"""Adaptive questionnaire branching, quality rules, and screening bridge."""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

ADAPTIVE_QUESTIONNAIRE_VERSION = "AIRA-Step3-V1.1"
METHODOLOGY_TARGET = "AIRA-DDA-3.0"
SCORING_ENGINE_VERSION = "AIRA-DDA-3.0"

_BANK_PATH = Path(__file__).with_name("question_bank.json")


@lru_cache(maxsize=1)
def load_question_bank() -> dict[str, Any]:
    data = json.loads(_BANK_PATH.read_text(encoding="utf-8"))
    return data


def _list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _has(answers: dict, qid: str, val: str) -> bool:
    return val in _list(answers.get(qid))


def _get(answers: dict, qid: str) -> Any:
    return answers.get(qid)


def _roles(answers: dict) -> list:
    c6 = answers.get("C6") or {}
    if isinstance(c6, dict):
        return _list(c6.get("roles"))
    return []


def _processing_location(answers: dict) -> str | None:
    c6 = answers.get("C6") or {}
    if isinstance(c6, dict):
        loc = c6.get("location")
        return loc if isinstance(loc, str) else None
    return None


def _supplier(answers: dict) -> bool:
    return any(v in _roles(answers) for v in ("vendorBuild", "vendorHost", "externalAI"))


def followup_ids(answers: dict[str, Any]) -> list[str]:
    """Return conditional question IDs that should be visible for these answers."""
    shown: list[str] = []
    affected = any(
        _has(answers, "C4", v)
        for v in ("customers", "employees", "vulnerable", "money", "essential")
    )
    decision = (
        any(_has(answers, "C1", v) for v in ("advise", "decide"))
        or any(_has(answers, "C4", v) for v in ("money", "vulnerable", "essential"))
        or _get(answers, "C5") in ("advice", "approval", "autonomous")
    )
    if any(_has(answers, "C2", v) for v in ("personal", "sensitive")):
        shown.append("F1")
    if _supplier(answers):
        shown.append("F2")
    loc = _processing_location(answers)
    if loc in ("overseas", "unknown"):
        shown.append("F3")
    if affected:
        shown.append("F4")
    if decision:
        shown.append("F5")
    if _has(answers, "C1", "act") or _get(answers, "C5") in ("approval", "autonomous"):
        shown.append("F6")
    if _get(answers, "C3") in ("broad", "customers", "public") or _has(answers, "C1", "act"):
        shown.append("F7")
    f7 = answers.get("F7") or {}
    channels = _list(f7.get("channels")) if isinstance(f7, dict) else []
    if _supplier(answers) or _has(answers, "C1", "act") or "api" in channels:
        shown.append("F8")
    if (
        _get(answers, "C7") in ("delayed", "material", "critical")
        or any(_has(answers, "C2", v) for v in ("sensitive", "cti", "secrets", "financial"))
        or _supplier(answers)
    ):
        shown.append("F9")
    return shown


def reconcile(answers: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Drop answers for hidden follow-ups (F8 can depend on F7)."""
    cleaned = deepcopy(answers)
    follow_ids = {q["id"] for q in load_question_bank()["questions"] if q["type"] == "Conditional"}
    for _ in range(3):
        visible = set(followup_ids(cleaned))
        changed = False
        for qid in list(cleaned.keys()):
            if qid in follow_ids and qid not in visible:
                del cleaned[qid]
                changed = True
            if qid == "F3_country" and "F3" not in visible:
                del cleaned[qid]
                changed = True
        if not changed:
            break
    return cleaned, followup_ids(cleaned)


def _is_unknown(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return value == "unknown"
    if isinstance(value, list):
        return "unknown" in value
    if isinstance(value, dict):
        return any(_is_unknown(v) for v in value.values())
    return False


def _complete(question: dict, answers: dict) -> bool:
    a = answers.get(question["id"])
    kind = question["kind"]
    if kind == "single":
        if not a:
            return False
        if question["id"] == "F3" and a == "overseas":
            return bool(str(answers.get("F3_country") or "").strip())
        return True
    if kind == "multi":
        return len(_list(a)) > 0
    # composite
    if not isinstance(a, dict):
        return False
    for group in question.get("groups") or []:
        key = group["key"]
        if group["kind"] == "single":
            if not a.get(key):
                return False
        elif not _list(a.get(key)):
            return False
    return True


def quality_flags(answers: dict[str, Any], visible_followups: list[str]) -> dict[str, Any]:
    bank = load_question_bank()["questions"]
    core = [q for q in bank if q["type"] == "Core"]
    follow = [q for q in bank if q["type"] == "Conditional" and q["id"] in visible_followups]
    shown = core + follow
    answered = [q for q in shown if _complete(q, answers)]
    unknown_keys = [
        key
        for key, val in answers.items()
        if key != "F3_country" and _is_unknown(val)
    ]
    hidden = [q["id"] for q in bank if q["type"] == "Conditional" and q["id"] not in visible_followups]
    return {
        "displayedCount": len(shown),
        "answeredCount": len(answered),
        "coreComplete": all(_complete(q, answers) for q in core),
        "intakeComplete": len(answered) == len(shown) and not unknown_keys,
        "unknownKeys": unknown_keys,
        "hiddenFollowups": hidden,
        "rule": "Hidden, skipped, or Not sure answers stay unresolved — never treat as No or Low.",
    }


def review_signals(answers: dict[str, Any]) -> list[str]:
    signals: list[str] = []
    data = _list(_get(answers, "C2"))
    if "personal" in data or "sensitive" in data:
        signals.append("Privacy: customer/employee or restricted personal information")
    if "secrets" in data:
        signals.append("Cybersecurity: access credentials or API secrets")
    if "cti" in data or _has(answers, "C4", "essential"):
        signals.append("Cybersecurity / CRA: critical telecom data or services")
    if _supplier(answers):
        signals.append("Cybersecurity: external supplier or AI service")
    if _processing_location(answers) == "overseas" or _get(answers, "F3") == "overseas":
        signals.append("Legal / CRA: overseas data processing or access")
    if _get(answers, "C8") == "yes":
        signals.append("Legal: possible restriction requires assessment")
    if _get(answers, "C5") == "autonomous" or _has(answers, "C1", "act"):
        signals.append("Risk owner: AI actions and autonomy require review")
    if _has(answers, "C4", "vulnerable"):
        signals.append("Risk owner: potential impact on disadvantaged groups")
    return signals


def derive_screening(answers: dict[str, Any]) -> dict[str, Any]:
    """Bridge adaptive facts → legacy Yes/No/Not sure screening.

    Never invent \"No\" from a missing or unknown answer.
    """
    unresolved = "Not sure"

    def pick(yes: bool, known: bool) -> str:
        if not known:
            return unresolved
        return "Yes" if yes else "No"

    c2 = _list(_get(answers, "C2"))
    c2_known = bool(c2) and "unknown" not in c2
    sensitive_yes = any(v in c2 for v in ("personal", "sensitive", "financial", "secrets", "cti"))
    if _get(answers, "F1") == "yes":
        sensitive_yes = True
    if _get(answers, "F1") == "unknown":
        c2_known = False

    c1 = _list(_get(answers, "C1"))
    c5 = _get(answers, "C5")
    c4 = _list(_get(answers, "C4"))
    decision_known = bool(c1) and "unknown" not in c1 and c5 not in (None, "unknown")
    decision_yes = (
        any(v in c1 for v in ("advise", "decide"))
        or c5 in ("advice", "approval", "autonomous")
        or any(v in c4 for v in ("money", "vulnerable", "essential"))
    )

    action_known = bool(c1) and "unknown" not in c1 and c5 not in (None, "unknown")
    action_yes = "act" in c1 or c5 in ("approval", "autonomous")
    f6 = _list(_get(answers, "F6"))
    if f6:
        if "unknown" in f6:
            action_known = False
        elif any(v in f6 for v in ("pay", "privileged", "system")):
            action_yes = True

    screening = {
        "data": pick(sensitive_yes, c2_known),
        "decision": pick(decision_yes, decision_known),
        "action": pick(action_yes, action_known),
    }
    return {
        "screening": screening,
        "note": (
            "Screening is derived as Data / Decision / Action context for AIRA-DDA-3.0. "
            "It is not the residual risk score. Step 3 answers do not become 1–5 ratings."
        ),
        "unresolvedRule": "Not sure and missing facts stay unresolved; do not interpret as No or Low.",
    }


def evaluate_answers(raw_answers: dict[str, Any] | None) -> dict[str, Any]:
    from app.adaptive.v3_facts import map_step3_to_v3_facts

    answers, visible = reconcile(raw_answers or {})
    quality = quality_flags(answers, visible)
    screening = derive_screening(answers)
    mapped = map_step3_to_v3_facts(answers)
    bank = load_question_bank()
    skipped = [
        {
            "id": q["id"],
            "question": q["question"],
            "showWhen": q.get("showWhen"),
        }
        for q in bank["questions"]
        if q["type"] == "Conditional" and q["id"] not in visible
    ]
    return {
        "questionnaireVersion": ADAPTIVE_QUESTIONNAIRE_VERSION,
        "methodologyTarget": METHODOLOGY_TARGET,
        "scoringEngineVersion": SCORING_ENGINE_VERSION,
        "answers": answers,
        "visibleFollowups": visible,
        "quality": quality,
        "reviewSignals": review_signals(answers),
        "skippedFollowups": skipped,
        "screeningBridge": screening,
        "v3Facts": mapped["facts"],
        "v3Screening": mapped["screening"],
        "scoresCalculated": False,
        "message": (
            "Step 3 V1.1 captures screening facts only. Residual risk and tier come from "
            f"{SCORING_ENGINE_VERSION} after specialist ratings, controls, scenarios and required facts are complete."
        ),
    }
