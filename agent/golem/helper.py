"""golem-helper – úzce omezený pomocník s právy správce.

Spouští se přes sudo (pravidlo NOPASSWD jen pro tento program a skupinu wheel).
Umí jen několik přesně daných operací a všechny vstupy kontroluje. Konfiguraci čte
výhradně z /etc/golem/config.json (kterou spravuje NixOS), nikdy z uživatelských souborů.

  golem-helper packages-add NÁZEV…
  golem-helper packages-remove NÁZEV…
  golem-helper rollback
  golem-helper update
  golem-helper service-restart JEDNOTKA
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .policy import valid_package_name, valid_unit_name

SYSTEM_CONFIG = Path("/etc/golem/config.json")
ACTIVE_STATE = Path("/etc/golem/state.json")  # stav aktuálně běžící generace systému
LOCK = Path("/run/golem-helper.lock")

# Služby, jejichž restart by uživatele odpojil nebo shodil systém.
PROTECTED_UNITS = {"dbus", "dbus-broker", "systemd-journald", "systemd-logind", "display-manager",
                   "gdm", "sshd", "polkit", "init", "systemd-udevd"}


def say(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str, code: int = 1) -> "None":
    say(f"CHYBA: {msg}")
    sys.exit(code)


def load_cfg() -> dict:
    try:
        return json.loads(SYSTEM_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(argv: list[str], **kw) -> int:
    say("$ " + " ".join(argv))
    return subprocess.run(argv, stdin=subprocess.DEVNULL, **kw).returncode


class Ctx:
    def __init__(self) -> None:
        cfg = load_cfg()
        self.flake_dir = Path(cfg.get("flake_dir", "/etc/nixos"))
        self.host = str(cfg.get("flake_host", "golem"))
        if not valid_unit_name(self.host):
            fail("neplatný název konfigurace v /etc/golem/config.json")
        self.state_file = self.flake_dir / "golem-state.json"
        self.flake = f"{self.flake_dir}#{self.host}"

    def read_state(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"packages": []}
        except (OSError, ValueError):
            return {"packages": []}

    def write_state(self, state: dict) -> None:
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.state_file)
        if (self.flake_dir / ".git").exists() and shutil.which("git"):
            subprocess.run(["git", "-C", str(self.flake_dir), "add", "golem-state.json"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def package_exists(self, name: str) -> bool:
        expr = f"{self.flake_dir}#nixosConfigurations.{self.host}.pkgs.{name}.name"
        p = subprocess.run(["nix", "eval", "--raw", expr], capture_output=True, text=True)
        return p.returncode == 0

    def rebuild(self) -> int:
        return run(["nixos-rebuild", "switch", "--flake", self.flake])


def change_packages(ctx: Ctx, names: list[str], add: bool) -> None:
    if not names:
        fail("nezadal jsi žádný balíček")
    for n in names:
        if not valid_package_name(n):
            fail(f"neplatný název balíčku: {n!r}")
    state = ctx.read_state()
    current: list[str] = list(state.get("packages", []))
    if add:
        say("Ověřuji, že balíčky existují…")
        missing = [n for n in names if not ctx.package_exists(n)]
        if missing:
            fail(f"balíček neexistuje: {', '.join(missing)} (zkus search_packages)")
        new = sorted(set(current) | set(names))
    else:
        unknown = [n for n in names if n not in current]
        if unknown:
            fail(f"tyto balíčky nebyly doinstalovány Golemem: {', '.join(unknown)}")
        new = [n for n in current if n not in names]
    if new == current:
        say("Není co měnit, vše už je v požadovaném stavu.")
        return
    backup = dict(state)
    state["packages"] = new
    ctx.write_state(state)
    say("Přestavuji systém…")
    if ctx.rebuild() != 0:
        ctx.write_state(backup)
        fail("přestavba systému selhala, vrátil jsem původní stav (systém se nezměnil)")
    say(("Nainstalováno: " if add else "Odinstalováno: ") + ", ".join(names))


def rollback(ctx: Ctx) -> None:
    if run(["nixos-rebuild", "switch", "--rollback"]) != 0:
        fail("návrat na předchozí verzi selhal")
    # Seznam balíčků srovnáme s generací, na kterou jsme se vrátili.
    try:
        active = json.loads(ACTIVE_STATE.read_text(encoding="utf-8"))
        ctx.write_state(active)
    except (OSError, ValueError):
        pass
    say("Systém je vrácen na předchozí verzi.")


def update(ctx: Ctx) -> None:
    lock = ctx.flake_dir / "flake.lock"
    backup = lock.read_bytes() if lock.exists() else None
    if run(["nix", "flake", "update", "--flake", str(ctx.flake_dir)]) != 0:
        fail("nepodařilo se stáhnout nové verze (je připojení k internetu?)")
    if ctx.rebuild() != 0:
        if backup is not None:
            lock.write_bytes(backup)
        fail("aktualizace selhala, vrátil jsem původní verze (systém se nezměnil)")
    say("Systém je aktualizovaný.")


def service_restart(name: str) -> None:
    if not valid_unit_name(name):
        fail("neplatný název služby")
    base = name.removesuffix(".service")
    if base in PROTECTED_UNITS:
        fail(f"službu {base} Golem nerestartuje – odpojilo by tě to od systému")
    if run(["systemctl", "restart", name]) != 0:
        fail(f"restart služby {name} selhal")
    run(["systemctl", "--no-pager", "--lines=5", "status", name])


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if os.geteuid() != 0:
        fail("golem-helper musí běžet jako root (přes sudo)")
    if not args:
        fail("chybí příkaz: packages-add | packages-remove | rollback | update | service-restart")
    os.environ["PATH"] = "/run/current-system/sw/bin:/run/wrappers/bin"
    LOCK.touch(exist_ok=True)
    with LOCK.open() as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("právě probíhá jiná změna systému, zkus to za chvíli")
        cmd, rest = args[0], args[1:]
        ctx = Ctx()
        if cmd == "packages-add":
            change_packages(ctx, rest, add=True)
        elif cmd == "packages-remove":
            change_packages(ctx, rest, add=False)
        elif cmd == "rollback" and not rest:
            rollback(ctx)
        elif cmd == "update" and not rest:
            update(ctx)
        elif cmd == "service-restart" and len(rest) == 1:
            service_restart(rest[0])
        else:
            fail(f"neznámý nebo chybně zadaný příkaz: {' '.join(args)}")


if __name__ == "__main__":
    main()
