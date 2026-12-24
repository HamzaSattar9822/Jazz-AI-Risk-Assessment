"""SEMANTIC-FIRST hybrid retrieval: dense vectors (primary) + SQLite FTS5 BM25 (supplementary), fused by weighted RRF.

Semantic-first means:
  * the vector leg has the larger candidate pool (RAG_VEC_CANDIDATES) and full fusion weight (RAG_W_VEC=1.0);
  * BM25 has a smaller pool (RAG_BM25_CANDIDATES) and a fraction of the weight (RAG_W_BM25=0.35), so a
    BM25-only hit ranks below every semantic candidate; agreement between both legs still lifts a passage;
  * exact identifiers (F2, 8.2, AIRA-RA-03, L5) keep a bonus, which is where keyword search beats embeddings;
  * the abstention gate accepts either strong semantic similarity or strong keyword coverage, so keyword
    search keeps its value for exact terms even though it no longer leads the ranking.

Latency notes: chunk metadata and the vector matrix are loaded once per process;
a search is one FTS query, one matrix-vector product and a few dict lookups.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import Config, load
from .embedders import make_embedder

STOP = set("""a an the and or of to in on for with from by at as is are was were be been being it its this that these those
what whats which who whom whose how why when where does do did can could would should will shall may might must please
tell me us you your our their there here about into than then also any all each per i we they he she not no yes if so
explain define describe mean means meant give show list name""".split())
ID_RE = re.compile(r"\b(?:[A-Za-z]{1,6}-){1,3}[A-Za-z0-9]{1,4}\b|\b\d+(?:\.\d+){1,3}\b|\b[A-Za-z]\d{1,2}\b")
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[./'-][A-Za-z0-9]+)*")


def stem(t: str) -> str:
    t = t.lower().replace("'", "")
    if t.endswith("s") and len(t) > 3:
        t = t[:-1]
    return t[:5] if len(t) > 5 else t


@dataclass
class Passage:
    rowid: int
    chunk_id: str
    source: str
    authority: str
    category: str
    kind: str
    locator: str
    heading_path: str
    text: str
    score: float = 0.0
    vec_cos: float = 0.0
    bm25_rank: int = 0
    vec_rank: int = 0
    coverage: float = 0.0


@dataclass
class Retrieval:
    passages: list[Passage]
    confident: bool
    top_coverage: float = 0.0
    top_cos: float = 0.0
    debug: dict = field(default_factory=dict)


class Retriever:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or load()
        path = Path(self.cfg.index_path)
        if not path.is_file():
            raise FileNotFoundError(f"Index missing: {path}. Run build_csv then build_index.")
        self.path = path
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        meta = dict(conn.execute("SELECT k, v FROM meta").fetchall())
        rows = conn.execute("SELECT * FROM chunks WHERE status='current' ORDER BY rowid").fetchall()
        vecs = conn.execute("SELECT rowid, dim, vec FROM vectors ORDER BY rowid").fetchall()
        conn.close()
        self.embedder_name = meta["embedder"]
        if self.cfg.require_transformers and self.embedder_name.startswith("lsa"):
            raise RuntimeError("This index was built with the non-transformer LSA fallback. Rebuild with the local transformer.")
        self.rows = {r["rowid"]: r for r in rows}
        self.by_chunk_id = {r["chunk_id"]: r["rowid"] for r in rows}
        self.children: dict[str, list[int]] = {}
        for r in rows:
            if r["parent_id"]:
                self.children.setdefault(r["parent_id"], []).append(r["rowid"])
        self.ids = np.array([v["rowid"] for v in vecs])
        self.M = np.vstack([np.frombuffer(v["vec"], dtype=np.float32) for v in vecs])
        self._pos = {int(r): i for i, r in enumerate(self.ids)}
        self.embedder = make_embedder(self.cfg, index_dir=path.parent, name=self.embedder_name)
        probe = self.embedder.embed_query("dimension check")
        if probe.shape[0] != self.M.shape[1]:
            raise RuntimeError(f"Query embedding is {probe.shape[0]}-d but the index holds {self.M.shape[1]}-d vectors: "
                               "the embedding model differs from the one that built the index. Rebuild the index.")
        self._qcache: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()
        # document frequencies (stemmed) for IDF-weighted coverage
        self.df: dict[str, int] = {}
        self.stems: dict[int, set[str]] = {}
        for r in rows:
            toks = {stem(w) for w in WORD_RE.findall(f"{r['heading_path']} {r['text']}".lower())}
            self.stems[r["rowid"]] = toks
            for t in toks:
                self.df[t] = self.df.get(t, 0) + 1
        self.N = len(rows)
        self.synonyms = {}
        sp = Path(self.cfg.synonyms_path)
        if sp.is_file():
            self.synonyms = {k.lower(): v for k, v in json.loads(sp.read_text(encoding="utf-8")).items()}

    # ------------------------------------------------------------ query analysis
    def terms(self, q: str) -> list[str]:
        out = []
        for w in WORD_RE.findall(q.lower()):
            if w in STOP or (len(w) < 2 and not w.isdigit()):
                continue
            if w not in out:
                out.append(w)
        return out[:20]

    def expansions(self, q: str) -> list[str]:
        ql = " " + re.sub(r"[^a-z0-9/ ]+", " ", q.lower()) + " "
        extra: list[str] = []
        for key, vals in self.synonyms.items():
            if f" {key} " in ql:
                extra += [v for v in vals if v not in extra]
        return extra[:12]

    @staticmethod
    def _phrase(p: str) -> str:
        return '"' + re.sub(r'["]', " ", p).strip() + '"'

    def fts_query(self, q: str) -> str:
        terms = self.terms(q)
        parts = []
        for t in terms:
            parts.append(self._phrase(t.replace("/", " ").replace("-", " ").replace(".", " ")))
        content = [t for t in re.findall(r"[a-z0-9]+", q.lower()) if t not in STOP]
        for a, b in zip(content, content[1:]):          # adjacent-pair phrases reward exact wording
            parts.append(self._phrase(f"{a} {b}"))
        for e in self.expansions(q):
            parts.append(self._phrase(e))
        return " OR ".join(dict.fromkeys(parts))

    def idf(self, s: str) -> float:
        return math.log(1 + (self.N + 1) / (self.df.get(s, 0) + 0.5))

    def alt_stems(self, q: str, terms: list[str]) -> dict[str, set[str]]:
        """term -> stems of its synonym expansions (a matched synonym key covers each word in the key)."""
        ql = " " + re.sub(r"[^a-z0-9/ ]+", " ", q.lower()) + " "
        alts: dict[str, set[str]] = {}
        for key, vals in self.synonyms.items():
            if f" {key} " in ql:
                alt = {stem(w) for v in vals for w in WORD_RE.findall(v.lower())}
                for w in key.split():
                    if w in terms:
                        alts.setdefault(w, set()).update(alt)
        return alts

    def coverage(self, terms: list[str], rowid: int, alts: dict[str, set[str]] | None = None) -> float:
        if not terms:
            return 0.0
        have = self.stems[rowid]
        alts = alts or {}
        w_all = w_hit = 0.0
        for t in terms:
            st = stem(t)
            w = self.idf(st)
            w_all += w
            if st in have or (alts.get(t) and alts[t] & have):
                w_hit += w
        return w_hit / w_all if w_all else 0.0

    # ------------------------------------------------------------ retrieval legs
    def bm25(self, q: str, n: int) -> list[int]:
        match = self.fts_query(q)
        if not match:
            return []
        conn = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        try:
            cur = conn.execute(
                "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts, 2.0, 1.0) LIMIT ?",
                (match, n))
            return [r[0] for r in cur.fetchall() if r[0] in self.rows]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def qvec(self, q: str) -> np.ndarray:
        with self._lock:
            v = self._qcache.get(q)
            if v is None:
                v = self.embedder.embed_query(q)
                if len(self._qcache) > 512:
                    self._qcache.clear()
                self._qcache[q] = v
            return v

    def vector(self, q: str, n: int) -> tuple[list[int], dict[int, float]]:
        sims = self.M @ self.qvec(q)
        top = np.argpartition(-sims, min(n, len(sims) - 1))[:n]
        top = top[np.argsort(-sims[top])]
        return [int(self.ids[i]) for i in top], {int(self.ids[i]): float(sims[i]) for i in top}

    # ------------------------------------------------------------ main entry
    @staticmethod
    def normalize_query(question: str) -> str:
        """Normalize governance terminology for retrieval only."""
        q = re.sub(r"\s+", " ", question).strip()

        replacements = (
            (r"\bwho is responsible for signing off on\b",
             "who approves"),
            (r"\bwho is responsible for approving\b",
             "who approves"),
            (r"\bwho needs to sign off on\b",
             "who approves"),
            (r"\bsigning off\b", "approval"),
            (r"\bsigns off\b", "approves"),
            (r"\bsign[- ]off\b", "approval"),
            (r"\bclassified as\b", ""),
            (r"\bcategorised as\b", ""),
            (r"\bcategorized as\b", ""),
            (r"\bunder the current methodology\b", ""),
        )

        for pattern, replacement in replacements:
            q = re.sub(pattern, replacement, q, flags=re.I)

        # Expand severity terminology only where the query
        # does not already contain an explicit tier number.
        if not re.search(r"\btier\s*\d+\b", q, re.I):
            tiers = {
                "low": 1,
                "medium": 2,
                "high": 3,
                "critical": 4,
            }

            severities = [
                name for name in tiers
                if re.search(rf"\b{name}\s+risk\b", q, re.I)
            ]

            if len(severities) == 1:
                severity = severities[0]
                tier = tiers[severity]

                q = re.sub(
                    rf"\b{severity}\s+risk\b",
                    f"Tier {tier} {severity} risk",
                    q,
                    flags=re.I
                )

        return re.sub(r"\s+", " ", q).strip()


    def search(self, question: str, mode: str = "hybrid") -> Retrieval:
        cfg = self.cfg
        q = self.normalize_query(question)[:1000]
        terms = self.terms(q)
        b_list = self.bm25(q, cfg.bm25_candidates) if mode in ("hybrid", "bm25") else []
        v_list, cos = self.vector(q, cfg.vec_candidates) if mode in ("hybrid", "vector") else ([], {})
        b_rank = {r: i + 1 for i, r in enumerate(b_list)}
        v_rank = {r: i + 1 for i, r in enumerate(v_list)}
        fused = fuse(v_list, b_list, cfg.w_vec, cfg.w_bm25, cfg.rrf_k)

        alts = self.alt_stems(q, terms)
        ids = {m.group(0).lower() for m in ID_RE.finditer(q)}
        for r in list(fused):
            row = self.rows[r]
            hay = f"{row['heading_path']} {row['text']}".lower()
            bonus = 0.0
            if ids and any(i in hay for i in ids):
                bonus += cfg.id_bonus                            # exact identifier (6.1.2, AIRA-RA-03, L5, C4)
            cov = self.coverage(terms, r, alts)
            bonus += cfg.coverage_bonus * cov
            if row["authority"] == "official":
                bonus += 0.001
            fused[r] += bonus

        # collapse row chunks into their whole-table chunk when several rows of one table matched
        ordered = sorted(fused, key=fused.get, reverse=True)
        top_pool = ordered[:max(cfg.vec_candidates, cfg.bm25_candidates)]
        groups: dict[str, list[int]] = {}
        for r in top_pool:
            pid = self.rows[r]["parent_id"]
            if pid:
                groups.setdefault(pid, []).append(r)
        for pid, kids in groups.items():
            if len(kids) >= 2 and pid in self.by_chunk_id:
                parent = self.by_chunk_id[pid]
                fused[parent] = max(fused.get(parent, 0), max(fused[k] for k in kids)) + 0.001
                for k in kids:
                    fused.pop(k, None)
        ordered = sorted(fused, key=fused.get, reverse=True)

        passages: list[Passage] = []
        seen_text: set[str] = set()
        budget = cfg.context_char_budget
        top_score = fused[ordered[0]] if ordered else 0
        for r in ordered:
            if len(passages) >= cfg.top_k:
                break
            if passages and fused[r] < cfg.rel_cutoff * top_score:
                break
            row = self.rows[r]
            sig = re.sub(r"\W+", "", row["text"].lower())[:200]
            if sig in seen_text:
                continue
            if passages and len(row["text"]) > budget:
                continue
            seen_text.add(sig)
            budget -= len(row["text"])
            passages.append(Passage(
                r, row["chunk_id"], row["source"], row["authority"], row["category"], row["kind"],
                row["locator"], row["heading_path"], row["text"], fused[r],
                cos.get(r) if r in cos else float(self.M[self._pos[r]] @ self.qvec(q)),
                b_rank.get(r, 0), v_rank.get(r, 0), self.coverage(terms, r, alts)))

        top_cov = max((p.coverage for p in passages), default=0.0)
        top_cos = max((p.vec_cos for p in passages), default=0.0)
        confident = gate(passages, cfg, mode)
        return Retrieval(passages, confident, top_cov, top_cos,
                         {"fts": self.fts_query(q), "terms": terms, "expansions": self.expansions(q)})


def fuse(v_list: list[int], b_list: list[int], w_vec: float, w_bm25: float, k: int = 60) -> dict[int, float]:
    """Weighted reciprocal-rank fusion. Semantic list first; with w_vec > w_bm25 the semantic order dominates."""
    fused: dict[int, float] = {}
    for i, r in enumerate(v_list, 1):
        fused[r] = fused.get(r, 0.0) + w_vec / (k + i)
    for i, r in enumerate(b_list, 1):
        fused[r] = fused.get(r, 0.0) + w_bm25 / (k + i)
    return fused


def gate(passages: list[Passage], cfg: Config, mode: str = "hybrid") -> bool:
    """Abstention gate: confident if either signal is strong.

    semantic : best cosine >= min_vec_cosine
    keyword  : best IDF term coverage >= min_term_coverage (and, only if configured, that passage's
               cosine >= keyword_gate_min_cos; the floor is off by default)
    """
    if not passages:
        return False
    if max(p.vec_cos for p in passages) >= cfg.min_vec_cosine:
        return True
    floor = -1.0 if mode == "bm25" else cfg.keyword_gate_min_cos
    return any(p.coverage >= cfg.min_term_coverage and p.vec_cos >= floor for p in passages)
