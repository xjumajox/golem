"""Hlas: nahrávání z mikrofonu, přepis (whisper.cpp) a řeč (Piper). Vše lokálně."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any


class VoiceError(RuntimeError):
    pass


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " (kód najdeš na obrazovce) ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)          # odkazy
    text = re.sub(r"^\s*#+\s*", "", text, flags=re.M)               # nadpisy
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)            # odrážky
    text = re.sub(r"[*_~|>]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class Voice:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.tmp = Path(tempfile.mkdtemp(prefix="golem-hlas-"))

    def missing(self) -> list[str]:
        problems = []
        if not (shutil.which(self.cfg["record_bin"]) or shutil.which("arecord")):
            problems.append("program pro nahrávání zvuku (pw-record)")
        if not shutil.which(self.cfg["whisper_bin"]):
            problems.append("whisper-cli (rozpoznávání řeči)")
        if not Path(self.cfg["whisper_model"]).exists():
            problems.append(f"model pro rozpoznávání řeči {self.cfg['whisper_model']}")
        if not shutil.which(self.cfg["piper_bin"]):
            problems.append("piper (syntéza řeči)")
        if not Path(self.cfg["piper_voice"]).exists():
            problems.append(f"český hlas {self.cfg['piper_voice']}")
        return problems

    # --- nahrávání ----------------------------------------------------------
    def start_recording(self) -> tuple[subprocess.Popen, Path]:
        wav = self.tmp / "vstup.wav"
        if shutil.which(self.cfg["record_bin"]):
            argv = [self.cfg["record_bin"], "--rate", "16000", "--channels", "1", "--format", "s16", str(wav)]
        else:
            argv = ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", str(wav)]
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proc, wav

    @staticmethod
    def stop_recording(proc: subprocess.Popen) -> None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    # --- přepis -------------------------------------------------------------
    def transcribe(self, wav: Path) -> str:
        if not wav.exists() or wav.stat().st_size < 8000:
            return ""
        argv = [self.cfg["whisper_bin"], "-m", self.cfg["whisper_model"], "-l", "cs",
                "-nt", "-np", "-t", str(max(os.cpu_count() or 4, 4)), "-f", str(wav)]
        p = subprocess.run(argv, capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise VoiceError(f"Rozpoznávání řeči selhalo: {p.stderr.strip()[-500:]}")
        text = re.sub(r"\[[^\]]*\]|\([^)]*hudba[^)]*\)", " ", p.stdout, flags=re.I)
        return " ".join(text.split())

    # --- řeč ----------------------------------------------------------------
    def speak(self, text: str) -> None:
        text = clean_for_speech(text)
        if not text:
            return
        wav = self.tmp / "vystup.wav"
        p = subprocess.run([self.cfg["piper_bin"], "-m", self.cfg["piper_voice"], "-f", str(wav)],
                           input=text, capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise VoiceError(f"Syntéza řeči selhala: {p.stderr.strip()[-500:]}")
        player = self.cfg["play_bin"] if shutil.which(self.cfg["play_bin"]) else "aplay"
        subprocess.run([player, str(wav)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
