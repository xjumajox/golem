// balic – pomocník pro sestavení: spojí binárky pro Mac do jedné (universal)
// a zabalí aplikaci .app do zipu se správnými právy. Bez závislostí.
//
//	balic fat VÝSTUP VSTUP...
//	balic zip VÝSTUP.zip SLOŽKA
package main

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

func main() {
	if len(os.Args) < 4 {
		fmt.Fprintln(os.Stderr, "použití: balic fat VÝSTUP VSTUP... | balic zip VÝSTUP.zip SLOŽKA")
		os.Exit(2)
	}
	var err error
	switch os.Args[1] {
	case "fat":
		err = fat(os.Args[2], os.Args[3:])
	case "zip":
		err = zipDir(os.Args[2], os.Args[3])
	default:
		err = fmt.Errorf("neznámý příkaz %s", os.Args[1])
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func fat(out string, inputs []string) error {
	const align = 14 // 16 KiB
	type slice struct {
		data              []byte
		cputype, subtype  uint32
	}
	var slices []slice
	for _, in := range inputs {
		b, err := os.ReadFile(in)
		if err != nil {
			return err
		}
		if len(b) < 12 || binary.LittleEndian.Uint32(b) != 0xfeedfacf {
			return fmt.Errorf("%s není 64bitová binárka Mach-O", in)
		}
		slices = append(slices, slice{b, binary.LittleEndian.Uint32(b[4:]), binary.LittleEndian.Uint32(b[8:])})
	}
	var buf bytes.Buffer
	binary.Write(&buf, binary.BigEndian, uint32(0xcafebabe))
	binary.Write(&buf, binary.BigEndian, uint32(len(slices)))
	off := uint32(8 + 20*len(slices))
	offsets := make([]uint32, len(slices))
	for i, s := range slices {
		off = (off + (1<<align - 1)) &^ (1<<align - 1)
		offsets[i] = off
		binary.Write(&buf, binary.BigEndian, []uint32{s.cputype, s.subtype, off, uint32(len(s.data)), align})
		off += uint32(len(s.data))
	}
	for i, s := range slices {
		buf.Write(make([]byte, int(offsets[i])-buf.Len()))
		buf.Write(s.data)
	}
	return os.WriteFile(out, buf.Bytes(), 0o755)
}

func zipDir(out, dir string) error {
	f, err := os.Create(out)
	if err != nil {
		return err
	}
	defer f.Close()
	z := zip.NewWriter(f)
	parent := filepath.Dir(filepath.Clean(dir))
	err = filepath.Walk(dir, func(p string, fi os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(parent, p)
		rel = filepath.ToSlash(rel)
		h, err := zip.FileInfoHeader(fi)
		if err != nil {
			return err
		}
		h.Name = rel
		if fi.IsDir() {
			h.Name += "/"
			h.SetMode(os.ModeDir | 0o755)
			_, err = z.CreateHeader(h)
			return err
		}
		h.Method = zip.Deflate
		mode := os.FileMode(0o644)
		if fi.Mode()&0o111 != 0 || strings.Contains(rel, "/Contents/MacOS/") {
			mode = 0o755
		}
		h.SetMode(mode)
		w, err := z.CreateHeader(h)
		if err != nil {
			return err
		}
		src, err := os.Open(p)
		if err != nil {
			return err
		}
		defer src.Close()
		_, err = io.Copy(w, src)
		return err
	})
	if err != nil {
		return err
	}
	return z.Close()
}
