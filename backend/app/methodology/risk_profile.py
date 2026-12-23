"""Risk-profile question bank and mapping to AIRA factor scores.

The portal collects answers. This module maps them and derives screening.
The backend is the calculation authority.
"""

from __future__ import annotations

import math
from typing import Any

from app.methodology.engine import CONTROL_FACTORS, IMPACT_FACTORS, LIKELIHOOD_FACTORS

INDICATIVE_VERSION = "AIRA-DDA-2.0 (proposed)"

# Each option is (label, level). Levels match the HTML question bank.
RISK_PROFILE_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "rp_host",
        "dim": "rel",
        "label": "Where it runs",
        "question": "Where will the AI run and process data?",
        "options": [
            ["On JazzWorld systems in Pakistan", 1],
            ["A vendor service hosted in Pakistan", 2],
            ["A vendor service abroad, under contract", 4],
            ["A public AI service, or not sure", 5],
        ],
    },
    {
        "id": "rp_vendor",
        "dim": "rel",
        "label": "Vendor dependency",
        "question": "If needed, how easily could you switch to another model or vendor?",
        "options": [
            ["We build it in-house", 1],
            ["Easily, it's a standard service", 2],
            ["With some effort", 3],
            ["Hard, we depend on one vendor", 4],
            ["Not realistically", 5],
        ],
    },
    {
        "id": "rp_data",
        "dim": "data",
        "label": "Most sensitive data",
        "question": "What's the most sensitive information it will use?",
        "options": [
            ["Public or made-up data only", 1],
            ["Internal business info, nothing about people", 2],
            ["Basic personal details, like names, numbers or emails", 3],
            ["Financial, transaction, location, call-record or CNIC data", 4],
            ["Biometric, voice or children's data, or bulk sensitive records", 5],
        ],
    },
    {
        "id": "rp_scale",
        "dim": "data",
        "label": "People affected",
        "question": "Roughly how many people does it touch?",
        "options": [
            ["A handful", 1],
            ["One team", 2],
            ["A customer segment or a department", 3],
            ["A large share of our customers", 4],
            ["All subscribers or the public", 5],
        ],
    },
    {
        "id": "rp_share",
        "dim": "data",
        "label": "Data leaves JazzWorld",
        "question": "Will that data leave JazzWorld, or could a vendor keep or train on it?",
        "options": [
            ["No, it stays on our systems", 1],
            ["Shared within JazzWorld only", 2],
            ["A vendor processes it under contract", 3],
            ["A vendor may keep it or train on it", 5],
        ],
        "when": "data_ge_3",
    },
    {
        "id": "rp_profile",
        "dim": "data",
        "label": "Profiling or inference",
        "question": "Will it combine records or work things out about people?",
        "options": [
            ["No", 1],
            ["It links records together", 3],
            ["It profiles people or predicts things about them, like creditworthiness", 5],
        ],
        "when": "data_ge_3",
    },
    {
        "id": "rp_role",
        "dim": "decision",
        "label": "Role of its output",
        "question": "What role does the AI's output play?",
        "options": [
            ["Information or drafts only", 1],
            ["It suggests, a person always decides", 2],
            ["It suggests, people usually go with it", 3],
            ["It decides, with spot checks", 4],
            ["It decides automatically", 5],
        ],
    },
    {
        "id": "rp_stakes",
        "dim": "decision",
        "label": "What it affects",
        "question": "What could its output affect?",
        "options": [
            ["Internal productivity only", 1],
            ["How smooth a service feels", 2],
            ["Service quality customers notice", 3],
            ["Money, pricing, eligibility or account status", 4],
            ["Access to credit, essential services, jobs or legal rights", 5],
        ],
    },
    {
        "id": "rp_who",
        "dim": "decision",
        "label": "Who is affected",
        "question": "Who is affected by its outputs?",
        "options": [
            ["Our staff, as a tool they use", 1],
            ["Employees, as the subject of decisions", 2],
            ["Customers", 3],
            ["Both customers and employees", 4],
        ],
    },
    {
        "id": "rp_vulnerable",
        "dim": "decision",
        "label": "Vulnerable groups",
        "question": "Could it affect vulnerable people, such as low-income, unbanked, elderly or low-literacy users, or minors?",
        "options": [
            ["No", 1],
            ["Only indirectly", 2],
            ["Possibly", 3],
            ["Yes, noticeably", 4],
            ["They are the main users", 5],
        ],
        "when": "vulnerable_visible",
    },
    {
        "id": "rp_explain",
        "dim": "decision",
        "label": "Explain and appeal",
        "question": "Can affected people see why, and challenge the result?",
        "options": [["Yes, clearly", 1], ["Partly", 3], ["No", 5]],
        "when": "role_ge_2",
    },
    {
        "id": "rp_reg",
        "dim": "decision",
        "label": "Regulated activity",
        "question": "Does it touch regulated or legally sensitive activity?",
        "options": [
            ["No", 1],
            ["General privacy rules apply", 3],
            ["Regulated banking or telecom activity (SBP, PTA)", 4],
            ["It might not be allowed, or could affect our licence", 5],
        ],
    },
    {
        "id": "rp_act",
        "dim": "action",
        "label": "What it can do",
        "question": "What can the AI actually do?",
        "options": [
            ["Shows output for a person to read", 1],
            ["Drafts content that staff use", 2],
            ["Chats directly with customers", 3],
            ["Updates records, like CRM or tickets", 4],
            ["Executes payments, account changes or network settings", 5],
        ],
    },
    {
        "id": "rp_trigger",
        "dim": "action",
        "label": "Who can trigger it",
        "question": "Who can start or use it?",
        "options": [
            ["A few named people", 1],
            ["Trusted specialists", 2],
            ["Staff in certain roles", 3],
            ["Customers who log in, or most staff", 4],
            ["Anyone, without logging in", 5],
        ],
    },
    {
        "id": "rp_freq",
        "dim": "action",
        "label": "How often it runs",
        "question": "How often will it run?",
        "options": [
            ["Once, or rarely", 1],
            ["Now and then", 2],
            ["Routinely, as part of normal work", 3],
            ["Every day, at high volume", 4],
            ["Non-stop", 5],
        ],
    },
    {
        "id": "rp_fallback",
        "dim": "action",
        "label": "If it fails",
        "question": "If it breaks or gets things wrong, what happens?",
        "options": [
            ["We switch back to manual easily", 1],
            ["Small slowdown", 2],
            ["Managers have to step in", 3],
            ["Important work is disrupted", 4],
            ["Essential operations stop", 5],
        ],
    },
    {
        "id": "rp_model",
        "dim": "action",
        "label": "Type of AI",
        "question": "What kind of AI is it?",
        "options": [
            ["Fixed rules", 1],
            ["A standard machine-learning model", 2],
            ["An ML model that's retrained regularly", 3],
            ["Generative AI (an LLM)", 4],
            ["An AI agent that uses tools and acts", 5],
        ],
    },
    {
        "id": "rp_human",
        "dim": "safe",
        "label": "Human approval",
        "question": "Does a person approve before the AI's output takes effect?",
        "options": [
            ["Always, a trained person approves", 1],
            ["Usually, with clear checks", 2],
            ["Only for samples", 3],
            ["Only after the fact", 4],
            ["No", 5],
        ],
    },
    {
        "id": "rp_guard",
        "dim": "safe",
        "label": "Guardrails and monitoring",
        "question": "Are guardrails and monitoring in place?",
        "options": [
            ["Built and tested", 2],
            ["Designed, not built yet", 3],
            ["Partly", 4],
            ["None yet", 5],
        ],
    },
    {
        "id": "rp_owner",
        "dim": "safe",
        "label": "Owner and test evidence",
        "question": "Is there a named owner, and evidence the safeguards were tested?",
        "options": [
            ["Yes, with test evidence", 2],
            ["Owner named, testing planned", 4],
            ["Not yet", 5],
        ],
    },
]

QUESTIONS_BY_ID = {item["id"]: item for item in RISK_PROFILE_QUESTIONS}
_LEVEL_DEFAULTS = {"rp_human": 3, "rp_guard": 3, "rp_owner": 4}


def question_bank() -> dict[str, Any]:
    return {
        "methodologyVersion": INDICATIVE_VERSION,
        "questions": RISK_PROFILE_QUESTIONS,
    }


def bankers_round(value: float) -> int:
    """Banker's rounding on exact .5, matching the original intake engine."""
    floor = math.floor(value)
    if abs(value - floor - 0.5) < 1e-9:
        return floor if floor % 2 == 0 else floor + 1
    return int(math.floor(value + 0.5))


def _clamp_score(value: float) -> int:
    return max(1, min(5, bankers_round(value)))


def _option_level(question_id: str, raw: Any) -> int | None:
    question = QUESTIONS_BY_ID.get(question_id)
    if question is None or raw is None or raw == "":
        return None
    if isinstance(raw, dict):
        if raw.get("level") is not None:
            try:
                level = int(raw["level"])
            except (TypeError, ValueError):
                level = None
            else:
                allowed = {int(opt[1]) for opt in question["options"]}
                if level in allowed:
                    return level
        raw = raw.get("answer", raw.get("value"))
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)) and float(raw).is_integer():
        level = int(raw)
        allowed = {int(opt[1]) for opt in question["options"]}
        return level if level in allowed else None
    text = str(raw).strip()
    for label, level in question["options"]:
        if text == label:
            return int(level)
    return None


def _visible(question: dict[str, Any], levels: dict[str, int]) -> bool:
    rule = question.get("when")
    if not rule:
        return True
    data = levels.get("rp_data", 1)
    who = levels.get("rp_who", 1)
    stakes = levels.get("rp_stakes", 1)
    role = levels.get("rp_role", 1)
    if rule == "data_ge_3":
        return data >= 3
    if rule == "vulnerable_visible":
        return who in {3, 4} or stakes >= 3
    if rule == "role_ge_2":
        return role >= 2
    return True


def resolve_profile(
    risk_profile: dict | None,
    not_sure_yet: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve labels/levels and apply the same visibility defaults as the HTML."""
    raw = risk_profile or {}
    assumed = set(not_sure_yet or [])
    answered: dict[str, int] = {}
    for question in RISK_PROFILE_QUESTIONS:
        qid = question["id"]
        entry = raw.get(qid)
        if isinstance(entry, dict) and entry.get("notSureYet"):
            assumed.add(qid)
        level = _option_level(qid, entry)
        if level is not None:
            answered[qid] = level

    # Visibility depends on resolved answers; hidden questions use HTML L() defaults.
    probe = {qid: answered.get(qid, 1) for qid in QUESTIONS_BY_ID}
    missing = [
        question["id"]
        for question in RISK_PROFILE_QUESTIONS
        if _visible(question, probe) and question["id"] not in answered
    ]
    levels = {}
    for question in RISK_PROFILE_QUESTIONS:
        qid = question["id"]
        if qid in answered:
            levels[qid] = answered[qid]
        else:
            levels[qid] = _LEVEL_DEFAULTS.get(qid, 1)
    return {
        "levels": levels,
        "answered": answered,
        "assumed": sorted(assumed),
        "missing": missing,
        "complete": not missing,
    }


def _level(levels: dict[str, int], question_id: str, default: int = 1) -> int:
    return int(levels.get(question_id, default))


def map_profile_to_scores(
    levels: dict[str, int],
    assumed: list[str] | None = None,
) -> dict[str, Any]:
    """Fixed HTML mapping from risk-profile levels to the 40 AIRA factors."""
    who = _level(levels, "rp_who")
    cust = who in {3, 4}
    emp = who in {2, 4}
    role = _level(levels, "rp_role")
    stakes = _level(levels, "rp_stakes")
    d1 = _level(levels, "rp_data")
    d2 = _level(levels, "rp_scale")
    d3 = _level(levels, "rp_share")
    d4 = _level(levels, "rp_profile")
    dc3 = _level(levels, "rp_vulnerable")
    dc4 = _level(levels, "rp_explain")
    l1 = _level(levels, "rp_reg")
    a1 = _level(levels, "rp_act")
    a2 = _level(levels, "rp_trigger")
    a3 = _level(levels, "rp_freq")
    a4 = _level(levels, "rp_fallback")
    a5 = _level(levels, "rp_model")
    r2 = _level(levels, "rp_host")
    r3 = _level(levels, "rp_vendor")
    c1 = _level(levels, "rp_human", 3)
    c2 = _level(levels, "rp_guard", 3)
    c3 = _level(levels, "rp_owner", 4)
    evidence = c3 == 2
    dec = stakes if role >= 4 else (stakes - 1 if role >= 2 else 1)

    scores_flat: dict[str, int | None] = {
        "Business Criticality": _clamp_score(max(a4, a1 - 1, dec - 1)),
        "Customer / Service Impact": _clamp_score((a4 + d2) / 2) if cust else None,
        "Decision Consequence": _clamp_score(dec),
        "Operational Dependency": _clamp_score(a4),
        "Financial Exposure": _clamp_score(max(a4 - 1, dec - 1, 4 if a1 == 5 else 1)),
        "Resilience / Continuity": _clamp_score(a4 if a3 >= 4 else a4 - 1),
        "Third-Party / Supplier Dependency": _clamp_score(r3),
        "Strategic / Sovereignty Dependency": _clamp_score(r2 if d1 >= 3 else min(r2, 3)),
        "Population Affected": _clamp_score(d2),
        "Vulnerable / Higher-Impact Groups": _clamp_score(dc3),
        "Employee Impact": _clamp_score(dec) if emp else (2 if who == 1 else None),
        "Customer Impact": _clamp_score(dec) if cust else None,
        "Data Sensitivity": _clamp_score(d1),
        "Personal Data Exposure": 1 if d1 <= 2 else _clamp_score((d1 + d2 + d4) / 3),
        "Privacy / Data Protection": _clamp_score(max(d3, d4) if d1 >= 3 else d3 - 1),
        "Individual Consequence": _clamp_score(dec) if (cust or emp) else None,
        "Human Rights / Wellbeing": _clamp_score(max(stakes, dc3) - 1) if (stakes >= 4 or dc3 >= 4) else None,
        "Fairness & Non-Discrimination": None if (role == 1 and d4 == 1) else _clamp_score((stakes + max(d4, dc3)) / 2),
        "Safety & Reliability": _clamp_score((a1 + a5 + stakes) / 3),
        "Transparency & Explainability": _clamp_score(dc4 if stakes >= 3 else min(dc4, 2)),
        "Human Oversight & Autonomy": _clamp_score(max(role, a1 - 1 if a1 >= 4 else 1)),
        "Cybersecurity": _clamp_score(max((a2 + a1 + a5) / 3, d1 - 1)),
        "Legal & Regulatory": _clamp_score(max(l1, d1 - 1)),
        "Reputation & Trust": _clamp_score((d2 + max(a2, stakes)) / 2) if cust else 2,
        "Societal Impact": _clamp_score((d2 + stakes) / 2 - 1) if (d2 == 5 and (a1 >= 3 or stakes >= 4)) else None,
        "Historical Occurrence": _clamp_score(a5 - 1),
        "Frequency of Use": _clamp_score(a3),
        "Scale of Exposure": _clamp_score(max(d2, a2 - 1)),
        "Duration / Persistence of Exposure": _clamp_score(a3),
        "Change / Volatility": _clamp_score(a5),
        "Technical Feasibility": _clamp_score(a5),
        "Access Required": _clamp_score(a2),
        "Skill / Complexity Required": 5 if (a2 >= 4 and a5 >= 4) else _clamp_score(a5 - 1),
        "Foreseeable Misuse": _clamp_score((a2 + d1) / 2),
        "Model / Data Susceptibility": _clamp_score(max(a5, d4)),
        "Preventive Controls": c2,
        "Detective Controls": c2,
        "Human Oversight Controls": c1,
        "Governance Controls": c3,
        "Control Validation / Testing": c3,
    }
    if not evidence:
        for name in CONTROL_FACTORS:
            scores_flat[name] = max(int(scores_flat[name]), 3)
        scores_flat["Control Validation / Testing"] = max(int(scores_flat["Control Validation / Testing"]), 4)

    def pick(names: list[str]) -> dict[str, int | None]:
        return {name: scores_flat[name] for name in names}

    scores = {
        "impact": {
            "business": pick(IMPACT_FACTORS["business"]),
            "peopleData": pick(IMPACT_FACTORS["peopleData"]),
            "ai": pick(IMPACT_FACTORS["ai"]),
        },
        "likelihood": {
            "occurrence": pick(LIKELIHOOD_FACTORS["occurrence"]),
            "feasibility": pick(LIKELIHOOD_FACTORS["feasibility"]),
        },
        "controls": pick(CONTROL_FACTORS),
    }
    intensity = {
        "data": max(0.0, min(1.0, (d1 - 2) / 2)),
        "decision": max(0.0, min(1.0, (role - 1) / 3)),
        "action": max(0.0, min(1.0, (a1 - 2) / 2)),
    }

    assumed_set = set(assumed or [])
    floors: list[dict[str, Any]] = []
    possible: list[dict[str, Any]] = []

    def add(tier: str, rule_id: str, text: str, deps: list[str]) -> None:
        item = {"tier": tier, "id": rule_id, "text": text}
        (possible if any(dep in assumed_set for dep in deps) else floors).append(item)

    if scores_flat["Legal & Regulatory"] == 5:
        add("Critical", "F1", "Legal or regulatory exposure is rated severe", ["rp_reg", "rp_data"])
    if role >= 5 and stakes >= 5 and dc3 >= 4:
        add(
            "Critical",
            "F2",
            "Fully automated decision on access to essential services for vulnerable people",
            ["rp_role", "rp_stakes", "rp_vulnerable"],
        )
    if role >= 4 and stakes >= 4 and c1 >= 4:
        add("High", "F3", "AI decides money or eligibility outcomes with no human check first", ["rp_role", "rp_stakes", "rp_human"])
    if a1 == 5 and a2 >= 4:
        add("High", "F4", "AI executes transactions or account changes that customers can trigger", ["rp_act", "rp_trigger"])
    if d1 >= 4 and d2 >= 4 and r2 >= 4:
        add("High", "F5", "Large-scale sensitive data processed outside JazzWorld's control", ["rp_data", "rp_scale", "rp_host"])
    impact_names = IMPACT_FACTORS["business"] + IMPACT_FACTORS["peopleData"] + IMPACT_FACTORS["ai"]
    if any(scores_flat[name] == 5 for name in impact_names) and int(scores_flat["Human Oversight & Autonomy"]) >= 4:
        add("High", "F7", "A severe impact combined with high AI autonomy", ["rp_role", "rp_act"])

    return {
        "scores": scores,
        "intensity": intensity,
        "floors": floors,
        "possible": possible,
        "evidence": evidence,
        "assumed": sorted(assumed_set),
    }


def derive_legacy(levels: dict[str, int]) -> dict[str, str | None]:
    """Derive Yes/No screening and follow-ups from the risk profile."""
    data = levels.get("rp_data")
    role = levels.get("rp_role")
    action = levels.get("rp_act")
    human = levels.get("rp_human")
    share = levels.get("rp_share")
    host = levels.get("rp_host")
    screening = {
        "sensitive": None if data is None else ("Yes" if data >= 3 else "No"),
        "decision": None if role is None else ("Yes" if role >= 2 else "No"),
        "action": None if action is None else ("Yes" if action >= 3 else "No"),
        "humanReview": None
        if human is None
        else (
            "Always"
            if human <= 2
            else "Sometimes / based on conditions"
            if human == 3
            else "No - AI output can determine the outcome"
        ),
        "autonomy": None
        if action is None
        else (
            "Advisory only - it cannot take action"
            if action <= 2
            else "Action requires human approval each time"
            if human is not None and human <= 2
            else "Can take actions automatically across a workflow"
            if (role or 1) >= 4 or action == 5
            else "Can take limited actions within defined rules"
        ),
        "dataExternal": (
            ("Yes" if share >= 3 else "No")
            if share is not None
            else ("Yes" if host is not None and host >= 2 else "No")
            if host is not None
            else None
        ),
    }
    return screening
