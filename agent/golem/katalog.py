"""Katalog AI modelů a nástrojů, které průvodce nabízí (velikosti jsou přibližné, ověřené z registrů)."""

from __future__ import annotations

import base64

# Úrovně jazykových modelů. Konkrétní název modelu bere průvodce z konfigurace (tier_models),
# aby se katalog nerozešel s tím, co nastaví NixOS.
UROVNE = [
    {"id": "nano", "nazev": "Nano", "velikost_gb": 2.7, "ram_gb": 8,
     "popis": "Vestavěný model. Rychlý a nenáročný, zvládne běžné dotazy a jednoduché úkoly v počítači."},
    {"id": "mini", "nazev": "Mini", "velikost_gb": 3.3, "ram_gb": 8,
     "popis": "O něco chytřejší než Nano, pořád zvládne slabší počítače."},
    {"id": "maly", "nazev": "Malý", "velikost_gb": 6.6, "ram_gb": 14,
     "popis": "Dobrý základ pro každodenní práci. Na procesoru pomalejší, s grafikou svižný."},
    {"id": "stredni", "nazev": "Střední", "velikost_gb": 8.0, "ram_gb": 24,
     "popis": "Znatelně lepší porozumění a češtině. Vhodný pro grafiku s 12 GB paměti a víc."},
    {"id": "velky", "nazev": "Velký", "velikost_gb": 18.0, "ram_gb": 40,
     "popis": "Nejchytřejší volba. Potřebuje výkonnou grafiku (24 GB paměti a víc)."},
]


def _hex(sri: str) -> str:
    return base64.b64decode(sri.removeprefix("sha256-")).hex()


# Přesnější rozpoznávání řeči. Soubor se stáhne do domovské složky uživatele a ověří kontrolním součtem.
HLAS = [
    {
        "id": "whisper-large",
        "klic": "whisper_model",
        "nazev": "Přesnější rozpoznávání řeči",
        "popis": "Whisper large-v3-turbo: lépe rozumí češtině a tichému hlasu, na slabším procesoru je ale pomalejší.",
        "velikost_mb": 574,
        "soubor": "ggml-large-v3-turbo-q5_0.bin",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
        "sha256": _hex("sha256-OUIhcJzVrR9AxG5gMcphvOiJMebgiMGIKUxtWlX/p+I="),
    },
]

# Co Golem umí (nástroje agenta) a co k tomu potřebuje. „zmena“ = vždy se souhlasem uživatele.
NASTROJE = [
    {"id": "soubory", "nazev": "Soubory a složky", "umi": "Najde, přečte a pomůže uspořádat tvoje soubory.",
     "pravidlo": "Čtení hned. Zápis a mazání jen s potvrzením. Hesla a klíče nikdy."},
    {"id": "system", "nazev": "Stav počítače", "umi": "Řekne, kolik máš místa, co běží a jestli něco nefunguje.",
     "pravidlo": "Jen čtení, žádný souhlas není potřeba."},
    {"id": "programy", "nazev": "Programy", "umi": "Otevře aplikaci, soubor nebo webovou stránku.",
     "pravidlo": "Spuštění neznámého programu vyžaduje potvrzení."},
    {"id": "balicky", "nazev": "Instalace programů", "umi": "Najde a nainstaluje software. Systém je NixOS, takže jde vždy vrátit.",
     "pravidlo": "Každá změna jen s potvrzením, s možností návratu."},
    {"id": "sluzby", "nazev": "Služby a aktualizace", "umi": "Restartuje službu, ukáže verze systému a vrátí starší.",
     "pravidlo": "Změny jen s potvrzením a jen přes úzkého pomocníka."},
    {"id": "pamet", "nazev": "Paměť", "umi": "Zapamatuje si, co jí řekneš: jméno, zvyky, kde máš data.",
     "pravidlo": "Uloženo jen u tebe. Smazat ji můžeš kdykoli."},
]

# Stránky nastavení, které průvodce smí otevřít (pevný seznam, nic jiného se nespouští).
NASTAVENI = {
    "bluetooth": ["systemsettings", "kcm_bluetooth"],
    "zvuk": ["systemsettings", "kcm_pulseaudio"],
    "sit": ["systemsettings", "kcm_networkmanagement"],
    "obrazovka": ["systemsettings", "kcm_kscreen"],
    "vzhled": ["systemsettings", "kcm_colors"],
}
