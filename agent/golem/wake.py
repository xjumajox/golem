"""golem-naslouchani – probouzecí slovo „Golem“.

Mikrofon se poslouchá úsporně a lokálně malým českým modelem Vosk, který zná jen
slovo „golem“ (gramatika). Když zazní, přepíše se zbytek věty (nebo následující
věta po pípnutí) přesným modelem Whisper a pošle se Golemovi. Odpověď se přečte nahlas.
Akce vyžadující svolení se potvrzují hlasem („ano“ / „ne“).

Vypnutí: golem --naslouchani ne
"""

from __future__ import annotations

import array
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from collections import deque
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from . import config as gconfig
from .policy import Risk

RATE = 16000
SAMPLE_BYTES = 2
CHUNK = 4000  # 125 ms
FRAME = 480   # 30 ms při 16 kHz (vzorků)

YES_WORDS = {"ano", "jo", "jasně", "povoluji", "povol", "souhlasím", "určitě", "dobře", "jojo"}
NO_WORDS = {"ne", "nechci", "zruš", "nepovoluji", "stop", "nikdy"}


# --- čisté funkce (testovatelné bez mikrofonu) -------------------------------

def rms(pcm: bytes) -> float:
    if len(pcm) < 2:
        return 0.0
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder != "little":
        a.byteswap()
    return math.sqrt(sum(x * x for x in a) / len(a))


def find_wake(result_json: str, words: Iterable[str], min_conf: float) -> float | None:
    """Vrátí čas (s) konce probouzecího slova ve výsledku Vosku, jinak None."""
    try:
        res = json.loads(result_json)
    except ValueError:
        return None
    targets = {w.lower() for w in words}
    for w in res.get("result", []):
        if w.get("word", "").lower() in targets and float(w.get("conf", 0)) >= min_conf:
            return float(w.get("end", 0))
    return None


_WAKE_PREFIX = re.compile(r"^\W*(?:hej\s+|ahoj\s+|hele\s+)?golem\w*\W*", re.I)


def strip_wake(text: str) -> str:
    """Odstraní oslovení „Golem“ ze začátku přepisu."""
    return _WAKE_PREFIX.sub("", text, count=1).strip()


def parse_yes_no(text: str) -> bool | None:
    words = set(re.findall(r"\w+", text.lower()))
    yes, no = bool(words & YES_WORDS), bool(words & NO_WORDS)
    if yes and not no:
        return True
    if no:
        return False
    return None


def speech_seconds(pcm: bytes, threshold: float) -> float:
    step = FRAME * SAMPLE_BYTES
    frames = [pcm[i:i + step] for i in range(0, len(pcm) - step + 1, step)]
    return sum(1 for f in frames if rms(f) > threshold) * FRAME / RATE


class Endpointer:
    """Jednoduchá detekce konce řeči podle hlasitosti."""

    def __init__(self, threshold: float, silence_end: float = 1.2, max_len: float = 15.0,
                 no_speech_timeout: float = 5.0) -> None:
        self.threshold = threshold
        self.silence_end = silence_end
        self.max_len = max_len
        self.no_speech_timeout = no_speech_timeout
        self.audio = bytearray()
        self.started = False
        self.silence = 0.0
        self.total = 0.0

    def feed(self, pcm: bytes) -> str | None:
        """Vrací None (pokračuj), 'done' (konec věty) nebo 'nothing' (nikdo nemluví)."""
        self.audio.extend(pcm)
        step = FRAME * SAMPLE_BYTES
        for i in range(0, len(pcm) - step + 1, step):
            frame_loud = rms(pcm[i:i + step]) > self.threshold
            dt = FRAME / RATE
            self.total += dt
            if frame_loud:
                self.started = True
                self.silence = 0.0
            elif self.started:
                self.silence += dt
            if self.started and self.silence >= self.silence_end:
                return "done"
            if not self.started and self.total >= self.no_speech_timeout:
                return "nothing"
            if self.total >= self.max_len:
                return "done" if self.started else "nothing"
        return None


def beep_wav(path: Path, freq: float = 880.0, dur: float = 0.12, volume: float = 0.3) -> None:
    n = int(RATE * dur)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        frames = b"".join(
            struct.pack("<h", int(volume * 32767 * math.sin(2 * math.pi * freq * i / RATE) * min(1, (n - i) / 400)))
            for i in range(n)
        )
        w.writeframes(frames)


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def short_summary(summary: str) -> str:
    first = summary.splitlines()[0] if summary else "provést akci"
    first = re.sub(r"`([^`]*)`", r"\1", first)
    return first[:160]


# --- mikrofon ----------------------------------------------------------------

class Microphone:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None

    def open(self) -> None:
        if shutil.which("arecord"):
            argv = ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]
        else:
            argv = ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"]
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def chunks(self) -> Iterator[bytes]:
        assert self.proc and self.proc.stdout
        while True:
            data = self.proc.stdout.read(CHUNK * SAMPLE_BYTES)
            if not data:
                raise RuntimeError("Mikrofon přestal posílat zvuk.")
            yield data

    def close(self) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None


# --- hlavní smyčka ----------------------------------------------------------

def notify(title: str, body: str = "") -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Golem", "-t", "6000", title, body],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


class VoiceUI:
    """UI pro agenta, když se s ním mluví: potvrzení hlasem, průběh v oznámeních."""

    def __init__(self, listener: "WakeListener") -> None:
        self.l = listener

    def on_delta(self, kind, text): pass
    def on_tool_output(self, line): pass
    def on_tool_result(self, name, result): pass

    def on_status(self, text):
        notify("Golem", text)

    def on_tool(self, name, summary, risk):
        if risk is Risk.SAFE:
            return
        if risk is Risk.DENY:
            notify("Golem to neudělá", short_summary(summary))

    def confirm(self, summary: str) -> bool:
        notify("Golem potřebuje svolení", summary)
        self.l.say(f"Potřebuji tvé svolení: {short_summary(summary)}. Řekni ano, nebo ne.")
        answer = self.l.listen_yes_no()
        self.l.say("Dobře." if answer else "Nebudu to dělat.")
        return answer


class WakeListener:
    def __init__(self, cfg: dict[str, Any], session_factory: Callable[[], Any] | None = None) -> None:
        from .voice import Voice
        self.cfg = cfg
        self.voice = Voice(cfg)
        self.mic = Microphone()
        self.tmp = Path(tempfile.mkdtemp(prefix="golem-naslouchani-"))
        self.beep = self.tmp / "pip.wav"
        beep_wav(self.beep)
        self.noise = 300.0
        self.session_factory = session_factory
        self._session = None
        import vosk  # noqa: F401 – chyba se ukáže hned při startu
        vosk.SetLogLevel(-1)
        self.model = vosk.Model(cfg["vosk_model"])
        self._vosk = vosk

    # --- pomocné ---
    def session(self):
        if self._session is None:
            if self.session_factory:
                self._session = self.session_factory()
            else:
                from .cli import open_session
                self._session = open_session(self.cfg, direct=False)
        return self._session

    def threshold(self) -> float:
        return max(self.noise * 2.5, 400.0)

    def play(self, path: Path) -> None:
        player = self.cfg["play_bin"] if shutil.which(self.cfg["play_bin"]) else "aplay"
        subprocess.run([player, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def say(self, text: str) -> None:
        try:
            self.voice.speak(text)
        except Exception as e:
            notify("Golem nemůže mluvit", str(e))

    def recognizer(self, words: list[str]):
        rec = self._vosk.KaldiRecognizer(self.model, RATE, json.dumps(words + ["[unk]"], ensure_ascii=False))
        rec.SetWords(True)
        return rec

    def record_utterance(self, prefix: bytes = b"") -> bytes:
        ep = Endpointer(self.threshold())
        if prefix:
            ep.feed(prefix)
        self.mic.open()
        try:
            for chunk in self.mic.chunks():
                state = ep.feed(chunk)
                if state == "done":
                    return bytes(ep.audio)
                if state == "nothing":
                    return b""
        finally:
            self.mic.close()
        return b""

    def listen_yes_no(self, timeout: float = 7.0) -> bool:
        rec = self.recognizer(sorted(YES_WORDS | NO_WORDS))
        self.mic.open()
        start = time.time()
        try:
            for chunk in self.mic.chunks():
                if rec.AcceptWaveform(chunk):
                    ans = parse_yes_no(json.loads(rec.Result()).get("text", ""))
                    if ans is not None:
                        return ans
                if time.time() - start > timeout:
                    ans = parse_yes_no(json.loads(rec.FinalResult()).get("text", ""))
                    return bool(ans)
        finally:
            self.mic.close()
        return False

    # --- jedna interakce ---
    def handle(self, after_wake: bytes) -> None:
        notify("Golem poslouchá…")
        if speech_seconds(after_wake, self.threshold()) >= 0.6:
            # Uživatel mluvil plynule dál („Golem, kolik je hodin?“) – doposlouchat konec věty.
            audio = self.record_utterance(prefix=after_wake)
        else:
            self.play(self.beep)
            audio = self.record_utterance()
        if not audio:
            return
        wav = self.tmp / "povel.wav"
        write_wav(wav, audio)
        text = strip_wake(self.voice.transcribe(wav))
        if len(text) < 2:
            return
        notify("Rozumím", text)
        try:
            answer = self.session().run(text, VoiceUI(self))
        except Exception as e:
            self._session = None
            self.say("Promiň, něco se pokazilo.")
            notify("Golem – chyba", str(e))
            return
        if answer:
            notify("Golem", answer[:300])
            self.say(answer)

    def run(self) -> None:
        words = list(self.cfg.get("wake_words") or ["golem"])
        min_conf = float(self.cfg.get("wake_confidence", 0.55))
        print(f"Naslouchám na slovo {', '.join(words)} (práh jistoty {min_conf}).", flush=True)
        while True:
            rec = self.recognizer(words)
            buf = bytearray()       # zvuk od posledního resetu rozpoznávače
            levels: deque[float] = deque(maxlen=80)
            triggered: bytes | None = None
            self.mic.open()
            try:
                for chunk in self.mic.chunks():
                    buf.extend(chunk)
                    levels.append(rms(chunk))
                    if rec.AcceptWaveform(chunk):
                        end = find_wake(rec.Result(), words, min_conf)
                        if end is not None:
                            triggered = bytes(buf[int(end * RATE) * SAMPLE_BYTES:])
                            break
                        rec = self.recognizer(words)
                        buf.clear()
                        if len(levels) > 20:
                            self.noise = sorted(levels)[len(levels) // 4]
                    elif len(buf) > 60 * RATE * SAMPLE_BYTES:
                        rec = self.recognizer(words)
                        buf.clear()
            finally:
                self.mic.close()
            if triggered is not None:
                self.handle(triggered)


def disabled_flag() -> Path:
    return gconfig.user_config_path().parent / "naslouchani-vypnuto"


def main() -> None:
    cfg = gconfig.load()
    if disabled_flag().exists():
        print("Naslouchání je vypnuté (golem --naslouchani ano ho zapne).")
        return
    model_dir = Path(cfg["vosk_model"])
    while not model_dir.exists():
        print(f"Čekám na model pro probouzecí slovo ({model_dir})…", flush=True)
        time.sleep(30)
    from .voice import Voice
    missing = Voice(cfg).missing()
    while missing:
        print("Čekám na hlasové modely: " + ", ".join(missing), flush=True)
        time.sleep(30)
        missing = Voice(cfg).missing()
    WakeListener(cfg).run()


if __name__ == "__main__":
    main()
