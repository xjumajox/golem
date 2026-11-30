"""golem-vyber-model – vybere jazykový model podle hardwaru, na kterém systém právě běží.

Hodí se hlavně pro přenosnou verzi na SSD: jednou běží na herním PC s velkou
grafikou, jindy na starém MacBooku. Spouští se při každém startu:
  * zjistí RAM a paměť grafické karty (z logu Ollamy, sysfs nebo nvidia-smi),
  * doporučí vhodnou velikost modelu,
  * použije největší už nainstalovaný model, který se do počítače vejde (vestavěný „nano“
    je k dispozici vždycky, takže Golem funguje hned a bez internetu),
  * nic nestahuje. Větší model nabídne průvodce a stáhne se jen na pokyn uživatele.
    Kdo chce staré chování (stáhnout doporučený model sám, když je internet), nastaví
    v konfiguraci "stahovat_automaticky": true.
  * výsledek zapíše do /var/lib/golem/config.json.
Ruční volba uživatele (golem --model) má vždy přednost.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from . import config as gconfig
from .llm import Ollama, OllamaError

TIER_ORDER = ["nano", "mini", "maly", "stredni", "velky"]
# Přibližná potřebná paměť (GB) pro běh modelu dané velikosti
TIER_NEED_VRAM = {"velky": 20, "stredni": 10, "maly": 6, "mini": 3.5, "nano": 2}
TIER_NEED_RAM = {"velky": 40, "stredni": 24, "maly": 14, "mini": 8, "nano": 0}

_SIZE_RE = re.compile(r'total="?([\d.]+)\s*([KMGT]i?B)', re.I)
_UNITS = {"k": 1 / 1024 / 1024, "m": 1 / 1024, "g": 1.0, "t": 1024.0}


def ram_gb(meminfo: str | None = None) -> float:
    if meminfo is None:
        try:
            meminfo = Path("/proc/meminfo").read_text()
        except OSError:
            return 0.0
    m = re.search(r"MemTotal:\s+(\d+)\s+kB", meminfo)
    return int(m.group(1)) / 1024 / 1024 if m else 0.0


def vram_from_ollama_log(log: str) -> tuple[float, str]:
    """Najde v logu Ollamy řádky „inference compute“ a vrátí (největší VRAM v GB, název GPU).

    Integrované grafiky (sdílí RAM) se nepočítají.
    """
    best, name = 0.0, ""
    for line in log.splitlines():
        if "inference compute" not in line:
            continue
        if re.search(r'library="?cpu', line, re.I):
            continue
        if re.search(r'type="?(iGPU|integrated)', line, re.I):
            continue
        desc = re.search(r'(?:description|name)="([^"]+)"', line)
        gpu = desc.group(1) if desc else ""
        if re.search(r"intel", gpu, re.I) and not re.search(r"\barc\b", gpu, re.I):
            continue  # integrovaná grafika Intel
        m = _SIZE_RE.search(line)
        if not m:
            continue
        size = float(m.group(1)) * _UNITS[m.group(2)[0].lower()]
        if size > best:
            best, name = size, gpu
    return best, name


def vram_from_sysfs(root: Path = Path("/sys/class/drm")) -> float:
    best = 0.0
    for f in root.glob("card*/device/mem_info_vram_total"):  # AMD
        try:
            best = max(best, int(f.read_text().strip()) / 1024 ** 3)
        except (OSError, ValueError):
            pass
    return best


def vram_from_nvidia_smi() -> float:
    if not shutil.which("nvidia-smi"):
        return 0.0
    p = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                       capture_output=True, text=True)
    try:
        return max(float(x) for x in p.stdout.split()) / 1024
    except ValueError:
        return 0.0


def detect() -> dict[str, Any]:
    log = ""
    if shutil.which("journalctl"):
        p = subprocess.run(["journalctl", "-u", "ollama", "-b", "--no-pager", "-o", "cat"],
                           capture_output=True, text=True)
        log = p.stdout
    vram, gpu = vram_from_ollama_log(log)
    vram = max(vram, vram_from_sysfs(), vram_from_nvidia_smi())
    return {"ram_gb": round(ram_gb(), 1), "vram_gb": round(vram, 1), "gpu": gpu}


def choose_tier(hw: dict[str, Any]) -> str:
    """Doporučená úroveň modelu. Bez výkonné grafiky běží model na procesoru, a tam je větší model než
    „mini“ už pomalý (několik slov za sekundu), takže se nedoporučuje. Uživatel si může vybrat větší."""
    vram, ram = hw.get("vram_gb", 0), hw.get("ram_gb", 0)
    for tier in reversed(TIER_ORDER):
        if vram >= TIER_NEED_VRAM[tier] and ram >= min(TIER_NEED_RAM[tier], 12):
            return tier
    if ram >= TIER_NEED_RAM["mini"]:
        return "mini"
    return "nano"


def fallback_model(tier: str, tier_models: dict[str, str], installed: list[str]) -> str | None:
    """Největší už stažený model, který není větší než zvolená úroveň."""
    names = {n.removesuffix(":latest") for n in installed}
    for t in reversed(TIER_ORDER[: TIER_ORDER.index(tier) + 1]):
        m = tier_models.get(t)
        if m and m.removesuffix(":latest") in names:
            return m
    return None


def online(url: str = "https://registry.ollama.ai/v2/") -> bool:
    import urllib.request
    try:
        urllib.request.urlopen(url, timeout=8)
        return True
    except Exception as e:  # 401 od registru znamená, že je dostupný
        return getattr(e, "code", None) is not None


def write_auto(updates: dict[str, Any]) -> None:
    gconfig.save_user(updates, path=gconfig.auto_config_path())


def best_installed(tier: str, tier_models: dict[str, str], installed: list[str]) -> str | None:
    """Největší nainstalovaný model do úrovně `tier`; když takový není, nejmenší nainstalovaný z katalogu."""
    m = fallback_model(tier, tier_models, installed)
    if m:
        return m
    names = {n.removesuffix(":latest") for n in installed}
    for t in TIER_ORDER:
        cand = tier_models.get(t)
        if cand and cand.removesuffix(":latest") in names:
            return cand
    return None


def main() -> None:
    cfg = gconfig.load()
    llm = Ollama(cfg["ollama_url"], timeout=3600)
    for _ in range(60):
        if llm.ping():
            break
        time.sleep(2)
    else:
        print("Ollama neběží, model nevybírám.")
        return
    time.sleep(3)  # ať Ollama stihne zalogovat nalezené GPU
    hw = detect()
    tier = choose_tier(hw)
    tiers: dict[str, str] = cfg["tier_models"]
    wanted = tiers[tier]
    try:
        installed = llm.list_models()
    except OllamaError:
        installed = []
    print(f"Hardware: RAM {hw['ram_gb']} GB, VRAM {hw['vram_gb']} GB {hw['gpu']} → doporučená úroveň {tier} ({wanted})", flush=True)

    have = wanted.removesuffix(":latest") in {n.removesuffix(":latest") for n in installed}
    current = wanted if have else best_installed(tier, tiers, installed)
    # Bez nainstalovaného modelu z katalogu zůstává to, co je v konfiguraci (vestavěný model).
    write_auto({"model": current or cfg.get("bundled_model") or cfg["model"], "hw": hw, "tier": tier, "doporuceny_model": wanted, "doporuceny_stazeny": have})
    if have or not cfg.get("stahovat_automaticky"):
        if not have:
            print(f"Doporučený model {wanted} není stažený. Stáhnout ho jde v průvodci (golem-pruvodce).", flush=True)
        return
    if not online():
        print("Bez internetu – model stáhnu, až bude připojení.", flush=True)
        return
    print(f"Stahuji {wanted}…", flush=True)
    last = [0.0]

    def progress(s: str) -> None:
        if time.time() - last[0] > 15:
            print(f"  {s}", flush=True)
            last[0] = time.time()

    try:
        llm.pull(wanted, on_progress=progress)
    except OllamaError as e:
        print(f"Stažení selhalo: {e}", flush=True)
        raise SystemExit(1)
    write_auto({"model": wanted, "hw": hw, "tier": tier, "doporuceny_model": wanted, "doporuceny_stazeny": True})
    print(f"Hotovo, Golem teď používá {wanted}.", flush=True)


if __name__ == "__main__":
    main()
