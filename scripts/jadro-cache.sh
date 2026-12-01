#!/usr/bin/env bash
# Mezipaměť jádra linux-t2 (pro Macy s čipem T2) mezi běhy CI. Jeho kompilace trvá kolem dvou hodin
# a binárně ho nikde stáhnout nejde. Ukládá se jen samotné jádro (out, dev, modules) jako export
# nix-store; jeho závislosti jsou běžné balíčky z cache.nixos.org (seznam v zavislosti.txt).
#
#   scripts/jadro-cache.sh drv SYSTEM_NEBO_OBRAZ.drv   vypíše .drv jádra (nic, když v systému není)
#   scripts/jadro-cache.sh nacist JADRO.drv SLOŽKA     přenese jádro z mezipaměti do /nix/store
#   scripts/jadro-cache.sh ulozit JADRO.drv SLOŽKA     uloží sestavené jádro do mezipaměti
set -euo pipefail

case "${1:-}" in
  drv)
    nix-store -q --requisites "$2" | grep -E -- '-linux-t2-[0-9][0-9.]*\.drv$' | head -n 1 || true
    ;;
  nacist)
    drv=$2 dir=$3
    if [ ! -f "$dir/jadro.nar.zst" ] || [ ! -f "$dir/zavislosti.txt" ]; then
      echo "Mezipaměť jádra je prázdná, jádro se bude kompilovat."; exit 0
    fi
    # Závislosti jádra (běžné balíčky) z cache.nixos.org, samotné jádro z mezipaměti.
    mapfile -t refs < "$dir/zavislosti.txt"
    if [ ${#refs[@]} -gt 0 ]; then nix-store --realise "${refs[@]}" >/dev/null; fi
    zstd -dc "$dir/jadro.nar.zst" | nix-store --import >/dev/null
    echo "Jádro načteno z mezipaměti:"; nix-store -q --outputs "$drv"
    ;;
  ulozit)
    drv=$2 dir=$3
    mapfile -t outs < <(nix-store -q --outputs "$drv")
    for o in "${outs[@]}"; do
      if [ ! -e "$o" ]; then echo "Jádro není sestavené ($o), nic se neukládá."; exit 0; fi
    done
    mkdir -p "$dir"
    # Binární mezipaměť (nix copy --to file://) odmítne cestu, jejíž závislosti v ní nejsou,
    # proto export: jen výstupy jádra + seznam závislostí mimo ně (ty jsou na cache.nixos.org).
    nix-store -q --references "${outs[@]}" | sort -u | grep -v -x -F -f <(printf '%s\n' "${outs[@]}") \
      > "$dir/zavislosti.txt" || true
    nix-store --export "${outs[@]}" | zstd -q -T0 -10 -o "$dir/jadro.nar.zst"
    du -sh "$dir"
    ;;
  *)
    sed -n '2,10p' "$0" >&2
    exit 2
    ;;
esac
