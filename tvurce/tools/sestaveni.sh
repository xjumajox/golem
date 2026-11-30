#!/bin/sh
# Vypíše přepínače -ldflags s číslem sestavení: zkrácený commit a čas v UTC (viz version.go).
# Použití: ld="-s -w $(tools/sestaveni.sh)". Bez gitu (např. Nix) je commit „vyvoj“.
# Při SOURCE_DATE_EPOCH (opakovatelná sestavení) se čas bere z něj.
cd "$(dirname "$0")/.." || exit 1
commit=$(git rev-parse --short=7 HEAD 2>/dev/null) || commit=vyvoj
if [ "$commit" != vyvoj ] && ! git diff --quiet HEAD -- . 2>/dev/null; then
  commit="$commit-upraveno"
fi
if [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
  cas=$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ)
else
  cas=$(date -u +%Y-%m-%dT%H:%M:%SZ)
fi
echo "-X main.buildCommit=$commit -X main.buildTime=$cas"
