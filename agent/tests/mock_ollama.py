"""Falešný Ollama server pro testy: přehrává připravené odpovědi."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockOllama:
    def __init__(self, script: list[dict], caps: list[str] | None = None) -> None:
        self.script = list(script)
        self.caps = caps if caps is not None else ["completion", "tools"]
        self.requests: list[dict] = []
        self.pulls: list[str] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/version":
                    self._json({"version": "0.40.17"})
                elif self.path == "/api/tags":
                    self._json({"models": [{"name": "test:latest"}]})
                else:
                    self.send_error(404)

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    self._json({"capabilities": outer.caps})
                    return
                if self.path == "/api/pull":
                    outer.pulls.append(payload.get("model"))
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    for obj in ({"status": "pulling manifest"},
                                {"status": "pulling abc", "total": 100, "completed": 40},
                                {"status": "pulling abc", "total": 100, "completed": 100},
                                {"status": "success"}):
                        self.wfile.write((json.dumps(obj) + "\n").encode())
                        self.wfile.flush()
                    return
                if self.path != "/api/chat":
                    self.send_error(404)
                    return
                outer.requests.append(payload)
                step = outer.script.pop(0) if outer.script else {"content": "hotovo"}
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                chunks = []
                text = step.get("content", "")
                for i in range(0, len(text), 5):
                    chunks.append({"message": {"role": "assistant", "content": text[i:i + 5]}, "done": False})
                if step.get("tool_calls"):
                    chunks.append({"message": {"role": "assistant", "content": "",
                                               "tool_calls": step["tool_calls"]}, "done": False})
                chunks.append({"message": {"role": "assistant", "content": ""}, "done": True,
                               "eval_count": 10, "eval_duration": 1_000_000_000})
                for ch in chunks:
                    self.wfile.write((json.dumps(ch) + "\n").encode())
                    self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()  # jinak by spojení k „vypnuté“ Ollamě viselo, ne selhalo


def call(name: str, **args) -> dict:
    return {"function": {"name": name, "arguments": args}}
