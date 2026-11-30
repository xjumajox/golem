"""golem-pruvodce – úvodní průvodce Golem OS.

Místní stránka (jen 127.0.0.1, s tokenem) v celoobrazovkovém okně Firefoxu. Ukazuje skutečný stav AI
(model, hlas, mikrofon), nechá ji vyzkoušet, nabídne větší modely a hlas ke stažení (jen na pokyn
uživatele, s kontrolou místa a kontrolním součtem) a vysvětlí, co Golem smí a nesmí.

  golem-pruvodce                 otevře průvodce
  golem-pruvodce --prvni-spusteni  otevře ho jen pokud ho uživatel ještě nedokončil (nejvýš 3×)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import config as gconfig
from . import hardware, katalog
from .llm import Ollama, OllamaError

UI_DIR = Path(__file__).parent / "pruvodce_ui"
MAX_AUTO_OPENINGS = 3
IDLE_EXIT_SECONDS = 90


def marker_done() -> Path:
    return gconfig.data_dir() / "pruvodce.hotovo"


def marker_count() -> Path:
    return gconfig.data_dir() / "pruvodce.pokusy"


def models_dir() -> Path:
    d = gconfig.data_dir() / "modely"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --- zjištění stavu ----------------------------------------------------------------------------------

def _file_ok(path: str) -> bool:
    try:
        return Path(path).exists()
    except OSError:
        return False


def _run_out(argv: list[str], timeout: float = 4.0) -> str:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def has_microphone() -> bool:
    return "card" in _run_out(["arecord", "-l"])


def has_bluetooth() -> bool:
    return any(Path("/sys/class/bluetooth").glob("hci*")) if Path("/sys/class/bluetooth").exists() else False


def input_devices(text: str | None = None) -> dict[str, bool]:
    """Je připojená klávesnice a myš (nebo touchpad)? Bezdrátová zařízení se v Linuxu musí napřed spárovat,
    takže po prvním startu často není vidět nic a uživatel potřebuje vědět proč."""
    if text is None:
        try:
            text = Path("/proc/bus/input/devices").read_text()
        except OSError:
            return {"klavesnice": True, "mys": True}  # nevíme, nepoplašíme
    kbd = mouse = False
    for block in text.split("\n\n"):
        ev = next((ln for ln in block.splitlines() if ln.startswith("B: EV=")), "")
        handlers = next((ln for ln in block.splitlines() if ln.startswith("H: Handlers=")), "")
        # Skutečná klávesnice hlásí klávesy a LED (EV=120013 nebo 12001f); tlačítko napájení jen klávesy.
        if "kbd" in handlers and ev.split("=")[-1].strip() in {"120013", "12001f", "10001f"}:
            kbd = True
        if "mouse" in handlers:
            mouse = True
    return {"klavesnice": kbd, "mys": mouse}


def firewall_active() -> bool | None:
    out = _run_out(["systemctl", "is-active", "firewall.service"]).strip()
    if not out:
        return None
    return out == "active"


def free_gb(path: Path | None = None) -> float:
    try:
        return shutil.disk_usage(path or Path.home()).free / 1e9
    except OSError:
        return 0.0


def wake_service_state() -> str:
    return _run_out(["systemctl", "--user", "is-active", "golem-naslouchani.service"]).strip() or "neznámý"


def installed_models(llm: Ollama) -> list[str] | None:
    try:
        return [m.removesuffix(":latest") for m in llm.list_models()]
    except OllamaError:
        return None


_HW: dict[str, Any] = {"t": 0.0, "v": None}


def cached_hw() -> dict[str, Any]:
    """Hardware se nemění, a zjištění spouští podprocesy, tak ho stačí zjistit jednou za minutu."""
    if _HW["v"] is None or time.time() - _HW["t"] > 60:
        _HW["v"], _HW["t"] = hardware.detect(), time.time()
    return _HW["v"]


def build_status(cfg: dict[str, Any], llm: Ollama, jobs: "Jobs") -> dict[str, Any]:
    models = installed_models(llm)
    hw = cached_hw()
    tier = hardware.choose_tier(hw)
    tier_models: dict[str, str] = cfg["tier_models"]
    active = cfg["model"]
    bundled = cfg.get("bundled_model") or tier_models.get("nano")
    have = set(models or [])

    levels = []
    for lv in katalog.UROVNE:
        name = tier_models.get(lv["id"], "")
        levels.append({
            **lv,
            "model": name,
            "nainstalovan": name.removesuffix(":latest") in have,
            "aktivni": name.removesuffix(":latest") == active.removesuffix(":latest"),
            "vestaveny": name == bundled,
            "doporuceny": lv["id"] == tier,
        })

    voice = []
    user_whisper = cfg.get("whisper_model", "")
    for v in katalog.HLAS:
        path = models_dir() / v["soubor"]
        voice.append({**{k: v[k] for k in ("id", "nazev", "popis", "velikost_mb")},
                      "nainstalovan": path.exists(),
                      "aktivni": str(path) == user_whisper})

    checks = [
        {"id": "ollama", "nazev": "Služba pro jazykový model",
         "ok": models is not None,
         "text": "běží" if models is not None else "neběží – zkus ji spustit znovu (nebo restartuj počítač)"},
        {"id": "model", "nazev": f"Jazykový model {active}",
         "ok": bool(models is not None and active.removesuffix(':latest') in have),
         "text": ("připraven" + (" (vestavěný)" if active == bundled else ""))
         if models is not None and active.removesuffix(":latest") in have
         else "není nainstalovaný – vyber model níže"},
        {"id": "whisper", "nazev": "Rozpoznávání řeči (Whisper)", "ok": _file_ok(cfg["whisper_model"]),
         "text": "připraveno" if _file_ok(cfg["whisper_model"]) else "model řeči chybí"},
        {"id": "piper", "nazev": "Český hlas (Piper)", "ok": _file_ok(cfg["piper_voice"]),
         "text": "připraven" if _file_ok(cfg["piper_voice"]) else "hlas chybí"},
        {"id": "vosk", "nazev": "Probouzecí slovo „Golem“ (Vosk)", "ok": _file_ok(cfg["vosk_model"]),
         "text": "připraveno" if _file_ok(cfg["vosk_model"]) else "model chybí"},
        {"id": "mikrofon", "nazev": "Mikrofon", "ok": has_microphone(),
         "text": "nalezen" if has_microphone() else "nenalezen – hlasem to zatím nepůjde, psát můžeš"},
    ]
    core_ok = checks[0]["ok"] and checks[1]["ok"]
    return {
        "verze": "0.3.0",
        "model_aktivni": active,
        "model_vestaveny": bundled,
        "kontroly": checks,
        "pripraven": core_ok,
        "hardware": {"ram_gb": hw["ram_gb"], "vram_gb": hw["vram_gb"], "gpu": hw["gpu"], "doporucena_uroven": tier},
        "urovne": levels,
        "hlas": voice,
        "nastroje": katalog.NASTROJE,
        "volne_misto_gb": round(free_gb(), 1),
        "online": hardware.online(),
        "bluetooth": has_bluetooth(),
        "vstup": input_devices(),
        "firewall": firewall_active(),
        "stahovani": jobs.snapshot(),
    }


# --- stahování --------------------------------------------------------------------------------------

class Jobs:
    """Stahování na pozadí (model Ollamy nebo soubor s hlasem). Průběh se čte z /api/stahovani."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._jobs.items()}

    def _set(self, job: str, **kw: Any) -> None:
        with self._lock:
            self._jobs.setdefault(job, {}).update(kw)

    def running(self, job: str) -> bool:
        with self._lock:
            return self._jobs.get(job, {}).get("stav") == "bezi"

    def start_model(self, job: str, llm: Ollama, model: str) -> None:
        self._set(job, stav="bezi", text="Začínám…", procent=0)

        def run() -> None:
            last = 0.0
            try:
                for obj in llm._stream("/api/pull", {"model": model, "stream": True}):  # noqa: SLF001
                    total, done = obj.get("total"), obj.get("completed")
                    pct = int(done * 100 / total) if total and done else None
                    if time.time() - last > 0.4 or obj.get("status") == "success":
                        upd: dict[str, Any] = {"text": obj.get("status", "")}
                        if pct is not None:
                            upd["procent"] = pct
                        self._set(job, **upd)
                        last = time.time()
                self._set(job, stav="hotovo", procent=100, text="Hotovo")
            except OllamaError as e:
                self._set(job, stav="chyba", text=str(e))
            except Exception as e:  # noqa: BLE001
                self._set(job, stav="chyba", text=f"Stažení selhalo: {e}")

        threading.Thread(target=run, daemon=True).start()

    def start_file(self, job: str, url: str, dest: Path, sha256: str, on_done: Any) -> None:
        self._set(job, stav="bezi", text="Začínám…", procent=0)

        def run() -> None:
            part = dest.with_suffix(dest.suffix + ".part")
            try:
                h = hashlib.sha256()
                with urllib.request.urlopen(url, timeout=60) as resp, part.open("wb") as out:
                    total = int(resp.headers.get("Content-Length") or 0)
                    done = 0
                    last = 0.0
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        out.write(chunk)
                        h.update(chunk)
                        done += len(chunk)
                        if time.time() - last > 0.4:
                            self._set(job, procent=int(done * 100 / total) if total else 0,
                                      text=f"{done / 1e6:.0f} z {total / 1e6:.0f} MB" if total else f"{done / 1e6:.0f} MB")
                            last = time.time()
                if h.hexdigest() != sha256:
                    part.unlink(missing_ok=True)
                    self._set(job, stav="chyba", text="Kontrolní součet nesedí, soubor jsem zahodil. Zkus to znovu.")
                    return
                part.replace(dest)
                on_done()
                self._set(job, stav="hotovo", procent=100, text="Hotovo")
            except Exception as e:  # noqa: BLE001
                part.unlink(missing_ok=True)
                self._set(job, stav="chyba", text=f"Stažení selhalo: {e}")

        threading.Thread(target=run, daemon=True).start()


# --- server -----------------------------------------------------------------------------------------

class State:
    def __init__(self, token: str) -> None:
        self.token = token
        self.cfg = gconfig.load()
        self.llm = Ollama(self.cfg["ollama_url"], timeout=180)
        self.jobs = Jobs()
        self.last_seen = time.time()
        self.done = threading.Event()
        self.finished_ok = False

    def reload(self) -> None:
        self.cfg = gconfig.load()


def launch_detached(argv: list[str]) -> bool:
    if not shutil.which(argv[0]):
        return False
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def restart_agent() -> None:
    subprocess.run(["systemctl", "--user", "restart", "golem-agent.service"], capture_output=True, timeout=15)


def make_handler(st: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GolemPruvodce"

        def log_message(self, *a: Any) -> None:  # ticho
            pass

        # --- pomocné ---
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _auth(self) -> bool:
            return self._host_ok() and secrets.compare_digest(self.headers.get("X-Golem-Token", ""), st.token)

        def _json(self, obj: Any, code: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                return data if isinstance(data, dict) else {}
            except (ValueError, OSError):
                return {}

        def _static(self, rel: str) -> None:
            if not self._host_ok():
                self.send_error(403)
                return
            rel = rel.lstrip("/") or "index.html"
            path = (UI_DIR / rel).resolve()
            if UI_DIR.resolve() not in path.parents or not path.is_file():
                self.send_error(404)
                return
            data = path.read_bytes()
            if rel == "index.html":
                data = data.replace(b"{{TOKEN}}", st.token.encode())
            ctype = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                     ".js": "text/javascript; charset=utf-8", ".jpg": "image/jpeg", ".png": "image/png",
                     ".svg": "image/svg+xml", ".woff2": "font/woff2"}.get(path.suffix, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        # --- směrování ---
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/"):
                if not self._auth():
                    self._json({"chyba": "zakázáno"}, 403)
                    return
                st.last_seen = time.time()
                if self.path == "/api/stav":
                    st.reload()
                    self._json(build_status(st.cfg, st.llm, st.jobs))
                elif self.path == "/api/ping":
                    self._json({"ok": True})
                else:
                    self._json({"chyba": "neznámé"}, 404)
                return
            self._static(self.path.split("?")[0])

        def do_POST(self) -> None:  # noqa: N802
            if not self._auth():
                self._json({"chyba": "zakázáno"}, 403)
                return
            st.last_seen = time.time()
            body = self._body()
            path = self.path
            try:
                if path == "/api/vyzkouset":
                    self._json(self._try_model(str(body.get("otazka", ""))))
                elif path == "/api/stahnout":
                    self._json(self._download(str(body.get("id", ""))))
                elif path == "/api/pouzit":
                    self._json(self._use(str(body.get("id", ""))))
                elif path == "/api/nastaveni":
                    cmd = katalog.NASTAVENI.get(str(body.get("kam", "")))
                    self._json({"ok": bool(cmd and launch_detached(cmd))})
                elif path == "/api/spustit-golema":
                    ok = launch_detached(["konsole", "--profile", "Golem", "-e", "golem"])
                    self._json({"ok": ok})
                elif path == "/api/hotovo":
                    if body.get("dokonceno"):
                        marker_done().write_text("ok\n")
                    st.finished_ok = bool(body.get("dokonceno"))
                    self._json({"ok": True})
                    st.done.set()
                else:
                    self._json({"chyba": "neznámé"}, 404)
            except Exception as e:  # noqa: BLE001
                self._json({"chyba": str(e)}, 500)

        # --- akce ---
        def _try_model(self, question: str) -> dict[str, Any]:
            question = question.strip()[:500] or "Představ se jednou větou."
            model = st.cfg["model"]
            t0 = time.time()
            try:
                msg = st.llm.chat(model, [
                    {"role": "system", "content": "Jsi Golem, AI asistent v operačním systému Golem OS. Odpovídej česky, stručně, bez Markdownu."},
                    {"role": "user", "content": question},
                ], think=False, options={"num_predict": 160, "num_ctx": 2048})
            except OllamaError as e:
                return {"ok": False, "chyba": str(e)}
            return {"ok": True, "odpoved": msg["content"].strip(), "sekund": round(time.time() - t0, 1), "model": model}

        def _tier_model(self, tier_id: str) -> str | None:
            return st.cfg["tier_models"].get(tier_id)

        def _download(self, item: str) -> dict[str, Any]:
            if item.startswith("model:"):
                model = self._tier_model(item[6:])
                level = next((x for x in katalog.UROVNE if x["id"] == item[6:]), None)
                if not model or not level:
                    return {"ok": False, "chyba": "neznámý model"}
                if free_gb() < level["velikost_gb"] + 2:
                    return {"ok": False, "chyba": f"Málo místa na disku: potřeba asi {level['velikost_gb'] + 2:.0f} GB, volno {free_gb():.1f} GB."}
                if st.jobs.running(item):
                    return {"ok": True}
                st.jobs.start_model(item, st.llm, model)
                return {"ok": True}
            if item.startswith("hlas:"):
                v = next((x for x in katalog.HLAS if x["id"] == item[5:]), None)
                if not v:
                    return {"ok": False, "chyba": "neznámá položka"}
                if free_gb() < v["velikost_mb"] / 1000 + 1:
                    return {"ok": False, "chyba": "Málo místa na disku."}
                if st.jobs.running(item):
                    return {"ok": True}
                dest = models_dir() / v["soubor"]
                st.jobs.start_file(item, v["url"], dest, v["sha256"],
                                   lambda: gconfig.save_user({v["klic"]: str(dest)}))
                return {"ok": True}
            return {"ok": False, "chyba": "neznámá položka"}

        def _use(self, item: str) -> dict[str, Any]:
            if item.startswith("model:"):
                model = self._tier_model(item[6:])
                have = installed_models(st.llm) or []
                if not model or model.removesuffix(":latest") not in have:
                    return {"ok": False, "chyba": "Model ještě není stažený."}
                gconfig.save_user({"model": model})
                st.reload()
                threading.Thread(target=restart_agent, daemon=True).start()
                return {"ok": True}
            return {"ok": False, "chyba": "neznámá položka"}

    return Handler


# --- okno -------------------------------------------------------------------------------------------

FIREFOX_PREFS = """\
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.enabled", false);
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("browser.tabs.warnOnClose", false);
user_pref("browser.warnOnQuit", false);
user_pref("app.update.auto", false);
user_pref("extensions.pocket.enabled", false);
"""


def open_window(url: str, profile: Path) -> subprocess.Popen | None:
    """Celoobrazovkové okno průvodce (Firefox v režimu kiosk s vlastním čistým profilem)."""
    firefox = shutil.which("firefox")
    if firefox:
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "user.js").write_text(FIREFOX_PREFS)
        try:
            return subprocess.Popen([firefox, "--no-remote", "--new-instance", "--profile", str(profile), "--kiosk", url],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    launch_detached(["xdg-open", url])
    return None


def serve(open_browser: bool = True) -> int:
    token = secrets.token_hex(16)
    st = State(token)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    print(f"Průvodce běží na {url}", flush=True)
    proc = None
    tmp = Path(tempfile.mkdtemp(prefix="golem-pruvodce-"))
    try:
        if open_browser:
            proc = open_window(url, tmp / "profil")
        started = time.time()
        while not st.done.is_set():
            time.sleep(0.5)
            if proc is not None and proc.poll() is not None:
                if time.time() - started < 5:
                    # Firefox se hned ukončil (např. běží jiná instance): otevřít stránku normálně.
                    launch_detached(["xdg-open", url])
                    proc = None
                else:
                    break  # uživatel okno zavřel
            if proc is None and time.time() - st.last_seen > IDLE_EXIT_SECONDS:
                break
    finally:
        httpd.shutdown()
        if proc is not None and proc.poll() is None:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="golem-pruvodce", description="Úvodní průvodce Golem OS")
    ap.add_argument("--prvni-spusteni", action="store_true", help="otevřít jen pokud ho uživatel ještě nedokončil")
    ap.add_argument("--bez-okna", action="store_true", help="jen spustit server a vypsat adresu (zkoušky)")
    args = ap.parse_args(argv)
    if args.prvni_spusteni:
        if marker_done().exists():
            return
        try:
            n = int(marker_count().read_text().strip() or 0)
        except (OSError, ValueError):
            n = 0
        if n >= MAX_AUTO_OPENINGS:
            return
        marker_count().write_text(str(n + 1))
    sys.exit(serve(open_browser=not args.bez_okna))


if __name__ == "__main__":
    main()
