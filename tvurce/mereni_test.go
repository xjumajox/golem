package main

import (
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"encoding/hex"
	"math/rand"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// TestMereniZapisu změří rychlost zápisu a kontroly obrazu (spouští se jen s GOLEM_MERENI=1,
// např. GOLEM_MERENI=1 go test -run TestMereniZapisu -v). Data jsou zčásti stlačitelná jako skutečný obraz.
func TestMereniZapisu(t *testing.T) {
	if os.Getenv("GOLEM_MERENI") == "" {
		t.Skip("měření jen s GOLEM_MERENI=1")
	}
	dir := t.TempDir()
	const size = 1536 << 20
	img := filepath.Join(dir, "obraz.img.gz")
	f, _ := os.Create(img)
	gz, _ := gzip.NewWriterLevel(f, gzip.BestSpeed)
	h := sha256.New()
	rnd := rand.New(rand.NewSource(1))
	block := make([]byte, 1<<20)
	for i := 0; i < size>>20; i++ {
		if i%3 == 0 { // třetina náhodná (model), zbytek opakující se data a nuly
			rnd.Read(block)
		} else if i%3 == 1 {
			copy(block, bytes.Repeat([]byte("golem os nix store "), len(block)/19+1))
		} else {
			clear(block)
		}
		gz.Write(block)
		h.Write(block)
	}
	gz.Close()
	f.Close()
	disk := filepath.Join(dir, "disk.bin")
	df, _ := os.Create(disk)
	df.Truncate(size + 64<<20)
	df.Close()
	t.Setenv("GOLEM_TEST_DISK", disk)
	job := &Job{Image: img, Compression: "gzip", RawSize: size, RawSHA256: hex.EncodeToString(h.Sum(nil)),
		DiskID: "test", DiskSize: size + 64<<20, ProgressFile: filepath.Join(dir, "p.json")}
	start := time.Now()
	if err := runJob(job); err != nil {
		t.Fatal(err)
	}
	d := time.Since(start)
	t.Logf("zápis + kontrola %d MB: %.1f s (%.0f MB/s)", size>>20, d.Seconds(), float64(size>>20)/d.Seconds())
}
