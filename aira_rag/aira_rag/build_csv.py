"""Step 1: convert approved source documents into per-source CSV chunk files.

    python -m aira_rag.build_csv
Superseded documents are skipped (never indexed). Output: knowledge_base/csv/<source>.csv
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .config import load
from .extract import COLUMNS, extract_file


def build(cfg=None) -> dict[str, int]:
    cfg = cfg or load()
    manifest = json.loads(Path(cfg.manifest_path).read_text(encoding="utf-8"))
    cfg.csv_dir.mkdir(parents=True, exist_ok=True)
    for old in cfg.csv_dir.glob("*.csv"):
        old.unlink()
    counts = {}
    for name, meta in sorted(manifest.items()):
        if meta.get("status") != "current":
            print(f"skip (not current): {name}")
            continue
        path = cfg.source_dir / name
        if not path.is_file():
            print(f"skip (missing): {name}")
            continue
        chunks = extract_file(path, cfg.max_chunk_chars, cfg.small_table_chars)
        seen, rows = set(), []
        for c in chunks:
            cid = c.key()
            if cid in seen:
                continue
            seen.add(cid)
            rows.append({
                "chunk_id": cid, "source": name, "authority": meta["authority"], "status": meta["status"],
                "category": meta.get("category", "general"), "kind": c.kind, "parent_id": c.parent_id,
                "heading_path": c.heading_path, "locator": c.locator, "title": c.title,
                "text": c.text, "n_chars": len(c.text),
            })
        with open(cfg.csv_dir / f"{Path(name).stem}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        counts[name] = len(rows)
        kinds = {k: sum(1 for r in rows if r["kind"] == k) for k in ("prose", "row", "table")}
        print(f"{name}: {len(rows)} chunks {kinds}")
    return counts


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    build()
