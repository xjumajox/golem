"""Smyčka agenta: model ↔ nástroje, s bezpečnostní bránou."""

from __future__ import annotations

import json
from typing import Any, Protocol

from . import prompts, tools
from .llm import Ollama, OllamaError
from .policy import Risk


class UI(Protocol):
    def on_delta(self, kind: str, text: str) -> None: ...
    def on_tool(self, name: str, summary: str, risk: Risk) -> None: ...
    def on_tool_output(self, line: str) -> None: ...
    def on_tool_result(self, name: str, result: str) -> None: ...
    def confirm(self, summary: str) -> bool: ...
    def on_status(self, text: str) -> None: ...


class NullUI:
    def on_delta(self, kind, text): pass
    def on_tool(self, name, summary, risk): pass
    def on_tool_output(self, line): pass
    def on_tool_result(self, name, result): pass
    def confirm(self, summary): return False
    def on_status(self, text): pass


DENIED_MSG = ("ZAMÍTNUTO bezpečnostními pravidly ({reason}). Nezkoušej to obejít jiným příkazem. "
              "Vysvětli uživateli, že tohle Golem nedělá a pokud to opravdu chce, musí to udělat sám.")
REFUSED_MSG = "Uživatel tuto akci NEPOVOLIL. Nezkoušej ji znovu; zeptej se, co chce udělat místo toho."


class Agent:
    def __init__(self, cfg: dict[str, Any], llm: Ollama | None = None) -> None:
        self.cfg = cfg
        self.llm = llm or Ollama(cfg["ollama_url"])
        self.messages: list[dict[str, Any]] = []
        self._warned_no_tools = False

    @property
    def model(self) -> str:
        return self.cfg["model"]

    def reset(self) -> None:
        self.messages = []

    # --- historie -----------------------------------------------------------
    def _trim_history(self) -> None:
        """Udrží historii pod limitem znaků; zahazuje nejstarší celé výměny."""
        def size() -> int:
            return sum(len(json.dumps(m, ensure_ascii=False)) for m in self.messages)

        while size() > self.cfg["history_chars"]:
            user_idx = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
            if len(user_idx) < 2:
                # Jediná (obří) výměna – zkrátíme výstupy nástrojů.
                for m in self.messages:
                    if m["role"] == "tool" and len(m["content"]) > 2000:
                        m["content"] = tools.truncate(m["content"], 2000)
                break
            self.messages = self.messages[user_idx[1]:]

    # --- hlavní smyčka ------------------------------------------------------
    def run(self, text: str, ui: UI) -> str:
        self.messages.append({"role": "user", "content": text})
        self._trim_history()

        try:
            caps = self.llm.capabilities(self.model)
        except OllamaError as e:
            self.messages.pop()
            raise e
        use_tools = "tools" in caps or not caps
        if not use_tools and not self._warned_no_tools:
            ui.on_status(f"Model {self.model} neumí používat nástroje – budu jen odpovídat. "
                         "Pro ovládání systému zvol jiný model (golem --model).")
            self._warned_no_tools = True
        think = bool(self.cfg.get("think")) if "thinking" in caps else None

        system = prompts.build_system_prompt(self.model, tools.read_memory())
        ctx = tools.ToolContext(self.cfg, progress=ui.on_tool_output)

        for _ in range(int(self.cfg["max_steps"])):
            reply = self.llm.chat(
                self.model,
                [{"role": "system", "content": system}, *self.messages],
                tools=tools.schemas() if use_tools else None,
                think=think,
                options={"num_ctx": int(self.cfg["num_ctx"])},
                on_delta=ui.on_delta,
            )
            reply.pop("_stats", None)
            reply.pop("thinking", None)  # myšlenky neukládáme, šetříme kontext
            self.messages.append(reply)
            calls = reply.get("tool_calls") or []
            if not calls:
                return reply.get("content", "")
            for call in calls:
                name, result = self._execute(call, ui, ctx)
                self.messages.append({"role": "tool", "tool_name": name, "content": result})

        return f"Zastavil jsem se po {self.cfg['max_steps']} krocích, abych se nezacyklil. Mám pokračovat?"

    def _execute(self, call: dict[str, Any], ui: UI, ctx: tools.ToolContext) -> tuple[str, str]:
        fn = call.get("function") or {}
        name = str(fn.get("name", ""))
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                return name, "Chyba: argumenty nástroje nejsou platný JSON."
        if not isinstance(args, dict):
            return name, "Chyba: argumenty nástroje musí být objekt."

        tool = tools.REGISTRY.get(name)
        if tool is None:
            return name, f"Nástroj „{name}“ neexistuje. Dostupné: {', '.join(tools.REGISTRY)}."
        try:
            risk, summary = tool.risk(args)
        except Exception as e:  # chybné argumenty od modelu
            return name, f"Chybné argumenty: {e}"

        ui.on_tool(name, summary, risk)
        if risk is Risk.DENY:
            result = DENIED_MSG.format(reason=summary)
        elif risk is Risk.CONFIRM and not ui.confirm(summary):
            result = REFUSED_MSG
        else:
            try:
                result = tool.run(args, ctx)
            except KeyError as e:
                result = f"Chybí povinný parametr {e}."
            except Exception as e:
                result = f"Nástroj selhal: {type(e).__name__}: {e}"
        ui.on_tool_result(name, result)
        return name, result
