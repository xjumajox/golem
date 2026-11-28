# Instalátor Golem OS (spouští se z živého USB jako root).
# Celý disk smaže, rozdělí a nainstaluje Golem OS.

SRC="${GOLEM_SRC:-/etc/golem-os/src}"
MNT=/mnt

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
info() { printf '\033[36m» %s\033[0m\n' "$*"; }
warn() { printf '\033[33m! %s\033[0m\n' "$*"; }
die() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

ask() { # ask "otázka" "výchozí" -> REPLY
  local q=$1 def=${2:-}
  if [ -n "$def" ]; then read -r -p "$q [$def]: " REPLY; REPLY=${REPLY:-$def}
  else read -r -p "$q: " REPLY; fi
}

choose() { # choose "otázka" výchozí_číslo možnost1 možnost2 … -> CHOICE (index od 1)
  local q=$1 def=$2; shift 2
  local i=1
  for opt in "$@"; do echo "  $i) $opt"; i=$((i + 1)); done
  while true; do
    ask "$q" "$def"
    if [[ $REPLY =~ ^[0-9]+$ ]] && [ "$REPLY" -ge 1 ] && [ "$REPLY" -le $# ]; then CHOICE=$REPLY; return; fi
    warn "Zadej číslo 1 až $#."
  done
}

[ "$(id -u)" -eq 0 ] || die "Instalátor musí běžet jako root: sudo golem-instalace"
[ -d "$SRC" ] || die "Nenašel jsem zdrojové soubory Golem OS v $SRC"

clear
bold "╔══════════════════════════════════════╗"
bold "║        Instalace Golem OS            ║"
bold "╚══════════════════════════════════════╝"
echo "Golem OS je systém s lokálním AI asistentem, který mluví česky."
echo "Instalace trvá zhruba 15–40 minut a potřebuje připojení k internetu."
echo

# --- internet -----------------------------------------------------------------
info "Kontroluji připojení k internetu…"
if ! curl -fsS --max-time 10 https://cache.nixos.org/nix-cache-info >/dev/null; then
  die "Nejsem připojený k internetu. Připoj se (ikona sítě vpravo nahoře) a spusť instalaci znovu."
fi

# --- disk ---------------------------------------------------------------------
echo
bold "1/5 Disk"
mapfile -t DISKS < <(lsblk -dpno NAME,TYPE,RM | awk '$2=="disk" {print $1}' | grep -v -E '/dev/(loop|sr|zram)')
[ "${#DISKS[@]}" -gt 0 ] || die "Nenašel jsem žádný disk."
LABELS=()
for d in "${DISKS[@]}"; do
  LABELS+=("$d  $(lsblk -dno SIZE "$d" | xargs)  $(lsblk -dno MODEL "$d" | xargs)")
done
choose "Na který disk nainstalovat Golem OS" 1 "${LABELS[@]}"
DISK=${DISKS[$((CHOICE - 1))]}
echo
warn "VŠECHNA DATA na $DISK budou SMAZÁNA:"
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS "$DISK"
ask "Pro pokračování napiš velkými písmeny SMAZAT"
[ "$REPLY" = "SMAZAT" ] || die "Instalace zrušena, disku jsem se nedotkl."

# --- uživatel -------------------------------------------------------------------
echo
bold "2/5 Uživatel"
while true; do
  ask "Uživatelské jméno (malá písmena bez diakritiky)" "uzivatel"
  [[ $REPLY =~ ^[a-z_][a-z0-9_-]{0,30}$ ]] && break
  warn "Jen malá písmena, číslice, - a _, začínat písmenem."
done
USERNAME=$REPLY
ask "Celé jméno (může mít diakritiku)" "$USERNAME"
FULLNAME=${REPLY//\"/}
while true; do
  read -r -s -p "Heslo: " PASS1; echo
  read -r -s -p "Heslo znovu: " PASS2; echo
  [ -n "$PASS1" ] && [ "$PASS1" = "$PASS2" ] && break
  warn "Hesla se neshodují nebo jsou prázdná."
done
while true; do
  ask "Název počítače" "golem"
  [[ $REPLY =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] && break
  warn "Jen malá písmena, číslice a pomlčka."
done
HOSTNAME=$REPLY

# --- grafika a model --------------------------------------------------------------
echo
bold "3/5 Grafická karta"
GPU_LINE=$(lspci | grep -iE 'vga|3d controller|display' || true)
echo "${GPU_LINE:-Nenašel jsem grafickou kartu.}"
DEF_GPU=4
if grep -qi nvidia <<<"$GPU_LINE"; then DEF_GPU=1
elif grep -qiE 'amd|ati|radeon' <<<"$GPU_LINE"; then DEF_GPU=2
elif grep -qi intel <<<"$GPU_LINE"; then DEF_GPU=3; fi
choose "Jakou grafickou kartu má AI používat" "$DEF_GPU" \
  "NVIDIA (CUDA)" "AMD Radeon (ROCm)" "Intel Arc / integrovaná (Vulkan)" "žádnou – jen procesor"
GPU=$(sed -n "${CHOICE}p" <<<$'nvidia\namd\nintel\nnone')

echo
bold "4/5 Velikost AI modelu"
if [ "$GPU" = "none" ]; then
  echo "Bez grafické karty doporučuji malý model (potřebuje aspoň 16 GB RAM)."
  DEF_TIER=1
else
  echo "Kolik paměti (VRAM) má tvoje grafická karta?"
  DEF_TIER=1
fi
choose "Vyber" "$DEF_TIER" \
  "malý   – do 8 GB VRAM nebo jen procesor  (qwen3.5:9b, ~7 GB)" \
  "střední – 12–16 GB VRAM                 (gemma4:12b, ~8 GB)" \
  "velký  – 24 GB VRAM a víc               (qwen3.8:27b, ~18 GB)"
TIER=$(sed -n "${CHOICE}p" <<<$'maly\nstredni\nvelky')

echo
bold "Shrnutí"
echo "  disk:      $DISK (bude smazán)"
echo "  uživatel:  $USERNAME ($FULLNAME), počítač: $HOSTNAME"
echo "  GPU:       $GPU, model: $TIER"
ask "Spustit instalaci? (a/n)" "a"
[[ $REPLY =~ ^[aAyY] ]] || die "Instalace zrušena."

# --- rozdělení disku -------------------------------------------------------------
echo
bold "5/5 Instalace"
info "Rozděluji disk…"
swapoff -a || true
umount -R "$MNT" 2>/dev/null || true
wipefs -af "$DISK" >/dev/null
if [ -d /sys/firmware/efi ]; then
  BOOT_MODE=uefi
  parted -s "$DISK" -- mklabel gpt \
    mkpart ESP fat32 1MiB 1025MiB set 1 esp on \
    mkpart golem ext4 1025MiB 100%
else
  BOOT_MODE=bios
  parted -s "$DISK" -- mklabel gpt \
    mkpart biosboot 1MiB 2MiB set 1 bios_grub on \
    mkpart golem ext4 2MiB 100%
fi
udevadm settle
mapfile -t PARTS < <(lsblk -lnpo NAME,TYPE "$DISK" | awk '$2=="part" {print $1}')
[ "${#PARTS[@]}" -ge 2 ] || die "Rozdělení disku se nepovedlo."
ROOT_PART=${PARTS[1]}

info "Formátuji…"
mkfs.ext4 -F -L golem "$ROOT_PART" >/dev/null
mount "$ROOT_PART" "$MNT"
if [ "$BOOT_MODE" = uefi ]; then
  mkfs.fat -F 32 -n BOOT "${PARTS[0]}" >/dev/null
  mkdir -p "$MNT/boot"
  mount -o umask=077 "${PARTS[0]}" "$MNT/boot"
fi

info "Připravuji konfiguraci…"
nixos-generate-config --root "$MNT" >/dev/null
rm -f "$MNT/etc/nixos/configuration.nix"
cp -rL "$SRC" "$MNT/etc/nixos/golem-os"
chmod -R u+w "$MNT/etc/nixos/golem-os"

if [ "$BOOT_MODE" = uefi ]; then
  BOOTLOADER='boot.loader.systemd-boot.enable = true;
  boot.loader.systemd-boot.configurationLimit = 20;
  boot.loader.efi.canTouchEfiVariables = true;'
else
  BOOTLOADER="boot.loader.grub.enable = true;
  boot.loader.grub.device = \"$DISK\";
  boot.loader.grub.configurationLimit = 20;"
fi

cat > "$MNT/etc/nixos/flake.nix" <<EOF
{
  description = "Golem OS – konfigurace počítače $HOSTNAME";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { nixpkgs, ... }: {
    nixosConfigurations.golem = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        ./golem-os/nix/module.nix
        ./hardware-configuration.nix
        ./configuration.nix
      ];
    };
  };
}
EOF

cat > "$MNT/etc/nixos/configuration.nix" <<EOF
# Konfigurace Golem OS. Po úpravě: sudo nixos-rebuild switch --flake /etc/nixos#golem
# (nebo řekni Golemovi, ať to udělá).
{ config, lib, pkgs, ... }:
{
  networking.hostName = "$HOSTNAME";

  $BOOTLOADER

  users.users.$USERNAME = {
    isNormalUser = true;
    description = "$FULLNAME";
    extraGroups = [ "wheel" "networkmanager" "audio" "video" "render" ];
  };

  golem = {
    enable = true;
    gpu = "$GPU";
    modelTier = "$TIER";
    desktop = "gnome";
    stateFile = ./golem-state.json;
  };

  zramSwap.enable = true;

  system.stateVersion = "26.11";
}
EOF

echo '{ "packages": [] }' > "$MNT/etc/nixos/golem-state.json"

info "Instaluji systém (stahuje se několik GB, chvíli to potrvá)…"
nixos-install --root "$MNT" --flake "$MNT/etc/nixos#golem" --no-root-passwd \
  || die "Instalace selhala. Výpis výše ukazuje proč; po opravě stačí spustit instalaci znovu."

info "Nastavuji heslo…"
printf '%s:%s\n' "$USERNAME" "$PASS1" | nixos-enter --root "$MNT" -c chpasswd >/dev/null 2>&1 \
  || warn "Heslo se nepodařilo nastavit; po prvním startu ho nastav příkazem passwd."

echo
bold "✓ Hotovo! Golem OS je nainstalovaný."
echo "Restartuj počítač a vytáhni instalační USB."
echo "Po prvním přihlášení se na pozadí stáhne AI model ($TIER) – podle rychlosti"
echo "připojení to trvá pár minut až desítky minut. Stav zjistíš příkazem: golem --stav"
