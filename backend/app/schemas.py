import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LoginIn(BaseModel):
    email: str
    password: str


class ConfirmedClarification(BaseModel):
    question: str = Field(max_length=1500)
    answer: str = Field(max_length=1500)


class UseCaseConfirmation(BaseModel):
    original_description: str = Field(
        min_length=1, max_length=8000
    )
    clarifications: list[ConfirmedClarification] = Field(
        default_factory=list, max_length=20
    )


class SessionCreate(BaseModel):
    description: str = Field(min_length=15, max_length=8000)
    confirmation: UseCaseConfirmation | None = None


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


class RagAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    mode: str = "hybrid"


class ConfirmIn(BaseModel):
    slotIds: list[str] | None = None


class AnswerIn(BaseModel):
    slotId: str
    value: Any


class ScreeningIn(BaseModel):
    data: str
    decision: str
    action: str


class AiSystemIn(BaseModel):
    name: str
    businessOwner: str
    businessUnit: str
    summary: str = ""
    description: str = ""


class SubmissionIn(BaseModel):
    """Payload posted by the approval portal."""

    model_config = ConfigDict(extra="allow")

    referenceId: str | None = None
    submittedAt: str | None = None
    category: str
    screening: ScreeningIn
    aiSystem: AiSystemIn
    conditionalInformation: dict = Field(default_factory=dict)
    provenance: dict = Field(default_factory=dict)
    intake: dict = Field(default_factory=dict)
    governance: dict = Field(default_factory=dict)
    riskProfile: dict = Field(default_factory=dict)


class TriageIn(BaseModel):
    sensitive: str = "No"
    decision: str = "No"
    action: str = "No"


class ScreeningBoolIn(BaseModel):
    data: bool = False
    decision: bool = False
    action: bool = False


class HumanReviewIn(BaseModel):
    status: Literal["APPROVED", "DRAFT", "REJECTED", "PENDING"] = "PENDING"
    reviewedBy: str = ""
    comments: str = ""


class CalculateIn(BaseModel):
    """Legacy calculator input (Yes/No triage). Prefer OfficialCalculateIn."""

    triage: TriageIn
    scores: dict


class OfficialCalculateIn(BaseModel):
    """Official AIRA-DDA-3.0 assessment calculation request.

    The LLM must not invent this result. Ratings should be human-confirmed.
    """

    model_config = ConfigDict(extra="allow")

    screening: dict = Field(default_factory=dict)
    scores: dict = Field(default_factory=dict)
    impact: dict = Field(default_factory=dict)
    likelihood: dict = Field(default_factory=dict)
    controls: dict = Field(default_factory=dict)
    facts: dict = Field(default_factory=dict)
    scenarios: list | dict = Field(default_factory=list)
    attestation: str = ""
    scenariosReviewed: str = ""
    answers: dict[str, Any] = Field(default_factory=dict)
    provenance: dict = Field(default_factory=dict)
    humanReview: HumanReviewIn = Field(default_factory=HumanReviewIn)
    context: dict = Field(default_factory=dict)
    mandatoryRequirements: dict = Field(default_factory=dict)
    enforceHumanApproval: bool = True


class AssessmentIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    scores: dict = Field(default_factory=dict)
    notes: str = ""
    provenance: dict = Field(default_factory=dict)
    humanReview: HumanReviewIn = Field(default_factory=lambda: HumanReviewIn(status="APPROVED"))
    context: dict = Field(default_factory=dict)
    mandatoryRequirements: dict = Field(default_factory=dict)
    impact: dict = Field(default_factory=dict)
    likelihood: dict = Field(default_factory=dict)
    controls: dict = Field(default_factory=dict)
    facts: dict = Field(default_factory=dict)
    scenarios: list | dict = Field(default_factory=list)
    attestation: str = ""
    scenariosReviewed: str = ""
    answers: dict[str, Any] = Field(default_factory=dict)
    screening: dict = Field(default_factory=dict)


class DecisionIn(BaseModel):
    outcome: Literal["approved", "approved_with_conditions", "rejected", "needs_information"]
    conditions: str = ""
    notes: str = ""
    # ServiceNow RITM number written back with the final RAIO decision.
    serviceNowTicket: str = Field(default="", max_length=64)

    @model_validator(mode="after")
    def conditions_required(self):
        if self.outcome == "approved_with_conditions" and not self.conditions.strip():
            raise ValueError("Conditions are required when approving with conditions.")
        ticket = self.serviceNowTicket.strip()
        self.serviceNowTicket = ticket
        if ticket and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}", ticket):
            raise ValueError("serviceNowTicket must look like a ServiceNow RITM number.")
        return self


class MailTestIn(BaseModel):
    to: str = Field(min_length=3, max_length=255)


class AdaptiveEvaluateIn(BaseModel):
    """Evaluate adaptive C1–C8 / F1–F9 answers (facts only — no residual score)."""

    answers: dict[str, Any] = Field(default_factory=dict)


class IndicativeIn(BaseModel):
    """Step 3 screening answers plus optional V3.1 ratings.

    Residual score is returned only when the V3.1 readiness rules are complete.
    """

    model_config = ConfigDict(extra="allow")

    answers: dict[str, Any] = Field(default_factory=dict)
    adaptiveAnswers: dict[str, Any] = Field(default_factory=dict)
    assessment: dict[str, Any] = Field(default_factory=dict)
    screening: dict[str, Any] = Field(default_factory=dict)
    facts: dict[str, Any] = Field(default_factory=dict)
    riskProfile: dict = Field(default_factory=dict)
    notSureYet: list[str] = Field(default_factory=list)
