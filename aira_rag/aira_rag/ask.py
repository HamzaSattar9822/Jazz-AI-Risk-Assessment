"""CLI:  python -m aira_rag.ask "Who approves a Tier 2 risk?" [--debug] [--mode hybrid|vector|bm25]"""
import argparse
import json

from . import egress
from .config import load
from .service import answer_question, get_retriever

ap = argparse.ArgumentParser()
ap.add_argument("question")
ap.add_argument("--mode", default="hybrid", choices=["hybrid", "vector", "bm25"])
ap.add_argument("--debug", action="store_true", help="show retrieved passages")
a = ap.parse_args()
cfg = load()
if cfg.egress_guard:
    egress.install(cfg)
if a.debug:
    r = get_retriever(cfg).search(a.question, a.mode)
    print(f"confident={r.confident} cos={r.top_cos:.3f} coverage={r.top_coverage:.2f}")
    for p in r.passages:
        print(f"- fused={p.score:.4f} cos={p.vec_cos:.3f} vec#{p.vec_rank or '-'} bm25#{p.bm25_rank or '-'} "
              f"[{p.kind}] {p.source} | {p.locator}\n    {p.text[:160]!r}")
    print()
print(json.dumps(answer_question(a.question, cfg, mode=a.mode), indent=2, ensure_ascii=False))
