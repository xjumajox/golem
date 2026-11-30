package main

import (
	"bufio"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

// Režim -okno: engine nesmí otevírat prohlížeč, musí vypsat adresu jako první řádek
// ("GOLEM_URL http://127.0.0.1:PORT/") a skončit, když okno aplikace zavře jeho vstup.
func TestEmbeddedMode(t *testing.T) {
	if _, err := exec.LookPath("go"); err != nil {
		t.Skip("go není k dispozici")
	}
	bin := filepath.Join(t.TempDir(), "tvurce")
	if runtime.GOOS == "windows" {
		bin += ".exe"
	}
	if out, err := exec.Command("go", "build", "-o", bin, ".").CombinedOutput(); err != nil {
		t.Fatalf("sestavení: %v\n%s", err, out)
	}

	cmd := exec.Command(bin, "-okno", "-port", "0")
	cmd.Env = append(os.Environ(), "GOLEM_MANIFEST=http://127.0.0.1:1/manifest.json")
	in, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	exited := make(chan error, 1)
	go func() { exited <- cmd.Wait() }()
	defer cmd.Process.Kill()

	lines := make(chan string, 1)
	go func() {
		if line, err := bufio.NewReader(out).ReadString('\n'); err == nil {
			lines <- strings.TrimSpace(line)
		}
	}()
	var first string
	select {
	case first = <-lines:
	case <-time.After(10 * time.Second):
		t.Fatal("engine nevypsal adresu")
	}
	if !strings.HasPrefix(first, "GOLEM_URL http://127.0.0.1:") {
		t.Fatalf("první řádek má být GOLEM_URL …, je %q", first)
	}
	url := strings.TrimPrefix(first, "GOLEM_URL ")
	resp, err := http.Get(url)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("stránka vrátila %d", resp.StatusCode)
	}

	in.Close() // okno aplikace skončilo
	select {
	case <-exited:
	case <-time.After(5 * time.Second):
		t.Fatal("engine po zavření vstupu neskončil")
	}
}
