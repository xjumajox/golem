"""Bezpečnostní pravidla: co smí Golem udělat sám, co musí potvrdit uživatel
a co neudělá nikdy.

Rozhodnutí dělá tento kód, ne jazykový model – model nemůže potvrzení obejít.
"""

from __future__ import annotations

import enum
import os
import re
import shlex
from pathlib import Path


class Risk(enum.Enum):
    SAFE = "safe"        # jen čte, provede se bez ptaní
    CONFIRM = "confirm"  # mění systém nebo data, uživatel musí potvrdit
    DENY = "deny"        # nikdy


# Příkazy, které jen čtou stav systému. Spouští se bez potvrzení,
# pokud v příkazu není přesměrování do souboru ani nebezpečný přepínač.
READONLY_COMMANDS = {
    "ls", "cat", "head", "tail", "less", "wc", "file", "stat", "du", "df", "free",
    "uptime", "uname", "hostname", "whoami", "id", "date", "cal", "pwd", "echo",
    "printf", "grep", "egrep", "rg", "find", "fd", "locate", "which", "whereis",
    "type", "tree", "sort", "uniq", "cut", "tr", "awk", "column", "diff", "cmp",
    "md5sum", "sha256sum", "ps", "pgrep", "top", "htop", "lsblk", "blkid", "lscpu",
    "lspci", "lsusb", "lsmod", "sensors", "nvidia-smi", "rocm-smi", "ip", "ss",
    "ping", "dig", "host", "nslookup", "nmcli", "iw", "journalctl", "dmesg",
    "systemctl", "loginctl", "timedatectl", "localectl", "hostnamectl", "env",
    "printenv", "nix-store", "nixos-version", "nixos-option", "basename", "dirname",
    "realpath", "readlink", "jq", "xxd", "hexdump", "strings", "pactl", "wpctl",
    "upower", "acpi", "inxi", "fastfetch", "neofetch", "vmstat", "iostat", "last",
    "w", "who", "groups", "getent", "test", "true", "sleep", "seq", "nproc",
}

# Pro tyto příkazy jsou bezpečné jen některé podpříkazy.
READONLY_SUBCOMMANDS = {
    "systemctl": {"status", "list-units", "list-unit-files", "is-active", "is-enabled",
                   "is-failed", "show", "cat", "list-timers", "--failed"},
    "nmcli": {"general", "device", "connection", "radio", "-t", "-f", "dev", "con", "g"},
    "ip": {"a", "addr", "address", "r", "route", "link", "l", "-br", "-c", "-4", "-6", "neigh"},
    "nix-store": {"-q", "--query", "--verify-path"},
    "loginctl": {"list-sessions", "show-session", "list-users", "session-status"},
    "timedatectl": {"status", "show"},
    "localectl": {"status"},
    "hostnamectl": {"status"},
    "pactl": {"list", "info", "get-default-sink", "get-default-source"},
    "wpctl": {"status", "inspect", "get-volume"},
}

DANGEROUS_FLAGS = {
    "find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"},
    "awk": {"system"},  # hrubý filtr, viz níže
}

# Vzory, které Golem neprovede nikdy (uživatel to může udělat ručně).
DENY_PATTERNS = [
    (re.compile(r"\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+(/|/\*|~|\$HOME)(\s|$)"), "smazání celého disku nebo domovské složky"),
    (re.compile(r"\bmkfs(\.\w+)?\b"), "formátování disku"),
    (re.compile(r"\bdd\b.*\bof=/dev/"), "přímý zápis na disk"),
    (re.compile(r">\s*/dev/(sd|nvme|vd|mmcblk)"), "přímý zápis na disk"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"), "fork bomba"),
    (re.compile(r"\bchmod\s+(-R\s+)?[0-7]*777\s+/(\s|$)"), "zrušení oprávnění celého systému"),
    (re.compile(r"\b(wipefs|shred|blkdiscard|sgdisk\s+--zap)"), "mazání disku"),
    (re.compile(r"\bpasswd\b|\bchpasswd\b"), "změna hesla"),
    (re.compile(r"/etc/shadow|\.ssh/id_|\.gnupg/"), "přístup k heslům nebo klíčům"),
]

SENSITIVE_PATHS = [
    "/etc/shadow", "/etc/gshadow", "/etc/sudoers", "~/.ssh", "~/.gnupg",
    "~/.password-store", "~/.local/share/keyrings", "~/.mozilla", "~/.config/chromium",
    "~/.config/google-chrome", "~/.netrc", "~/.aws", "~/.kube", "~/.docker/config.json",
]


def _expand(p: str) -> Path:
    return Path(os.path.expanduser(p)).resolve()


def is_sensitive(path: str) -> bool:
    target = _expand(path)
    for s in SENSITIVE_PATHS:
        sp = _expand(s)
        if target == sp or sp in target.parents:
            return True
    return False


def is_inside_home(path: str) -> bool:
    home = Path.home().resolve()
    target = _expand(path)
    return target == home or home in target.parents


_SPLIT_RE = re.compile(r"\|\||&&|[|;&\n]")
_HARMLESS_REDIRECTS = re.compile(r"\s*(?:[12]?>\s*/dev/null|&>\s*/dev/null|2>&1)\s*")


def _segments(command: str) -> list[str]:
    return [s.strip() for s in _SPLIT_RE.split(command) if s.strip()]


def classify_command(command: str) -> tuple[Risk, str]:
    """Vrátí (riziko, důvod) pro shellový příkaz."""
    cmd = command.strip()
    if not cmd:
        return Risk.DENY, "prázdný příkaz"
    for pattern, reason in DENY_PATTERNS:
        if pattern.search(cmd):
            return Risk.DENY, reason
    if "sudo" in cmd.split() or cmd.startswith("su ") or "pkexec" in cmd:
        return Risk.CONFIRM, "příkaz s právy správce"
    # Neškodná přesměrování (zahození výstupu) odstraníme, zbytek posoudíme.
    stripped = _HARMLESS_REDIRECTS.sub(" ", cmd)
    # Přesměrování do souboru, substituce příkazů, heredoc a běh na pozadí potvrzujeme.
    if re.search(r">|\$\(|`|<<|<\(|&\s*$", stripped):
        return Risk.CONFIRM, "příkaz zapisuje do souboru nebo spouští vnořený příkaz"
    for seg in _segments(stripped):
        try:
            words = shlex.split(seg)
        except ValueError:
            return Risk.CONFIRM, "příkaz nejde bezpečně rozebrat"
        # přeskočit přiřazení proměnných na začátku (LANG=C ls)
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog not in READONLY_COMMANDS:
            return Risk.CONFIRM, f"„{prog}“ může měnit systém"
        if prog in READONLY_SUBCOMMANDS:
            args = [w for w in words[1:] if not w.startswith("--no-pager")]
            first = next((a for a in args if not a.startswith("-") or a in READONLY_SUBCOMMANDS[prog]), None)
            if first is not None and first not in READONLY_SUBCOMMANDS[prog]:
                return Risk.CONFIRM, f"„{prog} {first}“ může měnit systém"
        if prog in DANGEROUS_FLAGS and any(w in DANGEROUS_FLAGS[prog] or "system(" in w for w in words[1:]):
            return Risk.CONFIRM, f"„{prog}“ s přepínačem, který může měnit soubory"
        if prog == "journalctl" and any(w.startswith("--vacuum") or w in ("--rotate", "--flush") for w in words):
            return Risk.CONFIRM, "úprava systémového žurnálu"
        if prog == "ip" and any(w in ("add", "del", "delete", "set", "flush", "change", "replace") for w in words):
            return Risk.CONFIRM, "změna síťového nastavení"
    return Risk.SAFE, "jen čtení"


_PKG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]*$")
_UNIT_RE = re.compile(r"^[A-Za-z0-9@_.:-]+$")


def valid_package_name(name: str) -> bool:
    return bool(_PKG_RE.match(name)) and ".." not in name and len(name) < 120


def valid_unit_name(name: str) -> bool:
    return bool(_UNIT_RE.match(name)) and len(name) < 200
