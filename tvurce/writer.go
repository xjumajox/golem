package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

const (
	blockSize   = 4096
	chunkSize   = 4 << 20
	pipeBuffers = 8 // bufferů po chunkSize v lince zápisu a kontroly (32 MB paměti)
	syncEvery   = 256 << 20
	minFreeTail = 1 << 30 // obraz + aspoň 1 GiB rezervy
)

// Výplň v obrazu (/var/lib/golem/prvni-start.json), viz agent/golem/firstboot.py a nix/portable-image.nix.
var placeholderMagic = []byte("GOLEM-PRVNI-START-v1\n")

func placeholderBlock() []byte {
	b := bytes.Repeat([]byte("#"), blockSize)
	copy(b, placeholderMagic)
	return b
}

// Setup jsou údaje pro první start, které se vepíšou do obrazu.
type Setup struct {
	User     string `json:"uzivatel"`
	FullName string `json:"jmeno"`
	PwHash   string `json:"heslo_hash"`
	// Autologin: přihlásit uživatele automaticky (disk bez kabelové klávesnice: bezdrátovou je nutné napřed spárovat).
	Autologin bool `json:"autologin,omitempty"`
}

func setupBlock(s *Setup) ([]byte, error) {
	if s == nil {
		return nil, nil
	}
	js, err := json.Marshal(s)
	if err != nil {
		return nil, err
	}
	if len(js)+1 > blockSize {
		return nil, fmt.Errorf("údaje o uživateli jsou příliš dlouhé")
	}
	b := bytes.Repeat([]byte(" "), blockSize)
	copy(b, js)
	b[len(js)] = '\n'
	return b, nil
}

// Job je úloha pro zapisovač (běží s právy správce, na macOS přímo v aplikaci se svolením authopen).
type Job struct {
	Image        string `json:"obraz"`
	Compression  string `json:"komprese"`
	RawSize      int64  `json:"rozbalena_velikost"`
	RawSHA256    string `json:"rozbaleny_sha256"`
	DiskID       string `json:"disk"`
	DiskSize     int64  `json:"velikost_disku"`
	SetupFile    string `json:"nastaveni"`
	ProgressFile string `json:"prubeh"`
	MacFirmware  bool   `json:"mac_firmware"`
}

type Progress struct {
	Phase   string `json:"faze"` // priprava | zapis | kontrola | firmware | hotovo | chyba
	Message string `json:"zprava"`
	Done    int64  `json:"hotovo"`
	Total   int64  `json:"celkem"`
	Error   string `json:"chyba,omitempty"`
	// Warning: zápis je hotový a disk funguje, jen se něco vedlejšího nepovedlo (např. firmware Wi-Fi).
	Warning  string  `json:"upozorneni,omitempty"`
	Finished bool    `json:"konec"`
	Time     float64 `json:"cas"`
}

type progressWriter struct {
	path string
	last time.Time
}

func (p *progressWriter) set(pr Progress, force bool) {
	if !force && time.Since(p.last) < 300*time.Millisecond {
		return
	}
	p.last = time.Now()
	pr.Time = float64(time.Now().UnixMilli()) / 1000
	data, _ := json.Marshal(pr)
	tmp := p.path + ".tmp"
	if os.WriteFile(tmp, data, 0o644) == nil {
		os.Rename(tmp, p.path)
	}
}

func readJob(path string) (*Job, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var j Job
	if err := json.Unmarshal(data, &j); err != nil {
		return nil, err
	}
	return &j, nil
}

// runJob provede zápis a průběh hlásí do souboru. Vrací chybu i v souboru průběhu.
func runJob(j *Job) error {
	defer releaseDisk()
	pw := &progressWriter{path: j.ProgressFile}
	warning, err := writeImage(j, pw)
	if err != nil {
		pw.set(Progress{Phase: "chyba", Error: err.Error(), Finished: true}, true)
		return err
	}
	pw.set(Progress{Phase: "hotovo", Message: "Hotovo", Warning: warning, Done: j.RawSize, Total: j.RawSize, Finished: true}, true)
	return nil
}

// writeImage vrací upozornění (neprázdné, když disk je hotový, ale něco vedlejšího se nepovedlo) nebo chybu.
func writeImage(j *Job, pw *progressWriter) (string, error) {
	pw.set(Progress{Phase: "priprava", Message: "Připravuji disk"}, true)

	// Kontroly znovu tady, až u zapisovače: disk musí pořád existovat, mít stejnou
	// velikost jako v okamžiku výběru a nesmí to být systémový disk.
	d, err := findDisk(j.DiskID)
	if err != nil {
		return "", err
	}
	if d.System {
		return "", errors.New("tohle je systémový disk tohoto počítače – na něj Golem Tvůrce nikdy nezapisuje")
	}
	if d.Size != j.DiskSize {
		return "", fmt.Errorf("disk %s se mezitím změnil (jiná velikost) – vyber ho prosím znovu", d.Name)
	}
	reserve := int64(minFreeTail)
	if isTest(d) {
		reserve = 0
	}
	if d.Size < j.RawSize+reserve {
		return "", fmt.Errorf("disk je příliš malý: potřeba aspoň %s", humanSize(j.RawSize+reserve))
	}
	var setup *Setup
	if j.SetupFile != "" {
		data, err := os.ReadFile(j.SetupFile)
		if err != nil {
			return "", err
		}
		setup = &Setup{}
		if err := json.Unmarshal(data, setup); err != nil {
			return "", err
		}
		os.Remove(j.SetupFile)
	}
	block, err := setupBlock(setup)
	if err != nil {
		return "", err
	}

	src, err := os.Open(j.Image)
	if err != nil {
		return "", err
	}
	defer src.Close()
	var r io.Reader = src
	if j.Compression == "gzip" {
		gz, err := gzip.NewReader(src)
		if err != nil {
			return "", fmt.Errorf("obraz v mezipaměti je poškozený: %v", err)
		}
		defer gz.Close()
		r = gz
	}

	if err := prepareDisk(d); err != nil {
		return "", fmt.Errorf("disk se nepodařilo odpojit (nepoužívá ho jiný program?): %v", err)
	}
	f, err := openDiskWrite(d)
	if err != nil {
		return "", fmt.Errorf("na disk nelze zapisovat: %v", err)
	}

	// Zápis běží jako linka: rozbalení obrazu, kontrolní součet obrazu, zápis na disk a kontrolní součet
	// zapsaných dat dělá každé ve vlastním vlákně. Celková rychlost je pak daná nejpomalejším krokem
	// (obvykle disk), ne jejich součtem.
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	free := make(chan []byte, pipeBuffers)
	for i := 0; i < pipeBuffers; i++ {
		free <- make([]byte, chunkSize, chunkSize+blockSize)
	}
	type blk struct {
		b []byte
		n int
	}
	// 1) rozbalení
	decoded := make(chan blk, pipeBuffers)
	decDone := make(chan struct{})
	var readErr error
	go func() {
		defer close(decDone)
		defer close(decoded)
		for {
			var b []byte
			select {
			case b = <-free:
			case <-ctx.Done():
				return
			}
			n, err := io.ReadFull(r, b[:chunkSize])
			if n > 0 {
				select {
				case decoded <- blk{b, n}:
				case <-ctx.Done():
					return
				}
			}
			if err == io.EOF || err == io.ErrUnexpectedEOF {
				return
			}
			if err != nil {
				readErr = err
				return
			}
		}
	}()
	// 2) kontrolní součet obrazu (před vepsáním uživatele)
	rawHash, writtenHash := sha256.New(), sha256.New()
	hashed := make(chan blk, pipeBuffers)
	go func() {
		defer close(hashed)
		for x := range decoded {
			rawHash.Write(x.b[:x.n])
			select {
			case hashed <- x:
			case <-ctx.Done():
				return
			}
		}
	}()
	// 4) kontrolní součet zapsaných dat; buffer se pak vrátí k dalšímu použití
	toCheck := make(chan blk, pipeBuffers)
	checkDone := make(chan struct{})
	go func() {
		defer close(checkDone)
		for x := range toCheck {
			writtenHash.Write(x.b[:x.n])
			free <- x.b
		}
	}()
	// Zastaví linku a počká, až vlákno s rozbalováním skončí (obraz se pak smí zavřít).
	stopPipe := func() {
		cancel()
		close(toCheck)
		<-checkDone
		<-decDone
	}

	// 3) zápis na disk (v tomto vlákně)
	var off, sinceSync int64
	patched := 0
	ph := placeholderBlock()
	var tailBuf []byte // poslední ≤ 1 MB disku: nuly + záložní tabulka oddílů (viz fixGPT)
	var tailOff int64
	for x := range hashed {
		n := x.n
		chunk := x.b[:n]
		if block != nil {
			for i := 0; i+blockSize <= n; i += blockSize {
				if bytes.Equal(chunk[i:i+len(placeholderMagic)], placeholderMagic) && bytes.Equal(chunk[i:i+blockSize], ph) {
					copy(chunk[i:i+blockSize], block)
					patched++
				}
			}
		}
		if off == 0 && d.Size >= j.RawSize+(2<<20) {
			// Tabulka oddílů z obrazu se přizpůsobí velikosti disku (záloha na konec disku).
			bk, bkOff, gerr := fixGPT(chunk, d.Size)
			if gerr != nil {
				stopPipe()
				f.Close()
				return "", fmt.Errorf("tabulka oddílů v obrazu nejde přizpůsobit disku: %v", gerr)
			}
			if bk != nil {
				tailOff = (d.Size - (1 << 20)) &^ (blockSize - 1)
				tailBuf = make([]byte, d.Size-tailOff)
				copy(tailBuf[bkOff-tailOff:], bk)
			}
		}
		if rem := n % blockSize; rem != 0 {
			// Poslední kus obrazu doplnit nulami na celý sektor (buffer na to má místo).
			chunk = x.b[:n+blockSize-rem]
			clear(chunk[n:])
		}
		if _, err := f.WriteAt(chunk, off); err != nil {
			stopPipe()
			f.Close()
			return "", fmt.Errorf("zápis na disk selhal na pozici %d MB: %v", off>>20, err)
		}
		off += int64(len(chunk))
		sinceSync += int64(len(chunk))
		toCheck <- blk{x.b, len(chunk)}
		if sinceSync >= syncEvery {
			syncDisk(f)
			sinceSync = 0
		}
		pw.set(Progress{Phase: "zapis", Message: "Zapisuji na disk", Done: off, Total: j.RawSize}, false)
	}
	stopPipe()
	if readErr != nil {
		f.Close()
		return "", fmt.Errorf("čtení obrazu selhalo: %v", readErr)
	}
	if j.RawSHA256 != "" && hex.EncodeToString(rawHash.Sum(nil)) != j.RawSHA256 {
		f.Close()
		return "", errors.New("obraz v mezipaměti je poškozený (kontrolní součet nesedí) – smaž mezipaměť a zkus to znovu")
	}
	// Konec disku: záložní tabulka oddílů (viz fixGPT), jinak jen nuly, ať nezůstane stará záloha.
	if tailBuf != nil {
		if _, err := f.WriteAt(tailBuf, tailOff); err != nil {
			f.Close()
			return "", fmt.Errorf("zápis záložní tabulky oddílů na konec disku selhal: %v", err)
		}
	} else if !isTest(d) && d.Size > off+(2<<20) {
		tail := (d.Size - (1 << 20)) &^ (blockSize - 1)
		f.WriteAt(make([]byte, d.Size-tail), tail)
	}
	if err := syncDisk(f); err != nil {
		f.Close()
		return "", fmt.Errorf("dokončení zápisu selhalo: %v", err)
	}
	f.Close()
	if block != nil && patched != 1 {
		// Bez vepsaného uživatele se vytvoří výchozí účet golem/golem – systém pořád funguje.
		fmt.Fprintf(os.Stderr, "upozornění: výplň pro první start nalezena %d×\n", patched)
	}

	// Kontrola: přečíst zapsaná data zpět a porovnat. Čtení a počítání součtu běží souběžně.
	pw.set(Progress{Phase: "kontrola", Message: "Kontroluji zápis", Done: 0, Total: off}, true)
	g, err := openDiskRead(d)
	if err != nil {
		return "", fmt.Errorf("disk nejde přečíst pro kontrolu: %v", err)
	}
	check, err := readBackHash(g, off, func(done int64) {
		pw.set(Progress{Phase: "kontrola", Message: "Kontroluji zápis", Done: done, Total: off}, false)
	})
	if err != nil {
		g.Close()
		return "", err
	}
	if tailBuf != nil {
		got := make([]byte, len(tailBuf))
		if k, err := g.ReadAt(got, tailOff); k < len(got) || !bytes.Equal(got, tailBuf) {
			g.Close()
			return "", fmt.Errorf("záložní tabulka oddílů na konci disku se nezapsala správně (%v)", err)
		}
	}
	g.Close()
	// Disk musí být zavřený všude, jinak systém nenačte nové oddíly (a firmware by nebylo kam zkopírovat).
	releaseDisk()
	if !bytes.Equal(check, writtenHash.Sum(nil)) {
		return "", errors.New("data na disku nesouhlasí se zapsanými – disk může být vadný nebo se odpojil")
	}
	if err := finishDisk(d); err != nil {
		return "", err
	}
	warning := ""
	if j.MacFirmware && macFirmwareAvailable() {
		pw.set(Progress{Phase: "firmware", Message: "Kopíruji firmware pro Wi-Fi z macOS"}, true)
		if err := copyMacFirmware(d, func(string) {}); err != nil {
			// Disk je v pořádku a půjde z něj nastartovat, firmware potřebuje jen Wi-Fi na Macu s čipem T2.
			warning = "Disk je hotový a půjde z něj nastartovat, ale firmware pro Wi-Fi z tohoto Macu se na něj nepodařilo přidat (" +
				err.Error() + "). Wi-Fi na Macu s čipem T2 proto zatím nepůjde, použij kabel."
		}
	}
	ejectDisk(d)
	return warning, nil
}

func tempPath(name string) string {
	return filepath.Join(os.TempDir(), fmt.Sprintf("golem-tvurce-%d-%s", os.Getpid(), name))
}

// readBackHash přečte prvních size bajtů disku a vrátí jejich SHA-256. Čtení a počítání běží souběžně,
// takže kontrola trvá zhruba tak dlouho jako samotné čtení disku.
func readBackHash(g *os.File, size int64, progress func(done int64)) ([]byte, error) {
	type blk struct {
		b []byte
		n int
	}
	free := make(chan []byte, 4)
	for i := 0; i < 4; i++ {
		free <- make([]byte, chunkSize)
	}
	full := make(chan blk, 4)
	stop := make(chan struct{})
	var readErr error
	go func() {
		defer close(full)
		var read int64
		for read < size {
			var b []byte
			select {
			case b = <-free:
			case <-stop:
				return
			}
			n := int64(len(b))
			if size-read < n {
				n = size - read
			}
			k, err := g.ReadAt(b[:n], read)
			if k > 0 {
				read += int64(k)
				full <- blk{b, k}
			}
			if err != nil && read < size {
				readErr = fmt.Errorf("kontrolní čtení selhalo: %v", err)
				return
			}
		}
	}()
	h := sha256.New()
	var done int64
	for x := range full {
		h.Write(x.b[:x.n])
		done += int64(x.n)
		free <- x.b
		progress(done)
	}
	close(stop)
	if readErr != nil {
		return nil, readErr
	}
	return h.Sum(nil), nil
}
