//go:build linux

package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// Napodobenina authopen: otevře soubor a pošle popisovač přes socket na stdout,
// stejně jako `authopen -stdoutpipe -o <příznaky> <soubor>`.
const fakeAuthopen = `#!/usr/bin/env python3
import array, os, socket, sys
a = sys.argv[1:]
assert a[0] == "-stdoutpipe" and a[1] == "-o", a
if os.environ.get("FAKE_AUTHOPEN_FAIL"):
    sys.stderr.write("Authorization denied\n")
    sys.exit(1)
fd = os.open(a[3], int(a[2]))
s = socket.socket(fileno=1)
s.sendmsg([b"\0"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd]))])
`

func fakeHelper(t *testing.T) string {
	t.Helper()
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 není k dispozici")
	}
	p := filepath.Join(t.TempDir(), "authopen")
	if err := os.WriteFile(p, []byte(fakeAuthopen), 0o755); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestOpenViaHelperPassesWritableFd(t *testing.T) {
	helper := fakeHelper(t)
	target := filepath.Join(t.TempDir(), "disk.img")
	if err := os.WriteFile(target, make([]byte, 8192), 0o600); err != nil {
		t.Fatal(err)
	}
	f, err := openViaHelper(helper, target, os.O_RDWR)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if _, err := f.WriteAt([]byte("GOLEM"), 4096); err != nil {
		t.Fatalf("zápis přes předaný popisovač: %v", err)
	}
	f.Sync()
	got := make([]byte, 5)
	if _, err := f.ReadAt(got, 4096); err != nil || string(got) != "GOLEM" {
		t.Fatalf("čtení zpět: %q %v", got, err)
	}
	onDisk, _ := os.ReadFile(target)
	if string(onDisk[4096:4101]) != "GOLEM" {
		t.Fatal("zápis se do souboru nedostal")
	}
}

func TestOpenViaHelperReadOnly(t *testing.T) {
	helper := fakeHelper(t)
	target := filepath.Join(t.TempDir(), "disk.img")
	os.WriteFile(target, []byte("abcdef"), 0o600)
	f, err := openViaHelper(helper, target, os.O_RDONLY)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if _, err := f.WriteAt([]byte("x"), 0); err == nil {
		t.Fatal("soubor otevřený jen pro čtení nesmí jít zapsat")
	}
}

func TestOpenViaHelperDeniedGivesReason(t *testing.T) {
	helper := fakeHelper(t)
	t.Setenv("FAKE_AUTHOPEN_FAIL", "1")
	_, err := openViaHelper(helper, "/neexistuje", os.O_RDWR)
	if err == nil {
		t.Fatal("odmítnutí pomocníka musí vrátit chybu")
	}
	if want := "Authorization denied"; !strings.Contains(err.Error(), want) {
		t.Fatalf("chyba má obsahovat důvod %q, je: %v", want, err)
	}
}

func TestDupFileIsIndependent(t *testing.T) {
	target := filepath.Join(t.TempDir(), "disk.img")
	if err := os.WriteFile(target, []byte("abcdef"), 0o600); err != nil {
		t.Fatal(err)
	}
	f, err := os.OpenFile(target, os.O_RDWR, 0)
	if err != nil {
		t.Fatal(err)
	}
	g, err := dupFile(f)
	if err != nil {
		t.Fatal(err)
	}
	f.Close() // zavření originálu nesmí zavřít kopii
	defer g.Close()
	got := make([]byte, 3)
	if _, err := g.ReadAt(got, 2); err != nil || string(got) != "cde" {
		t.Fatalf("čtení přes kopii: %q %v", got, err)
	}
}
