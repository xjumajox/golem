# Golem OS – přenosná verze (SSD). Tvoje vlastní nastavení patří sem.
# Po úpravě: sudo nixos-rebuild switch --flake /etc/nixos#golem
# (nebo řekni Golemovi „přestav systém“).
{ config, lib, pkgs, ... }:
{
  golem = {
    # Velikost modelu se vybírá automaticky podle počítače, ke kterému je SSD připojené.
    # Pevnou volbu nastavíš třeba takto:  modelTier = "stredni";
    stateFile = ./golem-state.json;
  };

  system.stateVersion = "26.11";
}
