"""Testing web server: JSON API + single-file UI. Standard library only (no web framework dependency).

    python -m aira_rag.server                # http://127.0.0.1:8088  (RAG_HOST / RAG_PORT to change)
Endpoints
  GET  /              the UI (ui/index.html, no external assets)
  GET  /api/health    readiness: chunk count, embedder, whether the corporate LLM is configured (never its URL/key)
  POST /api/search    retrieval only: passages with cosine / vector rank / BM25 rank / fused score (0 LLM tokens)
  POST /api/ask       grounded answer + citations + the same passage scores
If RAG_SERVER_TOKEN is set, /api/* requires the header  X-RAG-Token: <token>.
"""
from __future__ import annotations

import hmac
import json
import logging
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import egress, guardrails, service
from .config import Config, load

UI = Path(__file__).resolve().parents[1] / "ui" / "index.html"
MAX_BODY = 8192
MODES = ("hybrid", "vector", "bm25")
log = logging.getLogger(__name__)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def parse_query(body: bytes) -> tuple[str, str]:
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise ApiError(422, "Body must be JSON.")
    if not isinstance(data, dict):
        raise ApiError(422, "Body must be a JSON object.")
    q, mode = data.get("question"), data.get("mode", "hybrid")
    if not isinstance(q, str) or not q.strip() or len(q) > 1000:
        raise ApiError(422, "question must be a non-empty string of at most 1000 characters.")
    if mode not in MODES:
        raise ApiError(422, "mode must be one of: hybrid, vector, bm25.")
    return q, mode


def make_handler(cfg: Config):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AIRA-RAG"
        sys_version = ""

        def log_message(self, fmt, *args):            # path + status only; never bodies
            log.info("%s %s", self.command, self.path.split("?")[0][:100])

        def _send(self, status: int, payload, ctype="application/json; charset=utf-8"):
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _auth(self):
            if cfg.server_token and not hmac.compare_digest(self.headers.get("X-RAG-Token", ""), cfg.server_token):
                raise ApiError(401, "Unauthorized.")

        def _retriever(self):
            try:
                return service.get_retriever(cfg)
            except Exception:
                log.exception("retriever not ready")
                raise ApiError(503, "Knowledge base not ready. Check the server log.")

        def do_GET(self):
            path = self.path.split("?")[0]
            try:
                if path == "/":
                    return self._send(200, UI.read_bytes(), "text/html; charset=utf-8")
                if path == "/api/health":
                    self._auth()
                    R = self._retriever()
                    return self._send(200, {"status": "ok", "chunks": R.N, "embedder": R.embedder_name,
                                            "llm_configured": cfg.llm_configured, "egress_guard": egress.active(),
                                            "retrieval": "semantic-first hybrid",
                                            "min_vec_cosine": cfg.min_vec_cosine})
                raise ApiError(404, "Not found.")
            except ApiError as e:
                self._send(e.status, {"detail": e.detail})

        def do_POST(self):
            path = self.path.split("?")[0]
            try:
                if path not in ("/api/search", "/api/ask"):
                    raise ApiError(404, "Not found.")
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(min(n, 65536))      # always drain, so Windows doesn't reset the connection
                if n > MAX_BODY:
                    self.close_connection = True
                    raise ApiError(413, "Request too large.")
                self._auth()
                if "application/json" not in (self.headers.get("Content-Type") or ""):
                    raise ApiError(415, "Content-Type must be application/json.")
                q, mode = parse_query(body)
                R = self._retriever()
                if path == "/api/search":
                    if guardrails.check_question(q):
                        raise ApiError(400, "This request is not allowed.")
                    res = R.search(q, mode)
                    return self._send(200, {
                        "mode": mode, "confident": res.confident, "top_cos": round(res.top_cos, 4),
                        "top_coverage": round(res.top_coverage, 3),
                        "passages": [service.passage_view(p, i) for i, p in enumerate(res.passages, 1)]})
                return self._send(200, service.answer_question(q, with_passages=True, mode=mode))
            except ApiError as e:
                self._send(e.status, {"detail": e.detail})
            except Exception:
                log.exception("request failed")
                self._send(500, {"detail": "Internal error."})

        def do_PUT(self): self._send(405, {"detail": "Method not allowed."})
        do_DELETE = do_PATCH = do_PUT

    return Handler


def create_server(cfg: Config | None = None, host: str | None = None, port: int | None = None) -> ThreadingHTTPServer:
    cfg = cfg or load()
    return ThreadingHTTPServer((host or cfg.host, cfg.port if port is None else port), make_handler(cfg))


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = load()
    if cfg.egress_guard:
        egress.install(cfg)
    service.get_retriever(cfg)                       # load index + embedder once, fail fast
    srv = create_server(cfg, port=a.port)
    if not re.fullmatch(r"127\.\d+\.\d+\.\d+|localhost|::1", cfg.host):
        log.warning("Listening on %s (not loopback). Set RAG_SERVER_TOKEN and put it behind TLS.", cfg.host)
    print(f"AIRA RAG test UI on http://{srv.server_address[0]}:{srv.server_address[1]}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
