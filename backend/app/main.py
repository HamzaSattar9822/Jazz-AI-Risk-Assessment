import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import current_user
from app.api.router import router
from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.db_migrate import ensure_schema
from app.methodology.v3_engine import METHODOLOGY_VERSION
from app.models import User
from app.seed import seed_users

logger = logging.getLogger(__name__)

# Docker/Render packs the portal as /app/static/index.html.
# Local runs serve the portal HTML from the repo root.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_PORTAL_CANDIDATES = [
    Path("/app/static/index.html"),
    Path(__file__).resolve().parents[1] / "static" / "index.html",
    _REPO_ROOT / "SYRA_Frontend.html",
    _REPO_ROOT / "AIMS_final.html",
    _REPO_ROOT / "Ai_risk_assessment_icon_toggle.html",
]
_ADAPTIVE_CANDIDATES = [
    Path("/app/static/adaptive.html"),
    Path(__file__).resolve().parents[1] / "static" / "adaptive.html",
    _REPO_ROOT / "SYRA_Adaptive.html",
]
_ADAPTIVE_EMBED_CANDIDATES = [
    Path("/app/static/adaptive_intake_embed.js"),
    Path(__file__).resolve().parents[1] / "static" / "adaptive_intake_embed.js",
    _REPO_ROOT / "adaptive_intake_embed.js",
]
_V3_EMBED_CANDIDATES = [
    Path("/app/static/v3_assessment_embed.js"),
    Path(__file__).resolve().parents[1] / "static" / "v3_assessment_embed.js",
    _REPO_ROOT / "v3_assessment_embed.js",
]


def _portal_html() -> Path | None:
    for path in _PORTAL_CANDIDATES:
        if path.is_file():
            return path
    return None


def _adaptive_html() -> Path | None:
    for path in _ADAPTIVE_CANDIDATES:
        if path.is_file():
            return path
    return None


def _adaptive_embed_js() -> Path | None:
    for path in _ADAPTIVE_EMBED_CANDIDATES:
        if path.is_file():
            return path
    return None


def _v3_embed_js() -> Path | None:
    for path in _V3_EMBED_CANDIDATES:
        if path.is_file():
            return path
    return None


def _framework_json() -> Path | None:
    for path in (
        Path("/app/static/aira_risk_framework.json"),
        Path(__file__).resolve().parents[1] / "static" / "aira_risk_framework.json",
        _REPO_ROOT / "aira_risk_framework.json",
    ):
        if path.is_file():
            return path
    return None


def _ensure_sqlite_parent_writable(database_url: str) -> None:
    """Fail fast if SQLite cannot create its file (e.g. PVC mounted read-only/root-owned)."""
    if not database_url.startswith("sqlite:///"):
        return
    raw = database_url.removeprefix("sqlite:///")
    if raw in {"", ":memory:"} or raw.startswith(":memory:"):
        return
    db_path = Path(raw)
    parent = db_path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        probe = parent / ".aira_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"SQLite path is not writable: {parent}. "
            "On OpenShift the aira-db PVC at /data must be writable by UID 1001480000 "
            f"(DATABASE_URL={database_url}). Original error: {exc}"
        ) from exc
    logger.info("SQLite database file path ready at %s", db_path)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    _ensure_sqlite_parent_writable(settings.database_url)
    Base.metadata.create_all(bind=engine)
    ensure_schema(engine)
    with SessionLocal() as db:
        seed_users(db)

    # Warm RAG resources before accepting user requests.
    if (
        settings.feature_rag_enabled
        and settings.rag_enabled
        and (settings.rag_engine or "").lower() == "aira"
    ):
        import time
        from app.rag.aira_adapter import preload_aira

        started = time.perf_counter()
        logger.info("Preloading AIRA RAG resources...")

        try:
            preload_aira(settings)
            logger.info(
                "AIRA RAG ready in %.3fs",
                time.perf_counter() - started,
            )
        except Exception as exc:
            logger.warning(
                "AIRA RAG preload failed (%s); "
                "initialization will retry on demand.",
                type(exc).__name__,
            )
    logger.info(
        "JazzWorld AI approval API ready (%s) database=%s",
        METHODOLOGY_VERSION,
        settings.database_url,
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    # VULN-004: do not expose Swagger UI / OpenAPI without auth.
    app = FastAPI(
        title="JazzWorld AI Approval API",
        summary="Intake, duplicate check, and SYRA risk scoring for the Responsible AI Office.",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=r"https://.*\.onrender\.com",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Transport-only: shrink large portal HTML/JSON over the OpenShift route.
    # Skip /stream paths — gzip buffering hides progressive NDJSON until the LLM finishes.
    class _SelectiveGZipMiddleware(GZipMiddleware):
        async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
            if scope.get("type") == "http":
                path = scope.get("path") or ""
                if path.endswith("/stream") or path.endswith("/sessions/stream"):
                    await self.app(scope, receive, send)
                    return
            await super().__call__(scope, receive, send)

    app.add_middleware(_SelectiveGZipMiddleware, minimum_size=500)

    _STATIC_HEADERS = {
        "Cache-Control": "public, max-age=120",
    }

    @app.get("/health")
    def health():
        from app.mail.service import mail_status

        mail = mail_status(settings)
        rag_index = Path(settings.rag_index_path)
        if not rag_index.is_absolute():
            rag_index = Path(__file__).resolve().parents[1] / rag_index
        return {
            "status": "ok",
            "methodology": METHODOLOGY_VERSION,
            "llmConfigured": settings.llm_configured,
            "llmModel": settings.llm_model if settings.llm_configured else None,
            "emailConfigured": bool(mail["configured"] and mail["provider"] != "log"),
            "ssoConfigured": settings.entra_configured,
            "features": {
                "rag": settings.feature_rag_enabled,
                "gatekeeper": settings.feature_gatekeeper_enabled,
                "syraExplanations": settings.feature_syra_explanations_enabled,
            },
            "ragEnabled": bool(
                settings.feature_rag_enabled and settings.rag_enabled
            ),
            "ragEngine": settings.rag_engine if settings.feature_rag_enabled else None,
            "ragIndexReady": bool(
                settings.feature_rag_enabled
                and settings.rag_enabled
                and (
                    (settings.rag_engine or "").lower() == "aira"
                    or rag_index.is_file()
                )
            ),
            "mail": mail,
        }

    portal_html = _portal_html()
    adaptive_html = _adaptive_html()
    adaptive_embed_js = _adaptive_embed_js()
    v3_embed_js = _v3_embed_js()
    framework_json = _framework_json()

    # Optional: Risk Profile "?" explanations (CSV lookup; no LLM).
    if settings.feature_syra_explanations_enabled:
        from app.services.syra_explanations import get_explanation

        @app.get("/api/v1/risk-profile/explanations/{question_id}")
        def syra_risk_profile_explanation(question_id: str):
            explanation = get_explanation(question_id)
            if explanation is None:
                from fastapi import HTTPException

                raise HTTPException(status_code=404, detail="Explanation not found")
            return {"questionId": question_id, "explanation": explanation}

    @app.get("/")
    def root():
        if portal_html is not None:
            return FileResponse(
                portal_html,
                media_type="text/html; charset=utf-8",
                headers=_STATIC_HEADERS,
            )
        return {
            "service": "JazzWorld AI Approval API",
            "health": "/health",
            "portal": "/app",
        }

    @app.get("/app")
    def portal():
        if portal_html is None:
            return {"message": "Portal HTML was not packaged with this build."}
        return FileResponse(
            portal_html,
            media_type="text/html; charset=utf-8",
            headers=_STATIC_HEADERS,
        )

    @app.get("/adaptive")
    def adaptive_intake():
        """Step-3 adaptive questionnaire (C1–C8 + conditional F1–F9)."""
        if adaptive_html is None:
            return {"message": "Adaptive intake HTML was not packaged with this build."}
        return FileResponse(
            adaptive_html,
            media_type="text/html; charset=utf-8",
            headers=_STATIC_HEADERS,
        )

    @app.get("/adaptive_intake_embed.js")
    def adaptive_intake_embed():
        """Shared adaptive question bank + UI mount used by the main portal on localhost."""
        if adaptive_embed_js is None:
            return {"message": "adaptive_intake_embed.js was not packaged with this build."}
        return FileResponse(
            adaptive_embed_js,
            media_type="application/javascript; charset=utf-8",
            headers=_STATIC_HEADERS,
        )

    @app.get("/v3_assessment_embed.js")
    def v3_assessment_embed():
        """V3.1 rating, facts, scenario and attestation UI. Scoring stays on the backend."""
        if v3_embed_js is None:
            return {"message": "v3_assessment_embed.js was not packaged with this build."}
        return FileResponse(
            v3_embed_js,
            media_type="application/javascript; charset=utf-8",
            headers=_STATIC_HEADERS,
        )

    @app.get("/aira_risk_framework.json")
    def aira_framework(_user: User = Depends(current_user)):
        # VULN-005: internal methodology document requires an authenticated session.
        if framework_json is None:
            raise HTTPException(
                status_code=404,
                detail="aira_risk_framework.json was not packaged with this build.",
            )
        return FileResponse(
            framework_json,
            media_type="application/json",
            headers={
                **_STATIC_HEADERS,
                "Cache-Control": "private, max-age=120",
            },
        )

    app.include_router(router, prefix="/api/v1")

    # Optional: semantic definition gatekeeper (does not replace intake routes).
    if settings.feature_gatekeeper_enabled:
        from app.api.gatekeeper_router import router as gatekeeper_router

        app.include_router(gatekeeper_router, prefix="/api/v1")
        logger.info("Feature enabled: semantic gatekeeper (/api/v1/gatekeeper)")

    if settings.feature_rag_enabled:
        logger.info("Feature enabled: RAG knowledge assistant (intake chat)")
    if settings.feature_syra_explanations_enabled:
        logger.info("Feature enabled: Syra risk-profile explanations")

    if portal_html is not None and portal_html.parent.is_dir():
        # Optional assets directory when packaged as /app/static/
        static_dir = portal_html.parent
        if static_dir.name == "static":
            app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    return app


app = create_app()
