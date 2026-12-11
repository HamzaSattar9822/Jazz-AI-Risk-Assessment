from dataclasses import replace

import pytest

from aira_rag import egress


@pytest.fixture(autouse=True)
def clean():
    egress.uninstall()
    yield
    egress.uninstall()


def test_only_llm_host_and_extras_are_allowed(cfg):
    egress.install(replace(cfg, llm_base_url="https://10.20.30.40/v1", egress_allow="10.9.9.9, proxy.corp"))
    egress._check_connect(("10.20.30.40", 443))           # LLM host
    egress._check_connect(("10.9.9.9", 8080))             # explicit extra (e.g. proxy)
    egress._check_connect(("127.0.0.1", 8088))            # loopback
    with pytest.raises(egress.ExternalNetworkBlocked):
        egress._check_connect(("10.20.30.41", 443))
    assert "proxy.corp" in egress._allowed_names


def test_hf_hub_is_forced_offline(cfg):
    import os
    egress.install(cfg)
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"


def test_no_other_http_client_in_package():
    """The only outbound call site is llm_client.py."""
    from pathlib import Path
    pkg = Path(__file__).resolve().parents[1] / "aira_rag"
    users = [p.name for p in pkg.glob("*.py") if any(s in p.read_text() for s in
             ("urllib.request", "import requests", "import httpx", "http.client"))]
    assert users == ["llm_client.py"]
