# Golem OS – NixOS modul.
#
# Přidá do systému lokální AI agenta Golema: jazykový model (Ollama), rozpoznávání
# řeči (whisper.cpp), český hlas (Piper), službu agenta a omezeného pomocníka
# pro změny systému. Vše běží lokálně.
{ config, lib, pkgs, ... }:

let
  cfg = config.golem;
  inherit (lib) mkOption mkEnableOption mkIf mkMerge mkDefault types;

  golem = pkgs.callPackage ./package.nix { };

  tierModels = {
    # ~18 GB: GPU s 24 GB VRAM a víc
    velky = "qwen3.8:27b";
    # ~8 GB: GPU s 12–16 GB VRAM (zbyde místo na delší kontext)
    stredni = "gemma4:12b";
    # ~7 GB: GPU s 8 GB VRAM, nebo jen procesor a 16 GB RAM (pomalejší)
    maly = "qwen3.5:9b";
    # ~3,5 GB: slabší počítače s 8 GB RAM
    mini = "qwen3.5:4b";
    # ~3 GB: nouzově pro velmi slabé počítače
    nano = "qwen3.5:2b";
  };
  autoTier = cfg.modelTier == "auto" && cfg.model == null;
  model = if cfg.model != null then cfg.model
    else if autoTier then tierModels.maly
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

  voskModel = "vosk-model-small-cs-0.4-rhasspy";

  modelDir = "/var/lib/golem/modely";
  whisperFile = "${modelDir}/ggml-${cfg.voice.whisperModel}.bin";
  voiceFile = "${modelDir}/${cfg.voice.piperVoice}.onnx";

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

  welcome = pkgs.writeShellScript "golem-uvitani" ''
    marker="''${XDG_DATA_HOME:-$HOME/.local/share}/golem/uvitano"
    [ -e "$marker" ] && exit 0
    mkdir -p "$(dirname "$marker")" && touch "$marker"
    exec ${pkgs.gnome-console}/bin/kgx --title=Golem -- ${golem}/bin/golem "Ahoj! Představ se mi prosím v pár větách a řekni, s čím mi můžeš pomoct."
  '';

  desktopItems = [
    (pkgs.makeDesktopItem {
      name = "golem";
      desktopName = "Golem";
      genericName = "AI asistent";
      comment = "Lokální AI asistent, který ovládá počítač";
      exec = "kgx --title=Golem -- golem";
      icon = "user-available-symbolic";
      categories = [ "Utility" "System" ];
    })
    (pkgs.makeDesktopItem {
      name = "golem-hlas";
      desktopName = "Golem – hlasem";
      comment = "Mluv s Golemem pomocí mikrofonu";
      exec = "kgx --title=Golem -- golem --hlas";
      icon = "audio-input-microphone-symbolic";
      categories = [ "Utility" ];
    })
  ];
in
{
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
      default = true;
      description = "Stáhnout modely automaticky po startu (jednorázově, vyžaduje internet).";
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
        default = "large-v3-turbo-q5_0";
        description = "Model whisper.cpp pro rozpoznávání řeči. Na slabém procesoru zkus `medium-q5_0`.";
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
      type = types.enum [ "gnome" "none" ];
      default = "gnome";
      description = "Grafické prostředí. `none` = jen textová konzole.";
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
          OLLAMA_KEEP_ALIVE = "30m";
          OLLAMA_FLASH_ATTENTION = "1";
          OLLAMA_CONTEXT_LENGTH = toString cfg.contextLength;
        };
      };

      # --- AI: hlas ------------------------------------------------------
      systemd.services.golem-models = mkIf (cfg.voice.enable && cfg.pullModels) {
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
        wants = [ "network-online.target" ];
        after = [ "ollama.service" "network-online.target" ];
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
        vosk_model = "${modelDir}/${voskModel}";
        tier_models = tierModels;
        helper = "${golem}/bin/golem-helper";
        flake_dir = cfg.flakeDir;
        flake_host = cfg.flakeHost;
      };
      environment.etc."golem/state.json".text = builtins.toJSON state;

      environment.systemPackages =
        [ golem whisperPackage piper downloadModels pkgs.git pkgs.libnotify pkgs.jq pkgs.alsa-utils ]
        ++ lib.optionals (cfg.desktop == "gnome") desktopItems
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
        auto-optimise-store = true;
      };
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

    # --- plocha ---------------------------------------------------------------
    (mkIf (cfg.desktop == "gnome") {
      services.displayManager.gdm.enable = true;
      services.desktopManager.gnome.enable = true;

      environment.etc."xdg/autostart/golem-uvitani.desktop".text = ''
        [Desktop Entry]
        Type=Application
        Name=Golem – uvítání
        Exec=${welcome}
        NoDisplay=true
        X-GNOME-Autostart-Phase=Applications
      '';

      programs.dconf.profiles.user.databases = [
        {
          settings = {
            "org/gnome/desktop/input-sources".sources = [
              (lib.gvariant.mkTuple [ "xkb" "cz" ])
              (lib.gvariant.mkTuple [ "xkb" "us" ])
            ];
            "org/gnome/shell".favorite-apps = [
              "golem.desktop"
              "firefox.desktop"
              "org.gnome.Nautilus.desktop"
              "org.gnome.Console.desktop"
            ];
            "org/gnome/settings-daemon/plugins/media-keys".custom-keybindings = [
              "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/golem/"
              "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/golem-hlas/"
            ];
            "org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/golem" = {
              name = "Golem";
              command = "kgx --title=Golem -- golem";
              binding = "<Super>g";
            };
            "org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/golem-hlas" = {
              name = "Golem hlasem";
              command = "kgx --title=Golem -- golem --hlas";
              binding = "<Super><Shift>g";
            };
          };
        }
      ];
      programs.firefox.enable = mkDefault true;
    })
  ]);
}
