"""golem-prvni-start – první spuštění přenosné verze.

Aplikace Golem Tvůrce při zápisu na SSD vepíše do připraveného bloku
/var/lib/golem/prvni-start.json jméno uživatele a otisk hesla (heslo samotné
nikdy). Tady se z toho vytvoří účet a soubor se smaže.

Když soubor obsahuje jen výplň (obraz zapsaný ručně, např. přes dd), vytvoří se
uživatel „golem“ s heslem „golem“, které je nutné při prvním přihlášení změnit.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PLACEHOLDER_MAGIC = b"GOLEM-PRVNI-START-v1\n"
BLOCK = 4096
SETUP = Path("/var/lib/golem/prvni-start.json")
DONE = Path("/var/lib/golem/prvni-start.hotovo")
GROUPS = ["wheel", "networkmanager", "audio", "video", "render", "input"]

_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,30}$")
_HASH_RE = re.compile(r"^\$(6|y|5|2b)\$[./A-Za-z0-9$=]{8,200}$")


def placeholder_block() -> bytes:
    """Výplň, kterou hledá Golem Tvůrce. Musí přesně odpovídat i v aplikaci a v Nixu."""
    return PLACEHOLDER_MAGIC + b"#" * (BLOCK - len(PLACEHOLDER_MAGIC))


def parse_setup(data: bytes) -> dict | None:
    """None = žádné nastavení (jen výplň). Jinak ověřený slovník."""
    if data.startswith(PLACEHOLDER_MAGIC) or not data.strip():
        return None
    obj = json.loads(data.decode("utf-8").strip())
    user = str(obj.get("uzivatel", ""))
    if not _USER_RE.match(user) or user in {"root", "golem-system", "nixos"}:
        raise ValueError(f"neplatné uživatelské jméno {user!r}")
    pw = str(obj.get("heslo_hash", ""))
    if not _HASH_RE.match(pw):
        raise ValueError("neplatný otisk hesla")
    name = re.sub(r"[:,\n\r\t]", " ", str(obj.get("jmeno", user)))[:80].strip() or user
    return {"uzivatel": user, "jmeno": name, "heslo_hash": pw, "autologin": obj.get("autologin") is True}


def run(argv: list[str], **kw) -> subprocess.CompletedProcess:
    print("$ " + " ".join(a if not a.startswith("$") else "<otisk>" for a in argv), flush=True)
    return subprocess.run(argv, check=True, **kw)


def existing_groups() -> list[str]:
    out = subprocess.run(["getent", "group"], capture_output=True, text=True).stdout
    names = {ln.split(":", 1)[0] for ln in out.splitlines()}
    return [g for g in GROUPS if g in names]


def user_exists(user: str) -> bool:
    return subprocess.run(["getent", "passwd", user], capture_output=True).returncode == 0


def has_normal_user() -> bool:
    out = subprocess.run(["getent", "passwd"], capture_output=True, text=True).stdout
    for ln in out.splitlines():
        parts = ln.split(":")
        if len(parts) > 2 and parts[2].isdigit() and 1000 <= int(parts[2]) < 60000:
            return True
    return False


def create_user(user: str, name: str, pw_hash: str | None) -> None:
    groups = ",".join(existing_groups())
    if not user_exists(user):
        run(["useradd", "--create-home", "--comment", name, "--groups", groups, "--shell", "/run/current-system/sw/bin/bash", user])
    else:
        run(["usermod", "--append", "--groups", groups, user])
    if pw_hash:
        run(["usermod", "--password", pw_hash, user])
    else:
        subprocess.run(["chpasswd"], input=f"{user}:golem\n", text=True, check=True)
        run(["passwd", "--expire", user])


SDDM_DIR = Path("/etc/sddm.conf.d")


def write_autologin(user: str, directory: Path = SDDM_DIR) -> bool:
    """Automatické přihlášení uživatele (pro disk bez kabelové klávesnice: bezdrátovou je nutné napřed spárovat).

    Zapisuje se vedle konfigurace NixOS, aby přežilo přestavbu systému. Vrací False, když SDDM není.
    """
    if not directory.is_dir():
        return False
    (directory / "50-golem-autologin.conf").write_text(f"[Autologin]\nUser={user}\nSession=plasma.desktop\n")
    return True


def main() -> None:
    if DONE.exists():
        return
    try:
        data = SETUP.read_bytes()
    except OSError:
        data = b""
    try:
        setup = parse_setup(data)
    except (ValueError, UnicodeDecodeError) as e:
        print(f"Nastavení z Golem Tvůrce je poškozené ({e}), použiji výchozí účet.", file=sys.stderr)
        setup = None
    if setup:
        create_user(setup["uzivatel"], setup["jmeno"], setup["heslo_hash"])
        print(f"Vytvořen uživatel {setup['uzivatel']}.")
        if setup["autologin"] and write_autologin(setup["uzivatel"]):
            print("Zapnuto automatické přihlášení.")
    elif not has_normal_user():
        create_user("golem", "Golem", None)
        print("Vytvořen výchozí uživatel golem (heslo golem, při přihlášení se změní).")
    try:
        SETUP.unlink()
    except OSError:
        pass
    DONE.write_text("ok\n")


if __name__ == "__main__":
    main()
