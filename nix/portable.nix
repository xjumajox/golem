# Golem OS – přenosná verze na externí SSD.
#
# Jeden disk, který nabootuje na libovolném 64bitovém PC (Intel/AMD) i na Macu
# s procesorem Intel. Grafiku používá přes Vulkan (Intel, AMD i NVIDIA), velikost
# jazykového modelu volí při každém startu podle hardwaru.
#
# Na Macu s čipem T2 (2018–2020) se v nabídce při startu vybírá položka „mac-t2“
# (speciální jádro pro klávesnici, touchpad a zvuk). Wi-Fi firmware se na disk
# zkopíruje z macOS aplikací Golem Tvůrce – není součástí obrazu (licence Apple).
{ config, lib, pkgs, modulesPath, nixos-hardware, ... }:

let
  # Pevná UUID z obrazu disku (make-disk-image v deterministickém režimu).
  rootUUID = "6f1e3a2c-0d5b-4c7e-9a41-60e14c0b5e11";
  espPartUUID = "1c06f03b-704e-4657-b9cd-681a087a2fdc";

  getFirmware = pkgs.callPackage "${nixos-hardware}/apple/t2/pkgs/brcm-firmware/get-firmware.nix" { };

  macFirmware = pkgs.writeShellApplication {
    name = "golem-mac-firmware";
    runtimeInputs = [ getFirmware pkgs.kmod pkgs.coreutils ];
    text = ''
      src=/boot/golem/apple-firmware
      if [ ! -d "$src/wifi" ]; then
        echo "Firmware z macOS na disku není – Wi-Fi nepůjde (vytvoř disk aplikací Golem Tvůrce na Macu)."
        exit 0
      fi
      out=/run/golem-firmware
      rm -rf "$out"
      mkdir -p "$out"
      get-wifi "$src/wifi" "$out"
      if [ -d "$src/bluetooth" ]; then get-bluetooth "$src/bluetooth" "$out" || true; fi
      printf '%s' "$out" > /sys/module/firmware_class/parameters/path
      modprobe -r brcmfmac_wcc brcmfmac 2>/dev/null || true
      modprobe brcmfmac || true
      modprobe -r hci_bcm4377 2>/dev/null || true
      modprobe hci_bcm4377 || true
      echo "Firmware pro Wi-Fi a Bluetooth z macOS je načtený."
    '';
  };
in
{
  imports = [
    ./module.nix
    "${modulesPath}/profiles/all-hardware.nix"
  ];

  nixpkgs.hostPlatform = "x86_64-linux";

  golem = {
    enable = true;
    gpu = "auto";
    modelTier = lib.mkDefault "auto";
    desktop = "gnome";
    firstBoot.enable = true;
  };

  networking.hostName = lib.mkDefault "golem";

  # --- zavaděč: jen UEFI, bez zápisu do NVRAM cizích počítačů ------------------
  boot.loader.systemd-boot = {
    enable = true;
    configurationLimit = 10;
    editor = false;
  };
  boot.loader.efi.canTouchEfiVariables = false;
  boot.loader.timeout = 5;

  # --- disk: po prvním startu se rozroste na celé SSD -------------------------
  boot.growPartition = true;
  fileSystems."/" = {
    device = "/dev/disk/by-uuid/${rootUUID}";
    fsType = "ext4";
    autoResize = true;
    options = [ "noatime" ];
  };
  fileSystems."/boot" = {
    device = "/dev/disk/by-partuuid/${espPartUUID}";
    fsType = "vfat";
    options = [ "umask=0077" "nofail" ];
  };
  services.fstrim.enable = true;
  zramSwap.enable = true;

  # --- hardware: co nejširší podpora -------------------------------------------
  hardware.enableRedistributableFirmware = true;
  boot.initrd.availableKernelModules = [
    "xhci_pci" "uas" "usb_storage" "sd_mod" "nvme" "ahci" "thunderbolt" "usbhid" "hid_apple"
  ];
  # Externí disk nesmí usnout, jinak by systém ztratil kořenový oddíl.
  boot.kernelParams = [ "usbcore.autosuspend=-1" ];
  services.power-profiles-daemon.enable = lib.mkDefault true;

  # Zdroje nixos-hardware v systému, aby šla změna systému i bez stahování.
  system.extraDependencies = [ nixos-hardware.outPath ];

  # --- Mac s čipem T2 ------------------------------------------------------------
  specialisation.mac-t2.configuration = {
    imports = [ nixos-hardware.nixosModules.apple-t2 ];
    system.nixos.tags = [ "mac-t2" ];
    systemd.services.golem-mac-firmware = {
      description = "Golem – Wi-Fi a Bluetooth firmware z macOS";
      wantedBy = [ "multi-user.target" ];
      after = [ "boot.mount" ];
      before = [ "NetworkManager.service" ];
      unitConfig.RequiresMountsFor = "/boot";
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = lib.getExe macFirmware;
      };
    };
  };
}
