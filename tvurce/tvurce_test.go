package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func sum(b []byte) string { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }

// fakeImage vytvoří „obraz disku“ s výplní pro první start uprostřed.
func fakeImage(t *testing.T) (raw []byte, gz []byte) {
	raw = make([]byte, 3<<20)
	for i := range raw {
		raw[i] = byte(i * 7 % 251)
	}
	copy(raw[1<<20+8*4096:], placeholderBlock())
	var buf bytes.Buffer
	w := gzip.NewWriter(&buf)
	w.Write(raw)
	w.Close()
	return raw, buf.Bytes()
}

// serveImage rozdělí obraz na části a servíruje je s podporou Range.
// failAfter > 0: první požadavek na každou část se uprostřed přeruší.
func serveImage(t *testing.T, gz []byte, rawSize int64, rawSum string, parts int, interrupt bool) (*httptest.Server, *int32) {
	var hits int32
	size := len(gz) / parts
	var ps []Part
	chunks := map[string][]byte{}
	for i := 0; i < parts; i++ {
		end := (i + 1) * size
		if i == parts-1 {
			end = len(gz)
		}
		c := gz[i*size : end]
		name := fmt.Sprintf("obraz/golem.img.gz.%03d", i)
		chunks["/"+name] = c
		ps = append(ps, Part{URL: name, Size: int64(len(c)), SHA256: sum(c)})
	}
	man := Manifest{Version: "9.9.9", Date: "2026-11-30", MinDiskSize: 4 << 20,
		Image: Image{Name: "golem.img.gz", Compression: "gzip", Size: int64(len(gz)), SHA256: sum(gz),
			RawSize: rawSize, RawSHA256: rawSum, Parts: ps}}
	manJSON, _ := json.Marshal(man)
	seen := map[string]bool{}
	var seenMu sync.Mutex
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&hits, 1)
		if r.URL.Path == "/golem/manifest.json" {
			w.Write(manJSON)
			return
		}
		c, ok := chunks[strings.TrimPrefix(r.URL.Path, "/golem")]
		if !ok {
			http.NotFound(w, r)
			return
		}
		seenMu.Lock()
		first := !seen[r.URL.Path]
		seen[r.URL.Path] = true
		seenMu.Unlock()
		if interrupt && first {
			w.Header().Set("Content-Length", fmt.Sprint(len(c)))
			w.WriteHeader(200)
			w.Write(c[:len(c)/3])
			if hj, ok := w.(http.Hijacker); ok {
				conn, _, _ := hj.Hijack()
				conn.Close()
			}
			return
		}
		http.ServeContent(w, r, "x", time.Time{}, bytes.NewReader(c))
	}))
	return srv, &hits
}

func TestDownloadResumeAndVerify(t *testing.T) {
	t.Setenv("GOLEM_CACHE", t.TempDir())
	raw, gz := fakeImage(t)
	srv, _ := serveImage(t, gz, int64(len(raw)), sum(raw), 3, true)
	defer srv.Close()
	m, err := fetchManifest(srv.URL + "/golem/manifest.json")
	if err != nil {
		t.Fatal(err)
	}
	path, err := download(context.Background(), m, func(done, total int64) {})
	if err != nil {
		t.Fatal(err)
	}
	got, _ := os.ReadFile(path)
	if !bytes.Equal(got, gz) {
		t.Fatal("stažený obraz nesouhlasí")
	}
	// Druhé spuštění už nestahuje.
	srv.Close()
	if _, err := download(context.Background(), m, func(done, total int64) {}); err != nil {
		t.Fatal("uložený obraz se měl použít bez stahování:", err)
	}
}

func TestManifestValidation(t *testing.T) {
	m := &Manifest{Version: "1", Image: Image{Name: "x", Compression: "gzip", Size: 10, RawSize: 4096,
		Parts: []Part{{URL: "a", Size: 9, SHA256: strings.Repeat("0", 64)}}}}
	if m.validate() == nil {
		t.Fatal("nesedící součet velikostí měl selhat")
	}
	m.Image.Parts[0].Size = 10
	if err := m.validate(); err != nil {
		t.Fatal(err)
	}
}

func TestWriteImageToFileDisk(t *testing.T) {
	dir := t.TempDir()
	raw, gz := fakeImage(t)
	img := filepath.Join(dir, "obraz.img.gz")
	os.WriteFile(img, gz, 0o644)
	disk := filepath.Join(dir, "disk.bin")
	os.WriteFile(disk, bytes.Repeat([]byte{0xAA}, 8<<20), 0o644)
	t.Setenv("GOLEM_TEST_DISK", disk)
	setup := filepath.Join(dir, "setup.json")
	js, _ := json.Marshal(Setup{User: "petr", FullName: "Petr Novák", PwHash: sha512Crypt("tajne", "abcdefgh")})
	os.WriteFile(setup, js, 0o600)
	job := &Job{Image: img, Compression: "gzip", RawSize: int64(len(raw)), RawSHA256: sum(raw),
		DiskID: "test", DiskSize: 8 << 20, SetupFile: setup, ProgressFile: filepath.Join(dir, "p.json")}
	if err := runJob(job); err != nil {
		t.Fatal(err)
	}
	out, _ := os.ReadFile(disk)
	off := 1<<20 + 8*4096
	block := out[off : off+4096]
	if !bytes.HasPrefix(block, []byte(`{"uzivatel":"petr","jmeno":"Petr Novák","heslo_hash":"$6$abcdefgh$`)) {
		t.Fatalf("uživatel nebyl vepsán: %q", block[:80])
	}
	if len(bytes.TrimRight(block, " ")) > 300 {
		t.Fatal("blok má být doplněný mezerami")
	}
	// Mimo výplň musí data přesně odpovídat obrazu.
	if !bytes.Equal(out[:off], raw[:off]) || !bytes.Equal(out[off+4096:len(raw)], raw[off+4096:]) {
		t.Fatal("zapsaná data nesouhlasí s obrazem")
	}
	var p Progress
	b, _ := os.ReadFile(job.ProgressFile)
	json.Unmarshal(b, &p)
	if p.Phase != "hotovo" || !p.Finished {
		t.Fatalf("průběh: %+v", p)
	}
	if _, err := os.Stat(setup); !os.IsNotExist(err) {
		t.Fatal("soubor s otiskem hesla se měl smazat")
	}
}

func TestWriteRejectsChangedDisk(t *testing.T) {
	dir := t.TempDir()
	disk := filepath.Join(dir, "disk.bin")
	os.WriteFile(disk, make([]byte, 8<<20), 0o644)
	t.Setenv("GOLEM_TEST_DISK", disk)
	job := &Job{Image: "x", Compression: "gzip", RawSize: 4096, DiskID: "test", DiskSize: 123, ProgressFile: filepath.Join(dir, "p.json")}
	if err := runJob(job); err == nil || !strings.Contains(err.Error(), "změnil") {
		t.Fatalf("čekal jsem odmítnutí změněného disku, je: %v", err)
	}
}

func TestPlist(t *testing.T) {
	x := `<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>
	<key>WholeDisks</key><array><string>disk0</string><string>disk4</string></array>
	<key>Size</key><integer>500107862016</integer><key>Internal</key><false/><key>BusProtocol</key><string>USB</string>
	</dict></plist>`
	v, err := parsePlist(strings.NewReader(x))
	if err != nil {
		t.Fatal(err)
	}
	m := v.(map[string]any)
	if plistInt(m, "Size") != 500107862016 || plistBool(m, "Internal") || plistString(m, "BusProtocol") != "USB" {
		t.Fatalf("%v", m)
	}
	if len(m["WholeDisks"].([]any)) != 2 {
		t.Fatal("pole disků")
	}
}

// Celá cesta přes API: stažení, ověření, „zápis“ na soubor jako disk, kontrola.
func TestServerEndToEnd(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("test zápisu přes API potřebuje běžet jako root (bez pkexec)")
	}
	dir := t.TempDir()
	t.Setenv("GOLEM_CACHE", filepath.Join(dir, "cache"))
	raw, gz := fakeImage(t)
	img, _ := serveImage(t, gz, int64(len(raw)), sum(raw), 2, false)
	defer img.Close()
	disk := filepath.Join(dir, "disk.bin")
	os.WriteFile(disk, make([]byte, 8<<20), 0o644)
	t.Setenv("GOLEM_TEST_DISK", disk)

	s := newServer(img.URL + "/golem/manifest.json")
	ui := httptest.NewServer(s.routes())
	defer ui.Close()
	base := strings.Replace(ui.URL, "127.0.0.1", "127.0.0.1", 1)
	call := func(method, path string, body any, token string) (int, map[string]any) {
		var rd *bytes.Reader
		if body != nil {
			b, _ := json.Marshal(body)
			rd = bytes.NewReader(b)
		} else {
			rd = bytes.NewReader(nil)
		}
		req, _ := http.NewRequest(method, base+path, rd)
		req.Header.Set("X-Golem-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var out map[string]any
		json.NewDecoder(resp.Body).Decode(&out)
		return resp.StatusCode, out
	}
	if code, _ := call("GET", "/api/stav", nil, "spatny"); code != 403 {
		t.Fatalf("bez tokenu má být 403, je %d", code)
	}
	for i := 0; i < 50; i++ {
		_, st := call("GET", "/api/stav", nil, s.token)
		if st["manifest"] != nil {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	code, out := call("POST", "/api/vytvorit", map[string]any{"disk": "test", "velikost": 8 << 20,
		"jmeno": "Jana Dvořáková", "uzivatel": "jana", "heslo": "heslo123"}, s.token)
	if code != 202 {
		t.Fatalf("vytvořit: %d %v", code, out)
	}
	deadline := time.Now().Add(20 * time.Second)
	for {
		_, pr := call("GET", "/api/prubeh", nil, s.token)
		p := pr["prubeh"].(map[string]any)
		if p["faze"] == "hotovo" && p["konec"] == true {
			break
		}
		if p["faze"] == "chyba" {
			t.Fatalf("chyba: %v", p["chyba"])
		}
		if time.Now().After(deadline) {
			t.Fatalf("nedokončeno: %v", p)
		}
		time.Sleep(100 * time.Millisecond)
	}
	out2, _ := os.ReadFile(disk)
	if !bytes.Contains(out2[:len(raw)], []byte(`"uzivatel":"jana"`)) {
		t.Fatal("uživatel v obrazu chybí")
	}
	if bytes.Contains(out2, []byte("heslo123")) {
		t.Fatal("heslo v čitelné podobě nesmí být na disku")
	}
}

func TestSetupBlockAutologin(t *testing.T) {
	b, err := setupBlock(&Setup{User: "petr", FullName: "Petr", PwHash: "$6$abcdefgh$x"})
	if err != nil || len(b) != blockSize {
		t.Fatalf("blok: %v %d", err, len(b))
	}
	if bytes.Contains(b, []byte("autologin")) {
		t.Fatal("bez zapnutí se pole autologin nemá posílat")
	}
	b, _ = setupBlock(&Setup{User: "petr", FullName: "Petr", PwHash: "$6$abcdefgh$x", Autologin: true})
	if !bytes.Contains(b, []byte(`"autologin":true`)) || len(b) != blockSize {
		t.Fatalf("autologin chybí v bloku: %q", b[:120])
	}
}

func TestWithBootMenu(t *testing.T) {
	got := withBootMenu("timeout 0\ndefault nixos-x.conf\neditor 0\n", 4)
	if got != "timeout 4\ndefault nixos-x.conf\neditor 0\n" {
		t.Fatalf("nahrazení: %q", got)
	}
	got = withBootMenu("default x.conf\n", 4)
	if got != "timeout 4\ndefault x.conf\n" {
		t.Fatalf("doplnění: %q", got)
	}
}

// Navázání: hotové části se znovu nestahují a rozpracovaná pokračuje od uloženého místa (i ze stavu starší verze).
func TestDownloadResumesFromState(t *testing.T) {
	for _, oldFormat := range []bool{false, true} {
		t.Run(fmt.Sprint("stary_format=", oldFormat), func(t *testing.T) {
			t.Setenv("GOLEM_CACHE", t.TempDir())
			raw, gz := fakeImage(t)
			srv, _ := serveImage(t, gz, int64(len(raw)), sum(raw), 3, false)
			defer srv.Close()
			m, err := fetchManifest(srv.URL + "/golem/manifest.json")
			if err != nil {
				t.Fatal(err)
			}
			dst := imagePath(m)
			os.MkdirAll(filepath.Dir(dst), 0o755)
			p0 := m.Image.Parts[0].Size
			half := m.Image.Parts[1].Size / 2
			os.WriteFile(dst+".stahuji", gz[:p0+half], 0o644)
			if oldFormat {
				os.WriteFile(dst+".overene-casti", []byte("1"), 0o644)
			} else {
				st, _ := json.Marshal(dlState{Image: m.Image.SHA256, Done: []bool{true, false, false}, Written: []int64{p0, half, 0}})
				os.WriteFile(dst+".stav", st, 0o644)
			}
			var served int64
			counting := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				rec := httptest.NewRecorder()
				srv.Config.Handler.ServeHTTP(rec, r)
				for k, v := range rec.Header() {
					w.Header()[k] = v
				}
				w.WriteHeader(rec.Code)
				if !strings.HasSuffix(r.URL.Path, "manifest.json") {
					atomic.AddInt64(&served, int64(rec.Body.Len()))
				}
				w.Write(rec.Body.Bytes())
			}))
			defer counting.Close()
			m2, err := fetchManifest(counting.URL + "/golem/manifest.json")
			if err != nil {
				t.Fatal(err)
			}
			path, err := download(context.Background(), m2, func(done, total int64) {})
			if err != nil {
				t.Fatal(err)
			}
			got, _ := os.ReadFile(path)
			if !bytes.Equal(got, gz) {
				t.Fatal("stažený obraz nesouhlasí")
			}
			if want := int64(len(gz)) - p0 - half; served != want {
				t.Fatalf("staženo %d B, mělo se dostáhnout jen %d B", served, want)
			}
		})
	}
}
