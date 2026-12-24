"""Bridge SYRA settings → standalone aira_rag.service.answer_question."""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

from app.config import Settings

log = logging.getLogger(__name__)

_adapter_lock = threading.RLock()
_active_config = None

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_AIRA_ROOT = _PROJECT_ROOT / "aira_rag"
_DEFAULT_INDEX = _AIRA_ROOT / "knowledge_base" / "aira_index.sqlite3"
_DEFAULT_MODEL = _AIRA_ROOT / "models" / "bge-small-en-v1.5"


def _ensure_import_path() -> None:
    root = str(_AIRA_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def _sync_env(settings: Settings) -> tuple:
    """Push SYRA settings into the env vars aira_rag.config reads."""
    index = Path(getattr(settings, "rag_aira_index_path", "") or _DEFAULT_INDEX)
    if not index.is_absolute():
        index = _PROJECT_ROOT / index
    model = Path(getattr(settings, "rag_embed_model_dir", "") or _DEFAULT_MODEL)
    if not model.is_absolute():
        model = _PROJECT_ROOT / model

    mapping = {
        "LLM_BASE_URL": settings.llm_base_url or "",
        "LLM_API_KEY": settings.llm_api_key or "",
        "LLM_MODEL": settings.llm_model or "qwen38-27b",
        "LLM_TIMEOUT_SECONDS": str(int(settings.llm_timeout_seconds or 60)),
        "LLM_VERIFY_SSL": "true" if settings.llm_verify_ssl else "false",
        "LLM_REQUIRE_API_KEY": "true" if settings.llm_require_api_key else "false",
        "RAG_INDEX_PATH": str(index),
        "RAG_EMBED_MODEL_DIR": str(model),
        "RAG_EMBEDDER": "transformer",
        "RAG_REQUIRE_TRANSFORMERS": "true",
        "RAG_TOP_K": str(getattr(settings, "rag_top_k", 4) or 4),
        "RAG_EGRESS_GUARD": "true" if getattr(settings, "rag_egress_guard", True) else "false",
        "RAG_MIN_VEC_COSINE": str(getattr(settings, "rag_min_vec_cosine", 0.60)),
        "RAG_MIN_ANSWER_GROUNDING": str(getattr(settings, "rag_min_answer_grounding", 0.5)),
    }
    for key, value in mapping.items():
        os.environ[key] = value

    return tuple(sorted(mapping.items()))


def preload_aira(settings: Settings) -> None:
    """Initialize reusable RAG resources before serving requests."""
    global _active_config

    with _adapter_lock:
        _ensure_import_path()
        config_key = _sync_env(settings)

        import aira_rag.config as aira_config
        import aira_rag.service as aira_service

        aira_config._dotenv_loaded = True

        if _active_config != config_key:
            aira_service.reset()
            _active_config = config_key

        aira_service.get_retriever()
        log.info("AIRA RAG preload completed successfully.")


def answer_with_aira(question: str, settings: Settings) -> dict:
    """Reuse RAG resources while isolating configuration changes."""
    global _active_config

    with _adapter_lock:
        _ensure_import_path()
        config_key = _sync_env(settings)

        import aira_rag.config as aira_config
        import aira_rag.service as aira_service

        aira_config._dotenv_loaded = True

        if _active_config != config_key:
            aira_service.reset()
            _active_config = config_key
            log.info("AIRA RAG resources initialized or refreshed.")

        result = aira_service.answer_question(
            question,
            use_cache=False,
            with_passages=False
        )

    sources = result.get("sources") or []

    return {
        "answer": result.get("answer") or "",
        "sources": sources,
        "grounded": bool(result.get("grounded")),
        "mode": result.get("mode"),
        "reason": result.get("reason"),
        "timing": result.get("timing"),
        "engine": "aira",
    }
