package main

import (
	"bytes"
	"os"
	"testing"
	"unicode/utf16"
)

// Prostředky Windows (ikona, verze) jsou v repozitáři jako hotový rsrc_windows_amd64.syso.
// Když se změní verze aplikace a .syso se nepřegeneruje, ve vlastnostech souboru by zůstala stará.
func TestWindowsResourcesMatchVersion(t *testing.T) {
	syso, err := os.ReadFile("rsrc_windows_amd64.syso")
	if err != nil {
		t.Fatal(err)
	}
	var want []byte
	for _, c := range utf16.Encode([]rune(appVersion)) {
		want = append(want, byte(c), byte(c>>8))
	}
	want = append(want, 0, 0)
	if !bytes.Contains(syso, want) {
		t.Fatalf("v rsrc_windows_amd64.syso chybí verze %s – spusť tools/winres.sh a výsledek commitni", appVersion)
	}
}
