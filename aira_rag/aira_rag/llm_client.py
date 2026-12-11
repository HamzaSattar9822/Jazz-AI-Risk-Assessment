"""Corporate LLM client.

Mirrors the corporate application's integration (backend/app/services/gatekeeper.py and backend/app/config.py):
  * OpenAI-compatible  POST {LLM_BASE_URL}/chat/completions
  * header  Authorization: Bearer {LLM_API_KEY}   (Jazz AIOps meter gateway)
  * body    {"model", "temperature": 0, "max_tokens", "messages"}
  * timeout clamped to 5-45 s, TLS verification controlled by LLM_VERIFY_SSL, redirects NOT followed
  * a truncated generation (finish_reason length/max_tokens) is a failure, never a partial answer
  * nothing about prompts, documents, answers or credentials is logged

Implemented with the standard library (urllib + ssl) so the module adds no HTTP dependency.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

log = logging.getLogger(__name__)

MAX_RESPONSE_BYTES = 1_000_000
_TRUNCATED = {"length", "max_tokens", "max_output_tokens"}


class LLMError(RuntimeError):
    """Raised for any gateway failure. The message never contains credentials or content."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):   # follow_redirects=False, as in the corporate client
        return None


def _is_loopback(host: str) -> bool:
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class CorporateLLM:
    def __init__(self, cfg):
        if not cfg.llm_configured:
            raise LLMError("Corporate LLM is not configured (LLM_BASE_URL / LLM_API_KEY).")
        u = urlparse(cfg.llm_base_url)
        if u.scheme not in ("https", "http") or not u.hostname:
            raise LLMError("LLM_BASE_URL must be an http(s) URL.")
        if u.scheme == "http" and not _is_loopback(u.hostname):
            raise LLMError("LLM_BASE_URL must use https (plain http is allowed for localhost test stubs only).")
        self.endpoint = cfg.llm_base_url.rstrip("/") + "/chat/completions"
        self.model = cfg.llm_model
        self.max_tokens = int(cfg.llm_max_tokens)
        self.extra = dict(cfg.llm_extra_body or {})
        self.timeout = min(max(float(cfg.llm_timeout_seconds), 5.0), 45.0)
        self._key = cfg.llm_api_key
        if cfg.llm_verify_ssl:
            ctx = ssl.create_default_context(cafile=cfg.llm_ca_bundle or None)
        else:   # corporate default for Jazz AIOps (corporate TLS chain); prefer LLM_CA_BUNDLE instead
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        self._opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _NoRedirect())

    def chat(self, messages: list[dict]) -> tuple[str, dict]:
        payload = {"model": self.model, "temperature": 0, "max_tokens": self.max_tokens, "messages": messages}
        for k, v in self.extra.items():
            payload.setdefault(k, v)                       # never lets extra_body override the core fields
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        t0 = time.perf_counter()
        status = "failed"
        try:
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    raw = resp.read(MAX_RESPONSE_BYTES + 1)
            except urllib.error.HTTPError as e:
                status = f"http_{e.code}"
                raise LLMError(f"LLM gateway returned HTTP {e.code}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                status = "unreachable"
                raise LLMError(f"LLM gateway unreachable ({type(e).__name__})") from None
            if len(raw) > MAX_RESPONSE_BYTES:
                raise LLMError("LLM response too large")
            try:
                body = json.loads(raw)
                choice = body["choices"][0]
                finish = choice.get("finish_reason")
                content = choice["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                status = "bad_response"
                raise LLMError("LLM response was not a valid chat completion") from None
            if finish in _TRUNCATED:
                status = "truncated"
                raise LLMError("LLM output truncated")
            usage = _usage(body.get("usage"))
            status = "ok"
            return content, usage
        finally:
            # timings/outcome only - never prompts, documents, answers or credentials
            log.info("corporate LLM call outcome=%s ms=%.0f", status, (time.perf_counter() - t0) * 1000)


def _usage(u) -> dict:
    out = {}
    if isinstance(u, dict):
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if type(u.get(k)) is int and u[k] >= 0:
                out[k] = u[k]
    return out
