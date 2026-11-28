"""Minimální klient pro lokální Ollama API (jen standardní knihovna)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable, Iterator

DeltaCallback = Callable[[str, str], None]  # (druh: "content"|"thinking", text)


class OllamaError(RuntimeError):
    pass


class Ollama:
    def __init__(self, url: str, timeout: float = 900.0) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout
        self._caps: dict[str, list[str]] = {}

    # --- nízká úroveň -------------------------------------------------------
    def _request(self, path: str, payload: dict[str, Any] | None = None, method: str = "POST"):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            return urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                body = json.loads(body).get("error", body)
            except ValueError:
                pass
            raise OllamaError(f"Ollama vrátila chybu {e.code}: {body}") from e
        except urllib.error.URLError as e:
            raise OllamaError(
                f"Nemohu se spojit s Ollamou na {self.url} ({e.reason}). Běží služba ollama?"
            ) from e

    def _stream(self, path: str, payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
        with self._request(path, payload) as resp:
            for raw in resp:
                line = raw.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if "error" in obj:
                    raise OllamaError(str(obj["error"]))
                yield obj

    # --- API ----------------------------------------------------------------
    def ping(self) -> bool:
        try:
            with self._request("/api/version", method="GET") as r:
                r.read()
            return True
        except OllamaError:
            return False

    def list_models(self) -> list[str]:
        with self._request("/api/tags", method="GET") as r:
            data = json.load(r)
        return [m["name"] for m in data.get("models", [])]

    def capabilities(self, model: str) -> list[str]:
        if model not in self._caps:
            with self._request("/api/show", {"model": model}) as r:
                data = json.load(r)
            self._caps[model] = list(data.get("capabilities") or [])
        return self._caps[model]

    def pull(self, model: str, on_progress: Callable[[str], None] | None = None) -> None:
        last = ""
        for obj in self._stream("/api/pull", {"model": model, "stream": True}):
            status = obj.get("status", "")
            total, done = obj.get("total"), obj.get("completed")
            if total and done:
                status = f"{status} {done * 100 // total} %"
            if on_progress and status != last:
                on_progress(status)
                last = status

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        think: bool | None = None,
        options: dict[str, Any] | None = None,
        on_delta: DeltaCallback | None = None,
    ) -> dict[str, Any]:
        """Pošle konverzaci a vrátí výslednou zprávu asistenta.

        Odpověď se streamuje; text se průběžně předává do on_delta.
        """
        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": True}
        if tools:
            payload["tools"] = tools
        if think is not None:
            payload["think"] = think
        if options:
            payload["options"] = options

        content: list[str] = []
        thinking: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        stats: dict[str, Any] = {}
        for chunk in self._stream("/api/chat", payload):
            msg = chunk.get("message") or {}
            if msg.get("thinking"):
                thinking.append(msg["thinking"])
                if on_delta:
                    on_delta("thinking", msg["thinking"])
            if msg.get("content"):
                content.append(msg["content"])
                if on_delta:
                    on_delta("content", msg["content"])
            if msg.get("tool_calls"):
                tool_calls.extend(msg["tool_calls"])
            if chunk.get("done"):
                stats = {k: chunk.get(k) for k in ("eval_count", "eval_duration", "prompt_eval_count")}
        result: dict[str, Any] = {"role": "assistant", "content": "".join(content)}
        if thinking:
            result["thinking"] = "".join(thinking)
        if tool_calls:
            result["tool_calls"] = tool_calls
        result["_stats"] = stats
        return result
