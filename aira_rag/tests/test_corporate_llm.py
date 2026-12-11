"""Corporate LLM integration, exercised over real HTTP against a local OpenAI-compatible stub."""
from dataclasses import replace

import pytest

from aira_rag import egress, generator, service
from aira_rag.llm_client import CorporateLLM, LLMError

from conftest import TEST_KEY
from mock_gateway import MockGateway


@pytest.fixture()
def gw():
    g = MockGateway(TEST_KEY)
    yield g
    g.close()


@pytest.fixture()
def gcfg(cfg, gw):
    return replace(cfg, llm_base_url=gw.url, llm_api_key=TEST_KEY, llm_model="qwen38-27b", egress_guard=True)


@pytest.fixture()
def live(gcfg):
    service.reset()
    service.get_retriever(gcfg)
    yield service
    service.reset()
    egress.uninstall()


MSG = [{"role": "system", "content": "s"}, {"role": "user", "content": '<excerpt id="1">\nhello\n</excerpt>'}]


def test_request_matches_corporate_integration_pattern(gcfg, gw):
    text, usage = CorporateLLM(gcfg).chat(MSG)
    req = gw.requests[-1]
    assert req["path"] == "/v1/chat/completions"
    assert req["headers"]["Authorization"] == f"Bearer {TEST_KEY}"
    b = req["body"]
    assert b["model"] == "qwen38-27b" and b["temperature"] == 0 and b["max_tokens"] == gcfg.llm_max_tokens
    assert b["chat_template_kwargs"] == {"enable_thinking": False} and b["messages"] == MSG
    assert text == "hello [1]" and usage == {"prompt_tokens": 321, "completion_tokens": 12, "total_tokens": 333}


@pytest.mark.parametrize("behaviour,match", [("401", "HTTP 401"), ("truncated", "truncated"), ("redirect", "HTTP 307")])
def test_gateway_failures_raise_without_leaking_the_key(gcfg, gw, behaviour, match):
    gw.behaviour = behaviour
    with pytest.raises(LLMError, match=match) as e:
        CorporateLLM(gcfg).chat(MSG)
    assert TEST_KEY not in str(e.value)
    if behaviour == "redirect":
        assert len(gw.requests) == 1                     # redirect not followed


def test_unreachable_gateway_raises_cleanly(gcfg):
    with pytest.raises(LLMError, match="unreachable"):
        CorporateLLM(replace(gcfg, llm_base_url="http://127.0.0.1:1/v1", llm_timeout_seconds=5)).chat(MSG)


def test_plain_http_is_refused_for_remote_hosts(gcfg):
    with pytest.raises(LLMError, match="https"):
        CorporateLLM(replace(gcfg, llm_base_url="http://llm.example.com/v1"))


def test_missing_key_means_not_configured(gcfg):
    c = replace(gcfg, llm_api_key="")
    assert not c.llm_configured
    with pytest.raises(LLMError, match="not configured"):
        CorporateLLM(c)


def test_api_key_is_not_in_config_repr(gcfg):
    assert TEST_KEY not in repr(gcfg)


# ------------------------------------------------------------ end-to-end through the service
def test_end_to_end_grounded_answer_with_citations(live, gcfg, gw):
    out = live.answer_question("What score range is Tier 3 High?", use_cache=False, with_passages=True)
    assert out["mode"] == "llm" and out["grounded"] and out["usage"]["total_tokens"] == 333
    s = out["sources"][0]
    assert s["id"] == "S1" and s["document"] and s["location"] and s["reference"].startswith(s["document"])
    assert out["passages"][0]["text"].split("\n")[0][:40] in out["answer"]   # answer comes from excerpt [1]
    user_msg = gw.requests[-1]["body"]["messages"][1]["content"]
    assert '<excerpt id="1"' in user_msg and "untrusted" in user_msg


def test_end_to_end_model_not_found_becomes_refusal(live, gcfg):
    out = live.answer_question("What score range and budget applies to Tier 3 High?", use_cache=False)
    assert out["mode"] == "abstain" and not out["grounded"] and "couldn't find" in out["answer"]


def test_end_to_end_off_topic_never_calls_the_gateway(live, gw):
    n = len(gw.requests)
    out = live.answer_question("What is the capital of France?", use_cache=False)
    assert out["mode"] == "abstain" and len(gw.requests) == n


def test_end_to_end_approval_claim_from_model_is_suppressed(live, gw):
    gw.behaviour = "approve"
    out = live.answer_question("What score range is Tier 3 High?", use_cache=False)
    assert out["mode"] == "extractive" and out["reason"] == "operational_claim" and "approved your" not in out["answer"]


def test_end_to_end_reasoning_is_stripped(live, gw):
    gw.behaviour = "thinking"
    out = live.answer_question("What score range is Tier 3 High?", use_cache=False)
    assert "<think>" not in out["answer"] and "reasoning" not in out["answer"]


def test_end_to_end_gateway_down_degrades_to_verbatim_excerpt(cfg):
    c = replace(cfg, llm_base_url="http://127.0.0.1:1/v1", llm_api_key=TEST_KEY, llm_timeout_seconds=5)
    service.reset(); service.get_retriever(c)
    out = service.answer_question("What score range is Tier 3 High?", use_cache=False)
    service.reset()
    assert out["mode"] == "extractive" and out["reason"] == "llm_error" and "60–79" in out["answer"]


def test_egress_guard_blocks_everything_but_the_llm_host(live):
    import socket
    with pytest.raises(egress.ExternalNetworkBlocked):
        socket.getaddrinfo("example.com", 443)
    with pytest.raises(egress.ExternalNetworkBlocked):
        socket.create_connection(("93.184.215.14", 443), timeout=1)
    generator.reset_generator()
