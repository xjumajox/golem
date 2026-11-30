"""Načítání konfigurace Golema.

Pořadí (pozdější přepisuje dřívější):
  1. vestavěné výchozí hodnoty
  2. /etc/golem/config.json  (generuje NixOS modul)
  3. /var/lib/golem/config.json  (automatický výběr modelu podle hardwaru)
  4. ~/.config/golem/config.json  (uživatelská nastavení, např. zvolený model)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "ollama_url": "http://127.0.0.1:11434",
    "model": "qwen3.5:2b",
    "bundled_model": "qwen3.5:2b",
    "stahovat_automaticky": False,
    "think": False,
    "show_thinking": False,
    "num_ctx": 16384,
    "max_steps": 15,
    "command_timeout": 120,
    "max_tool_output": 8000,
    "history_chars": 60000,
    "whisper_bin": "whisper-cli",
    "whisper_model": "/var/lib/golem/modely/ggml-large-v3-turbo-q5_0.bin",
    "piper_bin": "piper",
    "piper_voice": "/var/lib/golem/modely/cs_CZ-jirka-medium.onnx",
    "record_bin": "pw-record",
    "play_bin": "pw-play",
    "helper": "golem-helper",
    "flake_dir": "/etc/nixos",
    "flake_host": "golem",
    "vosk_model": "/var/lib/golem/modely/vosk-model-small-cs-0.4-rhasspy",
    "wake_words": ["golem"],
    "wake_confidence": 0.55,
    "tier_models": {
        "velky": "qwen3.8:27b",
        "stredni": "gemma4:12b",
        "maly": "qwen3.5:9b",
        "mini": "qwen3.5:4b",
        "nano": "qwen3.5:2b",
    },
}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def system_config_path() -> Path:
    return Path(os.environ.get("GOLEM_SYSTEM_CONFIG", "/etc/golem/config.json"))


def auto_config_path() -> Path:
    return Path(os.environ.get("GOLEM_AUTO_CONFIG", "/var/lib/golem/config.json"))


def user_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "golem" / "config.json"


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    d = Path(base) / "golem"
    d.mkdir(parents=True, exist_ok=True)
    return d


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/golem-{os.getuid()}"
    d = Path(base) / "golem"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def socket_path() -> Path:
    return Path(os.environ.get("GOLEM_SOCKET", str(runtime_dir() / "agent.sock")))


def load() -> dict[str, Any]:
    cfg = dict(DEFAULTS)
    cfg.update(_read_json(system_config_path()))
    cfg.update(_read_json(auto_config_path()))
    cfg.update(_read_json(user_config_path()))
    return cfg


def save_user(updates: dict[str, Any], path: Path | None = None) -> None:
    path = path or user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = _read_json(path)
    current.update(updates)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
