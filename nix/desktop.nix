# Grafické prostředí Golem OS.
#   plasma – KDE Plasma 6 v motivu Golem OS (grafický manuál 4.0), přihlašovací obrazovka SDDM,
#            tichý start s animací Golema (Plymouth), Bluetooth, první přihlášení a průvodce.
#   gnome  – jen pro instalační ISO.
{ config, lib, pkgs, ... }:

let
  cfg = config.golem;
  inherit (lib) mkIf mkMerge mkDefault mkForce;

  golem = pkgs.callPackage ./package.nix { };
  motiv = import ./motiv.nix { inherit pkgs; };
  brandingDir = "${motiv.branding}/share";
  wallpaperPkg = "${motiv.branding}/share/wallpapers/org.golem.wallpaper";

  # --- Plasma: výchozí vzhled pro všechny uživatele (/etc/xdg) -------------------------------------
  # Barvy se musí dostat přímo do kdeglobals; samotný název schématu aplikace nečtou.
  kdeglobals = ''
    ${builtins.readFile ./motiv/barvy/GolemObsidian.colors}

    [General]
    ColorScheme=GolemObsidian
    font=Inter,10,-1,5,50,0,0,0,0,0
    menuFont=Inter,10,-1,5,50,0,0,0,0,0
    toolBarFont=Inter,10,-1,5,50,0,0,0,0,0
    smallestReadableFont=Inter,9,-1,5,50,0,0,0,0,0
    fixed=JetBrains Mono,10,-1,5,50,0,0,0,0,0

    [Icons]
    Theme=breeze-dark

    [KDE]
    AnimationDurationFactor=0.5
    widgetStyle=Breeze
    SingleClick=false
  '';

  # --- První přihlášení uživatele: vzhled a panel, potom průvodce ----------------------------------
  # Běží jednou za uživatele. Nic nevynucuje natrvalo: je to jen výchozí nastavení, uživatel ho může změnit.
  firstLogin = pkgs.writeShellApplication {
    name = "golem-prvni-prihlaseni";
    runtimeInputs = [ pkgs.coreutils pkgs.procps pkgs.glib pkgs.kdePackages.plasma-workspace ];
    text = ''
      marker="''${XDG_DATA_HOME:-$HOME/.local/share}/golem/vzhled-nastaven"
      if [ ! -e "$marker" ]; then
        mkdir -p "$(dirname "$marker")"
        # Počkat, až poběží plocha.
        for _ in $(seq 1 90); do
          pgrep -u "$(id -u)" -x plasmashell >/dev/null && break
          sleep 1
        done
        sleep 4
        plasma-apply-colorscheme GolemObsidian >/dev/null 2>&1 || true
        plasma-apply-wallpaperimage ${wallpaperPkg}/contents/images/2560x1440.jpg >/dev/null 2>&1 || true
        # Panel úloh: Golem, soubory, prohlížeč, terminál, nastavení.
        gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell \
          --method org.kde.PlasmaShell.evaluateScript '
            var ps = panels();
            for (var i = 0; i < ps.length; i++) {
              var ws = ps[i].widgets();
              for (var j = 0; j < ws.length; j++) {
                var w = ws[j];
                if (w.type == "org.kde.plasma.icontasks" || w.type == "org.kde.plasma.taskmanager") {
                  w.currentConfigGroup = ["General"];
                  w.writeConfig("launchers", ["applications:golem.desktop", "applications:org.kde.dolphin.desktop",
                    "applications:firefox.desktop", "applications:org.kde.konsole.desktop",
                    "applications:systemsettings.desktop"]);
                  w.reloadConfig();
                }
              }
            }' >/dev/null 2>&1 || true
        touch "$marker"
      fi
      exec ${golem}/bin/golem-pruvodce --prvni-spusteni
    '';
  };

  desktopEntries = [
    (pkgs.makeDesktopItem {
      name = "golem";
      desktopName = "Golem";
      genericName = "AI asistent";
      comment = "Lokální AI asistent, který ovládá počítač";
      exec = "konsole --profile Golem -e golem";
      icon = "golem-os";
      categories = [ "Utility" "System" ];
    })
    (pkgs.makeDesktopItem {
      name = "golem-hlas";
      desktopName = "Golem – hlasem";
      comment = "Mluv s Golemem pomocí mikrofonu";
      exec = "konsole --profile Golem -e golem --hlas";
      icon = "audio-input-microphone";
      categories = [ "Utility" ];
    })
    (pkgs.makeDesktopItem {
      name = "golem-pruvodce";
      desktopName = "Průvodce Golem OS";
      genericName = "Úvod do Golem OS";
      comment = "AI nástroje, modely, hlas a bezpečnost na jednom místě";
      exec = "golem-pruvodce";
      icon = "golem-os";
      categories = [ "Utility" "System" ];
    })
  ];

  gnomeWelcome = pkgs.writeShellScript "golem-uvitani" ''
    marker="''${XDG_DATA_HOME:-$HOME/.local/share}/golem/uvitano"
    [ -e "$marker" ] && exit 0
    mkdir -p "$(dirname "$marker")" && touch "$marker"
    exec ${pkgs.gnome-console}/bin/kgx --title=Golem -- ${golem}/bin/golem "Ahoj! Představ se mi prosím v pár větách a řekni, s čím mi můžeš pomoct."
  '';
in
{
  config = mkMerge [
    # ----------------------------------------------------------------------------------------------
    (mkIf (cfg.enable && cfg.desktop == "plasma") {
      # --- Plasma a přihlášení ----------------------------------------------------------------------
      services.desktopManager.plasma6.enable = true;
      services.desktopManager.plasma6.enableQt5Integration = false;
      environment.plasma6.excludePackages = with pkgs.kdePackages; [
        elisa khelpcenter krdp plasma-browser-integration
        # Discover na NixOS programy instalovat neumí (to dělá Golem přes Nix), a přitom po přihlášení
        # hledá aktualizace a zabírá paměť.
        discover
      ];

      services.displayManager.sddm = {
        enable = true;
        theme = "golem";
        # Přihlašovací okno běží na X11: funguje i na starších a méně obvyklých grafikách. Samotná
        # relace je Plasma (Wayland); kdo potřebuje, vybere při přihlášení jinou.
        wayland.enable = mkForce false;
        autoNumlock = true;
        settings.Theme = {
          CursorTheme = "breeze_cursors";
          CursorSize = 24;
        };
      };
      services.xserver.enable = true;

      # --- vzhled ----------------------------------------------------------------------------------------
      # gio (spouštění aplikací pro agenta) a xdg-utils (otevírání souborů a adres) na ploše Plasma chybí.
      environment.systemPackages = [ motiv.branding motiv.sddmTheme pkgs.glib pkgs.xdg-utils ] ++ desktopEntries;
      environment.etc."xdg/kdeglobals".text = kdeglobals;
      environment.etc."xdg/plasmarc".text = ''
        [Theme]
        name=breeze-dark
      '';
      environment.etc."xdg/konsolerc".text = ''
        [Desktop Entry]
        DefaultProfile=Golem.profile
      '';
      # Rozmazání a kontrast pod průhlednými panely jsou nejdražší efekty plochy; na starších grafikách
      # (např. iMac 2012–2015 s otevřenými ovladači) zpomalují celé prostředí. Uživatel si je může zapnout.
      environment.etc."xdg/kwinrc".text = ''
        [Plugins]
        blurEnabled=false
        contrastEnabled=false
      '';
      # Indexování souborů (Baloo) zbytečně zatěžuje procesor a přenosný disk.
      environment.etc."xdg/baloofilerc".text = ''
        [Basic Settings]
        Indexing-Enabled=false
      '';

      fonts = {
        enableDefaultPackages = true;
        packages = with pkgs; [ inter jetbrains-mono noto-fonts ];
        fontconfig.defaultFonts = {
          sansSerif = [ "Inter" "Noto Sans" ];
          monospace = [ "JetBrains Mono" "Noto Sans Mono" ];
        };
      };

      # --- tichý start s animací Golema ------------------------------------------------------------------
      boot.plymouth = {
        enable = true;
        theme = "golem";
        themePackages = [ motiv.plymouthTheme ];
        logo = motiv.plymouthLogo;
      };
      boot.consoleLogLevel = 0;
      boot.kernelParams = [
        "quiet"
        "splash"
        "udev.log_level=3"
        "rd.udev.log_level=3"
        "vt.global_cursor_default=0"
      ];

      # --- Bluetooth (klávesnice a myš Apple, sluchátka, …); nastavení v Plasmě (BlueDevil) ------------------
      hardware.bluetooth = {
        enable = true;
        powerOnBoot = true;
        settings.General = {
          FastConnectable = true;
          JustWorksRepairing = "always";
        };
      };

      # --- první přihlášení a průvodce -------------------------------------------------------------------
      environment.etc."xdg/autostart/golem-prvni-prihlaseni.desktop".text = ''
        [Desktop Entry]
        Type=Application
        Name=Golem – první přihlášení
        Exec=${lib.getExe firstLogin}
        OnlyShowIn=KDE;
        NoDisplay=true
        X-KDE-autostart-phase=2
      '';

      programs.firefox = {
        enable = mkDefault true;
        languagePacks = [ "cs" ];
        policies = {
          DisableTelemetry = true;
          DisableFirefoxStudies = true;
          DisablePocket = true;
          DontCheckDefaultBrowser = true;
          OverrideFirstRunPage = "";
          OverridePostUpdatePage = "";
          NoDefaultBookmarks = true;
        };
      };
    })

    # ----------------------------------------------------------------------------------------------
    (mkIf (cfg.enable && cfg.desktop == "gnome") {
      services.displayManager.gdm.enable = true;
      services.desktopManager.gnome.enable = true;

      environment.systemPackages = [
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

      environment.etc."xdg/autostart/golem-uvitani.desktop".text = ''
        [Desktop Entry]
        Type=Application
        Name=Golem – uvítání
        Exec=${gnomeWelcome}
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
  ];
}
