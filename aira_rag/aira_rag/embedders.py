"""Dense embedders. All return L2-normalised float32 matrices, so dot product == cosine similarity.

  transformer : a sentence-transformers model loaded from a LOCAL FOLDER (default models/bge-small-en-v1.5).
                A name that is not an existing directory is rejected, so the Hub is never contacted.
  lsa         : TF-IDF + truncated SVD. NOT a transformer; used by the test-suite and offline dev only.
"""
from __future__ import annotations

import logging
import pickle
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


def _norm(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.clip(n, 1e-9, None)


class Embedder:
    name = "base"

    def fit(self, passages: list[str]) -> None: ...
    def embed_passages(self, texts: list[str]) -> np.ndarray: raise NotImplementedError
    def embed_query(self, text: str) -> np.ndarray: raise NotImplementedError
    def save(self, path: Path) -> None: ...


def _load_sentence_transformer(model_dir: Path):
    """Isolated so tests can substitute a stand-in. Never downloads."""
    from sentence_transformers import SentenceTransformer  # heavy import, lazy
    return SentenceTransformer(str(model_dir), device="cpu", local_files_only=True)


class TransformerEmbedder(Embedder):
    def __init__(self, model_dir: Path, query_prefix: str = ""):
        model_dir = Path(model_dir)
        if not model_dir.is_dir():
            raise RuntimeError(
                f"Embedding model folder not found: {model_dir}. Copy the model there (see models/README.md); "
                "this system never downloads models.")
        self.name = f"transformer:{model_dir.name}"
        self.query_prefix = query_prefix
        self._m = _load_sentence_transformer(model_dir)

    def embed_passages(self, texts):
        return _norm(self._m.encode(list(texts), batch_size=32, normalize_embeddings=True,
                                    show_progress_bar=False, convert_to_numpy=True))

    def embed_query(self, text):
        return _norm(self._m.encode([self.query_prefix + text], normalize_embeddings=True,
                                    show_progress_bar=False, convert_to_numpy=True))[0]


class LSAEmbedder(Embedder):
    name = "lsa"

    def __init__(self, dims: int = 160):
        self.dims, self.vec, self.svd = dims, None, None

    def fit(self, passages):
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, strip_accents="unicode")
        X = self.vec.fit_transform(passages)
        k = max(2, min(self.dims, X.shape[0] - 1, X.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=k, random_state=7).fit(X)

    def embed_passages(self, texts):
        return _norm(self.svd.transform(self.vec.transform(texts)))

    def embed_query(self, text):
        return self.embed_passages([text])[0]

    def save(self, path):
        path.write_bytes(pickle.dumps((self.vec, self.svd)))

    @classmethod
    def load(cls, path):
        e = cls()
        e.vec, e.svd = pickle.loads(path.read_bytes())  # trusted, locally-built, test/dev only
        return e


def make_embedder(cfg, for_build: bool = False, index_dir: Path | None = None, name: str | None = None) -> Embedder:
    """`name` (recorded in the index) wins at query time so query and passage vectors always match."""
    want = (name or cfg.embedder or "transformer").split(":")[0]
    if want == "transformer":
        recorded = name.split(":", 1)[1] if name and ":" in name else None
        model_dir = Path(cfg.embed_model_dir)
        if recorded and model_dir.name != recorded:
            raise RuntimeError(f"Index was built with embedding model '{recorded}' but RAG_EMBED_MODEL_DIR points to "
                               f"'{model_dir.name}'. Rebuild the index or point at the original model.")
        return TransformerEmbedder(model_dir, cfg.resolved_query_prefix)
    if want == "lsa":
        if cfg.require_transformers:
            raise RuntimeError("LSA is not a transformer. Provide the local model folders, "
                               "or set RAG_REQUIRE_TRANSFORMERS=false for tests/dev.")
        if for_build:
            return LSAEmbedder()
        return LSAEmbedder.load(index_dir / (cfg.index_path.stem + ".lsa.pkl"))
    raise ValueError(f"unknown embedder {want!r}")
