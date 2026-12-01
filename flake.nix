{
  description = "Golem OS – Linuxová distribuce, která je lokálním AI agentem (česky)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    nixos-hardware = {
      url = "github:NixOS/nixos-hardware";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, nixos-hardware }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      lib = nixpkgs.lib;
      # Zdroj, který se kopíruje do obrazu (/etc/nixos/golem-os) a ze kterého se systém na disku přestavuje.
      # Jen to, co systém opravdu potřebuje: změna webu, aplikace Golem Tvůrce, skriptů nebo dokumentace
      # tak obraz nemění (a nové vydání webu nevynutí nové stahování 8 GB).
      src = lib.cleanSourceWith {
        src = lib.cleanSource ./.;
        name = "golem-os";
        filter = path: _type:
          let rel = lib.removePrefix (toString ./. + "/") (toString path);
          in lib.any (p: rel == p || lib.hasPrefix (p + "/") rel)
            [ "nix" "agent" "installer" "flake.nix" "flake.lock" ];
      };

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

      # --- /etc/nixos uvnitř přenosného obrazu ------------------------------------
      # Flake se stejnými (zamčenými) verzemi, z jakých byl obraz sestaven, aby
      # `nixos-rebuild` na SSD nic zbytečně nestahoval ani nepřestavoval.
      portableFlakeNix = ''
        {
          description = "Golem OS – přenosná verze";
          inputs = {
            nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
            nixos-hardware = {
              url = "github:NixOS/nixos-hardware";
              inputs.nixpkgs.follows = "nixpkgs";
            };
          };
          outputs = { nixpkgs, nixos-hardware, ... }: {
            nixosConfigurations.golem = nixpkgs.lib.nixosSystem {
              specialArgs = { inherit nixos-hardware; };
              modules = [ ./golem-os/nix/portable.nix ./configuration.nix ];
            };
          };
        }
      '';
      lockNode = input: original: {
        locked = {
          type = "github";
          inherit (original) owner repo;
          inherit (input) rev narHash lastModified;
        };
        inherit original;
      };
      canLock = nixpkgs ? rev && nixos-hardware ? rev;
      portableFlakeLock = if !canLock then null else builtins.toJSON {
        nodes = {
          nixpkgs = lockNode nixpkgs { type = "github"; owner = "NixOS"; repo = "nixpkgs"; ref = "nixos-26.11"; };
          nixos-hardware = lockNode nixos-hardware { type = "github"; owner = "NixOS"; repo = "nixos-hardware"; }
            // { inputs.nixpkgs = [ "nixpkgs" ]; };
          root.inputs = { nixpkgs = "nixpkgs"; nixos-hardware = "nixos-hardware"; };
        };
        root = "root";
        version = 7;
      };

      portable = lib.nixosSystem {
        specialArgs = {
          inherit nixos-hardware;
          golemSrc = src;
          golemFlakeNix = portableFlakeNix;
          golemFlakeLock = portableFlakeLock;
        };
        modules = [
          ./nix/portable.nix
          ./nix/portable/configuration.nix
          ./nix/portable-image.nix
        ];
      };
    in
    {
      packages.${system} = {
        golem = pkgs.callPackage ./nix/package.nix { };
        default = self.packages.${system}.golem;
        # Instalační ISO (instalace na vnitřní disk)
        iso = self.nixosConfigurations.iso.config.system.build.isoImage;
        # Obraz přenosné verze pro externí SSD (zapisuje ho aplikace Golem Tvůrce)
        portable = portable.config.system.build.golemImage;
        # Aplikace Golem Tvůrce pro Windows, macOS a Linux
        tvurce = pkgs.callPackage ./tvurce/package.nix { };
        # Vzhled a vestavěná AI samostatně (rychlá kontrola v CI: `nix build .#branding .#ai-modely …`)
        branding = (import ./nix/motiv.nix { inherit pkgs; }).branding;
        plymouth-theme = (import ./nix/motiv.nix { inherit pkgs; }).plymouthTheme;
        sddm-theme = (import ./nix/motiv.nix { inherit pkgs; }).sddmTheme;
        ai-modely = (import ./nix/ai-modely.nix { inherit lib pkgs; }).all;
      };

      nixosModules.default = ./nix/module.nix;
      nixosModules.portable = ./nix/portable.nix;

      nixosConfigurations = {
        iso = lib.nixosSystem {
          inherit system;
          specialArgs.golemSrc = src;
          modules = [ ./nix/iso.nix ];
        };
        inherit portable;
        example-cpu = example "none";
        example-nvidia = example "nvidia";
        example-amd = example "amd";
      };

      checks.${system} = {
        golem = self.packages.${system}.golem;
        tvurce = self.packages.${system}.tvurce;
      };
    };
}
