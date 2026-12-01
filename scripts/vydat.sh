#!/usr/bin/env bash
# Připraví složku dist/golem/ k nahrání na https://golem.bein.cz/ (stará adresa bein.cz/golem/ na ni přesměrovává)
#
#   scripts/vydat.sh                 # sestaví obraz přes Nix (Linux, ideálně s KVM)
#   OBRAZ=cesta.img scripts/vydat.sh # použije už sestavený obraz
#
# Proměnné: VELIKOST_CASTI (výchozí 1000M – kvůli limitům webhostingu),
#           VERZE (výchozí z tvurce/version.go), ZPRAVA (text pro uživatele v aplikaci),
#           OBRAZ_DRV (.drv obrazu; uloží se do manifestu, workflow podle něj pozná, že se obraz nezměnil)
set -euo pipefail
cd "$(dirname "$0")/.."
koren=$PWD
dist=$koren/dist/golem
verze=${VERZE:-$(sed -n 's/^const appVersion = "\(.*\)"/\1/p' tvurce/version.go)}
velikost_casti=${VELIKOST_CASTI:-1000M}

if [ -z "${OBRAZ:-}" ]; then
  echo "» Sestavuji obraz přenosné verze (první sestavení trvá dlouho – mimo jiné jádro pro Macy s T2)…"
  nix build .#portable --out-link result-portable --print-build-logs
  OBRAZ=$(echo "$koren"/result-portable/*.img)
fi
[ -f "$OBRAZ" ] || { echo "Obraz $OBRAZ neexistuje" >&2; exit 1; }

rm -rf "$dist"
mkdir -p "$dist/obraz" "$dist/stahnout"

nazev="golem-os-$verze-x86_64.img.gz"
echo "» Komprimuji $(du -h "$OBRAZ" | cut -f1) obraz…"
raw_size=$(stat -c %s "$OBRAZ")
raw_sha=$(sha256sum "$OBRAZ" | cut -d' ' -f1)
if command -v pigz >/dev/null; then gz="pigz -9"; else gz="gzip -9"; fi
$gz -c "$OBRAZ" > "$dist/obraz/$nazev"
gz_size=$(stat -c %s "$dist/obraz/$nazev")
gz_sha=$(sha256sum "$dist/obraz/$nazev" | cut -d' ' -f1)

echo "» Dělím na části po $velikost_casti…"
( cd "$dist/obraz" && split -d -a 3 -b "$velikost_casti" "$nazev" "$nazev." && rm "$nazev" )

echo "» Píšu manifest.json…"
python3 - "$dist" "$nazev" "$verze" "$gz_size" "$gz_sha" "$raw_size" "$raw_sha" "${ZPRAVA:-}" <<'PY'
import hashlib, json, os, sys, datetime
dist, name, ver, gz_size, gz_sha, raw_size, raw_sha, msg = sys.argv[1:]
parts = []
for f in sorted(os.listdir(os.path.join(dist, "obraz"))):
    p = os.path.join(dist, "obraz", f)
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    parts.append({"url": f"obraz/{f}", "velikost": os.path.getsize(p), "sha256": h.hexdigest()})
raw = int(raw_size)
manifest = {
    "verze": ver,
    "datum": datetime.date.today().isoformat(),
    "obraz": {
        "nazev": name, "komprese": "gzip",
        "velikost": int(gz_size), "sha256": gz_sha,
        "rozbalena_velikost": raw, "rozbaleny_sha256": raw_sha,
        "casti": parts,
        # Z čeho je obraz sestavený (cesta .drv). Stejná hodnota = stejný obraz, nic se nepřestavuje.
        **({"drv": os.environ["OBRAZ_DRV"]} if os.environ.get("OBRAZ_DRV") else {}),
    },
    # obraz + místo pro jazykový model a data
    "minimalni_velikost_disku": max(64_000_000_000, raw + 16_000_000_000),
    "min_verze_aplikace": ver,
    "zprava": msg,
}
assert sum(p["velikost"] for p in parts) == int(gz_size)
with open(os.path.join(dist, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
print(f"  {len(parts)} částí, {int(gz_size)/1e9:.2f} GB ke stažení, {raw/1e9:.2f} GB rozbaleno")
PY

echo "» Sestavuji Golem Tvůrce…"
tvurce/build.sh "$dist/stahnout"

echo "» Kopíruji web…"
cp -r web/. "$dist/"
# Odkazy na CSS a JS dostanou číslo sestavení (server drží soubory v mezipaměti několik hodin).
python3 scripts/oznacit-web.py "$dist" "$(git rev-parse HEAD 2>/dev/null | cut -c1-7 | grep . || date +%s)"

cat <<EOT

Hotovo. Obsah složky dist/golem/ (ne samotnou složku) nahraj tak, aby byl vidět na https://golem.bein.cz/:
$(cd "$dist" && find . -type f | sort | sed 's/^\./  golem/')

Tip: nejdřív nahraj obraz a stahnout/, až nakonec manifest.json – aplikace tak nikdy
neuvidí manifest, ke kterému by ještě chyběla data.
EOT
