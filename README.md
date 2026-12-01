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
| Jazykový model | **Ollama** s **vestavěným modelem** `qwen3.5:2b` (funguje hned a bez internetu); větší modely se stáhnou na přání, viz níže |
| Rozpoznávání řeči | **whisper.cpp** s vestavěným modelem `small-q5_1`, nastavený na češtinu (přesnější `large-v3-turbo` jde stáhnout v průvodci) |
| Hlas | **Piper**, český hlas `cs_CZ-jirka-medium` (vestavěný) |
| Probouzecí slovo | **Vosk** (malý český model, vestavěný) pozná jen slovo „Golem“ |
| Agent | `golem-agentd`: uživatelská služba s nástroji pro soubory, příkazy, software, služby a aplikace |
| Klient | `golem`: chat v terminálu a hlasový režim (`golem --hlas`) |
| Pomocník | `golem-helper`: jediná věc, která smí do systému jako root. Umí jen 5 přesně daných operací. |
| Plocha | **KDE Plasma 6** v češtině, v motivu Golem OS podle grafického manuálu 4.0 (tmavý Obsidian, světlý Daylight). Golem je v panelu a v nabídce aplikací. |
| Start | Tichý: hned animace Golema (Plymouth), bez textu a bez falešných procent. Mezerník při startu ukáže nabídku verzí a záchranný režim bez AI, Esc podrobný výpis. |
| Průvodce | `golem-pruvodce`: po prvním přihlášení ukáže, jestli AI opravdu funguje, nechá ji vyzkoušet, nabídne větší modely a hlas a vysvětlí, co Golem smí. |

## Dvě podoby Golem OS

1. **Přenosná verze na externím SSD** (doporučená): aplikace **Golem Tvůrce** ji zapíše
   na SSD a ten pak nabootuje na libovolném 64bitovém PC (Intel/AMD) i na Macu s procesorem Intel.
   Velikost AI modelu se při každém startu vybere podle počítače, ke kterému je SSD připojený.
2. **Instalace na vnitřní disk** z instalačního ISO (viz „Jak to rozjet – ISO“ níže).

## Probouzecí slovo „Golem“

Stačí říct **„Golem, …“** a pokračovat větou, nebo říct jen „Golem“, počkat na pípnutí
a pak mluvit. Golem odpoví nahlas. Akce, které něco mění, potvrdíš hlasem („ano“ / „ne“)
a zároveň se ukáže oznámení na ploše.

- Poslouchání běží úsporně: malý model Vosk zná jen slovo „golem“ (gramatika), přesný
  Whisper se spouští až po něm.
- Nic se neukládá ani neposílá. Plasma při používání mikrofonu ukazuje ikonu v systémové oblasti.
- Vypnutí: `golem --naslouchani ne`, zapnutí: `golem --naslouchani ano`.
  Úplně vypnout pro celý systém: `golem.voice.wakeWord.enable = false;`.

## Přenosná verze: Golem Tvůrce a web golem.bein.cz

```
golem.bein.cz/   (stejná složka je i na bein.cz/golem/, ta přesměrovává sem)
├── index.html, web.css, web.js, fonty/, obr/, demo/, styleguide.html   web (Web Design 1.0: stažení, návod)
├── manifest.json                          popis aktuální verze (verze, velikost, SHA-256 částí)
├── stahnout/
│   ├── GolemTvurce-Windows.exe            ~7 MB
│   ├── GolemTvurce-macOS.zip              ~6 MB (Intel i Apple Silicon v jedné aplikaci)
│   └── golem-tvurce-linux                 ~7 MB
└── obraz/golem-os-0.3.0-x86_64.img.gz.000…  obraz disku po částech (~1 GB)
```

**Co Golem Tvůrce dělá:**
1. Načte `https://golem.bein.cz/manifest.json`.
2. Nabídne jen externí disky. Systémový disk počítače nikdy, vnitřní disky jen po zaškrtnutí.
3. Zeptá se na jméno a heslo. Heslo se hned převede na otisk SHA-512 crypt, na disk se nikdy nezapíše čitelně.
4. Stáhne obraz po částech: ověří SHA-256 každé části i celku, přerušené stahování naváže
   a obraz si nechá v mezipaměti pro další disky.
5. Požádá o práva správce (UAC na Windows, heslo na macOS, pkexec na Linuxu) a zapíše obraz.
   Do připraveného bloku v obraze přitom vepíše uživatele, ze kterého se při prvním startu vytvoří účet.
6. Přečte zapsaná data zpět a porovná je.
7. Na Macu s procesorem Intel zkopíruje ovladače Wi-Fi a Bluetooth z macOS na EFI oddíl.
   Potřebují je Macy s čipem T2 a kvůli licenci Apple nesmí být v obrazu.

Rozhraní je webová stránka na `127.0.0.1`, chráněná náhodným tokenem, aby ji nemohl zneužít jiný
web. Engine je napsaný v Go jen se standardní knihovnou.

- **macOS:** skutečná aplikace s vlastním oknem, ikonou v Docku a nabídkou (`tvurce/mac/`, Swift +
  WKWebView). Okno spustí engine (`golem-tvurce -okno`), zobrazí jeho stránku a při zavření ho
  ukončí. Při běžícím stahování nebo zápisu se před zavřením zeptá. Cizí odkazy otevře v prohlížeči.
  Sestavuje se na macOS (`tvurce/build-mac.sh`, v CI režim `jen-mac`), podepsaná je ad-hoc.
- **Windows:** aplikace s vlastním oknem (Microsoft Edge WebView2, ve Windows 11 a aktualizovaném
  Windows 10 už je), s ikonou, názvem a údaji o verzi ve vlastnostech souboru. Okno je ve stejném
  procesu jako engine, zavření okna aplikaci ukončí a při běžícím stahování nebo zápisu se zeptá
  (`tvurce/window_windows.go`). Ikona, manifest a verze se vkládají do `.exe` z
  `rsrc_windows_amd64.syso` (generuje `tvurce/tools/winres.sh`). Když WebView2 chybí, použije se
  prohlížeč jako na Linuxu. Podepsaná aplikace to zatím není, takže SmartScreen při prvním spuštění varuje.
- **Linux (a Windows bez WebView2):** engine otevře stránku ve výchozím prohlížeči. Ukončí ho tlačítko
  „Zavřít Golem Tvůrce“ (obrazovka Hotovo i Chyba). Když zavřeš jen okno prohlížeče, ukončí se sám asi
  za 5 minut (okno se hlásí přes `/api/ping`, parametr `-necinnost` lhůtu mění). Při zápisu na disk
  se nikdy sám neukončí.

**Přenosný systém (`nix/portable.nix`):**
- UEFI, zavaděč systemd-boot bez zápisu do NVRAM cizích počítačů. Při prvním startu se oddíl roztáhne na celé SSD.
- Grafika přes Vulkan (Intel, AMD i NVIDIA přes ovladač NVK), jinak běží na procesoru.
- `golem-vyber-model` při každém startu zjistí RAM a VRAM a vybere model:

  | Úroveň | Model | Kdy |
  |---|---|---|
  | velky | qwen3.8:27b | GPU ≥ 20 GB |
  | stredni | gemma4:12b | GPU ≥ 10 GB |
  | maly | qwen3.5:9b | GPU ≥ 6 GB, nebo jen CPU a ≥ 14 GB RAM |
  | mini | qwen3.5:4b | slabší stroje, ≥ 8 GB RAM |
  | nano | qwen3.5:2b | vestavěný, vždy k dispozici |

  Je to **doporučení**: nic se nestahuje samo. Golem použije největší už nainstalovaný model,
  který se vejde (vestavěný `nano` je vždy), a větší nabídne průvodce, vždy jen na kliknutí uživatele
  (s kontrolou místa na disku). Bez výkonné grafiky se víc než `mini` nedoporučuje (na procesoru je to pomalé).
  Kdo chce staré chování, nastaví v konfiguraci `stahovat_automaticky`. Ruční volba (`golem --model`) má přednost.
- Položka **mac-t2** v nabídce při startu: jádro z nixos-hardware pro Macy s T2
  (klávesnice, touchpad, zvuk) a načtení Wi-Fi firmwaru z EFI oddílu.
- Na disku je kompletní `/etc/nixos` se zamčenými verzemi, ze kterých byl obraz sestaven
  (ověřeno: vyhodnotí se přesně na stejný systém). Instalace programů a návraty verzí tak
  fungují stejně jako na nainstalovaném systému.

### Vydání nové verze na golem.bein.cz

Možnost A: **GitHub Actions** (doporučuji). Repozitář nahraj na GitHub a spusť workflow
„Vydání Golem OS“. Aplikace Golem Tvůrce pro Windows a macOS se staví a zkoušejí na vlastních
strojích (Windows a macOS runner: okno, ikona, verze) a do vydání jdou právě tyto otestované
soubory. Linuxový stroj sestaví obraz (ve virtuálním stroji s KVM), Tvůrce pro Linux a web.
Výsledek se zkontroluje (obraz podle manifestu, typ a velikost aplikací, shoda webu s kódem)
a uloží jako artefakty `golem-vydani` (web a aplikace) a `golem-obraz` (jen když se obraz sestavoval). Na server se nahraje jen s volbou **nahrat** (tajemství `FTP_SERVER`,
`FTP_USER`, `FTP_PASS`; manifest až nakonec). FTP účet musí mířit přímo do složky webu (golem.bein.cz, stejná složka je i na staré adrese `bein.cz/golem/`),
nahrává se do jeho kořene. Mazání se týká jen složek `obraz/` a `stahnout/`, jiné soubory
v kořeni (třeba `.htaccess`) zůstanou.

Volba **rezim**:
- **automaticky** (výchozí): workflow porovná obraz z aktuálního kódu (cesta `.drv`) s obrazem na
  serveru (`manifest.json` → `obraz.drv`). Když se systém nezměnil, obraz se nesestavuje ani
  nestahuje a vydá se jen web a aplikace (minuty). Do obrazu jde jen `nix/`, `agent/`, `installer/`
  a `flake.*`, takže změna webu, Tvůrce nebo dokumentace nový obraz nevyvolá.
- **sestavit-obraz**: nový obraz vždy. Jádro pro Macy s T2 (kompilace ~2 h) se bere z mezipaměti
  GitHub Actions, dokud se nezmění `flake.lock`.
- **web-a-aplikace**: obraz zůstává na serveru, i kdyby se kód systému změnil.
- **jen-kontrola-nixu**, **jen-mac**, **jen-win**: rychlá kontrola Nixu, nebo jen jedna aplikace jako
  artefakt (`golem-tvurce-macos`, `golem-tvurce-windows`).

**prevzit_beh** (ID dřívějšího běhu): obraz se vezme z jeho artefaktu `golem-obraz` (u starších běhů
`golem-web`), třeba když sestavení prošlo a selhalo až nahrávání.

Verze nixpkgs a nixos-hardware jsou zamčené ve `flake.lock` (sestavení je opakovatelné). Aktualizace
systému = `nix flake update`, commit a vydání (obraz se pak sestaví znovu).

Možnost B: **vlastní Linux s Nixem a KVM**:
```bash
scripts/vydat.sh          # → dist/golem/  (jeho obsah nahraj tak, aby byl vidět na golem.bein.cz)
```

První sestavení trvá dlouho (hlavně jádro pro Macy s T2, kompiluje se ze zdrojáků) a potřebuje
zhruba 40 GB místa. Obraz má rozbalený přibližně 12–16 GB, ke stažení po kompresi asi 4–6 GB.
Zkontroluj, že tvůj webhosting takové soubory a takový přenos dat zvládne. Když ne, obraz
může ležet jinde (např. GitHub Releases) – v `manifest.json` stačí změnit adresy částí.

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
AI je součástí obrazu (jazykový model, rozpoznávání řeči, český hlas, probouzecí slovo),
takže **funguje hned po přihlášení a bez internetu**. Při prvním přihlášení se otevře průvodce
na celé obrazovce. Stav zjistíš i takhle:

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
  desktop = "plasma";          # "plasma" (výchozí), "gnome" (jen ISO) nebo "none" (jen konzole)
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
nix/portable.nix             # přenosná verze na SSD (PC + Intel Mac, mac-t2)
nix/portable-image.nix       # sestavení obrazu disku
nix/vosk.nix                 # Vosk pro probouzecí slovo
tvurce/                      # aplikace Golem Tvůrce (Go) + build.sh
web/                         # web pro golem.bein.cz
scripts/vydat.sh             # připraví dist/golem/ k nahrání
.github/workflows/vydani.yml # automatické vydání
```

## Co je ověřené a co ještě ne

Verze 0.3 (Plasma v motivu Golem OS, tichý start, vestavěná AI, průvodce):
- 51 testů agenta prochází, včetně průvodce (zabezpečení stránky, pravdivý stav AI, stahování s kontrolním
  součtem, pevný seznam stránek nastavení) a automatického přihlášení z prvního startu.
- Konfigurace (přenosný obraz, ISO, příklady CPU/NVIDIA/AMD) se vyhodnotí a vlastní derivace
  (motiv, tapety, animace, modely s pevnými otisky) se sestaví v CI režimem `jen-kontrola-nixu`.
- Skript bootovací animace jsem načetl do Plymouthu 24.004 (renderer X11 pod Xvfb) bez chyby, vykreslil
  animaci i hlášení v češtině. Zadání hesla (šifrovaný disk) se touto zkouškou ověřit nepodařilo.
- Zápis na macOS prošel na Catalině 10.15.8 až do konce včetně kontroly čtením zpět, Mac z disku nabootoval.

Neověřené u 0.3: start nového obrazu na hardwaru (tichý start, přihlášení, Plasma, Bluetooth),
chod vestavěného modelu v Ollamě (propojení souborů z /nix/store), kopírování firmwaru T2 na Macu.

Verze 0.2 (přenosná verze, probouzecí slovo, Golem Tvůrce, web):
- 57 testů agenta prochází, včetně probouzecího slova s hlasovým potvrzením (s napodobeným
  mikrofonem a Voskem), výběru modelu podle hardwaru a prvního spuštění.
- Testy Golem Tvůrce procházejí: SHA-512 crypt proti OpenSSL i oficiálním vektorům,
  stahování s přerušením a navázáním, zápis s vepsáním uživatele, odmítnutí změněného
  disku a celá cesta přes API.
- Celý postup jsem vyzkoušel od začátku do konce: `scripts/vydat.sh` s testovacím obrazem,
  web server, aplikace ovládaná v Chrome, stažení 9 částí, zápis na testovací „disk“
  a kontrola bajt po bajtu.
- Obraz přenosné verze, specializace mac-t2 a ISO se v Nixu bez chyby vyhodnotí.
  `/etc/nixos` v obrazu se vyhodnotí na identický systém.
- Aplikace jsou sestavené pro Windows (PE), Linux (ELF) a macOS (universal Mach-O
  x86_64 + arm64 v balíčku .app). Intel část macOS se staví Go 1.22 (poslední verze, která
  běží na macOS 10.15 Catalina), takže aplikace funguje od macOS 10.15.

Neověřené (vyžaduje skutečný hardware a stavbu obrazu, která tady nejde):
- Skutečné sestavení obrazu a boot na PC a Macu, zápis na reálné SSD ve Windows a macOS.
- Jak spolehlivě Vosk rozpozná „Golem“ v různých prostředích. Práh se ladí volbou `wake_confidence`.
- Aplikace nejsou podepsané. macOS a Windows při prvním spuštění varují, postup je na webu.
  Pro veřejné šíření doporučuji Apple Developer ID (99 USD/rok, podpis a notarizace)
  a certifikát pro podepisování kódu na Windows.
- Disk přenosné verze není šifrovaný. Šifrování (LUKS s heslem při startu) je kandidát na další verzi.

Verze 0.1:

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
