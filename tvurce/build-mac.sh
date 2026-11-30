#!/usr/bin/env bash
# Sestaví nativní aplikaci „Golem Tvůrce“ pro macOS: okno aplikace (Swift + WKWebView)
# a vedle něj engine (Go). Jde to jen na macOS (Swift, codesign, iconutil), v CI na macOS runneru.
#
#   tvurce/build-mac.sh [výstupní složka]      # výchozí ../dist/golem/stahnout
#   GOLEM_SELFTEST=1 tvurce/build-mac.sh …     # po sestavení aplikaci spustí a zkontroluje
#
# Výstup: GolemTvurce-macOS.zip (universal: Intel od macOS 10.15, Apple Silicon od macOS 11).
# Aplikace je podepsaná ad-hoc (bez certifikátu). S Developer ID jde přidat skutečný podpis.
set -euo pipefail

[ "$(uname -s)" = Darwin ] || { echo "Tohle jde jen na macOS (potřebuje Swift a codesign)." >&2; exit 1; }
cd "$(dirname "$0")"
out=${1:-../dist/golem/stahnout}
mkdir -p "$out"
out=$(cd "$out" && pwd)
verze=$(sed -n 's/^const appVersion = "\(.*\)"/\1/p' version.go)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export CGO_ENABLED=0 GOFLAGS=-trimpath
ld="-s -w $(tools/sestaveni.sh)"
go_intel=${GO_INTEL_MAC:-go1.22.12}

echo "Golem Tvůrce $verze pro macOS"

echo "  engine (Go): Intel ($go_intel) + Apple Silicon"
# Intel část Go 1.22: poslední verze, jejíž binárky běží na macOS 10.15 Catalina.
GOTOOLCHAIN=$go_intel GOOS=darwin GOARCH=amd64 go build -ldflags "$ld" -o "$tmp/engine-x86_64" .
GOOS=darwin GOARCH=arm64 go build -ldflags "$ld" -o "$tmp/engine-arm64" .
lipo -create -output "$tmp/engine" "$tmp/engine-x86_64" "$tmp/engine-arm64"

echo "  okno (Swift)"
swiftc -O -target x86_64-apple-macos10.15 -o "$tmp/okno-x86_64" mac/main.swift -framework Cocoa -framework WebKit
swiftc -O -target arm64-apple-macos11.0 -o "$tmp/okno-arm64" mac/main.swift -framework Cocoa -framework WebKit
lipo -create -output "$tmp/okno" "$tmp/okno-x86_64" "$tmp/okno-arm64"

echo "  kontrola minimální verze macOS"
python3 tools/minos.py "$tmp/engine" --max x86_64=10.15 --max arm64=11.0
python3 tools/minos.py "$tmp/okno" --max x86_64=10.15 --max arm64=11.0

app="$tmp/Golem Tvůrce.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$tmp/okno" "$app/Contents/MacOS/GolemTvurce"
cp "$tmp/engine" "$app/Contents/MacOS/golem-tvurce"
sed "s/@VERZE@/$verze/g" mac/Info.plist > "$app/Contents/Info.plist"
printf 'APPL????' > "$app/Contents/PkgInfo"

echo "  ikona"
iconset="$tmp/AppIcon.iconset"
mkdir "$iconset"
for s in 16 32 128 256 512; do
  sips -z "$s" "$s" mac/ikona.png --out "$iconset/icon_${s}x${s}.png" >/dev/null
  sips -z "$((s * 2))" "$((s * 2))" mac/ikona.png --out "$iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o "$app/Contents/Resources/AppIcon.icns"

echo "  podpis (ad-hoc)"
codesign --force --sign - "$app/Contents/MacOS/golem-tvurce"
codesign --force --sign - "$app/Contents/MacOS/GolemTvurce"
codesign --force --sign - "$app"
codesign --verify --strict --verbose=2 "$app"

if [ -n "${GOLEM_SELFTEST:-}" ]; then
  echo "  kontrola spuštěním (--self-test)"
  log="$tmp/selftest.log"
  if ! "$app/Contents/MacOS/GolemTvurce" --self-test >"$log" 2>&1; then
    cat "$log"
    echo "Kontrola spuštěním selhala." >&2
    exit 1
  fi
  cat "$log"
  grep -q "^SELFTEST OK" "$log" || { echo "Kontrola spuštěním nevypsala SELFTEST OK." >&2; exit 1; }
fi

rm -f "$out/GolemTvurce-macOS.zip"
ditto -c -k --keepParent "$app" "$out/GolemTvurce-macOS.zip"
ls -lh "$out/GolemTvurce-macOS.zip"
