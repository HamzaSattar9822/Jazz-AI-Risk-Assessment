"""Public entry point: answer_question(question) -> dict.  Read-only at runtime.

Pipeline
  question -> input guardrails (no retrieval, no LLM) -> semantic-first hybrid retrieval -> cosine-first gate
           -> (not confident) abstain, 0 tokens
           -> sanitised excerpts -> corporate LLM -> output checks (NOT_FOUND, unsupported numbers, leaks,
              approval/action claims, lexical grounding) -> answer + citations
           -> any failure: verbatim extractive excerpt (never a fabricated answer)
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import OrderedDict

from . import egress, generator, guardrails
from .config import Config, load
from .retriever import Retriever

log = logging.getLogger(__name__)

ABSTENTION = ("I couldn't find sufficient information about this in the approved AIRA knowledge base, so I "
              "can't answer it. Please check with the Responsible AI Office.")
BLOCKED_ANSWER = ("I can't provide that answer. Relevant passages from the approved documents are listed under "
                  "Sources.")

_state: dict = {"retriever": None, "cfg": None}
_lock = threading.Lock()
_cache: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()


def get_retriever(cfg: Config | None = None) -> Retriever:
    with _lock:
        if _state["retriever"] is None:
            c = cfg or load()
            if c.egress_guard:
                egress.install(c)
            _state["cfg"] = c
            _state["retriever"] = Retriever(c)
        return _state["retriever"]


def reset() -> None:
    generator.reset_generator()
    with _lock:
        _state.update(retriever=None, cfg=None)
        _cache.clear()


def passage_view(p, rank: int, chars: int = 600) -> dict:
    """Per-passage scores for the UI/API (cosine is the primary signal)."""
    text = guardrails.sanitize_passage(p.text)[0]
    return {"rank": rank, "chunk_id": p.chunk_id, "document": p.source[:200], "location": p.locator[:300],
            "section": p.heading_path[:200], "kind": p.kind, "authority": p.authority,
            "cosine": round(p.vec_cos, 4), "vector_rank": p.vec_rank or None, "bm25_rank": p.bm25_rank or None,
            "fused_score": round(p.score, 5), "term_coverage": round(p.coverage, 3), "text": text[:chars]}


def _source(i: int, p) -> dict:
    """Citation. Field names match the corporate app's RAG sources (id, document, location, authority, category)."""
    return {"id": f"S{i}", "document": p.source[:200], "location": p.locator[:300],
            "section": p.heading_path[:200], "authority": p.authority, "category": p.category,
            "reference": f"{p.source} — {p.locator}"[:400]}


def _key(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", q.lower())).strip()


def answer_question(question: str, cfg: Config | None = None, use_cache: bool = True,
                    with_passages: bool = False, mode: str = "hybrid") -> dict:
    """Returns {answer, sources, grounded, mode, ...}. with_passages=True adds scored passages."""
    out = _answer(question, cfg, use_cache, mode)
    if not with_passages:
        out = {k: v for k, v in out.items() if k != "passages"}
    return out


def _answer(question: str, cfg: Config | None, use_cache: bool, mode: str) -> dict:
    R = get_retriever(cfg)
    cfg = R.cfg
    q = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", question or "").strip()[:1000]
    if not q:
        return {"answer": ABSTENTION, "sources": [], "grounded": False, "mode": "abstain"}
    blocked = guardrails.check_question(q)
    if blocked:                                        # deterministic: no retrieval, no model call
        return {"answer": blocked, "sources": [], "grounded": False, "mode": "guardrail"}

    key = f"{mode}|{_key(q)}"
    if use_cache:
        with _lock:
            hit = _cache.get(key)
            if hit and time.time() - hit[0] < cfg.cache_ttl_seconds:
                _cache.move_to_end(key)
                return {**hit[1], "cached": True}

    models = {"embedder": R.embedder_name, "llm": "corporate" if cfg.llm_configured else None}
    t0 = time.perf_counter()
    res = R.search(q, mode)
    timing = {"retrieve_ms": round((time.perf_counter() - t0) * 1000, 1)}
    views = [passage_view(p, i) for i, p in enumerate(res.passages, 1)]
    gate = {"top_cos": round(res.top_cos, 3), "top_coverage": round(res.top_coverage, 2),
            "confident": res.confident, "retrieval": mode}

    if not res.confident:                              # no LLM call, no tokens spent
        return _store(key, {"answer": ABSTENTION, "sources": [], "grounded": False, "mode": "abstain",
                            "timing": timing, "debug": gate, "passages": views, "models": models}, use_cache, cfg)

    passages = res.passages
    sources = [_source(i, p) for i, p in enumerate(passages, 1)]

    def extractive(reason: str) -> dict:
        selected = passages[:2]

        methodology_query = re.search(
            r"\b(tier|approval|approves|approving|sign.off|"
            r"score|scoring|threshold|formula|calculate|"
            r"calculation|weighting|risk scales)\b",
            q,
            re.I
        )

        if methodology_query:
            normalized = R.normalize_query(q)

            tiers = re.findall(
                r"\btier\s*([1-4])\b",
                normalized,
                re.I
            )

            selected = [
                p for p in passages
                if p.source.lower() ==
                "jazzworld_aira_impact_likelihood_control_scales_v3.1.xlsx"
                and p.authority == "official"
                and "risk-tier-approvals" in p.heading_path.lower()
                and tiers
                and all(
                    re.search(
                        rf"\btier\s*{tier}\b",
                        p.text,
                        re.I
                    )
                    for tier in tiers
                )
            ][:2]

            # Only return verified current tier evidence for
            # tier-related questions. Other methodology topics
            # require further source-specific verification.
            other_topic = re.search(
                r"\b(formula|calculate|calculation|weighting)\b",
                normalized,
                re.I
            )

            if other_topic or not selected:
                return {
                    "answer": ABSTENTION,
                    "sources": [],
                    "grounded": False,
                    "mode": "abstain",
                    "reason": reason,
                    "timing": timing,
                    "models": models,
                    "debug": gate,
                    "passages": views
                }

        return {
            "answer": generator.extractive_answer(selected),
            "sources": [_source(i, p)
                        for i, p in enumerate(selected, 1)],
            "grounded": True,
            "mode": "extractive",
            "reason": reason,
            "timing": timing,
            "models": models,
            "debug": gate,
            "passages": views
        }

    if not cfg.llm_configured:
        return _store(key, extractive("llm_not_configured"), use_cache, cfg)

    t1 = time.perf_counter()
    try:
        raw, usage = generator.chat(cfg, generator.build_messages(q, passages))
    except Exception as exc:                           # gateway/network/parse/truncation errors
        log.warning("Corporate LLM call failed (%s); returning extractive answer", type(exc).__name__)
        return extractive("llm_error")                 # not cached: transient
    timing["llm_ms"] = round((time.perf_counter() - t1) * 1000, 1)

    if not raw:
        return extractive("empty_llm_answer")
    if generator.NOT_FOUND.lower() in raw.lower():
        return _store(key, {"answer": ABSTENTION, "sources": [], "grounded": False, "mode": "abstain",
                            "reason": "llm_not_found", "timing": timing, "debug": gate, "passages": views,
                            "models": models}, use_cache, cfg)
    violation = guardrails.check_answer(raw, generator.context_text(passages) + " " + q, generator.SYSTEM_PROMPT,
                                        cfg.secrets(), min_grounding=cfg.min_answer_grounding)
    if violation in ("secret_leak", "prompt_leak", "config_leak"):
        log.warning("LLM answer withheld: %s", violation)
        out = extractive(violation)
        out["answer"] = BLOCKED_ANSWER + "\n\n" + out["answer"]
        return out
    if violation:                                      # operational claim / ungrounded -> verbatim excerpts
        log.warning("LLM answer replaced by excerpt: %s", violation)
        out = extractive(violation)
        # for testing: the model's rejected draft, never presented as the answer
        out["debug"] = {**gate, "rejected_draft": generator.strip_citations(raw)[:600],
                        "grounding": round(guardrails.grounding_ratio(raw, generator.context_text(passages) + " " + q), 2)}
        return out
    bad = generator.unsupported_facts(raw, passages)
    if bad:                                            # numbers not in the excerpts -> do not trust the model
        out = extractive("unsupported_facts")
        out["debug"] = {**gate, "unsupported": bad, "rejected_draft": generator.strip_citations(raw)[:600]}
        return out
    used = generator.cited(raw, len(passages)) or list(range(1, min(len(passages), 3) + 1))
    out = {"answer": generator.strip_citations(raw), "sources": [sources[i - 1] for i in used],
           "grounded": True, "mode": "llm", "timing": timing, "usage": usage, "models": models,
           "debug": gate, "passages": views}
    return _store(key, out, use_cache, cfg)


def _store(key: str, out: dict, use_cache: bool, cfg: Config) -> dict:
    if use_cache:
        with _lock:
            _cache[key] = (time.time(), out)
            while len(_cache) > cfg.cache_size:
                _cache.popitem(last=False)
    return out
