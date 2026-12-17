
"""API endpoint for AIMS semantic definition validation.

This endpoint checks the meaning of a use-case description before
the normal intake begins.

It does not save intake sessions, approve projects, assign risk,
or modify existing user records.
"""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api import current_user
from app.config import get_settings
from app.models import User
from app.services.gatekeeper import validate_definition
from app.services.gatekeeper_state import (
    signing_available,
    issue_state,
    verify_state,
)


router = APIRouter(
    prefix="/gatekeeper",
    tags=["Semantic Gatekeeper"],
)


class ClarificationIn(BaseModel):
    """One question-and-answer pair from Syra's mini-chat."""

    question: str = Field(
        default="",
        max_length=1500,
    )

    answer: str = Field(
        default="",
        max_length=1500,
    )


class PreviousGatekeeperState(BaseModel):
    token: str = Field(max_length=4096)
    fields: dict[str, "GatekeeperFieldOut"]


class GatekeeperValidateIn(BaseModel):
    """Description and previously collected clarifications."""

    description: str = Field(
        min_length=1,
        max_length=8000,
    )

    answers: list[ClarificationIn] = Field(
        default_factory=list,
        max_length=20,
    )

    previous_state: PreviousGatekeeperState | None = None


class GatekeeperFieldOut(BaseModel):
    status: Literal[
        "complete",
        "needs_clarification",
    ]

    value: str = ""
    evidence: str = ""
    question: str = ""


class GatekeeperValidateOut(BaseModel):
    """Stable response contract for the frontend."""

    status: Literal[
        "complete",
        "needs_clarification",
        "unavailable",
    ]

    validated: bool
    retryable: bool
    complete: bool

    fields: dict[str, GatekeeperFieldOut]

    missing: list[str]
    nextQuestion: str
    message: str
    errorCode: str | None = None
    validationState: str | None = None
    consolidated_description: str | None = None


PreviousGatekeeperState.model_rebuild()
GatekeeperValidateIn.model_rebuild()


@router.post(
    "/validate",
    response_model=GatekeeperValidateOut,
)
def validate_gatekeeper(
    body: GatekeeperValidateIn,
    _user: User = Depends(current_user),
):
    """Validate the three mandatory use-case description elements.

    The original description and answers are supplied by the caller.

    A model outage produces an explicit unavailable response,
    never a successful validation.

    This endpoint is read-only: it does not persist or modify
    the description, answers, or any existing intake session.
    """

    answers = [
        {
            "question": item.question,
            "answer": item.answer,
        }
        for item in body.answers
    ]

    options = {}

    user_id = _user.id

    # Use previous state only after cryptographic verification.
    if body.previous_state is not None and signing_available():
        previous_fields = {
            name: field.model_dump()
            for name, field in body.previous_state.fields.items()
        }

        count = verify_state(
            body.previous_state.token,
            user_id,
            body.description,
            answers,
            previous_fields,
        )

        if (
            count is not None
            and count < len(answers)
            and set(previous_fields) == {
                "data", "decisions", "actions"
            }
        ):
            options = {
                "previous_result": {
                    "validated": True,
                    "fields": previous_fields,
                },
                "previous_answer_count": count,
            }

    result = validate_definition(
        description=body.description,
        answers=answers,
        settings=get_settings(),
        **options,
    )

    # Never issue trusted state for a failed validation.
    result["validationState"] = None

    if (
        result.get("validated") is True
        and result.get("status") in (
            "complete", "needs_clarification"
        )
        and signing_available()
    ):
        try:
            result["validationState"] = issue_state(
                user_id,
                body.description,
                answers,
                result["fields"],
            )
        except (ValueError, TypeError, KeyError):
            # Signing failure must not block normal validation.
            result["validationState"] = None

    return result


# Independent description generation endpoint.
from fastapi import HTTPException
import httpx

from app.services.use_case_consolidation import (
    consolidate_description,
)


class GatekeeperConsolidateOut(BaseModel):
    description: str


@router.post(
    "/consolidate",
    response_model=GatekeeperConsolidateOut,
)
def consolidate_gatekeeper(
    body: GatekeeperValidateIn,
    _user: User = Depends(current_user),
):

    answers = [
        item.model_dump()
        for item in body.answers
    ]

    settings = get_settings()
    fields = None

    # Reuse completed validation without another
    # semantic inference call when state is trusted.
    if body.previous_state is not None and signing_available():

        previous_fields = {
            name: field.model_dump()
            for name, field
            in body.previous_state.fields.items()
        }

        count = verify_state(
            body.previous_state.token,
            _user.id,
            body.description,
            answers,
            previous_fields,
        )

        if (
            count is not None
            and count == len(answers)
            and set(previous_fields) == {
                "data", "decisions", "actions"
            }
            and all(
                field.get("status") == "complete"
                for field in previous_fields.values()
            )
        ):
            fields = previous_fields

    # Never trust unsigned or modified client fields.
    # Fall back to normal validation if necessary.
    if fields is None:

        result = validate_definition(
            description=body.description,
            answers=answers,
            settings=settings,
        )

        if result.get("validated") is not True:
            raise HTTPException(
                status_code=503,
                detail="Validation unavailable. Please retry.",
            )

        fields = result.get("fields") or {}

        if (
            result.get("status") != "complete"
            or result.get("complete") is not True
            or set(fields) != {
                "data", "decisions", "actions"
            }
            or any(
                field.get("status") != "complete"
                for field in fields.values()
            )
        ):
            raise HTTPException(
                status_code=409,
                detail="Complete the missing details first.",
            )

    try:
        description = consolidate_description(
            description=body.description,
            answers=answers,
            fields=fields,
            settings=settings,
        )

    except (
        httpx.HTTPError,
        RuntimeError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Description generation is temporarily "
                "unavailable. Please retry."
            ),
        )

    return GatekeeperConsolidateOut(
        description=description,
    )
