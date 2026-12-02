"""Adaptive Step-3 intake (C1–C8 + conditional F1–F9).

Questions gather facts for AIRA V3.1 / AIRA-DDA-3.0. They do not invent residual
risk scores. Hidden, skipped, or \"Not sure\" answers stay unresolved.
"""

from app.adaptive.engine import (
    ADAPTIVE_QUESTIONNAIRE_VERSION,
    derive_screening,
    evaluate_answers,
    followup_ids,
    load_question_bank,
    quality_flags,
    review_signals,
)

__all__ = [
    "ADAPTIVE_QUESTIONNAIRE_VERSION",
    "derive_screening",
    "evaluate_answers",
    "followup_ids",
    "load_question_bank",
    "quality_flags",
    "review_signals",
]
