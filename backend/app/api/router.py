from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api import COOKIE_NAME, admin_user, current_user, extract_session_token, reviewer
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas import (
    AdaptiveEvaluateIn,
    AnswerIn,
    AssessmentIn,
    CalculateIn,
    ConfirmIn,
    DecisionIn,
    LoginIn,
    MailTestIn,
    MessageIn,
    IndicativeIn,
    OfficialCalculateIn,
    RagAskIn,
    SessionCreate,
    SubmissionIn,
    TriageIn,
)
from app.adaptive.engine import evaluate_answers, load_question_bank
from app.security import create_token, revoke_token, verify_password
from app.services.intake_flow import (
    IntakeError,
    add_message,
    answer_slot,
    build_user_memory,
    confirm_slots,
    create_session,
    examples,
    extract_description,
    get_owned,
    iter_create_session_progress,
    list_sessions_for,
    reset_slot,
    view_session,
)
from app.services.oidc import (
    OidcError,
    build_authorize_url,
    create_oidc_state,
    exchange_code,
    issue_session_token,
    upsert_oidc_user,
    user_roles,
    verify_oidc_state,
)
from app.services.report_pdf import build_final_approval_pdf
from app.services.submissions import (
    SubmissionError,
    get_visible,
    list_for,
    list_row,
    preview_duplicate,
    public_submission,
    save_assessment,
    save_decision,
    submit_portal,
    submit_state,
)
from app.adaptive.v3_facts import assemble_v3_assessment
from app.methodology.v3_engine import (
    METHODOLOGY_VERSION,
    calculate_v3,
    factor_schema_v3,
    get_weight_profile,
)
from app.methodology.provenance import ProvenanceError

router = APIRouter()
_bearer_optional = HTTPBearer(auto_error=False)


def _user_out(user: User) -> dict:
    roles = user_roles(user)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "businessUnit": user.business_unit,
        "role": user.role,
        "roles": roles,
    }


def _request_is_https(request: Request | None) -> bool:
    """Cookie Secure must match the browser URL scheme, not the Entra redirect host.

    Localhost uses http:// while ENTRA_REDIRECT_URI is often https://aims...;
    marking the session cookie Secure in that case makes the browser drop it,
    so every refresh looks logged out.
    """
    if request is None:
        settings = get_settings()
        return settings.entra_redirect_uri.startswith("https://")
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http")
    return proto.split(",")[0].strip().lower() == "https"


def _set_session_cookie(response: Response, token: str, request: Request | None = None) -> None:
    settings = get_settings()
    secure = _request_is_https(request)
    # VULN-003: SameSite=Strict keeps session cookies off cross-site requests (logout CSRF).
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="strict",
        secure=secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )


def _allowed_request_origins(request: Request) -> set[str]:
    settings = get_settings()
    allowed = {origin.rstrip("/") for origin in settings.cors_origin_list}
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if host:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http")
        proto = proto.split(",")[0].strip().lower()
        allowed.add(f"{proto}://{host.split(',')[0].strip()}".rstrip("/"))
    return allowed


def _origin_allowed(request: Request) -> bool:
    """Reject cross-site state-changing auth calls (logout CSRF defense in depth)."""
    allowed = _allowed_request_origins(request)
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin:
        return origin in allowed
    referer = (request.headers.get("referer") or "").strip()
    if not referer:
        # Same-origin API clients may omit both; allow only when Host matches.
        return True
    parsed = urlparse(referer)
    if not parsed.scheme or not parsed.netloc:
        return False
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/") in allowed


def _raise_intake(exc: IntakeError):
    raise HTTPException(status_code=exc.status_code, detail={"message": exc.message})


def _raise_submission(exc: SubmissionError):
    raise HTTPException(status_code=exc.status_code, detail={"message": exc.message, **exc.extra})


@router.post("/auth/login")
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    from sqlalchemy import func, select

    identifier = (body.email or "").strip()
    if not identifier:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    if "@" in identifier:
        user = db.scalar(select(User).where(User.email == identifier.lower()))
    else:
        # Allow username login (e.g. Admin) as well as email.
        user = db.scalar(select(User).where(func.lower(User.name) == identifier.lower()))
        if user is None:
            user = db.scalar(select(User).where(User.email == identifier.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    token = create_token(user.id)
    _set_session_cookie(response, token, request)
    return {"accessToken": token, "tokenType": "bearer", "user": _user_out(user)}


@router.get("/auth/oidc/config")
def oidc_config():
    settings = get_settings()
    return {
        "enabled": settings.entra_configured,
        "loginPath": "/api/v1/auth/oidc/login",
        "provider": "microsoft-entra-id",
        "roles": sorted(settings.entra_allowed_role_set),
    }


@router.get("/auth/oidc/login")
def oidc_login():
    settings = get_settings()
    try:
        state = create_oidc_state(settings)
        url = build_authorize_url(settings, state)
    except OidcError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/oidc/callback")
def oidc_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = Query(default=None, alias="error_description"),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    portal = "/"
    if error:
        detail = quote(error_description or error, safe="")
        return RedirectResponse(url=f"{portal}?sso=error&detail={detail}", status_code=302)
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OIDC code or state.")
    try:
        verify_oidc_state(settings, state)
        profile = exchange_code(settings, code)
        user = upsert_oidc_user(db, profile)
        token = issue_session_token(user)
    except OidcError as exc:
        return RedirectResponse(
            url=f"{portal}?sso=error&detail={quote(exc.message, safe='')}",
            status_code=302,
        )
    response = RedirectResponse(url=f"{portal}?sso=ok", status_code=302)
    # Entra callback is always the public https redirect URI in prod.
    _set_session_cookie(response, token)
    # Also expose token in a short-lived cookie readable by the SPA bootstrap.
    response.set_cookie(
        "aira_access_token",
        token,
        httponly=False,
        samesite="strict",
        secure=settings.entra_redirect_uri.startswith("https://"),
        max_age=120,
        path="/",
    )
    return response


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return _user_out(user)


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_optional),
):
    """Revoke the session server-side and clear browser cookies."""
    if not _origin_allowed(request):
        raise HTTPException(status_code=403, detail="Cross-site logout is not allowed.")
    token = extract_session_token(request, credentials)
    if token:
        # VULN-001: invalidate JWT so replay after logout fails.
        revoke_token(db, token)
    response.delete_cookie(COOKIE_NAME, path="/")
    response.delete_cookie("aira_access_token", path="/")
    return {"ok": True}


@router.get("/intake/examples")
def intake_examples(_user: User = Depends(current_user)):
    return {"examples": examples()}


@router.post("/intake/extract")
def extract_fields(body: SessionCreate, user: User = Depends(current_user)):
    """Fill intake slots from a free-text description using the configured LLM."""
    from app.sanitize import sanitize_plain_text

    try:
        return extract_description(sanitize_plain_text(body.description), get_settings())
    except IntakeError as exc:
        _raise_intake(exc)


@router.get("/intake/sessions")
def list_sessions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """List this user's saved intake chats (full transcripts live on each session)."""
    return {"sessions": list_sessions_for(db, user)}


@router.get("/intake/memory")
def intake_memory(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Prior sessions + submissions SYRA can reuse when the user refers to past data."""
    return build_user_memory(db, user)


@router.post("/intake/sessions", status_code=201)
def open_session(body: SessionCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        if body.confirmation is not None:
            draft = create_session(
                db,
                user,
                body.description,
                get_settings(),
                confirmation=body.confirmation.model_dump(),
            )
        else:
            draft = create_session(
                db, user, body.description, get_settings()
            )
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/stream")
def open_session_stream(
    body: SessionCreate,
    user: User = Depends(current_user),
):
    """Progressive create: keyword fills first, then LLM fields one-by-one (NDJSON)."""
    import json

    from app.db import SessionLocal

    settings = get_settings()
    description = body.description
    user_id = user.id

    def generate():
        db = SessionLocal()
        try:
            row = db.get(User, user_id)
            if row is None:
                yield json.dumps({"type": "error", "message": "User not found."}, ensure_ascii=False) + "\n"
                return
            for chunk in iter_create_session_progress(db, row, description, settings):
                yield chunk
        except IntakeError as exc:
            yield json.dumps({"type": "error", "message": exc.message}, ensure_ascii=False) + "\n"
        except Exception as exc:  # noqa: BLE001 — surface stream failures to the UI
            yield json.dumps({"type": "error", "message": str(exc) or "Session create failed."}, ensure_ascii=False) + "\n"
        finally:
            db.close()

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/intake/sessions/{session_id}")
def read_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/{session_id}/confirm")
def confirm(session_id: str, body: ConfirmIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
        draft = confirm_slots(db, draft, body.slotIds)
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/{session_id}/answers")
def answer(session_id: str, body: AnswerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
        draft = answer_slot(db, draft, body.slotId, body.value)
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/{session_id}/messages")
def message(session_id: str, body: MessageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
        draft = add_message(db, draft, body.text, get_settings())
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/{session_id}/slots/{slot_id}/clear")
def clear_slot(session_id: str, slot_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
        draft = reset_slot(db, draft, slot_id)
    except IntakeError as exc:
        _raise_intake(exc)
    return view_session(draft)


@router.post("/intake/sessions/{session_id}/duplicate-check")
def duplicate_check(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
    except IntakeError as exc:
        _raise_intake(exc)
    match = preview_duplicate(db, draft.state, draft.description, get_settings())
    return {"match": match, "blocked": bool(match and match["blocked"])}


@router.post("/intake/sessions/{session_id}/submit", status_code=201)
def submit_intake(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        draft = get_owned(db, user, session_id)
        if draft.status != "active":
            raise IntakeError("This request has already been submitted.", 409)
        view = view_session(draft)
        if not view["readyToSubmit"]:
            raise IntakeError("Confirm the remaining answers before submitting.", 422)
        row = submit_state(db, user, draft.state, draft.description, get_settings(), None, "conversational")
    except IntakeError as exc:
        _raise_intake(exc)
    except SubmissionError as exc:
        _raise_submission(exc)
    match = getattr(row, "duplicate_check", None)
    draft.status = "submitted"
    draft.submission_reference = row.reference_id
    db.commit()
    return public_submission(get_visible(db, user, row.reference_id), match)


@router.post("/rag/ask")
def rag_ask(body: RagAskIn, user: User = Depends(current_user)):
    """SYRA support-agent knowledge ask (corporate aira_rag when RAG_ENGINE=aira)."""
    settings = get_settings()
    if not (settings.feature_rag_enabled and settings.rag_enabled):
        raise HTTPException(status_code=404, detail="RAG is not enabled.")
    from app.rag.service import answer_question

    result = answer_question(body.question, settings)
    return {
        "answer": result.get("answer"),
        "sources": result.get("sources") or [],
        "grounded": bool(result.get("grounded")),
        "mode": result.get("mode"),
        "engine": result.get("engine") or settings.rag_engine,
        "timing": result.get("timing"),
    }


@router.post("/submissions", status_code=201)
def submit_from_portal(body: SubmissionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        row = submit_portal(db, user, body, get_settings())
    except SubmissionError as exc:
        _raise_submission(exc)
    match = getattr(row, "duplicate_check", None)
    return public_submission(get_visible(db, user, row.reference_id), match)


@router.get("/submissions")
def list_submissions(
    status: str | None = None,
    category: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = list_for(db, user, status, category)
    return {"requests": [list_row(row) for row in rows]}


@router.get("/submissions/{reference_id}")
def read_submission(reference_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        row = get_visible(db, user, reference_id)
    except SubmissionError as exc:
        _raise_submission(exc)
    return public_submission(row)


@router.get("/submissions/{reference_id}/report.pdf")
def download_report_pdf(
    reference_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Direct Final Approval Report PDF for ServiceNow / RAIO integrations."""
    try:
        row = get_visible(db, user, reference_id)
    except SubmissionError as exc:
        _raise_submission(exc)
    if row.assessment is None:
        raise HTTPException(
            status_code=422,
            detail="Score the request before downloading the final approval report.",
        )
    pdf_bytes, filename = build_final_approval_pdf(row)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/submissions/{reference_id}/assessment")
def assess(
    reference_id: str,
    body: AssessmentIn,
    user: User = Depends(reviewer),
    db: Session = Depends(get_db),
):
    try:
        row = get_visible(db, user, reference_id)
        scores = dict(body.scores or {})
        extra = body.model_extra or {}
        for key in (
            "impact",
            "likelihood",
            "controls",
            "facts",
            "scenarios",
            "attestation",
            "scenariosReviewed",
            "answers",
            "screening",
        ):
            value = getattr(body, key, None) or extra.get(key)
            if value and key not in scores:
                scores[key] = value
        save_assessment(
            db,
            user,
            row,
            scores,
            body.notes,
            provenance=body.provenance,
            human_review=body.humanReview.model_dump(),
            context=body.context,
            mandatory_requirements=body.mandatoryRequirements,
        )
        row = get_visible(db, user, reference_id)
    except SubmissionError as exc:
        _raise_submission(exc)
    return public_submission(row)


@router.post("/submissions/{reference_id}/decision")
def decide(
    reference_id: str,
    body: DecisionIn,
    user: User = Depends(reviewer),
    db: Session = Depends(get_db),
):
    try:
        row = get_visible(db, user, reference_id)
        save_decision(
            db,
            user,
            row,
            body.outcome,
            body.conditions,
            body.notes,
            get_settings(),
            service_now_ticket=body.serviceNowTicket,
        )
        row = get_visible(db, user, reference_id)
    except SubmissionError as exc:
        _raise_submission(exc)
    return public_submission(row)


@router.get("/mail/status")
def mail_status_endpoint(_user: User = Depends(reviewer)):
    from app.mail.service import mail_status

    return mail_status(get_settings())


@router.post("/mail/test")
def mail_test(body: MailTestIn, _user: User = Depends(reviewer)):
    """Send a short Outlook/Graph connectivity check to one address."""
    from app.services.emailer import probe_mail

    return probe_mail(get_settings(), body.to.strip())


def _step3_answers(body) -> dict:
    answers = dict(getattr(body, "answers", None) or {})
    adaptive = getattr(body, "adaptiveAnswers", None) or {}
    if isinstance(adaptive, dict) and adaptive.get("answers"):
        answers = dict(adaptive.get("answers") or answers)
    elif isinstance(adaptive, dict) and adaptive and not answers:
        answers = dict(adaptive)
    extra = getattr(body, "model_extra", None) or {}
    questionnaire = extra.get("adaptiveQuestionnaire") or {}
    if isinstance(questionnaire, dict) and questionnaire.get("answers"):
        answers = dict(questionnaire.get("answers") or answers)
    return answers


def _v3_payload_from_body(body) -> dict:
    scores = dict(getattr(body, "scores", None) or {})
    assessment = dict(getattr(body, "assessment", None) or {})
    payload = {**scores, **assessment}
    for key in (
        "impact",
        "likelihood",
        "controls",
        "facts",
        "scenarios",
        "attestation",
        "scenariosReviewed",
        "screening",
    ):
        value = getattr(body, key, None)
        if value:
            payload[key] = value
    extra = getattr(body, "model_extra", None) or {}
    if extra.get("v3Assessment"):
        payload.update(extra.get("v3Assessment") or {})
    return assemble_v3_assessment(
        answers=_step3_answers(body),
        assessment=payload,
        screening=getattr(body, "screening", None) or payload.get("screening"),
        facts=getattr(body, "facts", None) or payload.get("facts"),
    )


@router.get("/methodology")
def methodology(_user: User = Depends(current_user)):
    schema = factor_schema_v3()
    schema["screeningQuestionnaire"] = load_question_bank()
    return schema


@router.get("/methodology/risk-profile")
def methodology_risk_profile(_user: User = Depends(current_user)):
    """Step 3 V1.1 is the screening questionnaire. Ratings are not inferred from it."""
    bank = load_question_bank()
    return {
        "questionnaireVersion": bank.get("version"),
        "methodologyVersion": METHODOLOGY_VERSION,
        "questions": bank.get("questions") or [],
        "scoringRule": "Step 3 captures facts only. V3.1 ratings stay specialist-entered.",
    }


@router.post("/methodology/indicative")
def methodology_indicative(body: IndicativeIn, _user: User = Depends(current_user)):
    """Preview Step 3 facts and, only when complete, the V3.1 residual score."""
    answers = _step3_answers(body)
    if not answers and not (body.assessment or body.riskProfile):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Step 3 V1.1 answers are required. Risk-profile cards are not the screening authority.",
            },
        )
    if body.riskProfile and not answers and not body.assessment:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Use Step 3 V1.1 answers. The rp_* risk profile is not a scoring source.",
            },
        )
    payload = _v3_payload_from_body(body)
    evaluated = evaluate_answers(answers) if answers else None
    result = calculate_v3(payload)
    preview = {
        "methodologyVersion": METHODOLOGY_VERSION,
        "questionnaireVersion": "AIRA-Step3-V1.1",
        "complete": result.get("complete"),
        "readiness": result.get("readiness"),
        "screening": result.get("screening"),
        "facts": result.get("facts"),
        "specialistGates": result.get("specialistGates"),
        "step3": evaluated,
        "scoresCalculated": result.get("scoresCalculated"),
        "message": result.get("message"),
    }
    if result.get("complete"):
        preview["indicativeRisk"] = {
            "residualRiskScore": result["residualRiskScore"],
            "inherentRiskScore": result["inherentRiskScore"],
            "finalSeverity": (result.get("residualRiskGovernance") or {}).get("severity"),
            "tier": (result.get("residualRiskGovernance") or {}).get("tier"),
            "approval": (result.get("residualRiskGovernance") or {}).get("approval"),
            "methodologyVersion": METHODOLOGY_VERSION,
            "indicative": True,
        }
        preview["assessment"] = result
    return preview


@router.post("/methodology/weights")
def weights(body: TriageIn, _user: User = Depends(current_user)):
    screening = {
        "data": body.sensitive,
        "decision": body.decision,
        "action": body.action,
    }
    profile = get_weight_profile(screening)
    profile["legacyUnused"] = False
    return profile


@router.post("/methodology/calculate")
def calculate(body: CalculateIn, _user: User = Depends(reviewer)):
    """V3.1 calculator. Prefer /methodology/assess for the official pipeline."""
    payload = assemble_v3_assessment(assessment={"scores": body.scores, **(body.scores or {})})
    if body.triage:
        payload["screening"] = {
            "data": body.triage.sensitive,
            "decision": body.triage.decision,
            "action": body.triage.action,
        }
    result = calculate_v3(payload)
    if not result.get("complete"):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "V3.1 assessment inputs are incomplete.",
                "readiness": result.get("readiness"),
                "openIssues": result.get("openIssues"),
            },
        )
    return result


@router.post("/methodology/assess")
def assess_official(body: OfficialCalculateIn, _user: User = Depends(reviewer)):
    """Official deterministic AIRA-DDA-3.0 calculation. LLM output is never the score."""
    if body.enforceHumanApproval:
        try:
            from app.methodology.provenance import require_human_approval

            require_human_approval(body.humanReview.model_dump())
        except ProvenanceError as exc:
            raise HTTPException(
                status_code=422,
                detail={"message": exc.message, "rejected": exc.rejected},
            ) from exc
    result = calculate_v3(_v3_payload_from_body(body))
    if not result.get("complete"):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Assessment inputs are incomplete or invalid.",
                "readiness": result.get("readiness"),
                "errors": result.get("openIssues"),
            },
        )
    return result


@router.get("/adaptive/questions")
def adaptive_questions(_user: User = Depends(current_user)):
    """Return the Step-3 adaptive question bank (C1–C8 + F1–F9)."""
    return load_question_bank()


@router.post("/adaptive/evaluate")
def adaptive_evaluate(body: AdaptiveEvaluateIn, _user: User = Depends(current_user)):
    """Apply branching, quality rules, and screening bridge — no residual score."""
    return evaluate_answers(body.answers)


@router.get("/admin/use-cases")
def admin_use_cases(_user: User = Depends(admin_user)):
    """Excel-style Jazz AI use-case register for admin review."""
    from app.services.admin_library import load_use_case_workbook

    return load_use_case_workbook()


@router.get("/admin/library/documents")
def admin_list_library_documents(_user: User = Depends(admin_user)):
    from app.services.admin_library import list_documents

    return {"documents": list_documents()}


@router.post("/admin/library/documents", status_code=201)
async def admin_upload_library_document(
    file: UploadFile = File(...),
    note: str = Form(""),
    user: User = Depends(admin_user),
):
    from app.services.admin_library import save_document

    content = await file.read()
    try:
        saved = save_document(
            filename=file.filename or "document",
            content=content,
            content_type=file.content_type,
            uploaded_by=user.email or user.name or "",
            note=note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return saved


@router.get("/admin/library/documents/{doc_id}")
def admin_download_library_document(doc_id: str, _user: User = Depends(admin_user)):
    from app.services.admin_library import get_document_file

    found = get_document_file(doc_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    path, meta = found
    return FileResponse(
        path,
        media_type=meta.get("contentType") or "application/octet-stream",
        filename=meta.get("fileName") or path.name,
    )


@router.delete("/admin/library/documents/{doc_id}")
def admin_delete_library_document(doc_id: str, _user: User = Depends(admin_user)):
    from app.services.admin_library import delete_document

    if not delete_document(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"ok": True}
