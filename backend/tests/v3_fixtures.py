"""Complete AIRA-DDA-3.0 inputs used by backend tests. Ratings are explicit."""


def rated(value: int, source: str = "RAIO review", rationale: str = "Rated against the V3.1 scale.") -> dict:
    return {"rating": value, "source": source, "rationale": rationale}


def complete_assessment(*, impact: int = 1, likelihood: int = 1, control: int = 1) -> dict:
    facts = {
        "CH-PUB": "No",
        "SUP-OPS": "No",
        "DAT-PII": "No",
        "DAT-FIN": "No",
        "DAT-SEC": "No",
        "DAT-SEN": "No",
        "DAT-CTI": "No",
        "SOV-XB": "No",
        "ENV-UN": "No",
        "SUP-EXT": "No",
        "DEC-CONSEQ": "No",
        "DEC-MONEY": "No",
        "DEC-ESS": "No",
        "DEC-AUTO": "No",
        "DEC-HUM": "No",
        "DEC-PRIOR": "No",
        "ACT-PAY": "No",
        "ACT-BROAD": "No",
        "ACT-PRIV": "No",
        "LAW-BAR": "No",
    }
    return {
        "screening": {"data": "No", "decision": "No", "action": "No"},
        "facts": facts,
        "impact": {f"I{i:02d}": rated(impact) for i in range(1, 26)},
        "likelihood": {f"L{i:02d}": rated(likelihood) for i in range(1, 11)},
        "controls": {
            f"C{i:02d}": {
                "declared": control,
                "status": "Implemented & self-tested",
                "basis": "Requester self-test record",
                "owner": "Business owner",
            }
            for i in range(1, 6)
        },
        "attestation": "Yes",
        "scenariosReviewed": "Yes",
        "scenarios": [{"id": "SC-01", "material": "No"}],
    }


SIMPLE_STEP3 = {
    "C1": ["draft"],
    "C2": ["public"],
    "C3": "named",
    "C4": ["internal"],
    "C5": "draft",
    "C6": {"roles": ["internalBuild", "internalHost"], "location": "pakistan"},
    "C7": "minor",
    "C8": "no",
}
