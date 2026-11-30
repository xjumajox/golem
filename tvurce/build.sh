#!/usr/bin/env bash
# Sestaví Golem Tvůrce pro Windows, macOS (Intel + Apple Silicon v jedné aplikaci) a Linux.
# Potřebuje jen Go. Výstup: $1 (výchozí ../dist/golem/stahnout)
set -euo pipefail
cd "$(dirname "$0")"
out=${1:-../dist/golem/stahnout}
verze=$(sed -n 's/^const appVersion = "\(.*\)"/\1/p' version.go)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$out"
export CGO_ENABLED=0 GOFLAGS=-trimpath
ld="-s -w $(tools/sestaveni.sh)"

echo "Golem Tvůrce $verze"
go build -o "$tmp/balic" ./tools/balic

echo "  Windows"
GOOS=windows GOARCH=amd64 go build -ldflags "$ld -H windowsgui" -o "$out/GolemTvurce-Windows.exe" .

echo "  Linux"
GOOS=linux GOARCH=amd64 go build -ldflags "$ld" -o "$out/golem-tvurce-linux" .

echo "  macOS (záložní verze, otevře stránku v prohlížeči; aplikace s oknem se staví na macOS: build-mac.sh)"
# Intel část se staví Go 1.22: je to poslední verze, jejíž binárky běží na macOS 10.15 Catalina
# (od Go 1.23 vyžadují macOS 11). Část pro Apple Silicon (macOS 11+) jde aktuálním Go.
# Go si potřebnou verzi samo stáhne (GOTOOLCHAIN), jde přepsat proměnnou GO_INTEL_MAC.
GOTOOLCHAIN=${GO_INTEL_MAC:-go1.22.12} GOOS=darwin GOARCH=amd64 go build -ldflags "$ld" -o "$tmp/mac-amd64" .
GOOS=darwin GOARCH=arm64 go build -ldflags "$ld" -o "$tmp/mac-arm64" .
app="$tmp/Golem Tvůrce.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
"$tmp/balic" fat "$app/Contents/MacOS/golem-tvurce" "$tmp/mac-amd64" "$tmp/mac-arm64"
sed "s/@VERZE@/$verze/g" Info.plist > "$app/Contents/Info.plist"
printf 'APPL????' > "$app/Contents/PkgInfo"
rm -f "$out/GolemTvurce-macOS.zip"
"$tmp/balic" zip "$out/GolemTvurce-macOS.zip" "$app"

ls -lh "$out"
