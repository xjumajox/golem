# Sestavení obrazu disku přenosné verze (system.build.golemImage).
#
# Obraz obsahuje kompletní nainstalovaný systém včetně /etc/nixos, takže na SSD
# funguje instalace programů i návrat verzí stejně jako na nainstalovaném počítači.
{ config, lib, pkgs, modulesPath, golemSrc, golemFlakeNix, golemFlakeLock, ... }:

let
  # Výplň, do které aplikace Golem Tvůrce při zápisu vepíše uživatele (viz agent/golem/firstboot.py).
  firstBootPlaceholder = pkgs.runCommand "golem-prvni-start-vypln" { } ''
    { printf 'GOLEM-PRVNI-START-v1\n'; head -c 4075 /dev/zero | tr '\0' '#'; } > $out
    [ "$(stat -c %s $out)" = 4096 ]
  '';
in
{
  system.build.golemImage = import "${modulesPath}/../lib/make-disk-image.nix" {
    inherit lib config pkgs;
    name = "golem-os-prenosny";
    baseName = "golem-os";
    format = "raw";
    partitionTableType = "efi";
    bootSize = "1024M";
    diskSize = "auto";
    # Oddíl se při prvním startu roztáhne na celý disk (boot.growPartition), takže v obrazu stačí malá
    # rezerva. Každý GB navíc se zbytečně stahuje, zapisuje a kontroluje.
    additionalSpace = "1G";
    label = "golem-os";
    rootGPUID = "6F1E3A2C-0D5B-4C7E-9A41-60E14C0B5E11";
    copyChannel = false;
    installBootLoader = true;
    touchEFIVars = false;
    memSize = 4096;
    contents = [
      { source = golemSrc; target = "/etc/nixos/golem-os"; }
      { source = pkgs.writeText "flake.nix" golemFlakeNix; target = "/etc/nixos/flake.nix"; mode = "0644"; }
      { source = ./portable/configuration.nix; target = "/etc/nixos/configuration.nix"; mode = "0644"; }
      { source = ./portable/golem-state.json; target = "/etc/nixos/golem-state.json"; mode = "0644"; }
      { source = firstBootPlaceholder; target = "/var/lib/golem/prvni-start.json"; mode = "0600"; user = "root"; group = "root"; }
    ] ++ lib.optional (golemFlakeLock != null) {
      source = pkgs.writeText "flake.lock" golemFlakeLock;
      target = "/etc/nixos/flake.lock";
      mode = "0644";
    };
  };
}
