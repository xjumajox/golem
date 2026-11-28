# Golem OS

Linuxová distribuce, která je zároveň AI agentem. Ovládáš ji česky, textem nebo hlasem,
a všechna AI běží **lokálně na tvém počítači**. Nic se neposílá do cloudu.

```
ty › kolik mám místa na disku a co ho nejvíc zabírá?
  ⚙ spouštím příkaz – df -h /
  ⚙ spouštím příkaz – du -sh ~/* | sort -h | tail
golem › Na systémovém disku máš volných 112 GB z 500 GB. Nejvíc zabírají Videa (180 GB)…

ty › nainstaluj mi Blender
  ⚙ hledám software
  ⚙ instaluji software
  Golem potřebuje tvé svolení:
    nainstalovat: blender (systém se přestaví, chvíli to potrvá)
  Povolit? [a/N] a
golem › Hotovo, Blender najdeš v nabídce aplikací.
```

Jméno má po pražském Golemovi: umělé bytosti, která plní příkazy. Na rozdíl od legendy
se tenhle Golem před každým riskantním krokem zeptá.

## Z čeho se skládá

| Vrstva | Co to je |
|---|---|
| Základ | **NixOS 26.11**. Celý systém je popsaný v konfiguraci, takže každá změna jde jedním příkazem vrátit zpět. |
| Jazykový model | **Ollama** (0.40) s modelem podle tvé grafické karty, viz níže |
| Rozpoznávání řeči | **whisper.cpp** s modelem `large-v3-turbo`, nastavený na češtinu |
| Hlas | **Piper**, český hlas `cs_CZ-jirka-medium` |
| Agent | `golem-agentd`: uživatelská služba s nástroji pro soubory, příkazy, software, služby a aplikace |
| Klient | `golem`: chat v terminálu a hlasový režim (`golem --hlas`) |
| Pomocník | `golem-helper`: jediná věc, která smí do systému jako root. Umí jen 5 přesně daných operací. |
| Plocha | GNOME v češtině. **Super+G** otevře Golema, **Super+Shift+G** hlasový režim. |

## Velikost modelu (podle grafické karty)

| Volba `modelTier` | Model | Stahuje se | Na co stačí |
|---|---|---|---|
| `maly` | `qwen3.5:9b` | ~7 GB | GPU s 8 GB VRAM, nebo jen procesor se 16 GB RAM (pomalejší) |
| `stredni` | `gemma4:12b` | ~8 GB | GPU s 12–16 GB VRAM |
| `velky` | `qwen3.8:27b` | ~18 GB | GPU s 24 GB VRAM a víc |

Všechny tři podporují volání nástrojů. Qwen 3.5 výslovně podporuje přes 200 jazyků,
Gemma bývá v češtině tradičně silná. **Který je na češtinu nejlepší na tvém stroji,
zjistíš přímo:**

```
golem --model gemma4:12b        # stáhne a přepne model
golem --test-cestiny            # otestuje všechny stažené modely
```

Test zkouší skloňování, diakritiku, znalosti o Česku, odpovídání česky a správné volání
nástrojů. Nakonec vypíše body a rychlost. Libovolný jiný model z knihovny Ollama nastavíš
volbou `golem.model = "…";`.

## Jak to rozjet

### 1. Sestav instalační ISO
Potřebuješ Linux (stačí i WSL2) s nainstalovaným Nixem a asi 20 GB volného místa:

```bash
cd golem-os
nix build .#iso --extra-experimental-features 'nix-command flakes'
ls result/iso/        # golem-os-26.11…-x86_64-linux.iso
```

První sestavení stáhne asi 3 GB hotových balíčků z cache NixOS. Lokálně se sestaví jen malé části samotného Golema.

### 2. Nahraj ISO na USB
Použij Fedora Media Writer, balenaEtcher nebo `sudo dd if=result/iso/*.iso of=/dev/sdX bs=4M status=progress`.

### 3. Nainstaluj
Nabootuj z USB. Na ploše klikni na **Nainstalovat Golem OS**, nebo v terminálu spusť
`sudo golem-instalace`. Instalátor je česky a postupně se zeptá na:
1. disk (**celý se smaže**),
2. jméno uživatele a heslo,
3. grafickou kartu (sám ji rozpozná),
4. velikost modelu.

Zvládne UEFI i starší BIOS.

### 4. První start
Po přihlášení se na pozadí stáhne jazykový model a hlasové modely. Podle rychlosti
připojení to trvá pár minut až desítky minut a **je to jediný okamžik, kdy AI potřebuje
internet**. Pak už běží offline. Stav zjistíš takhle:

```
golem --stav
```

Při prvním přihlášení se Golem sám otevře a představí.

## Používání

```
golem                         # konverzace v terminálu
golem kolik mám RAM?          # jedna otázka
golem --hlas                  # mluvíš do mikrofonu, Golem odpovídá nahlas
golem --mluv                  # píšeš, Golem odpovídá i nahlas
golem --model [NÁZEV]         # zobrazit / přepnout model
```

V konverzaci fungují příkazy `/novy`, `/model`, `/mluv`, `/pamet`, `/stav` a `/konec`.

Co Golem umí:
- **Zjistit stav počítače**: disk, paměť, síť, GPU, proč selhala služba, co je v logu.
- **Pracovat se soubory**: najít, přečíst, shrnout, vytvořit nebo upravit soubor v domovské složce.
- **Instalovat a odinstalovat software** z katalogu NixOS (přes 100 000 balíčků).
- **Vrátit systém** na předchozí verzi, když po změně něco nefunguje.
- **Aktualizovat systém** a **restartovat služby**.
- **Otevírat aplikace**, soubory a webové stránky.
- **Pamatovat si** tvoje preference mezi konverzacemi (`/pamet`).
- **Sám upozornit**, když dochází místo na disku nebo selže služba (oznámení na ploše).

## Bezpečnost

O tom, co se smí provést, rozhoduje **kód, ne jazykový model**. Model tedy potvrzení
neobejde, ani když ho k tomu někdo přemluví (třeba textem schovaným v souboru).

- **Bez ptaní** jen čtení: `df`, `ls`, `journalctl`, `systemctl status` a podobně.
  Pozná i nebezpečné varianty, třeba `find -delete` nebo přesměrování do souboru.
- **S potvrzením** všechno, co něco mění: zápis souboru, instalace, restart služby,
  libovolný jiný příkaz.
- **Nikdy**: formátování disků, `rm -rf /` nebo `~`, změna hesel, čtení `~/.ssh`,
  `~/.gnupg`, hesel v prohlížeči. Zápis mimo domovskou složku taky ne, protože systém
  se mění jen přes NixOS konfiguraci.
- Práva správce dostane jen `golem-helper`. Ten umí jen operace `packages-add`,
  `packages-remove`, `rollback`, `update` a `service-restart` a všechny vstupy kontroluje.
  Když přestavba systému selže, vrátí konfiguraci do původního stavu.
- Ollama poslouchá jen na `127.0.0.1` a socket agenta je přístupný jen tobě.

## Úprava konfigurace

Nainstalovaný systém má konfiguraci v `/etc/nixos/`:

```
flake.nix               # verze NixOS (nixos-26.11)
configuration.nix       # tvoje nastavení, včetně bloku golem = { … };
golem-state.json        # software doinstalovaný Golemem (spravuje golem-helper)
golem-os/               # zdrojáky Golem OS
```

Příklady voleb do `configuration.nix`:

```nix
golem = {
  enable = true;
  gpu = "nvidia";              # nvidia | amd | intel | none
  modelTier = "stredni";       # maly | stredni | velky
  model = "gemma4:26b";        # nebo konkrétní model (přepíše modelTier)
  extraModels = [ "qwen3.5:9b" ];
  think = true;                # model přemýšlí před odpovědí (přesnější, pomalejší)
  contextLength = 32768;
  voice.whisperModel = "medium-q5_0";   # pro slabší procesory
  desktop = "gnome";           # nebo "none" (jen konzole)
};
```

Po úpravě spusť `sudo nixos-rebuild switch --flake /etc/nixos#golem`, nebo řekni
Golemovi „přestav systém“.

## Struktura projektu

```
flake.nix                    # ISO, NixOS modul, balíček, ukázkové konfigurace
nix/module.nix               # NixOS modul golem.*
nix/iso.nix                  # živé instalační ISO
nix/package.nix              # Python balíček agenta (testy běží při sestavení)
installer/golem-instalace.sh # český instalátor
agent/golem/                 # agent: cli, daemon, agent, tools, policy, voice, helper, czech_test
agent/tests/                 # testy včetně falešného Ollama serveru
```

## Co je ověřené a co ještě ne

Ověřené:
- Všech 22 testů agenta prochází: bezpečnostní pravidla, smyčka agenta, potvrzování,
  protokol démona, pomocník i návrat při selhání.
- Konfigurace NixOS se úspěšně vyhodnotí proti nixpkgs 26.11 (28. 11. 2026) pro ISO
  i pro nainstalovaný systém s CPU, NVIDIA a AMD, včetně konfigurace, kterou vygeneruje instalátor.
- Instalátor prošel kontrolou ShellCheck.

Zatím neověřené, protože to vyžaduje skutečný hardware a stažené modely:
- Sestavení ISO a instalace na fyzický stroj.
- Jak dobře konkrétní modely zvládají češtinu a nástroje v praxi. Na to je `golem --test-cestiny`.
- NVIDIA: použije se CUDA cache `cache.nixos-cuda.org`. Když v ní něco chybí, Nix to
  zkompiluje sám a první instalace se protáhne.
- Starší karty NVIDIA (před GTX 16xx) potřebují `hardware.nvidia.open = false;`.
  Některé karty AMD potřebují `services.ollama.rocmOverrideGfx`.

## Možná další vylepšení
- Probouzecí slovo („Golem…“) místo mačkání Enteru, třeba přes openWakeWord.
- Okno pro chat místo terminálu (GTK nebo webové rozhraní na localhostu).
- Agent pro úplné začátečníky, který vysvětluje, co na obrazovce vidí (vision modely to umí).
- Plánované úlohy („každý pátek zálohuj fotky“).
