#!/usr/bin/env bash
# Mezipaměť jádra linux-t2 (pro Macy s čipem T2) mezi běhy CI. Jeho kompilace trvá kolem dvou hodin
# a binárně ho nikde stáhnout nejde. Ukládá se jen samotné jádro (out, dev); jeho závislosti jsou
# běžné balíčky z cache.nixos.org.
#
#   scripts/jadro-cache.sh drv SYSTEM_NEBO_OBRAZ.drv   vypíše .drv jádra (nic, když v systému není)
#   scripts/jadro-cache.sh nacist JADRO.drv SLOŽKA     přenese jádro z mezipaměti do /nix/store
#   scripts/jadro-cache.sh ulozit JADRO.drv SLOŽKA     uloží sestavené jádro do mezipaměti
set -euo pipefail
nixc() { nix --extra-experimental-features 'nix-command flakes' "$@"; }

case "${1:-}" in
  drv)
    nix-store -q --requisites "$2" | grep -E -- '-linux-t2-[0-9][0-9.]*\.drv$' | head -n 1 || true
    ;;
  nacist)
    drv=$2 dir=$3
    if [ ! -d "$dir" ]; then echo "Mezipaměť jádra je prázdná, jádro se bude kompilovat."; exit 0; fi
    outs=$(nix-store -q --outputs "$drv")
    refs=()
    for o in $outs; do
      info="$dir/$(basename "$o" | cut -d- -f1).narinfo"
      if [ ! -f "$info" ]; then echo "V mezipaměti chybí $o, jádro se bude kompilovat."; exit 0; fi
      for r in $(sed -n 's/^References: //p' "$info"); do
        case " $outs " in *" /nix/store/$r "*) ;; *) refs+=("/nix/store/$r") ;; esac
      done
    done
    # Závislosti jádra (běžné balíčky) z cache.nixos.org, samotné jádro z mezipaměti.
    if [ ${#refs[@]} -gt 0 ]; then nix-store --realise "${refs[@]}" >/dev/null; fi
    # shellcheck disable=SC2086 # seznam cest
    nixc copy --no-recursive --no-check-sigs --from "file://$dir" $outs
    echo "Jádro načteno z mezipaměti:"; echo "$outs"
    ;;
  ulozit)
    drv=$2 dir=$3
    outs=$(nix-store -q --outputs "$drv")
    for o in $outs; do
      if [ ! -e "$o" ]; then echo "Jádro není sestavené ($o), nic se neukládá."; exit 0; fi
    done
    mkdir -p "$dir"
    # shellcheck disable=SC2086
    nixc copy --no-recursive --to "file://$dir?compression=zstd" $outs
    du -sh "$dir"
    ;;
  *)
    sed -n '2,10p' "$0" >&2
    exit 2
    ;;
esac
