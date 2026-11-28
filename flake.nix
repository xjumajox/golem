{
  description = "Golem OS – Linuxová distribuce, která je lokálním AI agentem (česky)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      lib = nixpkgs.lib;
      src = lib.cleanSource ./.;

      # Ukázkový nainstalovaný systém (pro kontrolu konfigurace bez hardwaru).
      example = gpu: lib.nixosSystem {
        inherit system;
        modules = [
          ./nix/module.nix
          {
            golem = { enable = true; inherit gpu; modelTier = "stredni"; };
            fileSystems."/" = { device = "/dev/disk/by-label/golem"; fsType = "ext4"; };
            boot.loader.systemd-boot.enable = true;
            users.users.test = { isNormalUser = true; extraGroups = [ "wheel" ]; };
            system.stateVersion = "26.11";
          }
        ];
      };
    in
    {
      packages.${system} = {
        golem = pkgs.callPackage ./nix/package.nix { };
        default = self.packages.${system}.golem;
        iso = self.nixosConfigurations.iso.config.system.build.isoImage;
      };

      nixosModules.default = ./nix/module.nix;

      nixosConfigurations = {
        iso = lib.nixosSystem {
          inherit system;
          specialArgs.golemSrc = src;
          modules = [ ./nix/iso.nix ];
        };
        example-cpu = example "none";
        example-nvidia = example "nvidia";
        example-amd = example "amd";
      };

      checks.${system} = {
        golem = self.packages.${system}.golem;
      };
    };
}
