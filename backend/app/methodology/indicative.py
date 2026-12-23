"""Indicative AIRA-DDA-2.0 calculator used by requester intake.

Indicative intake calculator. Official RAIO scoring remains
AIRA-DDA-1.0 in engine.py. This module is deterministic and never calls an LLM.
"""

from __future__ import annotations

from app.methodology.engine import (
    CONTROL_FACTORS,
    IMPACT_FACTORS,
    LIKELIHOOD_FACTORS,
    _CONTROL_PROFILES,
    _FEASIBILITY_MODIFIERS,
    _IMPACT_POINTS,
    _OCCURRENCE_MODIFIERS,
    _clamp,
    js_math_round,
    js_round,
)
from app.methodology.governance import get_risk_tier
from app.methodology.risk_profile import (
    INDICATIVE_VERSION,
    derive_legacy,
    map_profile_to_scores,
    resolve_profile,
)

_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
_DIMS = ("data", "decision", "action")


def _normalize(obj: dict[str, float]) -> dict[str, float]:
    total = sum(obj.values())
    return {key: js_round(val / total, 6) for key, val in obj.items()}


def _score_number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 1 or number > 5:
        return None
    return number


def _agg(group: dict | None, names: list[str]) -> float:
    values = []
    for name in names:
        number = _score_number((group or {}).get(name))
        if number is not None:
            values.append(number)
    values.sort(reverse=True)
    if not values:
        return 1.0
    mean = sum(values) / len(values)
    worst = values[:3]
    return 0.5 * mean + 0.5 * (sum(worst) / len(worst))


def _weighted_average(scores: dict | None, weights: dict[str, float], names: list[str]) -> float | None:
    scores = scores or {}
    total = 0.0
    for name in names:
        number = _score_number(scores.get(name))
        if number is None:
            return None
        total += number * weights[name]
    return total


def calculate_risk_v2(scores: dict | None, intensity: dict | None, floors: list | None = None) -> dict:
    scores = scores or {}
    weights_in = {"data": 0.0, "decision": 0.0, "action": 0.0}
    weights_in.update({key: float((intensity or {}).get(key) or 0) for key in _DIMS})
    impact = scores.get("impact") or {}
    factors = {
        "business": _agg(impact.get("business"), IMPACT_FACTORS["business"]),
        "peopleData": _agg(impact.get("peopleData"), IMPACT_FACTORS["peopleData"]),
        "ai": _agg(impact.get("ai"), IMPACT_FACTORS["ai"]),
    }
    points = {}
    for key in factors:
        points[key] = _IMPACT_POINTS["base"][key] + sum(
            _IMPACT_POINTS[dim][key] * weights_in[dim] for dim in _DIMS
        )
    impact_main = _normalize(points)
    impact_score = 3 * sum(factors[key] * impact_main[key] for key in factors)

    def sub_weights(names: list[str], table: dict) -> dict[str, float]:
        raw = {}
        for name in names:
            raw[name] = _clamp(
                1 + sum((table[dim][name] - 1) * weights_in[dim] for dim in _DIMS),
                1,
                2,
            )
        return _normalize(raw)

    occ_w = sub_weights(LIKELIHOOD_FACTORS["occurrence"], _OCCURRENCE_MODIFIERS)
    fea_w = sub_weights(LIKELIHOOD_FACTORS["feasibility"], _FEASIBILITY_MODIFIERS)
    likelihood = scores.get("likelihood") or {}
    occurrence = _weighted_average(likelihood.get("occurrence"), occ_w, LIKELIHOOD_FACTORS["occurrence"])
    feasibility = _weighted_average(likelihood.get("feasibility"), fea_w, LIKELIHOOD_FACTORS["feasibility"])
    if occurrence is None or feasibility is None:
        return {"complete": False}

    inherent_likelihood = 3 * ((occurrence + feasibility) / 2)
    total_intensity = sum(weights_in[dim] for dim in _DIMS)
    control_weights = {}
    for name in CONTROL_FACTORS:
        if total_intensity:
            control_weights[name] = (
                sum(_CONTROL_PROFILES[dim][name] * weights_in[dim] for dim in _DIMS) / (100 * total_intensity)
            )
        else:
            control_weights[name] = 0.2
    control_strength = _weighted_average(scores.get("controls"), control_weights, CONTROL_FACTORS)
    if control_strength is None:
        return {"complete": False}

    control_multiplier = 0.5 + 0.1 * control_strength
    residual_likelihood = max(3.0, inherent_likelihood * control_multiplier)
    inherent_risk = int(_clamp(js_math_round(((impact_score * inherent_likelihood) / 225) * 100), 1, 100))
    residual_risk = int(_clamp(js_math_round(((impact_score * residual_likelihood) / 225) * 100), 1, 100))
    computed = get_risk_tier(residual_risk) or {}
    final = computed.get("severity")
    applied = list(floors or [])
    for floor in applied:
        tier = floor.get("tier")
        if _RANK.get(tier, -1) > _RANK.get(final, -1):
            final = tier
    severity_score = {"Low": 1, "Medium": 26, "High": 60, "Critical": 80}[final]
    final_gov = get_risk_tier(severity_score)

    return {
        "complete": True,
        "methodologyVersion": INDICATIVE_VERSION,
        "weights": {
            "intensity": weights_in,
            "impactMain": impact_main,
            "likelihood": {"occurrence": occ_w, "feasibility": fea_w},
            "existingControls": control_weights,
        },
        "components": {
            "impact": {
                "business": js_round(factors["business"]),
                "peopleData": js_round(factors["peopleData"]),
                "ai": js_round(factors["ai"]),
            },
            "likelihood": {
                "occurrence": js_round(occurrence),
                "feasibility": js_round(feasibility),
            },
            "existingControlStrength": js_round(control_strength),
            "controlMultiplier": js_round(control_multiplier),
        },
        "impactScore": js_round(impact_score),
        "inherentLikelihood": js_round(inherent_likelihood),
        "residualLikelihood": js_round(residual_likelihood),
        "inherentRiskScore": inherent_risk,
        "residualRiskScore": residual_risk,
        "computedGovernance": computed,
        "floors": applied,
        "raisedByFloor": final != computed.get("severity"),
        "residualRiskGovernance": final_gov,
    }


def assess_indicative(
    risk_profile: dict | None,
    not_sure_yet: list[str] | None = None,
) -> dict:
    resolved = resolve_profile(risk_profile, not_sure_yet)
    if not resolved["complete"]:
        return {
            "complete": False,
            "methodologyVersion": INDICATIVE_VERSION,
            "missing": resolved["missing"],
            "errors": [f"missing risk-profile answer: {item}" for item in resolved["missing"]],
        }
    mapped = map_profile_to_scores(resolved["levels"], resolved["assumed"])
    result = calculate_risk_v2(mapped["scores"], mapped["intensity"], mapped["floors"])
    if not result.get("complete"):
        return {
            "complete": False,
            "methodologyVersion": INDICATIVE_VERSION,
            "errors": ["Mapped likelihood or control scores are incomplete."],
        }
    screening = derive_legacy(resolved["answered"])
    governance = result["residualRiskGovernance"] or {}
    computed = result["computedGovernance"] or {}
    return {
        "complete": True,
        "methodologyVersion": INDICATIVE_VERSION,
        "officialMethodologyVersion": "AIRA-DDA-1.0",
        "levels": resolved["levels"],
        "screening": screening,
        "scores": mapped["scores"],
        "intensity": mapped["intensity"],
        "floors": mapped["floors"],
        "possibleEscalations": mapped["possible"],
        "notSureYet": mapped["assumed"],
        "result": result,
        "indicativeRisk": {
            "methodologyVersion": INDICATIVE_VERSION,
            "residualRiskScore": result["residualRiskScore"],
            "inherentRiskScore": result["inherentRiskScore"],
            "computedSeverity": computed.get("severity"),
            "finalSeverity": governance.get("severity"),
            "tier": governance.get("tier"),
            "escalationRules": mapped["floors"],
            "possibleEscalations": mapped["possible"],
            "notSureYet": mapped["assumed"],
            "subcategoryScores": mapped["scores"],
            "intensity": mapped["intensity"],
        },
    }
