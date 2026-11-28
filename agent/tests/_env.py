"""Společné testovací prostředí (nastaví se jen jednou, i když se načte víc testů)."""
import os
import tempfile

TMP = os.environ.get("GOLEM_TEST_TMP") or tempfile.mkdtemp()
os.environ["GOLEM_TEST_TMP"] = TMP
os.environ.update(
    HOME=TMP,
    XDG_CONFIG_HOME=f"{TMP}/.config",
    XDG_DATA_HOME=f"{TMP}/.local/share",
    XDG_RUNTIME_DIR=f"{TMP}/run",
    GOLEM_SYSTEM_CONFIG=f"{TMP}/neexistuje.json",
    GOLEM_AUTO_CONFIG=f"{TMP}/auto.json",
    GOLEM_NO_WATCHDOG="1",
)
os.makedirs(f"{TMP}/run", exist_ok=True)
