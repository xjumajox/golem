# Živé instalační ISO Golem OS (GNOME, česky).
{ config, lib, pkgs, modulesPath, golemSrc, ... }:

let
  installer = pkgs.writeShellApplication {
    name = "golem-instalace";
    runtimeInputs = with pkgs; [
      coreutils util-linux parted dosfstools e2fsprogs pciutils gawk gnused gnugrep
      curl findutils nixos-install-tools systemd
    ];
    text = builtins.readFile ../installer/golem-instalace.sh;
  };
in
{
  imports = [
    "${modulesPath}/installer/cd-dvd/installation-cd-graphical-gnome.nix"
    ./module.nix
  ];

  isoImage.edition = "golem";
  isoImage.volumeID = lib.mkForce "GOLEM_OS";
  image.baseName = lib.mkForce "golem-os-${config.system.nixos.label}-${pkgs.stdenv.hostPlatform.system}";

  golem = {
    enable = true;
    gpu = "none";
    modelTier = "maly";
    desktop = "gnome";
    # Na živém USB nic automaticky nestahujeme (modely mají GB a vešly by se jen do RAM).
    # Kdo chce Golema vyzkoušet už tady: golem --model qwen3.5:4b
    pullModels = false;
    # Živé USB je jen na vyzkoušení a instalaci; modely (několik GB) by zbytečně zvětšily médium.
    ai.bundled = false;
  };

  environment.etc."golem-os/src".source = golemSrc;
  environment.systemPackages = [
    installer
    (pkgs.makeDesktopItem {
      name = "golem-instalace";
      desktopName = "Nainstalovat Golem OS";
      exec = "kgx --title=Instalace -- sudo golem-instalace";
      icon = "system-software-install-symbolic";
      categories = [ "System" ];
    })
  ];

  services.desktopManager.gnome.favoriteAppsOverride = lib.mkForce ''
    [org.gnome.shell]
    favorite-apps=[ 'golem-instalace.desktop', 'golem.desktop', 'firefox.desktop', 'org.gnome.Console.desktop', 'gparted.desktop' ]
  '';
}
