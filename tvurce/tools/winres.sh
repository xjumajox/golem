#!/usr/bin/env bash
# Vygeneruje rsrc_windows_amd64.syso (ikona, manifest, informace o verzi) pro Golem Tvůrce na Windows.
# Spusť, když se změní ikona (win/ikona.ico) nebo verze (version.go), a výsledek commitni –
# sestavení pak nepotřebuje žádný další nástroj ani síť. Používá jen vlastní generátor tools/winres.
set -euo pipefail
cd "$(dirname "$0")/.."
verze=$(sed -n 's/^const appVersion = "\(.*\)"/\1/p' version.go)
go run ./tools/winres -ico win/ikona.ico -version "$verze" -out rsrc_windows_amd64.syso
