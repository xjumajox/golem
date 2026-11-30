package main

import (
	"bytes"
	"debug/pe"
	"os"
	"testing"
)

// Vygenerovaný objekt musí jít přečíst jako COFF a mít obě sekce, jaké od něj čeká linker Go:
// .rsrc$01 (strom prostředků, na každý datový záznam jedna relokace) a .rsrc$02 (data).
func TestBuildCOFFLayout(t *testing.T) {
	ico, err := os.ReadFile("../../win/ikona.ico")
	if err != nil {
		t.Fatal(err)
	}
	res, err := buildResources(ico, "1.2.3")
	if err != nil {
		t.Fatal(err)
	}
	obj := buildCOFF(res)

	f, err := pe.NewFile(bytes.NewReader(obj))
	if err != nil {
		t.Fatalf("objekt není platný COFF: %v", err)
	}
	if f.Machine != pe.IMAGE_FILE_MACHINE_AMD64 {
		t.Fatalf("očekáván amd64, je 0x%x", f.Machine)
	}
	if len(f.Sections) != 2 || f.Sections[0].Name != ".rsrc$01" || f.Sections[1].Name != ".rsrc$02" {
		t.Fatalf("špatné sekce: %v", f.Sections)
	}
	if got := len(f.Sections[0].Relocs); got != len(res) {
		t.Fatalf("relokací má být tolik, kolik prostředků (%d), je %d", len(res), got)
	}
	for _, r := range f.Sections[0].Relocs {
		if r.Type != 3 { // IMAGE_REL_AMD64_ADDR32NB
			t.Fatalf("relokace má být ADDR32NB, je %d", r.Type)
		}
		if int(r.SymbolTableIndex) >= len(f.COFFSymbols) {
			t.Fatalf("relokace ukazuje mimo tabulku symbolů")
		}
	}
	data, _ := f.Sections[1].Data()
	if len(data)%4 != 0 {
		t.Fatalf("data prostředků mají být zarovnaná na 4 bajty, mají %d", len(data))
	}
}

func TestVersionInfoShape(t *testing.T) {
	vi, err := versionInfo("0.2.0")
	if err != nil {
		t.Fatal(err)
	}
	if int(vi[0])|int(vi[1])<<8 != len(vi) {
		t.Fatalf("wLength (%d) musí odpovídat velikosti struktury (%d)", int(vi[0])|int(vi[1])<<8, len(vi))
	}
	if got := versionQuad("0.2.0"); got != "0.2.0.0" {
		t.Fatalf("versionQuad: %q", got)
	}
}
