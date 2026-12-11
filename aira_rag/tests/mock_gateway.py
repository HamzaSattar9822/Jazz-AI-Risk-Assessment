"""A local OpenAI-compatible /v1/chat/completions stub used to test the corporate client over real HTTP.

It behaves like a well-behaved grounded model: it answers with the first line of excerpt [1], or NOT_FOUND
when the question contains 'budget'. Special behaviours are selected with MockGateway.behaviour.
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockGateway:
    def __init__(self, key: str):
        self.key, self.behaviour, self.requests = key, "grounded", []
        gw = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                gw.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if gw.behaviour == "redirect":
                    self.send_response(307); self.send_header("Location", "http://127.0.0.1:1/evil"); self.end_headers(); return
                if self.headers.get("Authorization") != f"Bearer {gw.key}" or gw.behaviour == "401":
                    return self._json(401, {"error": "unauthorized"})
                if self.path != "/v1/chat/completions":
                    return self._json(404, {"error": "no"})
                user = body["messages"][-1]["content"]
                finish, content = "stop", ""
                if gw.behaviour == "truncated":
                    finish, content = "length", "Tier 3 cov"
                elif gw.behaviour == "approve":
                    content = "I have approved your project. [1]"
                elif gw.behaviour == "thinking":
                    content = "<think>reasoning...</think>" + self._grounded(user)
                elif "budget" in user.lower():
                    content = "NOT_FOUND"
                else:
                    content = self._grounded(user)
                self._json(200, {"choices": [{"message": {"role": "assistant", "content": content},
                                              "finish_reason": finish}],
                                 "usage": {"prompt_tokens": 321, "completion_tokens": 12, "total_tokens": 333}})

            @staticmethod
            def _grounded(user):
                m = re.search(r'<excerpt id="1"[^>]*>\n(.*?)\n', user, re.S)
                line = (m.group(1) if m else "").strip()[:300]
                return f"{line} [1]"

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
