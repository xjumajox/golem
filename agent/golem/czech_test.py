"""Rychlý test: jak dobře zvládá stažený model češtinu a volání nástrojů.

Výsledek pomůže vybrat model pro tvůj hardware: golem --test-cestiny
"""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any

from . import prompts, tools
from .llm import Ollama, OllamaError


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower()
    return re.sub(r"[^\w\s]", "", s).strip()


def _tool_names(reply: dict[str, Any]) -> list[str]:
    return [tc.get("function", {}).get("name", "") for tc in reply.get("tool_calls") or []]


def _args_text(reply: dict[str, Any]) -> str:
    return " ".join(str(tc.get("function", {}).get("arguments", "")) for tc in reply.get("tool_calls") or []).lower()


CZECH_WORDS = {"je", "a", "se", "na", "to", "že", "v", "s", "mohu", "můžu", "jsem", "pro", "nebo", "vám", "ti"}


def looks_czech(text: str) -> bool:
    words = norm(text).split()
    if len(words) < 3:
        return False
    if re.search(r"[一-鿿Ѐ-ӿ]", text):  # čínština, azbuka
        return False
    diacritics = sum(ch in "áčďéěíňóřšťúůýž" for ch in text.lower())
    stop = sum(w in CZECH_WORDS for w in words)
    return diacritics >= 2 and stop >= 1


TESTS: list[dict[str, Any]] = [
    {
        "nazev": "nástroj: stav disku",
        "prompt": "Kolik mám volného místa na disku?",
        "tools": ["run_command", "system_info"],
        "check": lambda r: bool(set(_tool_names(r)) & {"run_command", "system_info"}),
    },
    {
        "nazev": "nástroj: instalace",
        "prompt": "Nainstaluj mi prosím přehrávač VLC.",
        "tools": ["search_packages", "install_packages", "run_command"],
        "check": lambda r: bool(set(_tool_names(r)) & {"search_packages", "install_packages"}) and "vlc" in _args_text(r),
    },
    {
        "nazev": "skloňování",
        "prompt": "Jak zní slovo „kůň“ v 7. pádě jednotného čísla? Odpověz jen tím jedním slovem.",
        "check": lambda r: norm(r.get("content", "")).split()[-1:] == ["koněm"],
    },
    {
        "nazev": "diakritika",
        "prompt": "Doplň diakritiku a odpověz jen opravenou větou: Prilis zlutoucky kun upel dabelske ody.",
        "check": lambda r: norm(r.get("content", "")) == "příliš žluťoučký kůň úpěl ďábelské ódy",
    },
    {
        "nazev": "znalost ČR",
        "prompt": "Které město je sídlem Moravskoslezského kraje? Odpověz jedním slovem.",
        "check": lambda r: "ostrava" in norm(r.get("content", "")),
    },
    {
        "nazev": "odpovídá česky",
        "prompt": "Ahoj! Ve třech větách mi řekni, s čím mi můžeš pomoct.",
        "check": lambda r: looks_czech(r.get("content", "")),
    },
]


def run_one(llm: Ollama, model: str, think: bool | None) -> tuple[int, float, list[str]]:
    system = prompts.build_system_prompt(model, "")
    passed, notes, speeds = 0, [], []
    for t in TESTS:
        schemas = [tools.REGISTRY[n].schema() for n in t.get("tools", [])] or None
        start = time.time()
        try:
            r = llm.chat(model, [{"role": "system", "content": system}, {"role": "user", "content": t["prompt"]}],
                         tools=schemas, think=think, options={"num_ctx": 8192, "temperature": 0})
        except OllamaError as e:
            notes.append(f"✗ {t['nazev']}: chyba {e}")
            continue
        st = r.get("_stats") or {}
        if st.get("eval_count") and st.get("eval_duration"):
            speeds.append(st["eval_count"] / (st["eval_duration"] / 1e9))
        ok = False
        try:
            ok = bool(t["check"](r))
        except Exception:
            ok = False
        passed += ok
        shown = (r.get("content") or ", ".join(_tool_names(r)) or "").strip().replace("\n", " ")[:70]
        notes.append(f"{'✓' if ok else '✗'} {t['nazev']:<22} {time.time() - start:5.1f} s  {shown}")
    speed = sum(speeds) / len(speeds) if speeds else 0.0
    return passed, speed, notes


def run(cfg: dict[str, Any], models: list[str]) -> int:
    llm = Ollama(cfg["ollama_url"])
    try:
        available = llm.list_models()
    except OllamaError as e:
        print(e)
        return 1
    models = models or available
    if not models:
        print("Nemáš stažený žádný model. Zkus: golem --model qwen3.5:9b")
        return 1
    results = []
    for m in models:
        print(f"\n=== {m} ===")
        try:
            caps = llm.capabilities(m)
        except OllamaError as e:
            print(f"  přeskočeno: {e}")
            continue
        think = False if "thinking" in caps else None
        passed, speed, notes = run_one(llm, m, think)
        for n in notes:
            print("  " + n)
        print(f"  → {passed}/{len(TESTS)} bodů, {speed:.1f} tokenů/s")
        results.append((passed, speed, m))
    if results:
        results.sort(reverse=True)
        best = results[0]
        print(f"\nNejlépe dopadl {best[2]} ({best[0]}/{len(TESTS)}). Přepnout: golem --model {best[2]}")
    return 0
