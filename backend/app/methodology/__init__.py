"""Official AIRA-DDA-3.0 methodology package.

Deterministic scoring lives here. The LLM must not invent or override scores.
"""

from app.methodology.engine import (
    calculate_assessment,
    calculate_risk,
    factor_schema,
    risk_level,
)
from app.methodology.v3_engine import METHODOLOGY_VERSION, calculate_v3, factor_schema_v3, get_weight_profile
from app.methodology.governance import get_governance_requirements, get_risk_tier, risk_statement
from app.methodology.indicative import assess_indicative, calculate_risk_v2
from app.methodology.risk_profile import INDICATIVE_VERSION, question_bank

__all__ = [
    "INDICATIVE_VERSION",
    "METHODOLOGY_VERSION",
    "assess_indicative",
    "calculate_assessment",
    "calculate_risk",
    "calculate_risk_v2",
    "calculate_v3",
    "factor_schema",
    "factor_schema_v3",
    "get_governance_requirements",
    "get_risk_tier",
    "get_weight_profile",
    "question_bank",
    "risk_level",
    "risk_statement",
]
