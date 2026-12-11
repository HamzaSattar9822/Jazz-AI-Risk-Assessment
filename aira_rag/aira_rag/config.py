"""Settings, read from environment variables (and an optional .env file).

Two prefixes are used on purpose:
  LLM_*  the corporate LLM gateway. Same names and meaning as the corporate application
         (backend/app/config.py), so the same secret / OpenShift env block works for both.
  RAG_*  everything specific to this RAG module (paths, retrieval tuning, server).

Secrets never appear in repr()/logs: the API key field is excluded from the dataclass repr.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
METHODOLOGY_VERSION = "AIRA-DDA-3.0"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_TRUE = {"1", "true", "yes", "on"}
_dotenv_loaded = False


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env reader (no extra dependency). Real environment variables always win."""
    global _dotenv_loaded
    if _dotenv_loaded:
        return
    _dotenv_loaded = True
    p = Path(path or os.environ.get("RAG_ENV_FILE") or ROOT / ".env")
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        os.environ.setdefault(k, v)


def _raw(name: str, default, cast=str):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    if cast is bool:
        return raw.strip().lower() in _TRUE
    return cast(raw.strip())


def _rag(name: str, default, cast=str):
    return _raw(f"RAG_{name.upper()}", default, cast)


def _llm(name: str, default, cast=str):
    return _raw(f"LLM_{name.upper()}", default, cast)


@dataclass
class Config:
    # ---- paths ----
    source_dir: Path = field(default_factory=lambda: Path(_rag("source_dir", str(ROOT / "knowledge_base" / "source_docs"))))
    manifest_path: Path = field(default_factory=lambda: Path(_rag("manifest_path", str(ROOT / "knowledge_base" / "manifest.json"))))
    csv_dir: Path = field(default_factory=lambda: Path(_rag("csv_dir", str(ROOT / "knowledge_base" / "csv"))))
    index_path: Path = field(default_factory=lambda: Path(_rag("index_path", str(ROOT / "knowledge_base" / "aira_index.sqlite3"))))
    synonyms_path: Path = field(default_factory=lambda: Path(_rag("synonyms_path", str(ROOT / "knowledge_base" / "synonyms.json"))))

    # ---- chunking (unchanged) ----
    max_chunk_chars: int = 900
    small_table_chars: int = 1100

    # ---- embedding model: LOCAL folder, unchanged from the original RAG ----
    embedder: str = field(default_factory=lambda: _rag("embedder", "transformer"))
    embed_model_dir: Path = field(default_factory=lambda: Path(_rag("embed_model_dir", str(ROOT / "models" / "bge-small-en-v1.5"))))
    query_prefix: str = field(default_factory=lambda: _rag("query_prefix", "auto"))
    require_transformers: bool = field(default_factory=lambda: _rag("require_transformers", True, bool))

    # ---- retrieval: SEMANTIC-FIRST hybrid ----
    # The vector leg is primary: it gets the larger candidate pool and full weight in fusion.
    # BM25 is supplementary: a smaller pool and a fraction of the weight. A passage found ONLY by
    # BM25 ranks below every semantic candidate unless it carries an exact identifier (F2, 8.2,
    # AIRA-RA-03) - that keeps keyword search's one real advantage without letting it lead.
    vec_candidates: int = field(default_factory=lambda: _rag("vec_candidates", 40, int))
    bm25_candidates: int = field(default_factory=lambda: _rag("bm25_candidates", 20, int))
    rrf_k: int = 60
    w_vec: float = field(default_factory=lambda: _rag("w_vec", 1.0, float))
    w_bm25: float = field(default_factory=lambda: _rag("w_bm25", 0.35, float))
    id_bonus: float = 0.012          # exact identifier present in passage (keyword strength, kept)
    coverage_bonus: float = 0.003    # was 0.006 in the keyword-leaning version
    top_k: int = field(default_factory=lambda: _rag("top_k", 4, int))
    context_char_budget: int = 3200
    rel_cutoff: float = 0.55
    # Abstention gate: answer if EITHER signal is strong - semantic similarity, or IDF-weighted keyword
    # coverage (exact formulas, field names and IDs often score low on cosine). keyword_gate_min_cos is an
    # optional cosine floor on the keyword path; off (-1) by default because on the golden set it cost
    # correct answers and blocked no unanswerable ones.
    min_vec_cosine: float = field(default_factory=lambda: _rag("min_vec_cosine", 0.65, float))
    min_term_coverage: float = field(default_factory=lambda: _rag("min_term_coverage", 0.4, float))
    keyword_gate_min_cos: float = field(default_factory=lambda: _rag("keyword_gate_min_cos", -1.0, float))

    # ---- corporate LLM (OpenAI-compatible /chat/completions, as in the corporate app) ----
    llm_base_url: str = field(default_factory=lambda: _llm("base_url", ""))
    llm_api_key: str = field(default_factory=lambda: _llm("api_key", ""), repr=False)
    llm_model: str = field(default_factory=lambda: _llm("model", "qwen38-27b"))
    llm_timeout_seconds: float = field(default_factory=lambda: _llm("timeout_seconds", 60.0, float))
    llm_verify_ssl: bool = field(default_factory=lambda: _llm("verify_ssl", True, bool))
    llm_ca_bundle: str = field(default_factory=lambda: _llm("ca_bundle", ""))
    llm_require_api_key: bool = field(default_factory=lambda: _llm("require_api_key", True, bool))
    llm_max_tokens: int = field(default_factory=lambda: _rag("llm_max_tokens", 400, int))
    # share of the answer's content words that must appear in the excerpts or the question
    min_answer_grounding: float = field(default_factory=lambda: _rag("min_answer_grounding", 0.5, float))
    # Qwen3 on vLLM: turn "thinking" off so the token budget goes to the answer. Set to {} if the
    # gateway rejects unknown fields.
    llm_extra_body: dict = field(default_factory=lambda: json.loads(
        _rag("llm_extra_body", '{"chat_template_kwargs": {"enable_thinking": false}}')))

    # ---- egress guard: only loopback + the LLM host (+ explicit extras such as a proxy) ----
    egress_guard: bool = field(default_factory=lambda: _rag("egress_guard", True, bool))
    egress_allow: str = field(default_factory=lambda: _rag("egress_allow", ""))

    # ---- server ----
    host: str = field(default_factory=lambda: _rag("host", "127.0.0.1"))
    port: int = field(default_factory=lambda: _rag("port", 8088, int))
    server_token: str = field(default_factory=lambda: _rag("server_token", ""), repr=False)

    # ---- runtime ----
    cache_size: int = 256
    cache_ttl_seconds: int = 3600

    def __post_init__(self):
        # relative paths in .env are relative to the module root, not the current directory
        for name in ("source_dir", "manifest_path", "csv_dir", "index_path", "synonyms_path", "embed_model_dir"):
            v = Path(getattr(self, name))
            if not v.is_absolute():
                setattr(self, name, ROOT / v)
        if self.llm_ca_bundle and not Path(self.llm_ca_bundle).is_absolute():
            self.llm_ca_bundle = str(ROOT / self.llm_ca_bundle)

    @property
    def llm_configured(self) -> bool:
        if not self.llm_base_url:
            return False
        if self.llm_require_api_key and not self.llm_api_key:
            return False
        return True

    @property
    def llm_host(self) -> str:
        return (urlparse(self.llm_base_url).hostname or "") if self.llm_base_url else ""

    @property
    def resolved_query_prefix(self) -> str:
        if self.query_prefix != "auto":
            return self.query_prefix
        return BGE_QUERY_PREFIX if "bge" in Path(self.embed_model_dir).name.lower() else ""

    def secrets(self) -> list[str]:
        """Values that must never appear in an answer, log line or API response."""
        return [s for s in (self.llm_api_key, self.server_token) if s and len(s) >= 6]


def load() -> Config:
    load_dotenv()
    return Config()
