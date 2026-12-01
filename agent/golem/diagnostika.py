"""golem --diagnostika: co na tomto počítači zpomaluje Golem OS.

Sebere jen místní informace (nic neodesílá): start systému, grafiku a její ovladač, rychlost USB disku,
paměť, nejvytíženější procesy a stav jazykového modelu. Na konci shrne, co z toho plyne, česky
a bez žargonu. Výpis se uloží i do ~/golem-diagnostika.txt, ať ho jde snadno poslat.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path


def run(argv: list[str], timeout: int = 15) -> str:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def meminfo(text: str) -> dict[str, int]:
    """Hodnoty z /proc/meminfo v kB."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"(\w+):\s+(\d+)", line)
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


def gpu_lines(lspci: str) -> list[tuple[str, str]]:
    """(zařízení, ovladač) pro grafické karty z výpisu `lspci -k`."""
    res, cur = [], None
    for line in lspci.splitlines():
        if not line.startswith(("\t", " ")):
            cur = line if re.search(r"VGA|3D controller|Display controller", line) else None
            if cur:
                res.append([cur.split(": ", 1)[-1], ""])
        elif cur and "Kernel driver in use:" in line:
            res[-1][1] = line.split(":", 1)[1].strip()
    return [(a, b) for a, b in res]


def usb_speed_of_root() -> str:
    """Rychlost USB spojení disku se systémem (Mb/s), nebo prázdný řetězec, když disk není na USB."""
    src = run(["findmnt", "-no", "SOURCE", "/"])
    dev = os.path.realpath(src) if src else ""
    name = os.path.basename(dev)
    if not name:
        return ""
    block = Path("/sys/class/block") / name
    if not block.exists():
        return ""
    path = block.resolve()
    if (path / "partition").exists():
        path = path.parent
    for p in [path, *path.parents]:
        speed = p / "speed"
        if (p / "idVendor").exists() and speed.exists():
            return speed.read_text().strip()
    return ""


def kwin_renderer() -> str:
    info = run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin",
                "--method", "org.kde.KWin.supportInformation"], timeout=10)
    info = info.replace("\\n", "\n")
    for key in ("OpenGL renderer string:", "Compositing Type:"):
        for line in info.splitlines():
            if key in line:
                return line.split(":", 1)[1].strip().strip("',)")
    return ""


def advice(facts: dict) -> list[str]:
    """Co z naměřeného plyne (prostá čeština). Čistá funkce kvůli testům."""
    out = []
    renderer = facts.get("renderer", "").lower()
    if "llvmpipe" in renderer or "softpipe" in renderer or "software" in renderer:
        out.append("Plocha se vykresluje bez grafické karty (softwarově). To zpomalí úplně všechno. "
                   "Grafika nemá funkční ovladač – pošli tenhle výpis, podíváme se na to.")
    for dev, drv in facts.get("gpus", []):
        if drv == "nouveau":
            if Path("/var/lib/golem/nvidia-takt-vypnuto").exists():
                out.append("Grafika NVIDIA (nouveau) běží na nejnižším taktu: zvýšení taktu se po zaseknutí vypnulo. "
                           "Zkusit znovu: sudo rm /var/lib/golem/nvidia-takt-vypnuto a restart.")
            else:
                out.append("Grafika NVIDIA běží s otevřeným ovladačem nouveau. Golem OS u karet Kepler (iMac 2012–2014) "
                           "při startu zvyšuje takt; stav ukáže: systemctl status golem-nvidia-takt")
        if drv == "radeon":
            out.append("Grafika AMD používá starší ovladač radeon (bez Vulkanu, AI pak počítá jen procesor).")
        if not drv and dev:
            out.append(f"Grafika „{dev}“ nemá načtený žádný ovladač.")
    speed = facts.get("usb_speed", "")
    if speed and speed.isdigit() and int(speed) < 5000:
        out.append(f"Disk se systémem je připojený rychlostí jen {speed} Mb/s (USB 2). Připoj ho do portu "
                   "USB 3 nebo Thunderbolt (na Macu přímo, ne přes rozbočovač) – bude několikrát rychlejší.")
    total = facts.get("mem_total_gb", 0)
    if total and total < 7.5:
        out.append(f"Počítač má jen {total:.0f} GB paměti. Golem OS potřebuje aspoň 8 GB, s méně pamětí bude pomalý.")
    avail = facts.get("mem_avail_gb", 0)
    if total and avail < 1.0:
        out.append("Volná paměť je skoro vyčerpaná. Zavři nepotřebné programy nebo okna prohlížeče.")
    if facts.get("swap_used_gb", 0) > 1.5:
        out.append("Systém hodně odkládá paměť (zram). Pomůže zavřít programy, nebo počkat, až Golem uvolní model.")
    if facts.get("model_on_cpu"):
        out.append("Jazykový model počítá jen procesor (grafika ho nezrychluje). Odpovědi budou pomalejší, "
                   "plocha by tím ale zpomalovat neměla.")
    if not out:
        out.append("Nenašel jsem nic zjevně špatného. Pošli výpis, podíváme se na podrobnosti.")
    return out


def collect() -> tuple[str, dict]:
    lines: list[str] = []
    facts: dict = {}
    add = lines.append

    os_release = Path("/etc/os-release").read_text() if Path("/etc/os-release").exists() else ""
    pretty = re.search(r'PRETTY_NAME="([^"]*)"', os_release)
    add(f"Systém:    {pretty.group(1) if pretty else '?'} · jádro {run(['uname', '-r'])}")
    cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text()) if Path("/proc/cpuinfo").exists() else None
    add(f"Procesor:  {cpu.group(1) if cpu else '?'} · {os.cpu_count()} vláken")
    model_id = Path("/sys/class/dmi/id/product_name")
    if model_id.exists():
        add(f"Počítač:   {model_id.read_text().strip()}")

    mi = meminfo(Path("/proc/meminfo").read_text()) if Path("/proc/meminfo").exists() else {}
    gb = lambda kb: kb / 1024 / 1024
    facts["mem_total_gb"] = gb(mi.get("MemTotal", 0))
    facts["mem_avail_gb"] = gb(mi.get("MemAvailable", 0))
    facts["swap_used_gb"] = gb(mi.get("SwapTotal", 0) - mi.get("SwapFree", 0))
    add(f"Paměť:     {facts['mem_total_gb']:.1f} GB, volná {facts['mem_avail_gb']:.1f} GB, "
        f"odloženo {facts['swap_used_gb']:.1f} GB")

    facts["gpus"] = gpu_lines(run(["lspci", "-k"]))
    for dev, drv in facts["gpus"]:
        add(f"Grafika:   {dev} · ovladač {drv or 'žádný'}")
    facts["renderer"] = kwin_renderer()
    if facts["renderer"]:
        add(f"Vykreslování plochy: {facts['renderer']}")

    facts["usb_speed"] = usb_speed_of_root()
    add(f"Disk:      {run(['findmnt', '-no', 'SOURCE', '/'])} · "
        + (f"USB {facts['usb_speed']} Mb/s" if facts["usb_speed"] else "není na USB (nebo rychlost nejde zjistit)"))

    boot = run(["systemd-analyze"])
    if boot:
        add("")
        add("Start systému: " + boot.splitlines()[0])
        blame = run(["systemd-analyze", "blame"]).splitlines()[:8]
        lines.extend("  " + b.strip() for b in blame)

    add("")
    add("Nejvytíženější procesy (procesor %, paměť %):")
    ps = run(["ps", "-eo", "pcpu,pmem,comm", "--sort=-pcpu"]).splitlines()[1:9]
    lines.extend("  " + p.strip() for p in ps)

    add("")
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5) as r:
            models = json.load(r).get("models") or []
        if not models:
            add("Jazykový model: teď není načtený v paměti (načte se při dotazu).")
        for m in models:
            size, vram = m.get("size", 0), m.get("size_vram", 0)
            where = "grafika" if vram and vram >= size * 0.9 else ("grafika + procesor" if vram else "jen procesor")
            facts["model_on_cpu"] = facts.get("model_on_cpu") or not vram
            add(f"Jazykový model: {m.get('name')} · {size / 1e9:.1f} GB · počítá {where}")
    except Exception:
        add("Jazykový model: služba Ollama neodpovídá.")

    failed = run(["systemctl", "--failed", "--no-legend", "--plain"])
    if failed:
        add("")
        add("Selhané služby:")
        lines.extend("  " + f.split()[0] for f in failed.splitlines() if f.strip())

    add("")
    add("Co z toho plyne:")
    lines.extend("  • " + a for a in advice(facts))
    return "\n".join(lines), facts


def main() -> int:
    text, _ = collect()
    print(text)
    out = Path.home() / "golem-diagnostika.txt"
    try:
        out.write_text(text + "\n", encoding="utf-8")
        print(f"\nVýpis je uložený v {out} – můžeš ho poslat.")
    except OSError:
        pass
    return 0
