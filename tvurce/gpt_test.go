package main

import (
	"bytes"
	"compress/gzip"
	"encoding/binary"
	"hash/crc32"
	"os"
	"path/filepath"
	"testing"
)

func gzipNewWriter(b *bytes.Buffer) *gzip.Writer { return gzip.NewWriter(b) }

// testGPT postaví malý obraz: ochranný MBR + GPT se dvěma oddíly, záložní tabulka na konci obrazu.
func testGPT(imageSectors int64) []byte {
	le := binary.LittleEndian
	img := make([]byte, 34*gptSector)
	img[510], img[511] = 0x55, 0xAA
	img[446+4] = 0xEE
	le.PutUint32(img[446+8:], 1)
	le.PutUint32(img[446+12:], uint32(imageSectors-1))
	ents := img[2*gptSector : 2*gptSector+128*128]
	esp := []byte{0x28, 0x73, 0x2a, 0xc1, 0x1f, 0xf8, 0xd2, 0x11, 0xba, 0x4b, 0x00, 0xa0, 0xc9, 0x3e, 0xc9, 0x3b}
	copy(ents[0:16], esp)
	le.PutUint64(ents[32:], 2048)
	le.PutUint64(ents[40:], 4095)
	copy(ents[128:144], []byte{1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16})
	le.PutUint64(ents[128+32:], 4096)
	le.PutUint64(ents[128+40:], uint64(imageSectors-34))
	h := img[gptSector : 2*gptSector]
	copy(h, "EFI PART")
	le.PutUint32(h[8:], 0x00010000)
	le.PutUint32(h[12:], 92)
	le.PutUint64(h[24:], 1)
	le.PutUint64(h[32:], uint64(imageSectors-1))
	le.PutUint64(h[40:], 34)
	le.PutUint64(h[48:], uint64(imageSectors-34))
	copy(h[56:72], "diskguid-0123456")
	le.PutUint64(h[72:], 2)
	le.PutUint32(h[80:], 128)
	le.PutUint32(h[84:], 128)
	le.PutUint32(h[88:], crc32.ChecksumIEEE(ents))
	c := append([]byte{}, h[:92]...)
	le.PutUint32(c[16:], 0)
	le.PutUint32(h[16:], crc32.ChecksumIEEE(c))
	return img
}

func hdrCRCOk(h []byte) bool {
	c := append([]byte{}, h[:92]...)
	binary.LittleEndian.PutUint32(c[16:], 0)
	return crc32.ChecksumIEEE(c) == binary.LittleEndian.Uint32(h[16:20])
}

func TestFixGPTMovesBackupToDiskEnd(t *testing.T) {
	le := binary.LittleEndian
	const imageSectors = 100000
	img := testGPT(imageSectors)
	diskSize := int64(5000000) * gptSector // mnohem větší disk
	backup, off, err := fixGPT(img, diskSize)
	if err != nil || backup == nil {
		t.Fatalf("očekávána záložní tabulka: %v %v", backup, err)
	}
	last := diskSize/gptSector - 1
	h := img[gptSector : 2*gptSector]
	if !hdrCRCOk(h) || le.Uint64(h[32:40]) != uint64(last) || le.Uint64(h[48:56]) != uint64(last-33) {
		t.Fatalf("hlavní hlavička: crc=%v alt=%d lastUsable=%d", hdrCRCOk(h), le.Uint64(h[32:40]), le.Uint64(h[48:56]))
	}
	if off != (last-32)*gptSector || int64(len(backup)) != 33*gptSector {
		t.Fatalf("záloha: off=%d len=%d", off, len(backup))
	}
	bh := backup[32*gptSector:]
	if !hdrCRCOk(bh) || le.Uint64(bh[24:32]) != uint64(last) || le.Uint64(bh[32:40]) != 1 || le.Uint64(bh[72:80]) != uint64(last-32) {
		t.Fatal("záložní hlavička nesedí")
	}
	if le.Uint32(bh[88:92]) != crc32.ChecksumIEEE(backup[:128*128]) || !bytes.Equal(backup[:128*128], img[2*gptSector:2*gptSector+128*128]) {
		t.Fatal("pole oddílů v záloze se liší od hlavního")
	}
	if got := le.Uint32(img[446+12:]); got != uint32(last) {
		t.Fatalf("ochranný MBR pokrývá %d sektorů, má %d", got, last)
	}
}

func TestFixGPTNoopCases(t *testing.T) {
	// Disk přesně velikosti obrazu: záloha už je na konci.
	img := testGPT(100000)
	before := append([]byte{}, img...)
	if b, _, err := fixGPT(img, 100000*gptSector); b != nil || err != nil || !bytes.Equal(img, before) {
		t.Fatal("záloha je na konci, nic se nemá měnit")
	}
	// Špatný kontrolní součet hlavičky: nesahat.
	img = testGPT(100000)
	img[gptSector+60] ^= 0xFF
	before = append([]byte{}, img...)
	if b, _, err := fixGPT(img, 5000000*gptSector); b != nil || err != nil || !bytes.Equal(img, before) {
		t.Fatal("vadná tabulka se nemá upravovat")
	}
	// Není GPT (třeba zkušební obraz).
	junk := bytes.Repeat([]byte{7}, 40*gptSector)
	if b, _, err := fixGPT(junk, 5000000*gptSector); b != nil || err != nil {
		t.Fatal("jiná data se nemají upravovat")
	}
	// Disk menší než tabulka v obrazu.
	if _, _, err := fixGPT(testGPT(100000), 90000*gptSector); err == nil {
		t.Fatal("příliš malý disk má vrátit chybu")
	}
}

func TestWriteImageFixesGPTOnLargerDisk(t *testing.T) {
	le := binary.LittleEndian
	dir := t.TempDir()
	const imageSectors = 20480 // 10 MiB
	raw := make([]byte, imageSectors*gptSector)
	copy(raw, testGPT(imageSectors))
	var gz bytes.Buffer
	zw := gzipNewWriter(&gz)
	zw.Write(raw)
	zw.Close()
	img := filepath.Join(dir, "obraz.img.gz")
	os.WriteFile(img, gz.Bytes(), 0o644)
	const diskSize = 32 << 20
	disk := filepath.Join(dir, "disk.bin")
	os.WriteFile(disk, bytes.Repeat([]byte{0xAA}, diskSize), 0o644)
	t.Setenv("GOLEM_TEST_DISK", disk)
	job := &Job{Image: img, Compression: "gzip", RawSize: int64(len(raw)), RawSHA256: sum(raw),
		DiskID: "test", DiskSize: diskSize, ProgressFile: filepath.Join(dir, "p.json")}
	if err := runJob(job); err != nil {
		t.Fatal(err)
	}
	out, _ := os.ReadFile(disk)
	last := int64(diskSize/gptSector - 1)
	h := out[gptSector : 2*gptSector]
	if !hdrCRCOk(h) || int64(le.Uint64(h[32:40])) != last {
		t.Fatalf("hlavní hlavička nesměřuje na konec disku (alt=%d, má být %d)", le.Uint64(h[32:40]), last)
	}
	bh := out[last*gptSector : (last+1)*gptSector]
	if string(bh[:8]) != "EFI PART" || !hdrCRCOk(bh) || int64(le.Uint64(bh[24:32])) != last || le.Uint64(bh[32:40]) != 1 {
		t.Fatal("na konci disku chybí platná záložní hlavička")
	}
	ents := out[2*gptSector : 2*gptSector+128*128]
	bents := out[(last-32)*gptSector : (last-32)*gptSector+128*128]
	if !bytes.Equal(ents, bents) || crc32.ChecksumIEEE(bents) != le.Uint32(bh[88:92]) {
		t.Fatal("pole oddílů v záloze nesouhlasí s hlavním")
	}
	if le.Uint32(out[446+12:]) != uint32(last) {
		t.Fatal("ochranný MBR nepokrývá celý disk")
	}
	// Data oddílů (za tabulkou) zůstala přesně podle obrazu.
	if !bytes.Equal(out[34*gptSector:len(raw)-33*gptSector], raw[34*gptSector:len(raw)-33*gptSector]) {
		t.Fatal("data v obrazu se změnila")
	}
}
