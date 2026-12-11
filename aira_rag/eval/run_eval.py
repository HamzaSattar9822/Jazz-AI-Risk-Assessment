"""Score retrieval: keyword-only vs vector-only vs hybrid, plus abstention.

    python -m eval.run_eval [--k 5] [--verbose]
A hit = a retrieved chunk whose source/heading/text match the expectation columns (regex).
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
import time
from dataclasses import replace
from pathlib import Path

from aira_rag.config import load
from aira_rag.retriever import Retriever

GOLD = Path(__file__).with_name("golden.csv")


def matches(p, row) -> bool:
    ok = True
    if row["expect_source"]:
        ok &= row["expect_source"].lower() in p.source.lower()
    if row["expect_heading"]:
        ok &= bool(re.search(row["expect_heading"], p.heading_path, re.I | re.S))
    if row["expect_text"]:
        ok &= bool(re.search(row["expect_text"], p.text, re.I | re.S))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    cfg = replace(load(), top_k=10, rel_cutoff=0.0, context_char_budget=10**6)
    R = Retriever(cfg)
    rows = list(csv.DictReader(open(GOLD, encoding="utf-8")))
    ans = [r for r in rows if r["kind"] == "answerable"]
    una = [r for r in rows if r["kind"] == "unanswerable"]
    print(f"embedder={R.embedder_name}  chunks={R.N}  answerable={len(ans)}  unanswerable={len(una)}\n")
    print(f"{'mode':8} {'hit@1':>6} {'hit@3':>6} {'hit@'+str(a.k):>6} {'MRR':>6} {'p50 ms':>7} {'p95 ms':>7}")
    misses = {}
    for mode in ("bm25", "vector", "hybrid"):
        h1 = h3 = hk = 0
        rr, lat = [], []
        for r in ans:
            t = time.perf_counter()
            res = R.search(r["question"], mode)
            lat.append((time.perf_counter() - t) * 1000)
            rank = next((i for i, p in enumerate(res.passages, 1) if matches(p, r)), None)
            h1 += rank == 1; h3 += bool(rank and rank <= 3); hk += bool(rank and rank <= a.k)
            rr.append(1 / rank if rank else 0)
            if mode == "hybrid" and (not rank or rank > a.k):
                misses[r["id"]] = (r["question"], rank, [(p.source[:14], p.locator[:28]) for p in res.passages[:3]])
        n = len(ans)
        lat.sort()
        print(f"{mode:8} {h1/n:6.2f} {h3/n:6.2f} {hk/n:6.2f} {statistics.mean(rr):6.2f} {lat[n//2]:7.1f} {lat[int(n*.95)-1]:7.1f}")
    if misses:
        print("\nHybrid misses (not in top-%d):" % a.k)
        for k, (q, rank, top) in misses.items():
            print(f"  {k} rank={rank} {q}\n      got: {top}")

    # abstention: cosine is the primary gate (semantic-first); keyword coverage only confirms
    print("\nAbstention gate (semantic-first): confident = top cosine >= RAG_MIN_VEC_COSINE, "
          "or term coverage >= RAG_MIN_TERM_COVERAGE")
    a_res = [R.search(r["question"]) for r in ans]
    u_res = [R.search(r["question"]) for r in una]
    a_cos, u_cos = [x.top_cos for x in a_res], [x.top_cos for x in u_res]
    a_cov, u_cov = [x.top_coverage for x in a_res], [x.top_coverage for x in u_res]
    print(f"  cosine    answerable min/median {min(a_cos):.3f}/{statistics.median(a_cos):.3f} | unanswerable max {max(u_cos):.3f}")
    print(f"  coverage  answerable min/median {min(a_cov):.2f}/{statistics.median(a_cov):.2f} | unanswerable max {max(u_cov):.2f}")
    best = None
    for th in [x / 100 for x in range(30, 96, 2)]:
        ra = sum(c >= th for c in a_cos) / len(a_cos)
        ru = sum(c < th for c in u_cos) / max(1, len(u_cos))
        score = ra + 1.5 * ru                       # wrongly answering is worse than abstaining
        if best is None or score > best[0]:
            best = (score, th, ra, ru)
    print(f"  suggested RAG_MIN_VEC_COSINE ~ {best[1]:.2f}  (answered {best[2]:.2f}, abstained correctly {best[3]:.2f}; "
          f"current {cfg.min_vec_cosine})")
    if best[3] < 1.0:
        print("  note: cosine alone cannot separate every unanswerable question here; the keyword path, "
              "the LLM's NOT_FOUND and the output checks are the next layers.")
    print(f"  final gate with current settings: answered {sum(x.confident for x in a_res)}/{len(a_res)}, "
          f"wrongly confident {sum(x.confident for x in u_res)}/{len(u_res)}")

if __name__ == "__main__":
    main()
