# Golem OS – NixOS modul.
#
# Přidá do systému lokální AI agenta Golema: jazykový model (Ollama), rozpoznávání
# řeči (whisper.cpp), český hlas (Piper), službu agenta a omezeného pomocníka
# pro změny systému. Vše běží lokálně.
{ config, lib, pkgs, ... }:

let
  cfg = config.golem;
  ai = import ./ai-modely.nix { inherit lib pkgs; };
  inherit (lib) mkOption mkEnableOption mkIf mkMerge mkDefault types;

  golem = pkgs.callPackage ./package.nix { };

  # Úrovně modelů. „nano“ je vestavěný (součást obrazu), ostatní se dostahují na přání uživatele.
  tierModels = {
    # ~18 GB: GPU s 24 GB VRAM a víc
    velky = "qwen3.8:27b";
    # ~8 GB: GPU s 12–16 GB VRAM (zbyde místo na delší kontext)
    stredni = "gemma4:12b";
    # ~7 GB: GPU s 8 GB VRAM, nebo jen procesor a 16 GB RAM (pomalejší)
    maly = "qwen3.5:9b";
    # ~3,5 GB: slabší počítače s 8 GB RAM
    mini = "qwen3.5:4b";
    # ~2,7 GB: vestavěný model, funguje hned a na každém počítači s 8 GB RAM
    nano = "qwen3.5:2b";
  };
  autoTier = cfg.modelTier == "auto" && cfg.model == null;
  model = if cfg.model != null then cfg.model
    else if autoTier then ai.bundledModel
    else tierModels.${cfg.modelTier};

  ollamaPackage = {
    nvidia = pkgs.ollama-cuda;
    amd = pkgs.ollama-rocm;
    intel = pkgs.ollama-vulkan;
    auto = pkgs.ollama-vulkan; # Vulkan funguje na grafikách Intel, AMD i NVIDIA (ovladač NVK)
    none = pkgs.ollama;
  }.${cfg.gpu};

  whisperPackage =
    if cfg.gpu == "nvidia" then pkgs.whisper-cpp.override { cudaSupport = true; }
    else if cfg.gpu == "none" then pkgs.whisper-cpp
    else pkgs.whisper-cpp.override { vulkanSupport = true; };

  # Piper bez závislostí pro trénování hlasů (PyTorch apod.) – ušetří přes 1 GB.
  piper = (pkgs.piper-tts.override {
    withTrain = false;
    withJapanese = false;
    withAlignment = false;
    withHTTP = false;
  }).overridePythonAttrs (_: {
    pythonImportsCheck = [ "piper" ];
    doCheck = false;
  });

  voskModel = ai.voskName;

  modelDir = "/var/lib/golem/modely";
  whisperFile = if cfg.ai.bundled then ai.whisperFile else "${modelDir}/ggml-${cfg.voice.whisperModel}.bin";
  voiceFile = if cfg.ai.bundled then ai.piperFile else "${modelDir}/${cfg.voice.piperVoice}.onnx";
  voskDir = if cfg.ai.bundled then ai.voskDir else "${modelDir}/${voskModel}";

  # Vestavěný model Ollamy se při startu služby propojí do jejího úložiště (symbolické odkazy do /nix/store,
  # takže nezabírá místo dvakrát). Běží pod uživatelem služby, ať jí soubory patří.
  importOllamaModels = pkgs.writeShellScript "golem-ollama-import" ''
    set -eu
    dst=${config.services.ollama.modelsDir}
    mkdir -p "$dst/blobs" "$dst/manifests"
    for f in ${ai.ollamaModels}/blobs/*; do
      ln -sfn "$f" "$dst/blobs/$(basename "$f")"
    done
    (cd ${ai.ollamaModels}/manifests && find . -type f) | while read -r f; do
      mkdir -p "$dst/manifests/$(dirname "$f")"
      install -m 0644 "${ai.ollamaModels}/manifests/$f" "$dst/manifests/$f"
    done
  '';

  state =
    if cfg.stateFile != null && builtins.pathExists cfg.stateFile
    then builtins.fromJSON (builtins.readFile cfg.stateFile)
    else { packages = [ ]; };
  statePackages = map (name: lib.getAttrFromPath (lib.splitString "." name) pkgs) (state.packages or [ ]);

  downloadModels = pkgs.writeShellApplication {
    name = "golem-stahni-modely";
    runtimeInputs = [ pkgs.curl pkgs.coreutils pkgs.unzip ];
    text = ''
      dir=${modelDir}
      mkdir -p "$dir"
      get() {
        local url=$1 out=$2
        if [ -s "$out" ]; then return 0; fi
        echo "Stahuji $(basename "$out")…"
        curl -fL --retry 5 --retry-delay 10 -o "$out.part" "$url"
        mv "$out.part" "$out"
      }
      hf=https://huggingface.co
      get "$hf/ggerganov/whisper.cpp/resolve/main/ggml-${cfg.voice.whisperModel}.bin" "${whisperFile}"
      # Název hlasu: <jazyk>_<ZEMĚ>-<mluvčí>-<kvalita>, např. cs_CZ-jirka-medium
      voice=${cfg.voice.piperVoice}
      lang=''${voice%%-*}; rest=''${voice#*-}; speaker=''${rest%-*}; quality=''${rest##*-}
      base="$hf/rhasspy/piper-voices/resolve/main/''${lang%%_*}/$lang/$speaker/$quality/$voice"
      get "$base.onnx" "${voiceFile}"
      get "$base.onnx.json" "${voiceFile}.json"
      ${lib.optionalString cfg.voice.wakeWord.enable ''
        # Malý český model Vosk pro probouzecí slovo (44 MB)
        if [ ! -d "$dir/${voskModel}" ]; then
          get "https://alphacephei.com/vosk/models/${voskModel}.zip" "$dir/${voskModel}.zip"
          unzip -q -o "$dir/${voskModel}.zip" -d "$dir" && rm -f "$dir/${voskModel}.zip"
        fi
      ''}
      chmod -R a+rX "$dir"
      echo "Hlasové modely jsou připravené."
    '';
  };

in
{
  imports = [ ./desktop.nix ];

  options.golem = {
    enable = mkEnableOption "Golem, lokálního AI agenta operačního systému";

    gpu = mkOption {
      type = types.enum [ "nvidia" "amd" "intel" "auto" "none" ];
      default = "none";
      description = ''
        Grafická karta pro běh AI modelů. `auto` = Vulkan pro jakoukoli grafiku (přenosná verze),
        `none` = jen procesor (funguje, ale pomaleji).
      '';
    };

    modelTier = mkOption {
      type = types.enum [ "auto" "nano" "mini" "maly" "stredni" "velky" ];
      default = "maly";
      description = ''
        Velikost jazykového modelu podle paměti grafické karty (viz README).
        `auto` = při každém startu vybrat podle hardwaru, na kterém systém zrovna běží.
      '';
    };

    model = mkOption {
      type = types.nullOr types.str;
      default = null;
      example = "gemma4:26b";
      description = "Konkrétní model z knihovny Ollama. Přepíše volbu `modelTier`.";
    };

    extraModels = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = "Další modely ke stažení (např. pro porovnání přes `golem --test-cestiny`).";
    };

    pullModels = mkOption {
      type = types.bool;
      default = false;
      description = ''
        Stáhnout vybraný model (`model`, `extraModels`) automaticky po startu. Standardně vypnuto:
        vestavěný model funguje hned a větší model si uživatel stáhne v průvodci, až bude chtít.
      '';
    };

    ai.bundled = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Základní AI je součástí systému (jazykový model Ollamy, rozpoznávání a syntéza řeči, probouzecí
        slovo), takže Golem funguje hned po prvním startu a bez internetu. Vypni jen u systému, kde
        na velikosti záleží víc.
      '';
    };

    think = mkOption {
      type = types.bool;
      default = false;
      description = "Nechat model před odpovědí „přemýšlet“ (přesnější, ale pomalejší).";
    };

    contextLength = mkOption {
      type = types.int;
      default = 16384;
      description = "Délka kontextu modelu v tokenech. Víc = delší konverzace, ale víc paměti.";
    };

    voice = {
      enable = mkOption {
        type = types.bool;
        default = true;
        description = "Hlasové ovládání (rozpoznávání a syntéza české řeči).";
      };
      whisperModel = mkOption {
        type = types.str;
        default = "small-q5_1";
        description = "Model whisper.cpp při stahování (vestavěný je small-q5_1; přesnější je `large-v3-turbo-q5_0`).";
      };
      piperVoice = mkOption {
        type = types.str;
        default = "cs_CZ-jirka-medium";
        description = "Český hlas pro Piper.";
      };
      wakeWord.enable = mkOption {
        type = types.bool;
        default = true;
        description = ''
          Probouzecí slovo „Golem“: mikrofon se lokálně poslouchá malým modelem, který zná jen
          toto slovo. Uživatel ho vypne příkazem `golem --naslouchani ne`.
        '';
      };
    };

    firstBoot.enable = mkOption {
      type = types.bool;
      default = false;
      description = "Při prvním startu vytvořit uživatele podle údajů z aplikace Golem Tvůrce (přenosná verze).";
    };

    desktop = mkOption {
      type = types.enum [ "plasma" "gnome" "none" ];
      default = "plasma";
      description = "Grafické prostředí. `plasma` = KDE Plasma 6 v motivu Golem OS, `none` = jen textová konzole.";
    };

    flakeDir = mkOption {
      type = types.str;
      default = "/etc/nixos";
      description = "Složka s konfigurací systému (flake), kterou Golem upravuje.";
    };

    flakeHost = mkOption {
      type = types.str;
      default = "golem";
      description = "Název konfigurace ve flake (`nixosConfigurations.<název>`).";
    };

    stateFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "JSON se seznamem balíčků, které doinstaloval Golem (spravuje golem-helper).";
    };
  };

  config = mkIf cfg.enable (mkMerge [
    {
      # --- čeština ---------------------------------------------------------
      i18n.defaultLocale = mkDefault "cs_CZ.UTF-8";
      time.timeZone = mkDefault "Europe/Prague";
      services.xserver.xkb.layout = mkDefault "cz";
      console.useXkbConfig = mkDefault true;

      # --- AI: jazykový model ----------------------------------------------
      system.nixos.distroName = mkDefault "Golem OS";

      services.ollama = {
        enable = true;
        package = ollamaPackage;
        host = "127.0.0.1"; # jen lokálně, nikdy do sítě
        loadModels = lib.optionals cfg.pullModels ((lib.optional (!autoTier) model) ++ cfg.extraModels);
        environmentVariables = {
          # Model zůstane v paměti 10 minut po posledním dotazu (dřív 30): na počítači s 8 GB jinak
          # zbytečně drží ~3 GB, které chybí ploše a prohlížeči.
          OLLAMA_KEEP_ALIVE = "10m";
          # Jeden rozhovor naráz a jeden model v paměti: paměť pro kontext se nealokuje víckrát.
          OLLAMA_NUM_PARALLEL = "1";
          OLLAMA_MAX_LOADED_MODELS = "1";
          OLLAMA_FLASH_ATTENTION = "1";
          # Paměť kontextu v 8 bitech: zhruba polovina paměti při stejné kvalitě odpovědí.
          OLLAMA_KV_CACHE_TYPE = "q8_0";
          OLLAMA_CONTEXT_LENGTH = toString cfg.contextLength;
        };
      };
      # (mkIf: v záchranném režimu je Ollama vypnutá a služba nesmí vzniknout jen z těchto voleb)
      systemd.services.ollama.serviceConfig = mkIf config.services.ollama.enable {
        ExecStartPre = mkIf cfg.ai.bundled [ "${importOllamaModels}" ];
        # Když model počítá a uživatel zároveň pracuje, má přednost plocha (jen při souběhu, jinak plný výkon).
        CPUWeight = 50;
        IOWeight = 50;
      };

      # --- AI: hlas ------------------------------------------------------
      systemd.services.golem-models = mkIf (cfg.voice.enable && cfg.pullModels && !cfg.ai.bundled) {
        description = "Golem – stažení hlasových modelů";
        wantedBy = [ "multi-user.target" ];
        wants = [ "network-online.target" ];
        after = [ "network-online.target" ];
        serviceConfig = {
          Type = "oneshot";
          ExecStart = lib.getExe downloadModels;
          StateDirectory = "golem";
          StateDirectoryMode = "0755";
          Restart = "on-failure";
          RestartSec = 120;
        };
      };

      # Probouzecí slovo „Golem“ (běží v relaci uživatele, kvůli mikrofonu a reproduktorům).
      systemd.user.services.golem-naslouchani = mkIf (cfg.voice.enable && cfg.voice.wakeWord.enable) {
        description = "Golem – naslouchání na probouzecí slovo";
        wantedBy = [ "graphical-session.target" ];
        partOf = [ "graphical-session.target" ];
        after = [ "graphical-session.target" "pipewire.service" ];
        path = [ "/run/wrappers" "/run/current-system/sw" ];
        unitConfig.ConditionPathExists = "!%h/.config/golem/naslouchani-vypnuto";
        serviceConfig = {
          ExecStart = "${golem}/bin/golem-naslouchani";
          Restart = "on-failure";
          RestartSec = 10;
          Nice = 5;
        };
      };

      # --- automatický výběr modelu podle hardwaru ----------------------------
      systemd.services.golem-vyber-model = mkIf autoTier {
        description = "Golem – výběr jazykového modelu podle hardwaru";
        wantedBy = [ "multi-user.target" ];
        # Bez čekání na síť: model se sám nestahuje (stahování je v průvodci), takže start nezdržuje.
        after = [ "ollama.service" ];
        requires = [ "ollama.service" ];
        path = [ config.systemd.package pkgs.pciutils ] ++ lib.optional (cfg.gpu == "nvidia") config.hardware.nvidia.package.bin;
        serviceConfig = {
          Type = "simple";
          ExecStart = "${golem}/bin/golem-vyber-model";
          StateDirectory = "golem";
          StateDirectoryMode = "0755";
          Restart = "on-failure";
          RestartSec = 300;
        };
      };

      # --- agent -------------------------------------------------------------
      environment.etc."golem/config.json".text = builtins.toJSON {
        ollama_url = "http://127.0.0.1:${toString config.services.ollama.port}";
        inherit model;
        think = cfg.think;
        num_ctx = cfg.contextLength;
        whisper_bin = "${whisperPackage}/bin/whisper-cli";
        whisper_model = whisperFile;
        piper_bin = "${piper}/bin/piper";
        piper_voice = voiceFile;
        vosk_model = voskDir;
        bundled_model = ai.bundledModel;
        tier_models = tierModels;
        helper = "${golem}/bin/golem-helper";
        flake_dir = cfg.flakeDir;
        flake_host = cfg.flakeHost;
      };
      environment.etc."golem/state.json".text = builtins.toJSON state;

      environment.systemPackages =
        [ golem whisperPackage piper downloadModels pkgs.git pkgs.libnotify pkgs.jq pkgs.alsa-utils
          pkgs.pciutils pkgs.usbutils ] # lspci a lsusb pro `golem --diagnostika`
        ++ statePackages;

      systemd.user.services.golem-agent = {
        description = "Golem – lokální AI agent";
        wantedBy = [ "default.target" ];
        path = [ "/run/wrappers" "/run/current-system/sw" ];
        serviceConfig = {
          ExecStart = "${golem}/bin/golem-agentd";
          Restart = "on-failure";
          RestartSec = 5;
        };
      };

      # Jediná výjimka pro práva správce: úzký pomocník, který umí jen
      # instalovat/odebírat balíčky, vracet verze a restartovat služby.
      security.sudo.extraRules = [
        {
          groups = [ "wheel" ];
          commands = [
            { command = "${golem}/bin/golem-helper"; options = [ "NOPASSWD" ]; }
          ];
        }
      ];

      nix.settings = {
        experimental-features = [ "nix-command" "flakes" ];
        # Slučování stejných souborů hned při každé instalaci zpomaluje práci s USB diskem; dělá se
        # jednou týdně na pozadí (nix.optimise).
        auto-optimise-store = false;
      };
      nix.optimise.automatic = mkDefault true;
      # Instalace a úklid systému na pozadí nesmí zpomalit plochu.
      nix.daemonCPUSchedPolicy = mkDefault "batch";
      nix.daemonIOSchedClass = mkDefault "best-effort";
      nix.daemonIOSchedPriority = mkDefault 7;
      systemd.services.nix-gc.serviceConfig = { CPUSchedulingPolicy = "idle"; IOSchedulingClass = "idle"; };
      systemd.services.nix-optimise.serviceConfig = { CPUSchedulingPolicy = "idle"; IOSchedulingClass = "idle"; };
      # Dokumentace NixOS (manuál, info, doc) se na přenosném systému nečte a zvětšuje obraz.
      documentation.nixos.enable = mkDefault false;
      documentation.doc.enable = mkDefault false;
      documentation.info.enable = mkDefault false;
      # Staré verze systému po měsíci uklidit (posledních pár zůstane pro návrat).
      nix.gc = {
        automatic = mkDefault true;
        dates = mkDefault "weekly";
        options = mkDefault "--delete-older-than 30d";
      };

      networking.networkmanager.enable = mkDefault true;
      services.pipewire = {
        enable = mkDefault true;
        pulse.enable = mkDefault true;
        alsa.enable = mkDefault true;
      };
      security.rtkit.enable = mkDefault true;

      # Velký model dokáže zabrat skoro celou paměť. Radši ukončit ho, než aby zamrzla celá plocha.
      services.earlyoom = {
        enable = mkDefault true;
        freeMemThreshold = mkDefault 5;
        enableNotifications = mkDefault true;
      };
      # Přenosný disk nesmí zaplnit protokoly.
      services.journald.settings.Journal = {
        SystemMaxUse = mkDefault "300M";
        RuntimeMaxUse = mkDefault "100M";
      };

      services.getty.helpLine = lib.mkAfter ''

        Golem OS – napiš „golem“ a stiskni Enter, pomůžu ti s čímkoli v počítači.
      '';
    }

    # --- grafické karty ------------------------------------------------------
    (mkIf (cfg.gpu == "nvidia") {
      hardware.graphics.enable = true;
      services.xserver.videoDrivers = [ "nvidia" ];
      hardware.nvidia = {
        open = mkDefault true; # karty řady GTX 16xx/RTX 20xx a novější; pro starší nastav false
        modesetting.enable = true;
      };
      nixpkgs.config.allowUnfree = mkDefault true;
      # Předpřipravené CUDA balíčky, ať se nemusí dlouho kompilovat.
      nix.settings = {
        substituters = [ "https://cache.nixos-cuda.org" ];
        trusted-public-keys = [ "cache.nixos-cuda.org:74DUi4Ye579gUqzH4ziL9IyiJBlDpMRn9MBN8oNan9M=" ];
      };
    })
    (mkIf (cfg.gpu == "amd" || cfg.gpu == "intel" || cfg.gpu == "auto") {
      hardware.graphics.enable = true;
    })

    # --- NVIDIA Kepler s otevřeným ovladačem nouveau: vyšší takt grafiky ------------------------------
    # nouveau nechá karty Kepler (GTX 6xx/7xx, např. iMac 2012–2014) na nejnižším taktu (paměť ~300 MHz
    # místo ~2500 MHz) a plocha s vysokým rozlišením je pak pomalá. Proprietární ovladač 470 Wayland
    # neumí, takže jediná cesta je přepnout nouveau na nejvyšší výkonový stupeň (pstate). Na některých
    # kusech to může grafiku zaseknout, proto pojistka: před přepnutím se uloží značka, kterou smaže
    # až řádné vypnutí (ExecStop). Když se počítač po přepnutí zasekne a vypne se tlačítkem, další
    # start značku najde a přepínání natrvalo vypne. V záchranném režimu se nepřepíná nikdy.
    # Ručně vypnout: sudo touch /var/lib/golem/nvidia-takt-vypnuto
    (mkIf (cfg.gpu == "auto" || cfg.gpu == "none") {
      systemd.services.golem-nvidia-takt = {
        description = "Golem – vyšší takt grafiky NVIDIA Kepler (nouveau)";
        wantedBy = [ "multi-user.target" ];
        before = [ "display-manager.service" ];
        after = [ "systemd-modules-load.service" "systemd-udev-settle.service" "sys-kernel-debug.mount" ];
        path = [ pkgs.coreutils pkgs.gnugrep pkgs.util-linux ];
        unitConfig.ConditionPathExists = "!/var/lib/golem/nvidia-takt-vypnuto";
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          StateDirectory = "golem";
          StateDirectoryMode = "0755";
          TimeoutStartSec = 30;
          ExecStop = "${pkgs.coreutils}/bin/rm -f /var/lib/golem/nvidia-takt-zkousim";
        };
        script = ''
          d=/var/lib/golem
          # Jen grafika NVIDIA řady Kepler (GK1xx) s ovladačem nouveau.
          kepler=""
          for _ in $(seq 1 20); do
            kepler=$(dmesg | grep -oE 'nouveau .*NVIDIA GK1[0-9]{2}' | head -n 1 || true)
            pst=$(ls /sys/kernel/debug/dri/*/pstate 2>/dev/null | head -n 1 || true)
            [ -n "$kepler" ] && [ -n "$pst" ] && break
            [ -d /sys/module/nouveau ] || exit 0
            sleep 0.5
          done
          if [ -z "$kepler" ] || [ -z "$pst" ]; then exit 0; fi
          if [ -e "$d/nvidia-takt-zkousim" ]; then
            echo "Minulý start po přepnutí taktu grafiky neskončil řádným vypnutím – přepínání natrvalo vypínám."
            mv "$d/nvidia-takt-zkousim" "$d/nvidia-takt-vypnuto"
            exit 0
          fi
          nejvyssi=$(grep -oE '^[0-9a-f]{2}:' "$pst" | tail -n 1 | tr -d :)
          if [ -z "$nejvyssi" ]; then echo "Výkonové stupně grafiky nejde zjistit."; exit 0; fi
          touch "$d/nvidia-takt-zkousim"
          sync
          if ! echo "$nejvyssi" > "$pst"; then
            rm -f "$d/nvidia-takt-zkousim"
            echo "Ovladač přepnutí taktu odmítl, grafika zůstává na původním stupni."
            exit 0
          fi
          echo "Grafika ($kepler) přepnuta na výkonový stupeň $nejvyssi:"
          cat "$pst"
        '';
      };
    })

    # --- první start přenosné verze -------------------------------------------
    (mkIf cfg.firstBoot.enable {
      users.mutableUsers = true;
      systemd.services.golem-prvni-start = {
        description = "Golem – vytvoření uživatele při prvním startu";
        wantedBy = [ "multi-user.target" ];
        before = [ "display-manager.service" "systemd-user-sessions.service" ];
        after = [ "local-fs.target" ];
        path = [ pkgs.shadow pkgs.getent ];
        unitConfig.ConditionPathExists = "!/var/lib/golem/prvni-start.hotovo";
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "${golem}/bin/golem-prvni-start";
          StateDirectory = "golem";
          StateDirectoryMode = "0755";
        };
      };
    })
  ]);
}
