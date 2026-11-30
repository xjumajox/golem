//go:build !windows

package main

// openWindow: vlastní okno aplikace je zatím jen na Windows (na macOS je nativní obálka
// v tvurce/mac, která engine spouští sama). Jinde se stránka otevře v prohlížeči.
func openWindow(url string, srv *server, selfTestFile string) bool { return false }
