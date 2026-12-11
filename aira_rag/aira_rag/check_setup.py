"""Go-live check:  python -m aira_rag.check_setup [--skip-llm]

1. the index exists and was built by the configured local embedding model (not the LSA test stand-in)
2. the embedding model loads from its local folder with Hugging Face forced offline
3. the egress guard blocks an arbitrary external host
4. the corporate LLM answers one tiny request (skipped with --skip-llm)
Prints only pass/fail lines - never the URL, key or model output.
"""
from __future__ import annotations

import argparse
import socket
import sys

from . import egress, generator
from .config import load
from .retriever import Retriever


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-llm", action="store_true")
    a = ap.parse_args()
    cfg = load()
    egress.install(cfg)
    ok = True

    def report(name, passed, detail=""):
        nonlocal ok
        ok &= passed
        print(f"[{'PASS' if passed else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")

    try:
        R = Retriever(cfg)
        report("index + local embedding model", True, f"{R.N} chunks, embedder {R.embedder_name}")
        r = R.search("What is the approving authority for a Tier 3 risk?")
        report("semantic retrieval returns passages", bool(r.passages), f"top cosine {r.top_cos:.3f}")
    except Exception as e:
        report("index + local embedding model", False, type(e).__name__ + ": " + str(e)[:200])
    try:
        socket.getaddrinfo("example.com", 443)
        report("egress guard blocks non-LLM hosts", False)
    except egress.ExternalNetworkBlocked:
        report("egress guard blocks non-LLM hosts", True)
    if a.skip_llm:
        print("[SKIP] corporate LLM")
    elif not cfg.llm_configured:
        report("corporate LLM configured", False, "set LLM_BASE_URL and LLM_API_KEY in .env")
    else:
        try:
            text, usage = generator.chat(cfg, [{"role": "system", "content": "Reply with the single word OK."},
                                               {"role": "user", "content": "ping"}])
            report("corporate LLM reachable", bool(text), f"tokens={usage.get('total_tokens', '?')}")
        except Exception as e:
            report("corporate LLM reachable", False, str(e)[:200])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
