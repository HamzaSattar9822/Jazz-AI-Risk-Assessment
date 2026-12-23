"""Load AIRA-DDA-3.0 parameters from the V3.1 scales workbook.

Assessment formulas and approval rules come from
JazzWorld_AIRA_Impact_Likelihood_Control_Scales_V3.1.xlsx.
This module does not invent methodology values.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

V3_WORKBOOK_NAME = "JazzWorld_AIRA_Impact_Likelihood_Control_Scales_V3.1.xlsx"
STEP3_WORKBOOK_NAME = "JazzWorld_AIRA_Step3_Question_Bank_Updated_V1.1.xlsx"

_APP_DIR = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _APP_DIR.parent
_REPO_DIR = _BACKEND_DIR.parent


def _first_existing(name: str) -> Path:
    candidates = [
        _BACKEND_DIR / "knowledge_base" / "source_docs" / name,
        Path("/app/knowledge_base/source_docs") / name,
        _REPO_DIR / name,
        _REPO_DIR / "aira_rag" / "knowledge_base" / "source_docs" / name,
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f"Required methodology workbook is missing: {name}")


def v3_workbook_path() -> Path:
    return _first_existing(V3_WORKBOOK_NAME)


def step3_workbook_path() -> Path:
    return _first_existing(STEP3_WORKBOOK_NAME)


def _cell(ws, coord: str) -> Any:
    value = ws[coord].value
    if value is None or value == "":
        raise ValueError(f"{ws.title}!{coord} is empty in the V3.1 workbook.")
    return value


def _num(ws, coord: str) -> float:
    value = _cell(ws, coord)
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).strip())


def _text(ws, coord: str) -> str:
    return str(_cell(ws, coord)).strip()


@lru_cache(maxsize=1)
def load_v3_workbook() -> dict[str, Any]:
    from openpyxl import load_workbook

    path = v3_workbook_path()
    wb = load_workbook(path, data_only=False)
    notes = wb["Methodology Notes"]
    weights = wb["Weighting Logic"]
    impact = wb["Impact Scales"]
    likelihood = wb["Likelihood Scales"]
    controls = wb["Control Strength"]
    approvals = wb["Risk-Tier-Approvals"]
    calculator = wb["Risk Calculator"]

    params = {
        "methodologyVersion": _text(notes, "B3"),
        "minRating": int(_num(notes, "B4")),
        "maxRating": int(_num(notes, "B5")),
        "scoreDenominator": _num(notes, "B6"),
        "residualLikelihoodMin": _num(notes, "B7"),
        "controlIntercept": _num(notes, "B8"),
        "controlIncrement": _num(notes, "B9"),
        "tier1Upper": int(_num(notes, "B10")),
        "tier2Upper": int(_num(notes, "B11")),
        "tier3Upper": int(_num(notes, "B12")),
        "tier4Lower": int(_num(notes, "B13")),
        "untestedControlFloor": _num(notes, "B14"),
        "untestedValidationFloor": _num(notes, "B15"),
        "vulnerableTrigger": _num(notes, "B16"),
        "populationTrigger": _num(notes, "B17"),
        "severeImpactTrigger": _num(notes, "B18"),
        "highAutonomyTrigger": _num(notes, "B19"),
        "minHighTier": int(_num(notes, "B20")),
        "minCriticalTier": int(_num(notes, "B21")),
    }
    if params["methodologyVersion"] != "AIRA-DDA-3.0":
        raise ValueError(
            f"V3.1 workbook methodology version is {params['methodologyVersion']!r}, expected AIRA-DDA-3.0."
        )

    impact_points = {
        "base": [_num(weights, "B4"), _num(weights, "C4"), _num(weights, "D4")],
        "data": [_num(weights, "B5"), _num(weights, "C5"), _num(weights, "D5")],
        "decision": [_num(weights, "B6"), _num(weights, "C6"), _num(weights, "D6")],
        "action": [_num(weights, "B7"), _num(weights, "C7"), _num(weights, "D7")],
    }
    likelihood_modifiers = {}
    for row, criterion in (
        (10, "L01"),
        (11, "L02"),
        (12, "L03"),
        (13, "L04"),
        (14, "L05"),
        (17, "L06"),
        (18, "L07"),
        (19, "L08"),
        (20, "L09"),
        (21, "L10"),
    ):
        likelihood_modifiers[criterion] = {
            "data": _num(weights, f"B{row}"),
            "decision": _num(weights, f"C{row}"),
            "action": _num(weights, f"D{row}"),
        }
    control_profiles = {}
    for row, control_id in ((24, "C01"), (25, "C02"), (26, "C03"), (27, "C04"), (28, "C05")):
        control_profiles[control_id] = {
            "neutral": _num(weights, f"B{row}"),
            "data": _num(weights, f"C{row}"),
            "decision": _num(weights, f"D{row}"),
            "action": _num(weights, f"E{row}"),
        }

    impact_criteria = []
    groups = {
        range(3, 11): "business",
        range(11, 20): "peopleData",
        range(20, 28): "ai",
    }
    for row in range(3, 28):
        group = next(name for rows, name in groups.items() if row in rows)
        impact_criteria.append(
            {
                "id": f"I{row - 2:02d}",
                "name": _text(impact, f"B{row}"),
                "group": group,
                "groupLabel": _text(impact, f"A{row}"),
                "scales": {
                    str(score): _text(impact, f"{col}{row}")
                    for score, col in zip(range(1, 6), "CDEFG")
                },
                "note": _text(impact, f"H{row}"),
            }
        )

    likelihood_criteria = []
    for row in range(3, 13):
        group = "occurrence" if row <= 7 else "feasibility"
        likelihood_criteria.append(
            {
                "id": f"L{row - 2:02d}",
                "name": _text(likelihood, f"B{row}"),
                "group": group,
                "groupLabel": _text(likelihood, f"A{row}"),
                "scales": {
                    str(score): _text(likelihood, f"{col}{row}")
                    for score, col in zip(range(1, 6), "CDEFG")
                },
                "note": _text(likelihood, f"H{row}"),
            }
        )

    control_criteria = []
    for row in range(10, 15):
        control_criteria.append(
            {
                "id": _text(controls, f"A{row}"),
                "name": _text(controls, f"B{row}"),
            }
        )

    facts = []
    for row in range(20, 49):
        facts.append(
            {
                "id": _text(calculator, f"A{row}"),
                "label": _text(calculator, f"B{row}"),
                "required": _text(calculator, f"D{row}") == "Required",
                "guidance": _text(calculator, f"E{row}"),
            }
        )

    approval_matrix = []
    for row, tier_num in ((3, 1), (4, 2), (5, 3), (6, 4)):
        approval_matrix.append(
            {
                "tierNumber": tier_num,
                "tier": f"Tier {tier_num}",
                "label": _text(approvals, f"A{row}"),
                "approval": _text(approvals, f"C{row}"),
                "managerLevel": _text(approvals, f"D{row}"),
                "minimumGovernanceAction": _text(approvals, f"E{row}"),
            }
        )

    return {
        "path": str(path),
        "params": params,
        "impactPoints": impact_points,
        "likelihoodModifiers": likelihood_modifiers,
        "controlProfiles": control_profiles,
        "impactCriteria": impact_criteria,
        "likelihoodCriteria": likelihood_criteria,
        "controlCriteria": control_criteria,
        "facts": facts,
        "approvalMatrix": approval_matrix,
        "controlStatuses": [
            "Implemented & self-tested",
            "Implemented; not tested",
            "Planned",
            "Absent",
            "Unknown",
        ],
    }
