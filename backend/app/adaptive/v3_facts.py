"""Map Step 3 V1.1 answers onto V3.1 security facts.

Direct answers become Yes/No. Hidden, skipped or Not sure facts stay unresolved.
This module never infers a 1–5 AIRA rating.
"""

from __future__ import annotations

from typing import Any

from app.adaptive.engine import derive_screening, reconcile


def _list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _has(answers: dict, qid: str, val: str) -> bool:
    return val in _list(answers.get(qid))


def _roles(answers: dict) -> list:
    c6 = answers.get("C6") or {}
    if isinstance(c6, dict):
        return _list(c6.get("roles"))
    return []


def _location(answers: dict) -> str | None:
    c6 = answers.get("C6") or {}
    if isinstance(c6, dict):
        loc = c6.get("location")
        return loc if isinstance(loc, str) else None
    return None


def _known_multi(values: list) -> bool:
    return bool(values) and "unknown" not in values


def _yes_no(yes: bool) -> str:
    return "Yes" if yes else "No"


def map_step3_to_v3_facts(raw_answers: dict[str, Any] | None) -> dict[str, Any]:
    answers, visible = reconcile(raw_answers or {})
    shown = set(visible)
    facts: dict[str, str] = {}

    f7 = answers.get("F7") if isinstance(answers.get("F7"), dict) else {}
    channels = _list(f7.get("channels"))
    if "F7" in shown and _known_multi(channels):
        if "internal" in channels:
            facts["CH-WEB"] = "No"
            facts["CH-MOB"] = "No"
            facts["CH-API"] = "No"
        else:
            facts["CH-WEB"] = _yes_no("web" in channels)
            facts["CH-MOB"] = _yes_no("mobile" in channels)
            facts["CH-API"] = _yes_no("api" in channels)
        internet = f7.get("internet")
        if internet == "yes":
            facts["CH-PUB"] = "Yes"
        elif internet == "no":
            facts["CH-PUB"] = "No"
        elif internet == "unknown":
            facts["CH-PUB"] = "Not sure"
    elif "F7" in shown and "unknown" in channels:
        facts["CH-WEB"] = "Not sure"
        facts["CH-MOB"] = "Not sure"
        facts["CH-API"] = "Not sure"
        facts["CH-PUB"] = "Not sure"
    elif answers.get("C3") == "unknown":
        facts["CH-PUB"] = "Not sure"

    f8 = _list(answers.get("F8"))
    if "F8" in shown and _known_multi(f8):
        if "neither" in f8:
            facts["NET-EXT"] = "No"
            facts["NET-ADM"] = "No"
        else:
            facts["NET-EXT"] = _yes_no("vpn" in f8)
            facts["NET-ADM"] = _yes_no("admin" in f8)
    elif "F8" in shown and "unknown" in f8:
        facts["NET-EXT"] = "Not sure"
        facts["NET-ADM"] = "Not sure"

    roles = _roles(answers)
    if _known_multi(roles):
        facts["SUP-DEV"] = _yes_no("vendorBuild" in roles)
        facts["SUP-OPS"] = _yes_no("vendorHost" in roles)
    elif "unknown" in roles:
        facts["SUP-DEV"] = "Not sure"
        facts["SUP-OPS"] = "Not sure"

    f9 = _list(answers.get("F9"))
    if "F9" in shown and _known_multi(f9):
        if "none" in f9:
            facts["DAT-STO"] = "No"
            facts["ENV-MULTI"] = "No"
            facts["BCP-REC"] = "No"
        else:
            facts["DAT-STO"] = _yes_no("stored" in f9)
            facts["ENV-MULTI"] = _yes_no("shared" in f9)
            facts["BCP-REC"] = _yes_no("backup" in f9)
    elif "F9" in shown and "unknown" in f9:
        facts["DAT-STO"] = "Not sure"
        facts["ENV-MULTI"] = "Not sure"
        facts["BCP-REC"] = "Not sure"

    c2 = _list(answers.get("C2"))
    f1 = answers.get("F1")
    if "unknown" in c2 or f1 == "unknown":
        facts["DAT-PII"] = "Not sure"
    elif any(v in c2 for v in ("personal", "sensitive")) or f1 == "yes":
        facts["DAT-PII"] = "Yes"
    elif _known_multi(c2) and "personal" not in c2 and "sensitive" not in c2:
        facts["DAT-PII"] = "No"

    def c2_flag(option: str) -> str | None:
        if "unknown" in c2:
            return "Not sure"
        if not c2:
            return None
        return _yes_no(option in c2)

    for fact_id, option in (("DAT-FIN", "financial"), ("DAT-SEC", "secrets"), ("DAT-SEN", "sensitive")):
        value = c2_flag(option)
        if value:
            facts[fact_id] = value

    c4 = _list(answers.get("C4"))
    if "unknown" in c2 or "unknown" in c4:
        facts["DAT-CTI"] = "Not sure"
    elif "cti" in c2:
        facts["DAT-CTI"] = "Yes"
    elif "essential" in c4:
        # Capture rule: critical telecom exposure needs Cybersecurity validation.
        facts["DAT-CTI"] = "Not sure"
    elif _known_multi(c2) and _known_multi(c4):
        facts["DAT-CTI"] = "No"

    loc = _location(answers)
    f3 = answers.get("F3")
    if loc == "unknown" or f3 == "unknown":
        facts["SOV-XB"] = "Not sure"
    elif loc == "overseas" or f3 == "overseas":
        facts["SOV-XB"] = "Yes"
    elif loc == "pakistan" and (f3 in (None, "pakistan") or "F3" not in shown):
        facts["SOV-XB"] = "No"

    f2 = answers.get("F2") if isinstance(answers.get("F2"), dict) else {}
    supplier = any(v in roles for v in ("vendorBuild", "vendorHost", "externalAI"))
    if supplier or "F2" in shown:
        approved = f2.get("approved")
        if approved == "no":
            facts["ENV-UN"] = "Yes"
        elif approved == "yes":
            facts["ENV-UN"] = "No"
        elif approved == "unknown":
            facts["ENV-UN"] = "Not sure"
    elif _known_multi(roles) and not supplier:
        facts["ENV-UN"] = "No"
    elif "unknown" in roles:
        facts["ENV-UN"] = "Not sure"

    access = f2.get("access")
    if "externalAI" in roles or access == "yes":
        facts["SUP-EXT"] = "Yes"
    elif access == "unknown" or "unknown" in roles:
        facts["SUP-EXT"] = "Not sure"
    elif access == "no" and _known_multi(roles) and "externalAI" not in roles:
        facts["SUP-EXT"] = "No"
    elif _known_multi(roles) and not supplier:
        facts["SUP-EXT"] = "No"
    elif supplier and "F2" in shown and not access:
        pass

    c1 = _list(answers.get("C1"))
    c5 = answers.get("C5")
    if "unknown" in c1 or c5 == "unknown" or "unknown" in c4:
        facts["DEC-CONSEQ"] = "Not sure"
    if _known_multi(c4):
        facts["DEC-MONEY"] = _yes_no("money" in c4)
        if "essential" in c4:
            # Capture rule: essential-service or credit decision needs reviewer confirmation.
            facts["DEC-ESS"] = "Not sure"
        else:
            facts["DEC-ESS"] = "No"
    elif "unknown" in c4:
        facts["DEC-MONEY"] = "Not sure"
        facts["DEC-ESS"] = "Not sure"

    if "unknown" in c1 or c5 == "unknown" or "unknown" in c4:
        facts["DEC-CONSEQ"] = "Not sure"
    elif (
        "decide" in c1
        or "money" in c4
        or "essential" in c4
        or c5 in ("approval", "autonomous")
    ):
        facts["DEC-CONSEQ"] = "Yes"
    elif c1 == ["draft"] and c5 == "draft" and c4 == ["internal"]:
        facts["DEC-CONSEQ"] = "No"
    elif c5 not in (None,) and _known_multi(c1) and _known_multi(c4):
        facts.setdefault("DEC-CONSEQ", "Not sure")

    if c5 == "autonomous" and facts.get("DEC-CONSEQ") == "Yes":
        facts["DEC-AUTO"] = "Yes"
    elif c5 in ("draft", "advice", "approval"):
        facts["DEC-AUTO"] = "No"
    elif c5 == "unknown":
        facts["DEC-AUTO"] = "Not sure"

    f5 = answers.get("F5")
    if "F5" in shown:
        if f5 == "prior":
            facts["DEC-HUM"] = "Yes"
            facts["DEC-PRIOR"] = "Yes"
        elif f5 == "later":
            facts["DEC-HUM"] = "Yes"
            facts["DEC-PRIOR"] = "No"
        elif f5 == "none":
            facts["DEC-HUM"] = "No"
            facts["DEC-PRIOR"] = "No"
        elif f5 == "unknown":
            facts["DEC-HUM"] = "Not sure"
            facts["DEC-PRIOR"] = "Not sure"

    f6 = _list(answers.get("F6"))
    action_absent = "act" not in c1 and c5 in ("draft", "advice") and "unknown" not in c1 and c5 != "unknown"
    if "F6" in shown and _known_multi(f6):
        if "none" in f6:
            facts["ACT-PAY"] = "No"
            facts["ACT-PRIV"] = "No"
        else:
            facts["ACT-PAY"] = _yes_no("pay" in f6)
            facts["ACT-PRIV"] = _yes_no("privileged" in f6)
        consequential = any(v in f6 for v in ("pay", "privileged", "system"))
        c3 = answers.get("C3")
        if c3 == "unknown":
            facts["ACT-BROAD"] = "Not sure"
        elif consequential and c3 in ("broad", "customers", "public"):
            facts["ACT-BROAD"] = "Yes"
        elif not consequential or c3 == "named":
            facts["ACT-BROAD"] = "No"
        else:
            facts["ACT-BROAD"] = "Not sure"
    elif "F6" in shown and "unknown" in f6:
        facts["ACT-PAY"] = "Not sure"
        facts["ACT-PRIV"] = "Not sure"
        facts["ACT-BROAD"] = "Not sure"
    elif action_absent:
        facts["ACT-PAY"] = "No"
        facts["ACT-PRIV"] = "No"
        facts["ACT-BROAD"] = "No"

    c8 = answers.get("C8")
    if c8 == "yes":
        facts["LAW-BAR"] = "Yes"
    elif c8 == "no":
        facts["LAW-BAR"] = "No"
    elif c8 == "unknown":
        facts["LAW-BAR"] = "Not sure"

    screening = derive_screening(answers)["screening"]
    # V3 Data screening is relevance of information, not only sensitive data.
    if "unknown" in c2 or not c2:
        data_relevant = "Not sure" if "unknown" in c2 or not c2 else screening["data"]
        if not c2:
            data_relevant = ""
        elif "unknown" in c2:
            data_relevant = "Not sure"
    else:
        data_relevant = "Yes"

    return {
        "answers": answers,
        "visibleFollowups": visible,
        "facts": {key: value for key, value in facts.items() if value},
        "screening": {
            "data": data_relevant if data_relevant else screening["data"],
            "decision": screening["decision"],
            "action": screening["action"],
        },
        "scoresInferred": False,
    }


def assemble_v3_assessment(
    *,
    answers: dict[str, Any] | None = None,
    assessment: dict[str, Any] | None = None,
    screening: dict[str, Any] | None = None,
    facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combine Step 3 facts with specialist V3 ratings. Ratings are never inferred."""
    mapped = map_step3_to_v3_facts(answers) if answers else None
    payload = dict(assessment or {})
    merged_facts = dict((mapped or {}).get("facts") or {})
    merged_facts.update(facts or {})
    merged_facts.update(payload.get("facts") or {})
    merged_screening = dict((mapped or {}).get("screening") or {})
    if screening:
        merged_screening.update({k: v for k, v in screening.items() if v})
    if payload.get("screening"):
        merged_screening.update(payload["screening"])
    payload["facts"] = merged_facts
    payload["screening"] = merged_screening
    if mapped:
        payload["step3Answers"] = mapped["answers"]
        payload["visibleFollowups"] = mapped["visibleFollowups"]
    return payload
