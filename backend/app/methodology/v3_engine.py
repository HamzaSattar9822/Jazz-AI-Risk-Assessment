"""AIRA-DDA-3.0 calculator loaded from the V3.1 scales workbook.

Step 3 answers never become 1–5 ratings here. Residual score and tier are
returned only when the workbook readiness rules are satisfied.
"""

from __future__ import annotations

import math
from typing import Any

from app.methodology.v3_workbook import load_v3_workbook

QUESTIONNAIRE_VERSION = "AIRA-Step3-V1.1"
_YES_NO = {"Yes", "No"}
_FACT_VALUES = {"Yes", "No", "Not sure"}
_NO_CREDIT_STATUS = {"Planned", "Absent", "Unknown"}


def methodology_version() -> str:
    return load_v3_workbook()["params"]["methodologyVersion"]


def excel_round(value: float) -> int:
    """Excel ROUND half away from zero, matching the workbook."""
    if value >= 0:
        return int(math.floor(value + 0.5))
    return int(math.ceil(value - 0.5))


def _yes(value: Any) -> bool:
    return str(value or "").strip() == "Yes"


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _rating_entry(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return {
            "rating": raw.get("rating", raw.get("value")),
            "naReason": _text(raw.get("naReason") or raw.get("n/aReason") or raw.get("reason")),
            "source": _text(raw.get("source")),
            "rationale": _text(raw.get("rationale") or raw.get("basis")),
        }
    return {"rating": raw, "naReason": "", "source": "", "rationale": ""}


def _as_int_rating(value: Any, minimum: int, maximum: int) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and float(value).is_integer():
        number = int(value)
    else:
        text = _text(value)
        if text.upper() == "N/A":
            return None
        try:
            number = int(text)
        except ValueError:
            return None
    if minimum <= number <= maximum:
        return number
    return None


def score_to_tier_number(score: int | None, params: dict[str, Any]) -> int | None:
    if score is None:
        return None
    if score >= params["tier4Lower"]:
        return 4
    if score > params["tier2Upper"]:
        return 3
    if score > params["tier1Upper"]:
        return 2
    return 1


def tier_label(tier_number: int | None) -> str:
    return {1: "Tier 1", 2: "Tier 2", 3: "Tier 3", 4: "Tier 4"}.get(tier_number or 0, "")


def classification_label(tier_number: int | None) -> str:
    return {
        1: "Low / Tier 1",
        2: "Medium / Tier 2",
        3: "High / Tier 3",
        4: "Critical / Tier 4",
    }.get(tier_number or 0, "")


def v3_governance(tier_number: int | None) -> dict[str, Any] | None:
    if not tier_number:
        return None
    workbook = load_v3_workbook()
    row = next(item for item in workbook["approvalMatrix"] if item["tierNumber"] == tier_number)
    severity = {1: "Low", 2: "Medium", 3: "High", 4: "Critical"}[tier_number]
    return {
        "severity": severity,
        "tier": row["tier"],
        "approval": row["approval"],
        "managerLevel": row["managerLevel"],
        "minimumGovernanceAction": row["minimumGovernanceAction"],
        "classification": classification_label(tier_number),
    }


def get_weight_profile(screening: dict[str, Any] | None) -> dict[str, Any]:
    workbook = load_v3_workbook()
    flags = _screening_flags(screening or {})
    return {
        "methodologyVersion": workbook["params"]["methodologyVersion"],
        "impactPoints": _impact_points(flags, workbook),
        "likelihoodWeights": {
            criterion: _likelihood_weight(criterion, flags, workbook)
            for criterion in workbook["likelihoodModifiers"]
        },
        "controlWeights": _control_weights(flags, workbook),
    }


def _screening_flags(screening: dict[str, Any]) -> dict[str, str]:
    data = screening.get("data", screening.get("sensitive", ""))
    return {
        "data": _text(data),
        "decision": _text(screening.get("decision")),
        "action": _text(screening.get("action")),
    }


def screening_complete(screening: dict[str, Any] | None) -> bool:
    flags = _screening_flags(screening or {})
    return all(flags[key] in _YES_NO for key in ("data", "decision", "action"))


def _impact_points(flags: dict[str, str], workbook: dict[str, Any]) -> list[float]:
    points = list(workbook["impactPoints"]["base"])
    for key in ("data", "decision", "action"):
        if flags[key] == "Yes":
            for index, increment in enumerate(workbook["impactPoints"][key]):
                points[index] += increment
    return points


def _likelihood_weight(criterion: str, flags: dict[str, str], workbook: dict[str, Any]) -> float:
    modifiers = workbook["likelihoodModifiers"][criterion]
    extra = 0.0
    for key in ("data", "decision", "action"):
        if flags[key] == "Yes":
            extra += modifiers[key] - 1
    return min(2.0, 1.0 + extra)


def _control_weights(flags: dict[str, str], workbook: dict[str, Any]) -> dict[str, float]:
    active = [key for key in ("data", "decision", "action") if flags[key] == "Yes"]
    weights = {}
    for control_id, profile in workbook["controlProfiles"].items():
        if not active:
            weights[control_id] = profile["neutral"] / 100.0
        else:
            weights[control_id] = sum(profile[key] for key in active) / (100.0 * len(active))
    return weights


def effective_control_rating(
    declared: Any,
    status: str,
    *,
    validation: bool,
    params: dict[str, Any],
) -> float | None:
    status = _text(status)
    if status == "":
        return None
    if status in _NO_CREDIT_STATUS:
        return float(params["maxRating"])
    rating = _as_int_rating(declared, params["minRating"], params["maxRating"])
    if status == "Implemented; not tested":
        floor = params["untestedValidationFloor"] if validation else params["untestedControlFloor"]
        base = float(rating) if rating is not None else float(params["maxRating"])
        return max(floor, base)
    if status == "Implemented & self-tested":
        return float(rating) if rating is not None else None
    return None


def _normalize_facts(raw: dict[str, Any] | None, workbook: dict[str, Any]) -> dict[str, str]:
    facts = {}
    source = raw or {}
    for item in workbook["facts"]:
        facts[item["id"]] = _text(source.get(item["id"]))
    return facts


def _impact_completeness(entry: dict[str, Any], params: dict[str, Any]) -> tuple[str, int | None]:
    rating = entry["rating"]
    text = _text(rating).upper() if not isinstance(rating, (int, float)) else ""
    if rating in (None, ""):
        return "Missing", None
    if text == "N/A" or _text(rating) == "N/A":
        return ("Complete", None) if entry["naReason"] else ("N/A reason needed", None)
    number = _as_int_rating(rating, params["minRating"], params["maxRating"])
    if number is None:
        return "Invalid rating", None
    if not entry["source"] or not entry["rationale"]:
        return "Source / rationale needed", number
    return "Complete", number


def _likelihood_completeness(entry: dict[str, Any], params: dict[str, Any]) -> tuple[str, int | None]:
    if entry["rating"] in (None, ""):
        return "Missing", None
    number = _as_int_rating(entry["rating"], params["minRating"], params["maxRating"])
    if number is None:
        return "Invalid rating", None
    if not entry["source"] or not entry["rationale"]:
        return "Source / rationale needed", number
    return "Complete", number


def _control_completeness(control: dict[str, Any]) -> str:
    status = _text(control.get("status"))
    if not status:
        return "Missing"
    if status in {"Implemented & self-tested", "Implemented; not tested"}:
        if control.get("declared") in (None, "") or not _text(control.get("basis")) or not _text(control.get("owner")):
            return "Declaration/basis needed"
    return "Complete"


def _scenario_rows(raw: Any) -> list[dict[str, Any]]:
    rows = []
    if isinstance(raw, dict):
        items = [{"id": key, **(value if isinstance(value, dict) else {"material": value})} for key, value in raw.items()]
    else:
        items = list(raw or [])
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "id": _text(item.get("id")) or f"SC-{index:02d}",
                "event": _text(item.get("event") or item.get("consequence")),
                "material": _text(item.get("material")),
                "impact": item.get("impact"),
                "likelihood": item.get("likelihood"),
                "control": item.get("control"),
                "status": _text(item.get("status")),
                "basis": _text(item.get("basis") or item.get("source")),
            }
        )
    return rows


def _scenario_completeness(row: dict[str, Any], params: dict[str, Any]) -> str:
    if row["material"] == "No":
        return "Not applicable"
    if row["material"] != "Yes":
        return "Incomplete" if row["material"] or row["event"] else ""
    rating_ok = _as_int_rating(row["impact"], params["minRating"], params["maxRating"]) is not None
    like_ok = _as_int_rating(row["likelihood"], params["minRating"], params["maxRating"]) is not None
    status = row["status"]
    control_ok = status in _NO_CREDIT_STATUS or _as_int_rating(
        row["control"], params["minRating"], params["maxRating"]
    ) is not None
    if row["event"] and rating_ok and like_ok and status and row["basis"] and control_ok:
        return "Complete"
    return "Incomplete"


def _scenario_residual(
    row: dict[str, Any],
    params: dict[str, Any],
) -> dict[str, Any] | None:
    if row["material"] != "Yes":
        return None
    impact = _as_int_rating(row["impact"], params["minRating"], params["maxRating"])
    likelihood = _as_int_rating(row["likelihood"], params["minRating"], params["maxRating"])
    effective = effective_control_rating(
        row["control"],
        row["status"],
        validation=False,
        params=params,
    )
    if impact is None or likelihood is None or effective is None:
        return None
    inherent_impact = 3 * impact
    inherent_likelihood = 3 * likelihood
    residual_likelihood = max(
        params["residualLikelihoodMin"],
        inherent_likelihood * (params["controlIntercept"] + params["controlIncrement"] * effective),
    )
    score = max(
        1,
        min(
            100,
            excel_round(100 * inherent_impact * residual_likelihood / params["scoreDenominator"]),
        ),
    )
    return {
        "id": row["id"],
        "effectiveControl": effective,
        "residualRiskScore": score,
        "tierNumber": score_to_tier_number(score, params),
    }


def _rule_status_f1(impact_scores: dict[str, int | None], impact_na: set[str], params: dict[str, Any]) -> str:
    if "I23" in impact_na:
        return "Not triggered"
    value = impact_scores.get("I23")
    if value is None:
        return "Unresolved"
    return "Triggered" if value >= params["severeImpactTrigger"] else "Not triggered"


def _unresolved_fact(facts: dict[str, str], *ids: str) -> bool:
    return any(facts.get(fid, "") in ("", "Not sure") for fid in ids)


def evaluate_escalation(
    facts: dict[str, str],
    impact_scores: dict[str, int | None],
    impact_na: set[str],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    scored = [value for value in impact_scores.values() if value is not None]
    rules = []

    f1 = _rule_status_f1(impact_scores, impact_na, params)
    rules.append({"id": "F1", "status": f1, "minimumTier": params["minCriticalTier"] if f1 == "Triggered" else 0})

    if _unresolved_fact(facts, "DEC-AUTO", "DEC-ESS", "DEC-HUM"):
        f2 = "Unresolved"
    elif "I10" in impact_na:
        f2 = "Not triggered"
    elif impact_scores.get("I10") is None:
        f2 = "Unresolved"
    elif (
        facts.get("DEC-AUTO") == "Yes"
        and facts.get("DEC-ESS") == "Yes"
        and facts.get("DEC-HUM") == "No"
        and impact_scores["I10"] >= params["vulnerableTrigger"]
    ):
        f2 = "Triggered"
    else:
        f2 = "Not triggered"
    rules.append({"id": "F2", "status": f2, "minimumTier": params["minCriticalTier"] if f2 == "Triggered" else 0})

    if _unresolved_fact(facts, "DEC-MONEY", "DEC-PRIOR"):
        f3 = "Unresolved"
    elif facts.get("DEC-MONEY") == "Yes" and facts.get("DEC-PRIOR") == "No":
        f3 = "Triggered"
    else:
        f3 = "Not triggered"
    rules.append({"id": "F3", "status": f3, "minimumTier": params["minHighTier"] if f3 == "Triggered" else 0})

    if _unresolved_fact(facts, "ACT-PAY", "ACT-BROAD"):
        f4 = "Unresolved"
    elif facts.get("ACT-PAY") == "Yes" and facts.get("ACT-BROAD") == "Yes":
        f4 = "Triggered"
    else:
        f4 = "Not triggered"
    rules.append({"id": "F4", "status": f4, "minimumTier": params["minHighTier"] if f4 == "Triggered" else 0})

    if _unresolved_fact(facts, "DAT-SEN", "DAT-FIN", "SOV-XB", "ENV-UN", "SUP-EXT"):
        f5 = "Unresolved"
    elif "I09" in impact_na:
        f5 = "Not triggered"
    elif impact_scores.get("I09") is None:
        f5 = "Unresolved"
    elif (
        (facts.get("DAT-SEN") == "Yes" or facts.get("DAT-FIN") == "Yes")
        and impact_scores["I09"] >= params["populationTrigger"]
        and facts.get("SUP-EXT") == "Yes"
        and (facts.get("SOV-XB") == "Yes" or facts.get("ENV-UN") == "Yes")
    ):
        f5 = "Triggered"
    else:
        f5 = "Not triggered"
    rules.append({"id": "F5", "status": f5, "minimumTier": params["minHighTier"] if f5 == "Triggered" else 0})

    if not scored:
        f7 = "Unresolved"
    elif "I21" in impact_na:
        f7 = "Not triggered"
    elif impact_scores.get("I21") is None:
        f7 = "Unresolved"
    elif max(scored) >= params["severeImpactTrigger"] and impact_scores["I21"] >= params["highAutonomyTrigger"]:
        f7 = "Triggered"
    else:
        f7 = "Not triggered"
    rules.append({"id": "F7", "status": f7, "minimumTier": params["minHighTier"] if f7 == "Triggered" else 0})
    return rules


def specialist_gates(facts: dict[str, str], f1_status: str) -> dict[str, str]:
    def pending_or(ids: tuple[str, ...], triggered: bool) -> str:
        if any(facts.get(fid) == "Not sure" for fid in ids):
            return "Pending clarification"
        return "Yes" if triggered else "No"

    dpo = "Pending clarification" if facts.get("DAT-PII") == "Not sure" else ("Yes" if facts.get("DAT-PII") == "Yes" else "No")
    legal = pending_or(
        ("DEC-CONSEQ", "LAW-BAR"),
        facts.get("DEC-CONSEQ") == "Yes"
        or facts.get("DEC-MONEY") == "Yes"
        or facts.get("LAW-BAR") == "Yes"
        or f1_status == "Triggered",
    )
    cyber = pending_or(
        ("ENV-UN", "ACT-PRIV", "NET-ADM", "CH-PUB"),
        any(facts.get(fid) == "Yes" for fid in ("ENV-UN", "ACT-PRIV", "NET-ADM", "CH-PUB")),
    )
    cra = pending_or(
        ("DAT-CTI", "SOV-XB"),
        facts.get("DAT-CTI") == "Yes" or facts.get("SOV-XB") == "Yes",
    )
    if facts.get("LAW-BAR") == "Not sure":
        prohibition = "Pending clarification"
    elif facts.get("LAW-BAR") == "Yes":
        prohibition = "On hold / Not permitted"
    else:
        prohibition = "No known prohibition declared"
    return {
        "dpo": dpo,
        "legal": legal,
        "cybersecurity": cyber,
        "cra": cra,
        "legalProhibition": prohibition,
    }


def calculate_v3(assessment: dict[str, Any] | None) -> dict[str, Any]:
    workbook = load_v3_workbook()
    params = workbook["params"]
    payload = assessment or {}
    screening = _screening_flags(payload.get("screening") or {})
    facts = _normalize_facts(payload.get("facts"), workbook)
    impact_in = payload.get("impact") or payload.get("impactRatings") or {}
    likelihood_in = payload.get("likelihood") or payload.get("likelihoodRatings") or {}
    controls_in = payload.get("controls") or {}
    scenarios = _scenario_rows(payload.get("scenarios"))
    attestation = _text(payload.get("attestation") or payload.get("requesterAttestation"))
    scenarios_reviewed = _text(payload.get("scenariosReviewed") or payload.get("materialScenariosReviewed"))

    impact_status = {}
    impact_scores: dict[str, int | None] = {}
    impact_na: set[str] = set()
    group_values = {"business": [], "peopleData": [], "ai": []}
    for criterion in workbook["impactCriteria"]:
        entry = _rating_entry(impact_in.get(criterion["id"]) or impact_in.get(criterion["name"]))
        status, number = _impact_completeness(entry, params)
        impact_status[criterion["id"]] = status
        impact_scores[criterion["id"]] = number
        if _text(entry["rating"]) == "N/A":
            impact_na.add(criterion["id"])
        if number is not None:
            group_values[criterion["group"]].append(number)

    likelihood_status = {}
    likelihood_scores: dict[str, int | None] = {}
    for criterion in workbook["likelihoodCriteria"]:
        entry = _rating_entry(likelihood_in.get(criterion["id"]) or likelihood_in.get(criterion["name"]))
        status, number = _likelihood_completeness(entry, params)
        likelihood_status[criterion["id"]] = status
        likelihood_scores[criterion["id"]] = number

    control_status = {}
    control_effective: dict[str, float | None] = {}
    for criterion in workbook["controlCriteria"]:
        raw = controls_in.get(criterion["id"]) or controls_in.get(criterion["name"]) or {}
        if not isinstance(raw, dict):
            raw = {"declared": raw}
        control_status[criterion["id"]] = _control_completeness(raw)
        control_effective[criterion["id"]] = effective_control_rating(
            raw.get("declared", raw.get("rating")),
            _text(raw.get("status")),
            validation=criterion["id"] == "C05",
            params=params,
        )

    scenario_status = {row["id"]: _scenario_completeness(row, params) for row in scenarios}
    dda_complete = screening_complete(screening)
    scored_complete = (
        sum(1 for status in impact_status.values() if status == "Complete")
        + sum(1 for status in likelihood_status.values() if status == "Complete")
        + sum(1 for status in control_status.values() if status == "Complete")
    )
    required_unresolved = 0
    not_sure_facts = 0
    for item in workbook["facts"]:
        value = facts[item["id"]]
        if item["required"] and value in ("", "N/A"):
            required_unresolved += 1
        if value == "Not sure":
            not_sure_facts += 1

    scenario_review_complete = (
        scenarios_reviewed == "Yes"
        and not any(status == "Incomplete" for status in scenario_status.values())
        and any(row["material"] in {"Yes", "No"} for row in scenarios)
    )

    rules = evaluate_escalation(facts, impact_scores, impact_na, params)
    unresolved_rules = sum(1 for rule in rules if rule["status"] == "Unresolved")
    unknown_controls = sum(
        1
        for criterion in workbook["controlCriteria"]
        if _text((controls_in.get(criterion["id"]) or {}).get("status") if isinstance(controls_in.get(criterion["id"]), dict) else "")
        == "Unknown"
    )
    contradictions = 0
    if screening["data"] == "No" and any(facts.get(fid) == "Yes" for fid in ("DAT-PII", "DAT-FIN", "DAT-SEC", "DAT-SEN", "DAT-CTI")):
        contradictions += 1
    if screening["decision"] == "No" and any(facts.get(fid) == "Yes" for fid in ("DEC-CONSEQ", "DEC-MONEY", "DEC-AUTO")):
        contradictions += 1
    if screening["action"] == "No" and any(facts.get(fid) == "Yes" for fid in ("ACT-PAY", "ACT-PRIV")):
        contradictions += 1
    open_issues = not_sure_facts + unresolved_rules + unknown_controls + contradictions + required_unresolved

    groups_have_scores = all(group_values[name] for name in ("business", "peopleData", "ai"))
    if (
        not dda_complete
        or scored_complete < 40
        or not scenario_review_complete
        or attestation != "Yes"
        or not groups_have_scores
    ):
        readiness = "Incomplete"
    elif open_issues > 0:
        readiness = "Needs clarification"
    else:
        readiness = "Complete"

    result: dict[str, Any] = {
        "methodologyVersion": params["methodologyVersion"],
        "questionnaireVersion": QUESTIONNAIRE_VERSION,
        "workbook": workbook["path"],
        "complete": readiness == "Complete",
        "readiness": readiness,
        "screening": screening,
        "facts": facts,
        "impactCompleteness": impact_status,
        "likelihoodCompleteness": likelihood_status,
        "controlCompleteness": control_status,
        "scenarioCompleteness": scenario_status,
        "openIssues": open_issues,
        "escalationRules": rules,
        "specialistGates": specialist_gates(facts, next(rule["status"] for rule in rules if rule["id"] == "F1")),
        "scoresCalculated": False,
        "message": (
            "V3.1 calculates residual risk only after ratings, required facts, "
            "scenarios, attestation and escalation rules are complete."
        ),
    }
    if readiness != "Complete":
        return result

    flags = screening
    impact_avgs = [
        sum(group_values["business"]) / len(group_values["business"]),
        sum(group_values["peopleData"]) / len(group_values["peopleData"]),
        sum(group_values["ai"]) / len(group_values["ai"]),
    ]
    points = _impact_points(flags, workbook)
    inherent_impact = 3 * sum(avg * point for avg, point in zip(impact_avgs, points)) / sum(points)

    likelihood_weights = {
        criterion: _likelihood_weight(criterion, flags, workbook) for criterion in workbook["likelihoodModifiers"]
    }
    occurrence_ids = [item["id"] for item in workbook["likelihoodCriteria"] if item["group"] == "occurrence"]
    feasibility_ids = [item["id"] for item in workbook["likelihoodCriteria"] if item["group"] == "feasibility"]
    occurrence = sum(likelihood_scores[cid] * likelihood_weights[cid] for cid in occurrence_ids) / sum(
        likelihood_weights[cid] for cid in occurrence_ids
    )
    feasibility = sum(likelihood_scores[cid] * likelihood_weights[cid] for cid in feasibility_ids) / sum(
        likelihood_weights[cid] for cid in feasibility_ids
    )
    inherent_likelihood = 3 * ((occurrence + feasibility) / 2)

    control_weights = _control_weights(flags, workbook)
    weakness = sum(control_effective[cid] * control_weights[cid] for cid in control_weights)
    multiplier = params["controlIntercept"] + params["controlIncrement"] * weakness
    residual_likelihood = max(params["residualLikelihoodMin"], inherent_likelihood * multiplier)

    inherent_score = max(1, min(100, excel_round(100 * inherent_impact * inherent_likelihood / params["scoreDenominator"])))
    residual_score = max(1, min(100, excel_round(100 * inherent_impact * residual_likelihood / params["scoreDenominator"])))
    inherent_tier = score_to_tier_number(inherent_score, params)
    aggregate_tier = score_to_tier_number(residual_score, params)

    scenario_results = []
    scenario_tiers = []
    for row in scenarios:
        scored = _scenario_residual(row, params)
        if scored:
            scenario_results.append(scored)
            scenario_tiers.append(scored["tierNumber"])
    scenario_tier = max(scenario_tiers) if scenario_tiers else 0
    escalation_tier = max((rule["minimumTier"] for rule in rules), default=0)
    final_tier = max(aggregate_tier or 0, scenario_tier, escalation_tier)
    governance = v3_governance(final_tier)

    result.update(
        {
            "scoresCalculated": True,
            "inherentImpact": inherent_impact,
            "inherentLikelihood": inherent_likelihood,
            "residualLikelihood": residual_likelihood,
            "weightedControlWeakness": weakness,
            "controlMultiplier": multiplier,
            "impactAverages": {
                "business": impact_avgs[0],
                "peopleData": impact_avgs[1],
                "ai": impact_avgs[2],
            },
            "impactPoints": {"business": points[0], "peopleData": points[1], "ai": points[2]},
            "likelihoodWeights": likelihood_weights,
            "controlWeights": control_weights,
            "controlEffectiveRatings": control_effective,
            "inherentRiskScore": inherent_score,
            "residualRiskScore": residual_score,
            "inherentTierNumber": inherent_tier,
            "aggregateResidualTierNumber": aggregate_tier,
            "scenarioTierNumber": scenario_tier,
            "escalationTierNumber": escalation_tier,
            "finalTierNumber": final_tier,
            "finalClassification": classification_label(final_tier),
            "scenarioResults": scenario_results,
            "residualRiskGovernance": {
                **(governance or {}),
                "indicative": False,
            },
            "message": "AIRA-DDA-3.0 residual score and tier calculated from the V3.1 workbook.",
        }
    )
    return result


def factor_schema_v3() -> dict[str, Any]:
    workbook = load_v3_workbook()
    params = workbook["params"]
    return {
        "methodologyVersion": params["methodologyVersion"],
        "questionnaireVersion": QUESTIONNAIRE_VERSION,
        "workbook": V3_source_name(),
        "scoreScale": {"min": params["minRating"], "max": params["maxRating"], "integer": True},
        "controlDirection": "1 is strong control, 5 is weak or absent",
        "impactScale": "3-15",
        "likelihoodScale": "3-15",
        "riskFormula": "ROUND(100 × Impact × Likelihood ÷ 225), bounded 1–100",
        "residualLikelihood": "MAX(3, inherent likelihood × (0.5 + 0.1 × weighted control weakness))",
        "finalTierSource": "MAX(aggregate residual tier, material scenario tier, escalation floor)",
        "impact": workbook["impactCriteria"],
        "likelihood": workbook["likelihoodCriteria"],
        "controls": workbook["controlCriteria"],
        "facts": workbook["facts"],
        "approvalMatrix": workbook["approvalMatrix"],
        "controlStatuses": workbook["controlStatuses"],
        "scoringRule": (
            "Step 3 answers capture facts only. No unanswered criterion is auto-rated 1 or N/A. "
            "Not sure stays unresolved."
        ),
        "subFactorCount": {"impact": 25, "likelihood": 10, "controls": 5, "total": 40},
    }


def V3_source_name() -> str:
    from app.methodology.v3_workbook import V3_WORKBOOK_NAME

    return V3_WORKBOOK_NAME


# Public alias used by routers and health checks.
METHODOLOGY_VERSION = "AIRA-DDA-3.0"
