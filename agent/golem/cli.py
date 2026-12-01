"""golem – terminálový a hlasový klient."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import config as gconfig
from . import tools
from .agent import Agent
from .llm import Ollama, OllamaError
from .policy import Risk

TTY = sys.stdout.isatty()


def c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if TTY else text


DIM, BOLD, CYAN, YELLOW, RED, GREEN = "2", "1", "36", "33", "31", "32"

TOOL_LABELS = {
    "run_command": "spouštím příkaz",
    "read_file": "čtu soubor",
    "list_directory": "procházím složku",
    "write_file": "zapisuji soubor",
    "system_info": "zjišťuji stav počítače",
    "service_status": "kontroluji službu",
    "restart_service": "restartuji službu",
    "search_packages": "hledám software",
    "list_installed_packages": "zjišťuji nainstalovaný software",
    "install_packages": "instaluji software",
    "remove_packages": "odinstalovávám software",
    "list_generations": "zjišťuji verze systému",
    "rollback_system": "vracím systém zpět",
    "update_system": "aktualizuji systém",
    "list_applications": "zjišťuji aplikace",
    "open": "otevírám",
    "remember": "ukládám si poznámku",
    "forget": "mažu poznámku",
}


class TerminalUI:
    def __init__(self, show_thinking: bool = False) -> None:
        self.show_thinking = show_thinking
        self.mid_line = False
        self.in_thinking = False
        self.need_prefix = True  # „golem ›“ se vypíše před první částí odpovědi

    def _nl(self) -> None:
        if self.mid_line:
            print()
            self.mid_line = False

    def on_delta(self, kind: str, text: str) -> None:
        if kind == "thinking":
            if not self.show_thinking:
                return
            if not self.in_thinking:
                self._nl()
                print(c(DIM, "(přemýšlím) "), end="")
                self.in_thinking = True
            print(c(DIM, text), end="", flush=True)
        else:
            if self.in_thinking:
                print()
                self.in_thinking = False
            if self.need_prefix:
                self._nl()
                text = text.lstrip()
                if not text:
                    return
                print(c(CYAN + ";" + BOLD, "golem › "), end="")
                self.need_prefix = False
            print(text, end="", flush=True)
        self.mid_line = not text.endswith("\n")

    def on_tool(self, name: str, summary: str, risk: Risk) -> None:
        self._nl()
        self.need_prefix = True
        label = TOOL_LABELS.get(name, name)
        detail = summary.split("\n", 1)[0] if summary else ""
        color = RED if risk is Risk.DENY else (YELLOW if risk is Risk.CONFIRM else CYAN)
        print(c(color, f"  ⚙ {label}") + (c(DIM, f" – {detail}") if detail and risk is Risk.SAFE else ""))
        if risk is Risk.DENY:
            print(c(RED, f"  ✗ zamítnuto: {summary}"))

    def on_tool_output(self, line: str) -> None:
        if os.environ.get("GOLEM_VERBOSE"):
            print(c(DIM, f"    │ {line}"))

    def on_tool_result(self, name: str, result: str) -> None:
        pass

    def on_status(self, text: str) -> None:
        self._nl()
        print(c(YELLOW, f"  ! {text}"))

    def confirm(self, summary: str) -> bool:
        self._nl()
        print(c(YELLOW + ";" + BOLD, "  Golem potřebuje tvé svolení:"))
        for line in summary.splitlines():
            print(c(YELLOW, f"    {line}"))
        try:
            ans = input(c(BOLD, "  Povolit? [a/N] ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        ok = ans in ("a", "ano", "y", "yes", "jo", "jj")
        print(c(GREEN, "  ✓ povoleno") if ok else c(RED, "  ✗ nepovoleno"))
        return ok


# --- relace: přes démona, nebo přímo v procesu ------------------------------

class RemoteSession:
    def __init__(self, path: Path, session: str = "default") -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(path))
        self.f = self.sock.makefile("rwb")
        self.session = session

    def _send(self, obj: dict[str, Any]) -> None:
        self.f.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        self.f.flush()

    def _recv(self) -> dict[str, Any]:
        line = self.f.readline()
        if not line:
            raise ConnectionError("Spojení s Golemem se přerušilo.")
        return json.loads(line)

    def ping(self) -> bool:
        self._send({"type": "ping"})
        return self._recv().get("type") == "pong"

    def reset(self) -> None:
        self._send({"type": "reset", "session": self.session})
        self._recv()

    def run(self, text: str, ui: TerminalUI) -> str:
        self._send({"type": "chat", "session": self.session, "text": text})
        while True:
            ev = self._recv()
            t = ev.get("type")
            if t == "delta":
                ui.on_delta(ev["kind"], ev["text"])
            elif t == "tool":
                ui.on_tool(ev["name"], ev.get("summary", ""), Risk(ev.get("risk", "safe")))
            elif t == "tool_output":
                ui.on_tool_output(ev["line"])
            elif t == "tool_result":
                ui.on_tool_result(ev["name"], ev.get("preview", ""))
            elif t == "status":
                ui.on_status(ev["text"])
            elif t == "confirm_request":
                self._send({"type": "confirm", "approved": ui.confirm(ev["summary"])})
            elif t == "done":
                return ev.get("text", "")
            elif t == "error":
                raise OllamaError(ev.get("message", "neznámá chyba"))


class LocalSession:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.agent = Agent(cfg)

    def reset(self) -> None:
        self.agent.reset()

    def run(self, text: str, ui: TerminalUI) -> str:
        self.agent.cfg = gconfig.load()
        return self.agent.run(text, ui)


def open_session(cfg: dict[str, Any], direct: bool) -> RemoteSession | LocalSession:
    path = gconfig.socket_path()
    if not direct and path.exists():
        try:
            s = RemoteSession(path)
            if s.ping():
                return s
        except OSError:
            pass
    return LocalSession(cfg)


# --- příkazy ---------------------------------------------------------------

def cmd_status(cfg: dict[str, Any]) -> int:
    ok = lambda b: c(GREEN, "✓") if b else c(RED, "✗")  # noqa: E731
    llm = Ollama(cfg["ollama_url"], timeout=10)
    alive = llm.ping()
    print(f"{ok(alive)} Ollama ({cfg['ollama_url']})")
    models: list[str] = []
    if alive:
        try:
            models = llm.list_models()
        except OllamaError:
            pass
    has_model = cfg["model"] in models or f"{cfg['model']}:latest" in models
    print(f"{ok(has_model)} model {cfg['model']}" + ("" if has_model else c(DIM, "  (stahuje se, nebo spusť: golem --model " + cfg["model"] + ")")))
    if has_model:
        caps = llm.capabilities(cfg["model"])
        print(f"{ok('tools' in caps)} model umí používat nástroje")
    if models:
        print(c(DIM, "  stažené modely: " + ", ".join(models)))
    print(f"{ok(Path(cfg['whisper_model']).exists())} rozpoznávání řeči ({Path(cfg['whisper_model']).name})")
    print(f"{ok(Path(cfg['piper_voice']).exists())} český hlas ({Path(cfg['piper_voice']).name})")
    sock = gconfig.socket_path()
    running = False
    if sock.exists():
        try:
            running = RemoteSession(sock).ping()
        except OSError:
            pass
    print(f"{ok(running)} služba golem-agent" + ("" if running else c(DIM, "  (systemctl --user start golem-agent)")))
    if shutil.which("nvidia-smi"):
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True).stdout.strip()
        print(f"{ok(bool(out))} GPU: {out or 'nedostupná'}")
    return 0 if alive and has_model else 1


def cmd_model(cfg: dict[str, Any], name: str | None) -> int:
    llm = Ollama(cfg["ollama_url"])
    if not name:
        print(f"Aktuální model: {c(BOLD, cfg['model'])}")
        try:
            print("Stažené modely: " + ", ".join(llm.list_models()))
        except OllamaError as e:
            print(c(RED, str(e)))
        return 0
    try:
        if name not in llm.list_models() and f"{name}:latest" not in llm.list_models():
            print(f"Stahuji {name} (může to chvíli trvat)…")
            llm.pull(name, on_progress=lambda s: print(f"\r  {s:<60}", end="", flush=True))
            print()
        caps = llm.capabilities(name)
    except OllamaError as e:
        print(c(RED, str(e)))
        return 1
    gconfig.save_user({"model": name})
    print(c(GREEN, f"✓ Golem teď používá model {name}."))
    if "tools" not in caps:
        print(c(YELLOW, "  Pozor: tento model neumí používat nástroje, takže nebude ovládat systém."))
    return 0


def cmd_wake(value: str) -> int:
    from .wake import disabled_flag
    flag = disabled_flag()
    systemctl = ["systemctl", "--user"]
    if value == "ne":
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.touch()
        subprocess.run(systemctl + ["stop", "golem-naslouchani"], check=False)
        print("Probouzecí slovo je vypnuté. Mikrofon se neposlouchá.")
    elif value == "ano":
        flag.unlink(missing_ok=True)
        subprocess.run(systemctl + ["restart", "golem-naslouchani"], check=False)
        print("Probouzecí slovo je zapnuté. Řekni „Golem…“ a pak, co potřebuješ.")
    else:
        state = subprocess.run(systemctl + ["is-active", "golem-naslouchani"], capture_output=True, text=True).stdout.strip()
        if flag.exists():
            print("Probouzecí slovo je vypnuté (golem --naslouchani ano).")
        else:
            print(f"Probouzecí slovo je zapnuté, služba: {state or 'neznámý stav'}.")
    return 0


HELP = """\
Příkazy:
  /novy        začít novou konverzaci
  /model [X]   zobrazit nebo přepnout model
  /mluv        zapnout/vypnout čtení odpovědí nahlas
  /pamet       co si o tobě Golem pamatuje
  /stav        stav AI služeb
  /konec       ukončit (nebo Ctrl+D)
"""


def repl(cfg: dict[str, Any], session, speak: bool) -> int:
    try:
        import readline  # noqa: F401
        hist = gconfig.data_dir() / "historie"
        try:
            readline.read_history_file(hist)
        except OSError:
            pass
        import atexit
        atexit.register(lambda: readline.write_history_file(hist))
    except ImportError:
        pass

    voice = None
    print(c(BOLD, "Golem") + c(DIM, f" · model {cfg['model']} · /pomoc pro nápovědu"))
    ui = TerminalUI(cfg.get("show_thinking", False))
    while True:
        try:
            text = input(c(GREEN + ";" + BOLD, "\nty › ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        if text.startswith("/"):
            cmd, _, arg = text[1:].partition(" ")
            if cmd in ("konec", "exit", "quit"):
                return 0
            if cmd in ("pomoc", "help", "?"):
                print(HELP)
            elif cmd in ("novy", "nový", "new"):
                session.reset()
                print(c(DIM, "Nová konverzace."))
            elif cmd == "model":
                cmd_model(gconfig.load(), arg.strip() or None)
                cfg = gconfig.load()
            elif cmd == "mluv":
                speak = not speak
                print(c(DIM, "Odpovědi budu číst nahlas." if speak else "Čtení nahlas vypnuto."))
            elif cmd in ("pamet", "paměť"):
                print(tools.read_memory() or "Zatím si nic nepamatuji.")
            elif cmd == "stav":
                cmd_status(gconfig.load())
            else:
                print(c(RED, f"Neznámý příkaz /{cmd}") + "\n" + HELP)
            continue
        answer = ask(session, text, ui)
        if speak and answer:
            if voice is None:
                from .voice import Voice
                voice = Voice(cfg)
            try:
                voice.speak(answer)
            except Exception as e:
                print(c(RED, f"  (nelze přečíst nahlas: {e})"))


def ask(session, text: str, ui: TerminalUI) -> str:
    ui.need_prefix = True
    try:
        answer = session.run(text, ui)
    except (OllamaError, ConnectionError) as e:
        ui._nl()
        print(c(RED, f"Chyba: {e}"))
        return ""
    except KeyboardInterrupt:
        ui._nl()
        print(c(DIM, "(přerušeno)"))
        return ""
    ui._nl()
    return answer


def voice_loop(cfg: dict[str, Any], session) -> int:
    from .voice import Voice, VoiceError
    v = Voice(cfg)
    missing = v.missing()
    if missing:
        print(c(RED, "Hlasový režim teď nejde spustit, chybí:"))
        for m in missing:
            print(f"  – {m}")
        print(c(DIM, "Modely se stahují po instalaci automaticky (služba golem-models). Stav: golem --stav"))
        return 1
    ui = TerminalUI(cfg.get("show_thinking", False))
    print(c(BOLD, "Hlasový režim.") + " Stiskni Enter a mluv, dalším Enterem nahrávání ukončíš. "
          "Napiš q a Enter pro konec.")
    while True:
        try:
            if input(c(GREEN, "\n[Enter = mluvit] ")).strip().lower() in ("q", "konec"):
                return 0
            proc, wav = v.start_recording()
            input(c(RED + ";" + BOLD, "● nahrávám… [Enter = hotovo] "))
            v.stop_recording(proc)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        print(c(DIM, "  přepisuji…"))
        try:
            text = v.transcribe(wav)
        except VoiceError as e:
            print(c(RED, str(e)))
            continue
        if not text:
            print(c(YELLOW, "  Nic jsem neslyšel, zkus to znovu."))
            continue
        print(c(GREEN + ";" + BOLD, "ty › ") + text)
        answer = ask(session, text, ui)
        if answer:
            try:
                v.speak(answer)
            except VoiceError as e:
                print(c(RED, str(e)))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="golem",
        description="Golem – lokální AI asistent, který ovládá tvůj počítač. Mluví česky.",
    )
    p.add_argument("text", nargs="*", help="Otázka nebo úkol. Bez textu se spustí konverzace.")
    p.add_argument("--hlas", action="store_true", help="hlasový režim (mikrofon + reproduktor)")
    p.add_argument("--mluv", action="store_true", help="odpovědi i číst nahlas")
    p.add_argument("--stav", action="store_true", help="zkontrolovat, že vše běží")
    p.add_argument("--model", nargs="?", const="", metavar="NÁZEV", help="zobrazit / přepnout jazykový model")
    p.add_argument("--test-cestiny", nargs="*", metavar="MODEL", help="otestovat češtinu a nástroje stažených modelů")
    p.add_argument("--naslouchani", nargs="?", const="", choices=["", "ano", "ne"], metavar="ano|ne",
                   help="zapnout/vypnout probouzecí slovo „Golem“ (bez hodnoty zobrazí stav)")
    p.add_argument("--pruvodce", action="store_true", help="otevřít úvodního průvodce (AI nástroje, modely, hlas)")
    p.add_argument("--diagnostika", action="store_true", help="zjistit, co na tomto počítači zpomaluje systém")
    p.add_argument("--primo", action="store_true", help="nepoužívat službu golem-agent, běžet v tomto procesu")
    args = p.parse_args(argv)
    cfg = gconfig.load()

    if args.diagnostika:
        from . import diagnostika
        return diagnostika.main()
    if args.pruvodce:
        from . import pruvodce
        return pruvodce.serve()
    if args.stav:
        return cmd_status(cfg)
    if args.model is not None:
        return cmd_model(cfg, args.model or None)
    if args.naslouchani is not None:
        return cmd_wake(args.naslouchani)
    if args.test_cestiny is not None:
        from .czech_test import run as run_test
        return run_test(cfg, args.test_cestiny)

    session = open_session(cfg, args.primo)
    if args.hlas:
        return voice_loop(cfg, session)
    if args.text:
        answer = ask(session, " ".join(args.text), TerminalUI(cfg.get("show_thinking", False)))
        if args.mluv and answer:
            from .voice import Voice
            Voice(cfg).speak(answer)
        return 0 if answer else 1
    return repl(cfg, session, args.mluv)


if __name__ == "__main__":
    sys.exit(main())
