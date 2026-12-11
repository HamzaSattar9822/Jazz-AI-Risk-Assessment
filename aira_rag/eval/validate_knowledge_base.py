"""AIRA RAG acceptance check: source/version integrity + semantic retrieval.

Run from the project root (the folder containing aira_rag/, knowledge_base/, eval/):
    python -m eval.validate_knowledge_base
    python -m eval.validate_knowledge_base --k 5 --verbose
    python -m eval.validate_knowledge_base --skip-retrieval

This checks:
  1. Manifest entries point to source files that exist.
  2. Only manifest entries marked current have generated CSV chunks.
  3. Superseded documents do not appear in CSV chunks or the SQLite index.
  4. CSV chunks and indexed chunks agree (IDs, source, status, content).
  5. The index records the expected methodology version and embedding type.
  6. Semantic-only (vector) and hybrid retrieval find expected passages from the
     expected source(s), using eval/golden.csv as the human-reviewed test set.

Important:
- Retrieval scores do not prove that an answer is factually correct. Review the
  returned passages and compare them with the authoritative source documents.
- The golden set is only as good as its expected-source/text annotations.
- Run after build_csv and build_index, and use the real BGE embedder for the
  meaningful semantic test. An LSA index is flagged as a development fallback.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from aira_rag.config import METHODOLOGY_VERSION, load

ROOT = Path(__file__).resolve().parents[1]
GOLD = Path(__file__).with_name("golden.csv")


def read_csv_rows(folder: Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(folder.glob("*.csv")):
        if path.name == "golden.csv":
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows.extend(csv.DictReader(f))
    return rows


def expected_match(passage, case: dict) -> bool:
    source = case.get("expect_source", "").strip()
    heading = case.get("expect_heading", "").strip()
    text = case.get("expect_text", "").strip()
    if source and not re.search(source, passage.source, re.I):
        return False
    if heading and not re.search(heading, passage.heading_path, re.I | re.S):
        return False
    if text and not re.search(text, passage.text, re.I | re.S):
        return False
    return bool(source or heading or text)


def static_checks(cfg, verbose=False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not cfg.manifest_path.is_file():
        return [f"Manifest not found: {cfg.manifest_path}"], warnings
    manifest = json.loads(cfg.manifest_path.read_text(encoding="utf-8"))
    current = {n for n, m in manifest.items() if m.get("status") == "current"}
    superseded = {n for n, m in manifest.items() if m.get("status") != "current"}

    for name in sorted(current):
        if not (cfg.source_dir / name).is_file():
            errors.append(f"Current source file is missing: {name}")

    csv_rows = read_csv_rows(cfg.csv_dir)
    csv_sources = {r.get("source", "") for r in csv_rows}
    expected_csv_sources = {n for n in current if (cfg.source_dir / n).is_file()}
    missing_csv = expected_csv_sources - csv_sources
    unexpected_csv = csv_sources - expected_csv_sources
    if missing_csv:
        errors.append("Current manifest sources missing from generated CSV chunks: " + ", ".join(sorted(missing_csv)))
    if unexpected_csv:
        errors.append("CSV chunks contain sources not currently approved in manifest: " + ", ".join(sorted(unexpected_csv)))
    stale_csv = csv_sources & superseded
    if stale_csv:
        errors.append("Superseded sources found in CSV chunks: " + ", ".join(sorted(stale_csv)))
    if any(r.get("status") != "current" for r in csv_rows):
        errors.append("At least one generated CSV chunk is not marked current.")

    if not cfg.index_path.is_file():
        errors.append(f"SQLite index not found: {cfg.index_path}. Run build_index first.")
        return errors, warnings

    try:
        with sqlite3.connect(f"file:{cfg.index_path.as_posix()}?mode=ro", uri=True) as conn:
            meta = dict(conn.execute("SELECT k, v FROM meta").fetchall())
            indexed = conn.execute(
                "SELECT chunk_id, source, status, heading_path, text FROM chunks ORDER BY chunk_id"
            ).fetchall()
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    except Exception as exc:
        errors.append(f"Could not read SQLite index: {exc}")
        return errors, warnings

    if integrity != "ok":
        errors.append(f"SQLite integrity_check returned: {integrity}")

    indexed_ids = {r[0] for r in indexed}
    csv_ids = {r.get("chunk_id", "") for r in csv_rows}
    if indexed_ids != csv_ids:
        errors.append(
            f"CSV/index chunk mismatch: {len(csv_ids - indexed_ids)} CSV-only IDs; "
            f"{len(indexed_ids - csv_ids)} index-only IDs."
        )

    indexed_sources = {r[1] for r in indexed}
    stale_index = indexed_sources & superseded
    if stale_index:
        errors.append("Superseded sources found in SQLite index: " + ", ".join(sorted(stale_index)))
    unexpected_index = indexed_sources - expected_csv_sources
    if unexpected_index:
        errors.append("Unexpected sources found in SQLite index: " + ", ".join(sorted(unexpected_index)))
    if any(r[2] != "current" for r in indexed):
        errors.append("At least one indexed chunk is not marked current.")

    # Compare actual chunk contents as well as IDs, to catch a stale index after CSV edits.
    csv_by_id = {r.get("chunk_id", ""): r for r in csv_rows}
    for chunk_id, source, status, heading, text in indexed:
        csv_row = csv_by_id.get(chunk_id)
        if csv_row and (
            csv_row.get("source") != source
            or csv_row.get("status") != status
            or csv_row.get("heading_path") != heading
            or csv_row.get("text") != text
        ):
            errors.append(f"Indexed content differs from generated CSV for chunk {chunk_id}.")
            break

    if meta.get("n_chunks") and int(meta["n_chunks"]) != len(indexed):
        errors.append(f"Index metadata n_chunks={meta['n_chunks']} but actual rows={len(indexed)}.")
    if meta.get("embedder", "").lower().startswith("lsa"):
        warnings.append("Index uses LSA, not the real transformer embedding model. Semantic results are not a valid BGE acceptance test.")
    elif not meta.get("embedder"):
        errors.append("Index metadata does not identify its embedder.")

    # Methodology version is declared in config and should be present in the current
    # official scales source's extracted content.
    version_chunks = [
        r for r in csv_rows
        if "V3.1" in r.get("source", "") and METHODOLOGY_VERSION.lower() in r.get("text", "").lower()
    ]
    if not version_chunks:
        warnings.append(
            f"Could not find {METHODOLOGY_VERSION} in extracted V3.1 CSV content. "
            "Check the workbook extraction and version label manually."
        )

    if verbose:
        print(f"Manifest: {len(manifest)} entries ({len(current)} current, {len(superseded)} non-current)")
        print(f"CSV chunks: {len(csv_rows)} from {len(csv_sources)} sources")
        print(f"Index chunks: {len(indexed)} from {len(indexed_sources)} sources")
        print(f"Index embedder: {meta.get('embedder', 'UNKNOWN')}; dimension: {meta.get('dim', 'UNKNOWN')}")
        print("Current manifest sources:")
        for name in sorted(current):
            status = "present" if name in csv_sources else "MISSING FROM CSV"
            print(f"  [{status}] {name}")
        print("Non-current manifest sources:")
        for name in sorted(superseded):
            print(f"  [must not be indexed] {name}")

    return errors, warnings


def retrieval_checks(cfg, k: int, verbose: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not GOLD.is_file():
        return [f"Golden test file not found: {GOLD}"], warnings

    with GOLD.open(encoding="utf-8-sig", newline="") as f:
        cases = list(csv.DictReader(f))
    answerable = [r for r in cases if r["kind"].strip().lower() == "answerable"]
    unanswerable = [r for r in cases if r["kind"].strip().lower() == "unanswerable"]
    if not answerable:
        return ["No answerable cases in eval/golden.csv."], warnings

    # Import only when retrieval is requested; --skip-retrieval can be used before
    # installing/loading the local embedding model.
    from aira_rag.retriever import Retriever

    retriever = Retriever(cfg)
    print(f"\nRetrieval evaluation: embedder={retriever.embedder_name}; "
          f"{len(answerable)} answerable; {len(unanswerable)} unanswerable; k={k}")
    print(f"{'mode':<10} {'hit@1':>8} {f'hit@{k}':>8} {'source@k':>10} {'MRR':>8}")

    mode_results = {}
    for mode in ("vector", "hybrid"):
        hit1 = hitk = sourcek = 0
        reciprocal_ranks = []
        misses = []
        for case in answerable:
            result = retriever.search(case["question"], mode=mode)
            rank = next(
                (i for i, p in enumerate(result.passages, 1) if expected_match(p, case)),
                None,
            )
            # Source@k deliberately checks source only, even if the text annotation
            # is incomplete; a source-only case is still meaningful.
            expected_source = case.get("expect_source", "").strip()
            source_rank = next(
                (i for i, p in enumerate(result.passages, 1)
                 if expected_source and re.search(expected_source, p.source, re.I)),
                None,
            )
            hit1 += rank == 1
            hitk += bool(rank and rank <= k)
            sourcek += bool(source_rank and source_rank <= k)
            reciprocal_ranks.append(1 / rank if rank else 0.0)
            if not rank or rank > k:
                misses.append((case["id"], case["question"], result.passages[:3]))
        n = len(answerable)
        mode_results[mode] = (hitk / n, sum(reciprocal_ranks) / n)
        print(f"{mode:<10} {hit1/n:8.1%} {hitk/n:8.1%} "
              f"{sourcek/max(1, sum(bool(x.get('expect_source','').strip()) for x in answerable)):10.1%} "
              f"{sum(reciprocal_ranks)/n:8.3f}")
        if verbose and misses:
            print(f"  {mode} misses:")
            for case_id, question, passages in misses:
                print(f"    {case_id}: {question}")
                for p in passages:
                    print(f"      {p.source} | {p.heading_path} | {p.text[:180]}")

    # Unanswerable cases should generally not retrieve confident evidence.
    confident = 0
    for case in unanswerable:
        if retriever.search(case["question"], mode="hybrid").confident:
            confident += 1
    if unanswerable:
        print(f"Hybrid abstention on unanswerable cases: "
              f"{(len(unanswerable)-confident)/len(unanswerable):.1%} "
              f"({len(unanswerable)-confident}/{len(unanswerable)} correctly not confident)")
        if confident:
            warnings.append(f"{confident}/{len(unanswerable)} unanswerable test questions were marked confident.")

    # A small set of cases has no expected source/heading/text annotation. Those rows
    # are not counted as grounded hits: they should be annotated by a reviewer.
    unannotated = [r["id"] for r in answerable if not any(
        r.get(c, "").strip() for c in ("expect_source", "expect_heading", "expect_text")
    )]
    if unannotated:
        warnings.append("Golden cases need expected-source/text annotations: " + ", ".join(unannotated))

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--k", type=int, default=5, help="Top-k passages counted as a retrieval hit (default: 5)")
    parser.add_argument("--verbose", action="store_true", help="Print retrieved passages for failed cases")
    parser.add_argument("--skip-retrieval", action="store_true", help="Only check manifest, CSV and SQLite integrity")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be at least 1")

    cfg = load()
    print("AIRA RAG knowledge-base acceptance check")
    print(f"Project root: {ROOT}")
    print(f"Methodology version configured in code: {METHODOLOGY_VERSION}\n")

    errors, warnings = static_checks(cfg, args.verbose)
    if not args.skip_retrieval and not errors:
        e2, w2 = retrieval_checks(cfg, args.k, args.verbose)
        errors.extend(e2)
        warnings.extend(w2)

    print("\nRESULT")
    if errors:
        print(f"FAIL: {len(errors)} error(s)")
        for item in errors:
            print(f"  ERROR: {item}")
    else:
        print("PASS: no structural/source-integrity errors found.")
    for item in warnings:
        print(f"  REVIEW: {item}")

    if not args.skip_retrieval and not errors:
        print("\nInterpretation: compare vector vs hybrid hit rates. A high hit@k means")
        print("the expected passage was retrieved within the first k results; it does")
        print("not certify the generated answer. Open the UI in Retrieve-only mode")
        print("and manually verify the source, heading, version and passage text.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
