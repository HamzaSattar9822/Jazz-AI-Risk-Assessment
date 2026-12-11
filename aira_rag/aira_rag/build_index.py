"""Step 2: CSV chunks -> one SQLite file holding FTS5 keyword index + dense vectors.

    python -m aira_rag.build_index
The index is built in a temp file and swapped in atomically.
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import tempfile
from pathlib import Path

import numpy as np

from . import egress
from .config import load
from .embedders import make_embedder

SCHEMA = """
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE chunks (
  rowid INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, source TEXT, authority TEXT, status TEXT,
  category TEXT, kind TEXT, parent_id TEXT, heading_path TEXT, locator TEXT, title TEXT, text TEXT);
CREATE VIRTUAL TABLE chunks_fts USING fts5(
  title, text, content='', tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE vectors (rowid INTEGER PRIMARY KEY, dim INTEGER, vec BLOB);
"""


def embed_input(r: dict) -> str:
    """What the transformer sees: context + content (never the file name)."""
    return f"{r['heading_path']}\n{r['text']}"[:2000]


def build(cfg=None) -> Path:
    cfg = cfg or load()
    rows = []
    for f in sorted(cfg.csv_dir.glob("*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            rows.extend(csv.DictReader(fh))
    rows = [r for r in rows if r["status"] == "current"]
    if not rows:
        raise RuntimeError("No chunks found. Run: python -m aira_rag.build_csv")

    emb = make_embedder(cfg, for_build=True)
    texts = [embed_input(r) for r in rows]
    emb.fit(texts)
    mat = emb.embed_passages(texts).astype(np.float32)

    cfg.index_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".idx.", suffix=".tmp", dir=cfg.index_path.parent)
    os.close(fd)
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(SCHEMA)
        for i, r in enumerate(rows, 1):
            conn.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (i, r["chunk_id"], r["source"], r["authority"], r["status"], r["category"], r["kind"],
                          r["parent_id"], r["heading_path"], r["locator"], r["title"], r["text"]))
            conn.execute("INSERT INTO chunks_fts(rowid, title, text) VALUES (?,?,?)", (i, r["heading_path"], r["text"]))
            conn.execute("INSERT INTO vectors VALUES (?,?,?)", (i, mat.shape[1], mat[i - 1].tobytes()))
        conn.executemany("INSERT INTO meta VALUES (?,?)", [
            ("embedder", emb.name), ("dim", str(mat.shape[1])), ("n_chunks", str(len(rows)))])
        conn.commit()
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
    emb.save(cfg.index_path.parent / (cfg.index_path.stem + ".lsa.pkl")) if emb.name == "lsa" else None
    os.replace(tmp, cfg.index_path)
    print(f"Indexed {len(rows)} chunks with embedder '{emb.name}' ({mat.shape[1]}-d) -> {cfg.index_path}")
    return cfg.index_path


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    egress.install()
    build()
