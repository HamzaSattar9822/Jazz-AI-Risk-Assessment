"""Semantic-first hybrid retrieval: the vector leg leads, BM25 supplements, both still contribute."""
import csv
from dataclasses import replace
from pathlib import Path

import pytest

from aira_rag.retriever import Passage, Retriever, fuse, gate

GOLD = Path(__file__).resolve().parents[1] / "eval" / "golden.csv"


# ------------------------------------------------------------ fusion arithmetic (embedder-independent)
def test_semantic_rank_beats_keyword_rank_of_the_same_position():
    f = fuse(v_list=[1, 2, 3], b_list=[3, 2, 1], w_vec=1.0, w_bm25=0.35)
    assert sorted(f, key=f.get, reverse=True)[0] == 1          # vector #1 wins over BM25 #1


def test_keyword_only_hit_ranks_below_every_semantic_candidate():
    v = list(range(1, 41))                                     # 40 semantic candidates
    f = fuse(v_list=v, b_list=[999], w_vec=1.0, w_bm25=0.35)
    assert f[999] < min(f[r] for r in v)


def test_agreement_between_both_legs_still_lifts_a_passage():
    f = fuse(v_list=[1, 2, 3, 4, 5], b_list=[3], w_vec=1.0, w_bm25=0.35)
    assert f[3] > f[2]                                         # hybrid benefit kept


def test_weights_are_semantic_first_by_default(cfg):
    assert cfg.w_vec > cfg.w_bm25 and cfg.vec_candidates > cfg.bm25_candidates


# ------------------------------------------------------------ cosine-first gate
def P(cos, cov):
    p = Passage(1, "c", "s", "official", "x", "prose", "l", "h", "t")
    p.vec_cos, p.coverage = cos, cov
    return p


def test_gate_semantic_similarity_alone_is_enough(cfg):
    c = replace(cfg, min_vec_cosine=0.6)
    assert gate([P(0.7, 0.0)], c)


def test_gate_strong_keyword_coverage_alone_is_enough_by_default(cfg):
    c = replace(cfg, min_vec_cosine=0.6, min_term_coverage=0.4)
    assert cfg.keyword_gate_min_cos < 0                        # no cosine floor by default
    assert gate([P(0.2, 1.0)], c)                              # exact-term match with low cosine still answers
    assert not gate([P(0.2, 0.1)], c)                          # neither signal strong -> abstain


def test_gate_optional_cosine_floor_on_keyword_path(cfg):
    c = replace(cfg, min_vec_cosine=0.6, keyword_gate_min_cos=0.4, min_term_coverage=0.4)
    assert not gate([P(0.2, 1.0)], c) and gate([P(0.45, 0.6)], c)
    assert gate([P(0.2, 1.0)], c, mode="bm25")


# ------------------------------------------------------------ on the real knowledge base
@pytest.fixture(scope="module")
def R(cfg):
    return Retriever(replace(cfg, top_k=10, rel_cutoff=0.0, context_char_budget=10**6))


def answerable():
    return [r for r in csv.DictReader(open(GOLD, encoding="utf-8")) if r["kind"] == "answerable"]


def test_hybrid_top_result_comes_from_the_semantic_leg(R):
    """Every hybrid top-1 is a semantic candidate, unless it was lifted by an exact identifier."""
    import re
    from aira_rag.retriever import ID_RE
    for r in answerable():
        top = R.search(r["question"]).passages[0]
        has_id = any(m.group(0).lower() in (top.heading_path + " " + top.text).lower()
                     for m in ID_RE.finditer(r["question"]))
        assert top.vec_rank or has_id or top.kind == "table", r["question"]


def test_hybrid_still_uses_both_legs(R):
    """BM25 is supplementary, not ignored: it re-orders the semantic candidates for many questions."""
    both = reordered = 0
    for r in answerable():
        hyb = R.search(r["question"]).passages
        vec = R.search(r["question"], "vector").passages
        both += any(p.vec_rank and p.bm25_rank for p in hyb)
        reordered += [p.chunk_id for p in hyb[:5]] != [p.chunk_id for p in vec[:5]]
    n = len(answerable())
    assert both >= 0.8 * n and reordered >= 0.3 * n, (both, reordered, n)


def test_hybrid_is_at_least_as_good_as_either_leg_alone(R):
    from eval.run_eval import matches

    def hit3(mode):
        return sum(any(matches(p, r) for p in R.search(r["question"], mode).passages[:3]) for r in answerable())
    h, v, b = hit3("hybrid"), hit3("vector"), hit3("bm25")
    assert h >= max(v, b), (h, v, b)


def test_exact_identifier_lookup_survives_semantic_first(R):
    res = R.search("When is follow-up question F2 shown?")
    assert any("F2" in p.text for p in res.passages[:3])
