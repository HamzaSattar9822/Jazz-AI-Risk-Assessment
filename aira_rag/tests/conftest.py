import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aira_rag import build_csv, build_index, egress, service  # noqa: E402
from aira_rag.config import Config  # noqa: E402

TEST_KEY = "sk-test-corporate-key-0123456789"


@pytest.fixture(scope="session")
def cfg(tmp_path_factory):
    """Index built from the real source documents with the LSA stand-in embedder (no model weights in CI).
    LSA cosines don't separate on/off-topic as well as the real transformer, so the tests pin the cosine gate
    high and let the keyword path decide; the gate logic itself is unit-tested separately."""
    d = tmp_path_factory.mktemp("kb")
    c = Config(csv_dir=d / "csv", index_path=d / "idx.sqlite3", embedder="lsa", require_transformers=False,
               egress_guard=False, llm_base_url="", llm_api_key="", min_vec_cosine=0.99,
               min_term_coverage=0.4)
    build_csv.build(c)
    build_index.build(c)
    return c


@pytest.fixture()
def llm_cfg(cfg):
    """Corporate LLM 'configured' (calls are faked or go to a local stub)."""
    return replace(cfg, llm_base_url="http://127.0.0.1:9/v1", llm_api_key=TEST_KEY)


@pytest.fixture()
def svc(cfg):
    service.reset()
    service.get_retriever(cfg)
    yield service
    service.reset()
    egress.uninstall()
