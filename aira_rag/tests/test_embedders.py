"""Plumbing of the local transformer embedding path, using stand-ins (no weights are available in CI).
The real model is verified on the target machine with: python -m aira_rag.check_setup"""
import numpy as np
import pytest

from aira_rag import embedders


class FakeST:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kw):
        self.calls.append((list(texts), kw))
        rng = np.random.default_rng(len(texts[0]))
        return rng.normal(size=(len(texts), 8)).astype(np.float32)


def test_embedder_requires_an_existing_local_folder(tmp_path):
    with pytest.raises(RuntimeError, match="never downloads"):
        embedders.TransformerEmbedder(tmp_path / "BAAI-not-here")


def test_embedder_normalises_and_prefixes_queries_only(tmp_path, monkeypatch):
    fake = FakeST()
    monkeypatch.setattr(embedders, "_load_sentence_transformer", lambda d: fake)
    e = embedders.TransformerEmbedder(tmp_path, query_prefix="PFX: ")
    m = e.embed_passages(["a", "b"])
    q = e.embed_query("hello")
    assert np.allclose(np.linalg.norm(m, axis=1), 1) and np.isclose(np.linalg.norm(q), 1)
    assert fake.calls[0][0] == ["a", "b"] and fake.calls[1][0] == ["PFX: hello"]


def test_model_mismatch_with_index_is_rejected(cfg, tmp_path):
    from dataclasses import replace
    c = replace(cfg, embedder="transformer", embed_model_dir=tmp_path / "other-model", require_transformers=True)
    with pytest.raises(RuntimeError, match="Rebuild the index"):
        embedders.make_embedder(c, name="transformer:bge-small-en-v1.5")


def test_bge_prefix_is_automatic_only_for_bge(cfg, tmp_path):
    from dataclasses import replace
    assert replace(cfg, embed_model_dir=tmp_path / "bge-small-en-v1.5").resolved_query_prefix.startswith("Represent")
    assert replace(cfg, embed_model_dir=tmp_path / "e5-small").resolved_query_prefix == ""
