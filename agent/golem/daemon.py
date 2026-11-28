"""golem-agentd – trvale běžící agent uživatele.

Poslouchá na unixovém socketu ($XDG_RUNTIME_DIR/golem/agent.sock, přístupný jen
uživateli) a mluví JSON-lines protokolem. Klienti: `golem` (terminál, hlas).
Navíc hlídá stav systému a při problému pošle upozornění na plochu.
"""

from __future__ import annotations

import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
from typing import Any

from . import config as gconfig
from .agent import Agent
from .llm import OllamaError
from .policy import Risk

SESSIONS: dict[str, Agent] = {}
LOCKS: dict[str, threading.Lock] = {}
GLOBAL = threading.Lock()


def get_session(name: str) -> tuple[Agent, threading.Lock]:
    with GLOBAL:
        if name not in SESSIONS:
            SESSIONS[name] = Agent(gconfig.load())
            LOCKS[name] = threading.Lock()
        agent = SESSIONS[name]
        agent.cfg = gconfig.load()  # např. změna modelu se projeví hned
        return agent, LOCKS[name]


class SocketUI:
    def __init__(self, handler: "Handler") -> None:
        self.h = handler

    def on_delta(self, kind: str, text: str) -> None:
        self.h.send({"type": "delta", "kind": kind, "text": text})

    def on_tool(self, name: str, summary: str, risk: Risk) -> None:
        self.h.send({"type": "tool", "name": name, "summary": summary, "risk": risk.value})

    def on_tool_output(self, line: str) -> None:
        self.h.send({"type": "tool_output", "line": line})

    def on_tool_result(self, name: str, result: str) -> None:
        self.h.send({"type": "tool_result", "name": name, "preview": result[:300]})

    def on_status(self, text: str) -> None:
        self.h.send({"type": "status", "text": text})

    def confirm(self, summary: str) -> bool:
        self.h.send({"type": "confirm_request", "summary": summary})
        while True:
            msg = self.h.recv()
            if msg is None:
                return False
            if msg.get("type") == "confirm":
                return bool(msg.get("approved"))


class Handler(socketserver.StreamRequestHandler):
    def send(self, obj: dict[str, Any]) -> None:
        try:
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def recv(self) -> dict[str, Any] | None:
        line = self.rfile.readline()
        if not line:
            return None
        try:
            return json.loads(line)
        except ValueError:
            return {}

    def handle(self) -> None:
        while True:
            msg = self.recv()
            if msg is None:
                return
            kind = msg.get("type")
            session = str(msg.get("session") or "default")
            if kind == "chat":
                agent, lock = get_session(session)
                if not lock.acquire(timeout=1):
                    self.send({"type": "error", "message": "Golem právě pracuje na jiném úkolu v této relaci."})
                    continue
                try:
                    text = agent.run(str(msg.get("text", "")), SocketUI(self))
                    self.send({"type": "done", "text": text})
                except OllamaError as e:
                    self.send({"type": "error", "message": str(e)})
                except Exception as e:  # nechceme spadnout celý démon
                    self.send({"type": "error", "message": f"Vnitřní chyba: {type(e).__name__}: {e}"})
                finally:
                    lock.release()
            elif kind == "reset":
                agent, _ = get_session(session)
                agent.reset()
                self.send({"type": "done", "text": ""})
            elif kind == "ping":
                self.send({"type": "pong", "pid": os.getpid()})
            else:
                self.send({"type": "error", "message": f"Neznámý požadavek {kind!r}"})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


# --- hlídač systému ---------------------------------------------------------

def notify(title: str, body: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Golem", "--icon=dialog-information", title, body],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    print(f"[upozornění] {title}: {body}", flush=True)


def watchdog(interval: int = 600) -> None:
    last_sent: dict[str, float] = {}

    def once(key: str, title: str, body: str, every: int = 6 * 3600) -> None:
        if time.time() - last_sent.get(key, 0) > every:
            last_sent[key] = time.time()
            notify(title, body)

    time.sleep(60)
    while True:
        try:
            for mount in ("/", os.path.expanduser("~")):
                du = shutil.disk_usage(mount)
                pct = du.used * 100 // du.total
                if pct >= 90:
                    once(f"disk:{mount}", "Dochází místo na disku",
                         f"{mount} je zaplněn na {pct} %. Napiš mi „uvolni místo na disku“ a pomůžu.")
            p = subprocess.run(["systemctl", "--failed", "--no-legend", "--plain"],
                               capture_output=True, text=True, timeout=20)
            failed = [ln.split()[0] for ln in p.stdout.splitlines() if ln.strip()]
            if failed:
                once("failed:" + ",".join(sorted(failed)), "Některé služby selhaly",
                     f"Nefunguje: {', '.join(failed[:5])}. Napiš mi „proč selhala služba {failed[0]}“.")
        except Exception as e:
            print(f"[hlídač] chyba: {e}", file=sys.stderr, flush=True)
        time.sleep(interval)


def main() -> None:
    path = gconfig.socket_path()
    if path.exists():
        path.unlink()
    os.umask(0o077)
    server = Server(str(path), Handler)
    os.chmod(path, 0o600)
    if not os.environ.get("GOLEM_NO_WATCHDOG"):
        threading.Thread(target=watchdog, daemon=True).start()
    cfg = gconfig.load()
    print(f"Golem poslouchá na {path} (model {cfg['model']})", flush=True)
    try:
        server.serve_forever()
    finally:
        try:
            path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
