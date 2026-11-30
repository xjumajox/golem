package main

const appVersion = "0.2.0"

// Doplňuje sestavení přes -ldflags "-X main.buildCommit=… -X main.buildTime=…" (tools/sestaveni.sh):
// zkrácený commit a čas sestavení v UTC (ISO 8601). Bez nich zůstanou výchozí hodnoty.
var (
	buildCommit = "vyvoj"
	buildTime   = ""
)
