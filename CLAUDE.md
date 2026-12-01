# Golem OS – kontext pro Claude Code

Linuxová distribuce (NixOS 26.11), která je lokálním AI agentem. Ovládá se česky textem
nebo hlasem (probouzecí slovo „Golem“). Všechna AI běží lokálně, internet je potřeba jen ke
stažení modelů, programů a aktualizací. Hlavní forma distribuce je **přenosná verze na
externím SSD**, kterou zapisuje aplikace **Golem Tvůrce** a stahuje se z **https://golem.bein.cz/** (stará adresa bein.cz/golem/ je stejná složka a přesměrovává sem).

Cíle projektu (podle autora): **stabilní, jednoduchý, bezpečný a velmi chytrý**.
Každý uživatel má mít **vlastní „brain“** se svými znalostmi a skilly.

Jazyk: veškeré texty pro uživatele jsou česky (tykání, prostá čeština, bez žargonu).
Kód a identifikátory anglicky, komentáře česky.

## Struktura

```
flake.nix                    vstupy nixpkgs (nixos-26.11) + nixos-hardware; výstupy níže
nix/module.nix               NixOS modul golem.* (Ollama, whisper.cpp, Piper, Vosk, služby, sudo pravidlo, earlyoom)
nix/desktop.nix              plocha: Plasma 6 v motivu Golem OS + SDDM + Plymouth + Bluetooth + první přihlášení; GNOME jen pro ISO
nix/motiv.nix, nix/motiv/    motiv podle grafického manuálu 4.0: barvy, tapety, ikony, animace Plymouth, motiv SDDM
nix/plymouth/                skript a popis bootovací animace (Golem bez textu a bez falešných procent)
nix/ai-modely.nix, nix/ai/   vestavěná AI: model Ollamy (manifest + blobs s pevnými otisky), Whisper, Piper, Vosk
nix/portable.nix             přenosná verze: UEFI/systemd-boot bez NVRAM (timeout 0), Vulkan, auto model, specializace mac-t2 a zachrana
nix/portable-image.nix       obraz disku (make-disk-image, deterministická UUID, výplň pro první start)
nix/portable/                configuration.nix + golem-state.json, které se kopírují do /etc/nixos na SSD
nix/iso.nix                  instalační ISO (GNOME) + installer/golem-instalace.sh
nix/package.nix, vosk.nix    Python balíček agenta (testy běží při sestavení), Vosk z PyPI wheelu
agent/golem/                 agent v Pythonu (jen stdlib + vosk):
  agent.py                   smyčka model ↔ nástroje, bezpečnostní brána
  policy.py                  co je SAFE / CONFIRM / DENY – rozhoduje kód, ne model
  tools.py                   nástroje (shell, soubory, balíčky přes helper, služby, aplikace, paměť)
  daemon.py                  golem-agentd: uživatelská služba, unix socket, JSON-lines, hlídač systému
  cli.py                     golem: terminál, --hlas, --model, --stav, --test-cestiny, --naslouchani
  wake.py                    golem-naslouchani: Vosk gramatika „golem“ → Whisper → agent → Piper
  hardware.py                golem-vyber-model: RAM/VRAM → úroveň modelu, /var/lib/golem/config.json
  firstboot.py               golem-prvni-start: vytvoří uživatele z bloku vepsaného Golem Tvůrcem (+ automatické přihlášení SDDM)
  pruvodce.py, katalog.py    golem-pruvodce: úvodní průvodce (místní stránka v kiosku Firefoxu; pruvodce_ui/ = HTML/CSS/JS)
  helper.py                  golem-helper (root přes sudo NOPASSWD, jen 5 operací, validace vstupů)
tvurce/                      Golem Tvůrce (Go, jen stdlib): webové UI na 127.0.0.1 s tokenem,
                             manifest, stahování po částech s navázáním, zápis s povýšením práv
                             (UAC/authopen/pkexec), kontrola čtením zpět, Mac firmware Wi-Fi
  mac/                       nativní okno pro macOS (Swift, WKWebView): main.swift, Info.plist, ikona
                             (ikona-original.png → tools/ikona.py → ikona.png); spouští engine `-okno`
  build-mac.sh               sestaví .app (okno + engine, universal, ad-hoc podpis, --self-test), jen na macOS
  tools/minos.py             hlídá minimální verzi macOS v binárkách (Intel ≤ 10.15)
  tools/sestaveni.sh         přepínače -ldflags s commitem a časem sestavení (patička okna, `golem-tvurce verze`)
  gpt.go                     při zápisu přesune zálohu GPT z konce obrazu na konec skutečného disku (+ ochranný MBR)
  window_windows.go          okno pro Windows (Edge WebView2 přes go-webview2), stejný proces jako engine
  rsrc_windows_amd64.syso    ikona, manifest (DPI, asInvoker) a verze v .exe; generuje tools/winres.sh
  tools/winres/, win/        vlastní generátor prostředků (jen stdlib) a ikona win/ikona.ico
  vendor/                    go-webview2, go-winloader, x/sys (sestavení i Nix bez sítě)
web/                         web pro golem.bein.cz podle „GOLEM OS Web Design 1.0“ (stejné tokeny a komponenty jako Tvůrce a průvodce):
                             index.html + web.css + web.js, fonty/ (OFL, místní), obr/ (hero, mockupy, ikony, skutečné snímky
                             průvodce a Tvůrce), demo/komora.html (simulace Komory z designu), styleguide.html
scripts/pripravit-motiv.py    z grafického manuálu (GOLEM_OS_Handoff) vyrobí nix/motiv/ (zmenšené podklady, snímky animace)
scripts/modely-kandidati.txt, soubory-kandidati.txt  seznamy pro režim jen-kontrola-nixu (zjištění otisků modelů)
scripts/vydat.sh             sestaví dist/golem/ k nahrání (obraz po částech, manifest, aplikace, web)
scripts/lftp-prikazy.py      příkazy pro lftp: nahrává jen změněné části obrazu (SHA-256 z manifestu na serveru)
.github/workflows/vydani.yml vydání na GitHub Actions: úlohy mac-aplikace (macOS) a win-aplikace (Windows) staví a zkouší
                             aplikace, úloha obraz (Linux, KVM) sestaví obraz souběžně s nimi (nečeká na volný Mac) a úloha vydani složí a nahraje vydání; FTP jen s volbou `nahrat`
                             (tajemství FTP_SERVER/FTP_USER/FTP_PASS; účet míří přímo do složky webu golem.bein.cz, nahrává se do
                             jeho kořene; části obrazu se stejným SHA-256 jako na serveru se nenahrávají, `nahrat_vse` to vypne);
                             `prevzit_beh` = obraz z dřívějšího běhu bez sestavování; volba `rezim` (výchozí
                             automaticky: nový obraz jen když se změnil `.drv` obrazu proti `obraz.drv` na serveru)
scripts/jadro-cache.sh       mezipaměť jádra linux-t2 mezi běhy CI (actions/cache, klíč = .drv jádra)
scripts/oznacit-web.py       doplní číslo sestavení do odkazů na web.css/web.js
agent/golem/diagnostika.py   golem --diagnostika: co zpomaluje konkrétní počítač (grafika, USB, paměť, start, model)
```

## Důležité invarianty (nerozbít)

- **Výplň pro první start** musí být stejná na třech místech: `agent/golem/firstboot.py`
  (`placeholder_block`), `tvurce/writer.go` (`placeholderBlock`) a `nix/portable-image.nix`:
  `"GOLEM-PRVNI-START-v1\n"` + `#` do 4096 bajtů. Golem Tvůrce ji při zápisu nahradí JSONem
  `{uzivatel, jmeno, heslo_hash}` (SHA-512 crypt) doplněným mezerami na 4096 B.
- **/etc/nixos na SSD se musí vyhodnotit na identický systém** jako obraz. Lock se generuje
  ve `flake.nix` (`portableFlakeLock`). Po změnách to ověř: vyhodnoť
  `nixosConfigurations.portable.config.system.build.toplevel.drvPath` a porovnej ho s
  `nixosConfigurations.golem` ve složce, kam zkopíruješ `_module.specialArgs.golemFlakeNix`,
  `nix/portable/*` a filtrovaný zdroj (`src` ve `flake.nix`: jen nix/, agent/, installer/, flake.*) jako `golem-os/`.
- **Vestavěná AI je zamčená otisky**: manifest modelu Ollamy v `nix/ai/*.manifest.json` je přesná kopie z registru
  a blobs se berou podle `sha256` z něj; Whisper/Piper/Vosk mají `hash` v `nix/ai-modely.nix`. Změna modelu =
  nový manifest (zjistí ho režim `jen-kontrola-nixu`), úprava `ai-modely.nix` a `tierModels.nano` v `module.nix`
  (musí být stejný model: `bundledModel`) a `tier_models` v `agent/golem/config.py`.
- **Tichý start**: `boot.loader.timeout = 0`, nabídka jen po stisku mezerníku (T2: `extraInstallCommands` a Tvůrce
  nastaví `timeout 4`, když je na ESP firmware z macOS). ESP má 1 GB: `configurationLimit = 5`, záchranný režim
  (`specialisation.zachrana`) musí mít stejné jádro a initrd jako běžná položka, jinak se ESP zbytečně plní.
- NixOS 26.11: initrd je jen systemd (scripted stage 1 je pryč), Plasma 6.8 má jen Wayland (SDDM greeter běží na X11 záměrně),
  `services.journald.settings.Journal` místo `extraConfig`.
- **`flake.lock` je v gitu** (nixpkgs + nixos-hardware zamčené): sestavení je opakovatelné, klíč mezipaměti jádra
  i porovnání `obraz.drv` dávají smysl. Aktualizace = `nix flake update` + commit + nové vydání. Proxy v cloudové
  relaci github.com/NixOS nepustí, zámek proto upravuj v CI (krok „Zámek vstupů“ vypíše, co Nix změnil).
- **Do obrazu jde jen `nix/`, `agent/`, `installer/`, `flake.*`** (`src` ve `flake.nix`). Cokoli dalšího by měnilo
  obraz (a nutilo uživatele stahovat 8 GB) při každé změně webu nebo Tvůrce.
- **NVIDIA Kepler + nouveau** (iMac 2012–2014, např. iMac13,2 s GTX 660M a 2560×1440 – stroj autora): služba
  `golem-nvidia-takt` při startu přepne nouveau na nejvyšší pstate, jinak je plocha pomalá (proprietární 470 neumí
  Wayland). Pojistka: značka `/var/lib/golem/nvidia-takt-zkousim` maže jen řádné vypnutí; po tvrdém vypnutí se
  přepínání natrvalo vypne (`nvidia-takt-vypnuto`). V záchranném režimu vypnuto. **Zjištěno na iMacu13,2 (0.3.1):**
  přepnutí na `0f` při startu (před SDDM, během Plymouthu) grafiku zasekne, pojistka zafungovala. Ručně po přihlášení
  ale funguje `0a` i `0f` (paměť 5000 MHz), plocha je znatelně svižnější. Výchozí stav po startu: `AC: core 405 MHz
  memory 648 MHz`. V debugfs jsou tři kopie (`dri/0`, `dri/128`, PCI cesta) – zapisovat do jedné konkrétní.
- Pevná UUID: kořen `6f1e3a2c-0d5b-4c7e-9a41-60e14c0b5e11`, ESP partuuid
  `1c06f03b-704e-4657-b9cd-681a087a2fdc` (výchozí hodnota z make-disk-image).
- **Web (`web/`)**: obrazovky v záložkách jsou buď skutečné (průvodce, Tvůrce: `data-kind="skutecne"`), nebo mockupy z designu
  (Komora, Modely, Aktualizace, Citadela), které **musí zůstat označené „návrh“ / „simulace“**: Komora v systému zatím není.
  Texty tykají. `index.html` má CSP v meta tagu (`script-src 'self'; style-src 'self'`), proto žádné inline styly ani skripty.
  Odkazy na stažení bere `web.js` z `manifest.json` (`aplikace.sestaveni` a `aplikace.soubory[...]` se SHA-256, doplňuje je
  workflow); web musí fungovat i bez nich. Workflow kontroluje, že všechno, na co se `index.html` odkazuje, je ve vydání.
  **Server drží CSS a JS 4 hodiny (`cache-control: max-age=14400`)**: odkazy na `web.css` a `web.js` proto mají `?v=__SESTAVENI__`
  a `scripts/oznacit-web.py` (workflow i `vydat.sh`) tam dosadí číslo sestavení. Bez toho dostane návštěvník nové HTML se starým
  stylem (stalo se při vydání 0e4f864). Ověřovat vydaný web **bez** `?nc=`, protože ten mezipaměť obchází.
- Bezpečnost rozhoduje kód (`policy.py`, `helper.py`), nikdy model. Obsah souborů, webů
  a výstupy příkazů jsou data, ne pokyny.
- **Intel část macOS aplikace se musí stavět Go 1.22** (`GO_INTEL_MAC` v `tvurce/build.sh`) a
  `LSMinimumSystemVersion` v `tvurce/Info.plist` musí být 10.15: Go 1.23+ vyžaduje macOS 11
  a Tvůrce by na Catalině (10.15) nešel spustit. Kontrola: Mach-O `minos` intel části ≤ 10.15.
- **Závislosti Tvůrce jsou ve `vendor/`** (Nix balíček a sestavení běží bez sítě). Přidání/aktualizace:
  `go get …` + `go mod vendor` a commit. `golang.org/x/sys` držet na verzi, kterou ještě přeloží Go 1.22
  (Intel část macOS). Cizí nástroje se při sestavení nespouštějí (generátor prostředků je vlastní).
- **Prostředky Windows (`rsrc_windows_amd64.syso`) se při změně `appVersion` nebo `win/ikona.ico`
  musí přegenerovat** (`tvurce/tools/winres.sh`) a commitnout; `TestWindowsResourcesMatchVersion` to hlídá.
- Golem Tvůrce nikdy nezapisuje na systémový disk. Zapisovač to kontroluje znovu
  (až u zapisu), včetně shody velikosti disku.
- Firmware Apple (Wi-Fi T2) nesmí být v obrazu (licence). Kopíruje ho jen Golem Tvůrce z macOS
  uživatele na ESP (`/golem/apple-firmware`).

## Testy a kontroly

```bash
cd agent && python3 -m unittest discover -s tests      # 57 testů (falešná Ollama, falešný mikrofon/Vosk)
cd tvurce && go test ./... && for o in linux darwin windows; do GOOS=$o go vet ./...; done
tvurce/build.sh /tmp/out                                # Windows .exe, Linux, macOS (jen záložní verze v prohlížeči)
tvurce/build-mac.sh /tmp/out                            # skutečná macOS aplikace (okno), jen na macOS; v CI: režim jen-mac
nix eval .#packages.x86_64-linux.portable.drvPath       # obraz; .#iso, .#golem, .#tvurce podobně
shellcheck installer/golem-instalace.sh scripts/vydat.sh tvurce/build.sh
```
End-to-end bez hardwaru: `OBRAZ=fake.img VELIKOST_CASTI=6M scripts/vydat.sh`, pak servírovat
`dist/` přes `python3 -m http.server`, spustit Tvůrce s `GOLEM_TEST_DISK=soubor`
a `-manifest http://127.0.0.1:PORT/golem/manifest.json` (v manifestu snížit
`minimalni_velikost_disku`).

## Stav

Hotovo a otestované (bez reálného hardwaru): agent, probouzecí slovo, výběr modelu, první
start, Golem Tvůrce (celá cesta přes API i v Chrome), web, vydávací skript. Všechny NixOS
konfigurace (ISO, přenosný obraz včetně mac-t2, příklady CPU/NVIDIA/AMD) se vyhodnotí.

**Stav 0.3 (2026-11-30, vydáno z `main` 74a5367):** Plasma 6 v motivu Golem OS, tichý start s animací, vestavěná AI
(qwen3.5:2b, Whisper small, Piper, Vosk), nový průvodce, Tvůrce a web v novém vzhledu, automatické přihlášení pro disk
s Bluetooth periferiemi. Viz `README.md` („Co je ověřené“). Rychlá kontrola Nixu: workflow `Vydání Golem OS` se vstupem
`jen-kontrola-nixu` (minuty); plné sestavení obrazu trvá hodiny (bez mezipaměti jádra). Místně jde vyhodnotit konfiguraci: klon `nixpkgs` (nixos-26.11)
+ zástupný `nixos-hardware`, `nix eval --override-input …` (nové soubory musí být v gitu: `git add`).

**Vydání 0.3 na bein.cz:** run 46505823283 (celý běh včetně sestavení obrazu a nahrání trval 2 h 32 min). Na serveru jsou
manifest (`aplikace.sestaveni` = `74a5367`), 8 částí obrazu (7,84 GB, velikosti odpovídají manifestu) a aplikace pro
Windows, macOS i Linux; ZIP pro macOS obsahuje commit 74a5367 a `LSMinimumSystemVersion` 10.15. Odkazy na stažení mají
`?v=<sestavení>` (Cloudflare jinak drží starou aplikaci). Nahrávání prošlo bez chyby z nedostatku místa. Hlavičky na
serveru jde ověřit `curl -I …?nc=$(date +%s)`.

**Web a Tvůrce v novém vzhledu (vydáno 2026-11-30 z `main` 0e4f864, run 46535710101, bez nového obrazu přes `prevzit_beh`; oprava
mezipaměti CSS/JS vydána z d545f32, run 46539152970, ověřeno bez `?nc=` na desktopu i mobilu):**
web podle „Web Design 1.0“ a Tvůrce se stejnými komponenty. Na serveru ověřeno stažením: manifest (`aplikace.sestaveni` = `0e4f864`,
`aplikace.soubory` se součty), 8 částí obrazu, všech 26 souborů webu (index/css/js shodné s repozitářem) a aplikace pro Windows,
macOS a Linux (velikost i SHA-256 podle manifestu, v binárkách commit 0e4f864). Živá stránka se v prohlížeči vykreslí správně.
Cloudflare k HTML na serveru přidává skript Web Analytics (`static.cloudflareinsights.com/beacon.min.js`); CSP v `index.html` ho
blokuje (v konzoli je jedno hlášení, stránka funguje). Je to záměr: web slibuje žádné externí trackery. Chce-li provozovatel
statistiky, buď to povolit v CSP (`script-src` a `connect-src`), nebo je v Cloudflare vypnout.

**Vydání 0.3.1 na golem.bein.cz (2026-12-01, `main` efd8f00, run 46682870704):** audit rychlosti (Tvůrce: souběžné stahování,
zápis a kontrola; systém: zram, lehčí Plasma, priority Nixu a Ollamy, `golem --diagnostika`), služba `golem-nvidia-takt`
pro Kepler + nouveau, přechod na golem.bein.cz s přesměrováním bein.cz/golem/ (301, blok v `.htaccess` spravuje workflow).
Obraz se sestavil s kompilací jádra (2 h 19 min); jádro je od té doby v mezipaměti (`jadro-cache.sh`, 334 MB, export
`nix-store`, protože `nix copy --to file://` odmítl jádro bez závislostí). Ověřeno na serveru bez `?nc=`: manifest 0.3.1
s `obraz.drv`, 8 částí (7,79 GB) podle manifestu, 32 souborů webu shodných s repozitářem, 3 aplikace podle SHA-256
(commit efd8f00, výchozí manifest golem.bein.cz, macOS minimum 10.15), přesměrování 301 i pro části a aplikace, stránka
se vykreslí na desktopu i mobilu. **Na hardwaru neověřeno:** zrychlení plochy na iMacu13,2 (nouveau takt), rychlost Tvůrce.

**Neověřeno u 0.3 (co otestovat na hardwaru jako první):** start nového obrazu (Plasma, motiv SDDM, animace Plymouth
a kontrola, že `timeout 0` ukáže jen Golema); první přihlášení (`golem-prvni-prihlaseni`: barvy, tapeta, panel) a průvodce
v kiosku Firefoxu; model Ollamy vestavěný přes symlinky (`importOllamaModels`, `ollama list` hned po startu); Bluetooth
s klávesnicí a myší Apple; automatické přihlášení z Tvůrce; kopírování firmwaru Wi-Fi T2; zadání hesla v Plymouthu
u šifrovaného disku (zatím jen prověřeno v zástupném prostředí); shoda `/etc/nixos` na SSD s obrazem (po změnách ověřit
postupem v invariantech, v CI se to nepočítá).

**Dřívější vydání (0.2, `main` 827dc9c):** obraz 0.2.0 (sestaven v CI, ~3 h; obraz se
při dalších vydáních bere z artefaktu přes `prevzit_beh`, nesestavuje se znovu), Golem Tvůrce 0.2.0
pro Windows (okno WebView2), macOS (nativní okno, Intel od 10.15 i Apple Silicon) a Linux (prohlížeč)
a aktualizovaný web. Nahrávání ze `stahnout/` maže soubory, které nejsou ve vydání (při tomto vydání
se smazal cizí `GolemTvurce-macOSold.zip`). Potom vydána jen oprava zápisu na macOS (authopen, viz níže;
`prevzit_beh` + `nahrat`, obraz se znovu nesestavoval).

**Neověřeno – první úkoly:**
1. ~~Spustit workflow „Vydání Golem OS“ a opravit chyby sestavení~~ – hotovo, sestavení obrazu (včetně
   jádra linux-t2, make-disk-image ve VM) prošlo. Zbývá jen ověřit na hardwaru, že obraz bootuje.
2. Nabootovat SSD na reálném PC a na Macu s Intelem (i T2). Ověřit růst oddílu, první start,
   výběr modelu a hlas.
3. Vyzkoušet zápis Golem Tvůrcem na Windows a macOS (offline disk ve Windows, `/dev/rdiskN`, ESP mount).
   Zjištěno na Catalině 10.15.8 (iMac): zápis na `/dev/rdiskN` v aplikaci vydané jako 0.2.0 selhal
   s „operation not permitted“ i po zadání hesla a po přidání aplikace do Úplného přístupu k disku
   (na SSD se nic nezapsalo, `diskutil list` ukázal původní EFI + „Golem“). Z Terminálu přes
   `sudo sh -c 'exec 3<>/dev/rdisk2'` se odpojený disk otevřít dal. Podezření: osascript
   („with administrator privileges“) spouští zapisovač mimo aplikaci, takže se na něj povolení
   aplikace nevztahuje. Proto macOS zapisuje **přímo v procesu aplikace jako uživatel** a disk
   otevírá přes `/usr/libexec/authopen` (jako Raspberry Pi Imager; `openRaw` v `disks_darwin.go`,
   předání popisovače v `fdpass_unix.go`, zápisový popisovač se dupem využije i na kontrolní čtení,
   ať se heslo nezadává podruhé). Na Catalině zápis přes authopen prošel až na konec; `Sync` na
   `/dev/rdiskN` ale vrací ENOTTY (Go používá F_FULLFSYNC), proto `syncDisk` na macOS ENOTTY ignoruje
   a po zápisu se disk odpojí (`ejectDisk`). Kontrola čtením zpět na Catalině prošla (SHA-256).
   Firmware T2 na EFI oddíl: obyčejný uživatel EFI oddíl na macOS nepřipojí (`diskutil mount` →
   kDAReturnNotPermitted), proto kopírování běží v podprocesu `golem-tvurce firmware -disk diskN`
   s právy správce přes osascript (druhé heslo, jen na Macu s firmwarem); jeho selhání je jen
   upozornění na obrazovce „Hotovo“ (`Progress.Warning`), ne chyba. Firmware se kopíruje jen na Macu
   s čipem T2 (`macIsT2`, `system_profiler SPiBridgeDataType`).
   **Start z SSD (ověřeno 2026-11-30):** zápis Tvůrcem 5a5b784 na iMacu (Catalina 10.15.8) doběhl, kontrola
   čtením zpět prošla a Mac z disku nabootoval (⌥ Option → EFI Boot). Předchozí zápis (bez `gpt.go`) se
   v nabídce ⌥ Option vůbec neukázal; platný obraz byl ověřen (ochranný MBR, CRC GPT, FAT32,
   `EFI/BOOT/BOOTX64.EFI`, položky zavaděče, UUID), takže pravděpodobná příčina byla záloha GPT uprostřed
   disku (`gpt.go` ji přesouvá na konec disku) – není ale jisté, že to byla jediná změna. Na T2 Macu se
   externí disk bez povolení v Utilitě pro zabezpečení spouštění vůbec neukáže (návod je na obrazovce „Hotovo“).
   Když by se disk jinde neukázal: `system_profiler SPHardwareDataType | grep -E "Model Identifier|Boot ROM"`,
   `sudo gpt -r show /dev/diskN`, `diskutil info diskN | grep -i "block size"`.
   **Systém po startu zatím neotestován:** uživatel má jen bezdrátovou klávesnici a myš Apple (Bluetooth),
   které se v Linuxu musí napřed spárovat, a GDM nemá automatické přihlášení – bez USB klávesnice se nedá
   přihlásit. Ověřit: první start (vytvoření účtu, růst oddílu, výběr modelu), Bluetooth/Wi-Fi na starém
   iMacu (firmware Broadcom?), hlas. Nápady pro příští sestavení obrazu (jen po odsouhlasení): Bluetooth
   a firmware Broadcom v konfiguraci, snazší první přihlášení (automatické přihlášení účtu z Tvůrce).
   Kopírování firmwaru T2 **neověřeno na Macu.** Když ani to nepomůže: stabilní podpis aplikace (Developer ID), případně
   zapisovač přes Terminál (`sudo golem-tvurce zapis -uloha …`).
   Nativní okno macOS (`tvurce/mac`): v CI na macOS runneru prošlo `--self-test` (okno načte stránku
   enginu, ping 200, ad-hoc podpis platný). **Na skutečné Catalině 10.15 neověřeno.** Zbývá: zařadit
   macOS aplikaci do vydání (dosud jen artefakt `golem-tvurce-macos` přes režim `jen-mac`; v `stahnout/`
   je pořád záložní verze v prohlížeči).
   Okno Windows (`window_windows.go`): na Windows runneru v CI (režim `jen-win`) prošlo: vlastnosti souboru
   (produkt, verze, ikona) a `-zkouska-okna` (WebView2 157, stránka načtena, ping 200, ikona z prostředků).
   Windows `.exe` z běžného vydání (`build.sh` z Linuxu) má okno taky. **Na skutečném PC neověřeno**
   (UAC a zápis na disk z okna, počítač bez WebView2 = záložní prohlížeč, SmartScreen u nepodepsané aplikace).
4. Odladit práh probouzecího slova (`wake_confidence`) a falešné poplachy.

## Plán dalšího vývoje

### 0. Hned po 0.3 (podle výsledků testu na hardwaru)
- Opravit, co ukáže start nového obrazu (viz „Neověřeno u 0.3“). Do té doby neměnit obraz bez důvodu: sestavení trvá
  hodiny a každá nová verze se stahuje znovu (7,8 GB).
- Ověřit shodu `/etc/nixos` s obrazem (`portable` vs. `golem`, postup v invariantech); zatím jen neprověřená oponentura.
- Plymouth: zadání hesla u šifrovaného disku (LUKS) – ověřit na skutečném stroji, v testovacím prostředí nejde.
- Uživatelské rozhraní „Komora“ z grafického manuálu (okno s chatem, indikátor „Golem poslouchá“) – v 0.3 jen průvodce.
- Podepsání aplikací (Apple Developer ID + notarizace, certifikát pro Windows) odstraní varování při prvním spuštění.

### Do příštího sestavení obrazu (0.3.2) – podle testu na iMacu13,2 (2026-12-01)
- **Takt grafiky až po naběhnutí plochy:** `golem-nvidia-takt` nespouštět před SDDM, ale až po přihlášení
  (graphical-session / zpoždění), a přepínat po krocích `07 → 0a → 0e → 0f` do nejvyššího stupně. Pojistku
  (`nvidia-takt-zkousim` / `-vypnuto`) zachovat; po tvrdém vypnutí si pamatovat poslední fungující stupeň, ne vypnout vše.
  Zapisovat do `dri/<číslo>/pstate` jedné karty (glob dává tři soubory).
- **Rozpadlý obraz po výběru disku na Macu:** mezi nabídkou disků (⌥) a animací Golema je vidět starý obraz nabídky
  ve špatném rozlišení, dokud se nenačte nouveau (teď až po initrd). Řešení: ovladač grafiky do initrd
  (`boot.initrd.availableKernelModules` = `nouveau`, případně `i915`; ne amdgpu – firmware by zaplnil ESP), aby
  Plymouth naběhl hned. Ověřit velikost initrd (ESP 1 GB, 5 generací).
- **Ovládání AI přímo na ploše** (přání autora): ikona v panelu Plasmy / widget, kde jde jedním kliknutím
  zapnout a vypnout jazykový model (Ollama, uvolnění paměti) a poslouchání (`golem --naslouchani ano|ne`)
  a vidět využití hardwaru: procesor, paměť, grafika (VRAM, takt), kolik si bere model. Dnes jen v terminálu.

### 1. Vlastní „brain“ pro každého uživatele (priorita)
- Sdílené: jazykový model, systémové skilly Golem OS (jen pro čtení, z Nix store).
- Osobní, v `~/.local/share/golem/mozek/`:
  - `pamet/` – fakta a preference (dnes `pamet.md`, převést na strukturované záznamy),
  - `znalosti/` – dokumenty uživatele + lokální vektorový index (embeddingy přes Ollamu),
    nástroj pro vyhledávání ve znalostech (RAG),
  - `skilly/` – složky se `SKILL.md` (návod) a volitelně skripty; Golem je načítá podle popisu
    (krátký popis v promptu, celý návod až při použití),
  - `historie/` – konverzace (volitelně, s možností mazání).
- Oddělení: každý uživatel = vlastní linuxový účet + vlastní instance golem-agentd (už funguje).
- Přenositelnost: export a import celé složky brainu (záloha, přenos na jiný Golem).
- Skill, který potřebuje software, si o něj řekne přes Nix (helper, s potvrzením) –
  reprodukovatelné.

### 2. Bezpečnost
- **Šifrování domovské složky každého uživatele** (systemd-homed nebo fscrypt). Na přenosném SSD zásadní.
- **Sandbox pro skilly s kódem** (bubblewrap / systemd-run s omezeními) a výslovná oprávnění
  ve `SKILL.md` (síť, soubory, mikrofon…). Skilly od cizích autorů považovat za nedůvěryhodné.
- **Secure Boot:** instalační média a obraz NixOS nejsou podepsané, takže na většině PC je
  nutné Secure Boot vypnout (T2 Macy: „Žádné zabezpečení“). NixOS pracuje na shimu
  podepsaném Microsoftem – sledovat a převzít, jakmile bude. Pro nainstalované systémy
  zatím nabídnout Lanzaboote s vlastními klíči. Na webu krok vypnutí Secure Boot dobře popsat.
- Podepsání aplikací Golem Tvůrce: Apple Developer ID + notarizace, certifikát pro Windows.

### 3. Jednoduchost a stabilita
- **Grafické aplikace přes Flatpak** (Flathub): okamžité, v sandboxu, bez přestavby systému
  a bez soupeření s AI modelem o paměť. Nix nechat jen pro systémové změny. Přidat nástroje
  agenta `flatpak_search` / `flatpak_install` / `flatpak_remove`.
- Přechody na nové verze NixOS (každých 6 měsíců) řídit agentem s automatickým návratem při selhání.
- Okno pro chat místo terminálu (GTK nebo lokální web), indikátor „Golem poslouchá“.

### 4. „Velmi chytrý“
- Strop určuje lokální model a hardware. Průběžně testovat nové modely přes
  `golem --test-cestiny` a aktualizovat `tierModels` v `nix/module.nix`
  (a `tier_models` v `agent/golem/config.py`).
- Lepší práce s kontextem: shrnování dlouhých konverzací, plánování vícekrokových úloh,
  využití brainu (paměť + znalosti + skilly).
