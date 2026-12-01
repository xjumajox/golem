package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

// cacheDir je složka, kam se ukládá stažený obraz (aby šlo vytvořit víc disků bez nového stahování).
func cacheDir() string {
	if d := os.Getenv("GOLEM_CACHE"); d != "" {
		return d
	}
	base, err := os.UserCacheDir()
	if err != nil {
		base = os.TempDir()
	}
	return filepath.Join(base, "GolemTvurce")
}

func imagePath(m *Manifest) string {
	return filepath.Join(cacheDir(), m.Version, m.Image.Name)
}

type progressFn func(done, total int64)

// downloadWorkers: kolik částí obrazu se stahuje najednou. Víc spojení obvykle zrychlí stahování
// (server i Cloudflare omezují rychlost jednoho spojení); víc než 3 by jen zatěžovalo slabší linky.
const downloadWorkers = 3

// dlState je rozpracované stahování uložené vedle obrazu (soubor .stav): které části jsou hotové
// a ověřené a kolik bajtů z rozpracovaných částí už je zapsáno.
type dlState struct {
	Image   string  `json:"obraz"` // SHA-256 celého obrazu, ke kterému stav patří
	Done    []bool  `json:"hotovo"`
	Written []int64 `json:"stazeno"`
}

// download stáhne obraz do jednoho souboru v mezipaměti. Části se stahují souběžně (každá na své místo
// v souboru) a kontrolní součet se počítá už při stahování, takže se nic nečte podruhé. Přerušené
// stahování naváže: hotové části se znovu nestahují a rozpracované pokračují, kde skončily.
func download(ctx context.Context, m *Manifest, progress progressFn) (string, error) {
	dst := imagePath(m)
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return "", err
	}
	if ok, _ := fileHasHash(dst, m.Image.Size, m.Image.SHA256); ok {
		progress(m.Image.Size, m.Image.Size)
		return dst, nil
	}
	tmp := dst + ".stahuji"
	stateFile := dst + ".stav"
	parts := m.Image.Parts
	offsets := make([]int64, len(parts)+1)
	for i, p := range parts {
		offsets[i+1] = offsets[i] + p.Size
	}
	st := loadDlState(stateFile, dst+".overene-casti", tmp, m, offsets)

	f, err := os.OpenFile(tmp, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return "", fmt.Errorf("nelze zapisovat do mezipaměti: %v", err)
	}
	var mu sync.Mutex
	var lastSave time.Time
	// report a save volat jen se zamčeným mu.
	report := func() {
		var done int64
		for i, p := range parts {
			if st.Done[i] {
				done += p.Size
			} else {
				done += st.Written[i]
			}
		}
		progress(done, m.Image.Size)
	}
	save := func() {
		if b, err := json.Marshal(st); err == nil {
			os.WriteFile(stateFile, b, 0o644)
		}
		lastSave = time.Now()
	}
	mu.Lock()
	report()
	mu.Unlock()

	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	jobs := make(chan int)
	errs := make(chan error, len(parts))
	var wg sync.WaitGroup
	for w := 0; w < downloadWorkers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range jobs {
				if err := fetchPart(ctx, m, f, i, offsets[i], st, &mu, func(final bool) {
					if final || time.Since(lastSave) > 3*time.Second {
						save()
					}
					report()
				}); err != nil {
					errs <- err
					cancel()
				}
			}
		}()
	}
	for i := range parts {
		if st.Done[i] {
			continue
		}
		select {
		case jobs <- i:
		case <-ctx.Done():
		}
	}
	close(jobs)
	wg.Wait()
	mu.Lock()
	save()
	mu.Unlock()
	f.Close()
	close(errs)
	var firstErr error
	for err := range errs {
		if firstErr == nil || errors.Is(firstErr, context.Canceled) {
			firstErr = err
		}
	}
	if firstErr != nil {
		if ctx.Err() != nil && errors.Is(firstErr, context.Canceled) {
			return "", context.Canceled
		}
		return "", firstErr
	}
	if err := ctx.Err(); err != nil {
		return "", err
	}
	for _, d := range st.Done {
		if !d {
			return "", errors.New("stahování se nedokončilo, zkus to znovu")
		}
	}
	// Každá část je ověřená svým součtem a leží na svém místě, takže celý soubor odpovídá manifestu;
	// celých 8 GB se znovu nepočítá (poškození by stejně odhalil kontrolní součet při zápisu).
	if err := os.Rename(tmp, dst); err != nil {
		return "", err
	}
	os.Remove(stateFile)
	markVerified(dst, m.Image.SHA256)
	return dst, nil
}

// loadDlState načte rozpracované stahování. Neplatný nebo cizí stav znamená začít znovu.
// Umí převzít i stav ze starší verze aplikace (počet hotových částí + soubor stahovaný za sebou).
func loadDlState(stateFile, oldStateFile, tmp string, m *Manifest, offsets []int64) *dlState {
	n := len(m.Image.Parts)
	fresh := &dlState{Image: m.Image.SHA256, Done: make([]bool, n), Written: make([]int64, n)}
	tmpSize := int64(-1)
	if fi, err := os.Stat(tmp); err == nil {
		tmpSize = fi.Size()
	}
	if b, err := os.ReadFile(stateFile); err == nil {
		var st dlState
		if json.Unmarshal(b, &st) == nil && st.Image == m.Image.SHA256 && len(st.Done) == n && len(st.Written) == n && tmpSize >= 0 {
			ok := true
			for i, p := range m.Image.Parts {
				if st.Written[i] < 0 || st.Written[i] > p.Size || st.Written[i] > 0 && !st.Done[i] && offsets[i]+st.Written[i] > tmpSize {
					ok = false
				}
				if st.Done[i] && offsets[i+1] > tmpSize {
					ok = false
				}
			}
			if ok {
				return &st
			}
		}
	}
	if b, err := os.ReadFile(oldStateFile); err == nil && tmpSize >= 0 {
		// Starší verze: části 0..k-1 hotové, soubor má délku have (část k rozpracovaná).
		k, _ := strconv.Atoi(strings.TrimSpace(string(b)))
		os.Remove(oldStateFile)
		if k >= 0 && k <= n && tmpSize >= offsets[k] && tmpSize <= m.Image.Size {
			for i := 0; i < k; i++ {
				fresh.Done[i] = true
				fresh.Written[i] = m.Image.Parts[i].Size
			}
			if k < n {
				fresh.Written[k] = tmpSize - offsets[k]
			}
			return fresh
		}
	}
	os.Remove(tmp)
	return fresh
}

// fetchPart stáhne (a dostáhne) jednu část obrazu na její místo v souboru a ověří její součet.
// Při chybě to zkouší znovu; vrátí chybu, až když to nejde ani po několika pokusech.
func fetchPart(ctx context.Context, m *Manifest, f *os.File, i int, start int64, st *dlState, mu *sync.Mutex, changed func(final bool)) error {
	p := m.Image.Parts[i]
	u, err := m.PartURL(p)
	if err != nil {
		return err
	}
	for attempt := 0; ; attempt++ {
		mu.Lock()
		have := st.Written[i]
		mu.Unlock()
		// Součet už stažené části se dopočítá ze souboru, zbytek se počítá při stahování.
		h := sha256.New()
		if have > 0 {
			if _, err := io.Copy(h, io.NewSectionReader(f, start, have)); err != nil {
				have = 0
				h.Reset()
			}
		}
		n, err := fetchRange(ctx, u, f, start, have, p.Size, h, func(written int64) {
			mu.Lock()
			st.Written[i] = written
			changed(false)
			mu.Unlock()
		})
		have += n
		if err == nil && have == p.Size {
			if hex.EncodeToString(h.Sum(nil)) == p.SHA256 {
				mu.Lock()
				st.Done[i], st.Written[i] = true, p.Size
				changed(true)
				mu.Unlock()
				return nil
			}
			err = fmt.Errorf("část %d je poškozená (kontrolní součet nesedí)", i+1)
			have = 0
		}
		if err == nil && have != p.Size {
			err = fmt.Errorf("staženo jen %d z %d bajtů", have, p.Size)
		}
		if have > p.Size || err != nil && strings.Contains(err.Error(), "poškozená") {
			have = 0
		}
		mu.Lock()
		st.Written[i] = have
		mu.Unlock()
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if attempt >= 7 {
			return fmt.Errorf("stahování se nezdařilo: %v", err)
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(time.Duration(attempt+1) * 3 * time.Second):
		}
	}
}

// fetchRange stáhne část od pozice have (navázání přes Range) a zapíše ji na místo start+have v souboru.
// Data rovnou přidává do součtu h. written dostává, kolik bajtů části je celkem zapsáno.
func fetchRange(ctx context.Context, u string, f *os.File, start, have, size int64, h hash.Hash, written func(int64)) (int64, error) {
	req, err := http.NewRequestWithContext(ctx, "GET", u, nil)
	if err != nil {
		return 0, err
	}
	req.Header.Set("User-Agent", "GolemTvurce/"+appVersion)
	if have > 0 {
		req.Header.Set("Range", "bytes="+strconv.FormatInt(have, 10)+"-")
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	switch {
	case have > 0 && resp.StatusCode == http.StatusPartialContent:
	case resp.StatusCode == http.StatusOK:
		if have > 0 {
			// Server neumí navazovat – přeskočíme, co už máme.
			if _, err := io.CopyN(io.Discard, resp.Body, have); err != nil {
				return 0, err
			}
		}
	default:
		return 0, fmt.Errorf("server vrátil chybu %d pro %s", resp.StatusCode, u)
	}
	buf := make([]byte, 1<<20)
	var n int64
	for {
		k, rerr := resp.Body.Read(buf)
		if k > 0 {
			if have+n+int64(k) > size {
				return n, fmt.Errorf("server poslal víc dat, než má část %s", u)
			}
			if _, werr := f.WriteAt(buf[:k], start+have+n); werr != nil {
				return n, fmt.Errorf("nelze zapisovat do mezipaměti (dost místa na disku?): %v", werr)
			}
			h.Write(buf[:k])
			n += int64(k)
			written(have + n)
		}
		if rerr == io.EOF {
			return n, nil
		}
		if rerr != nil {
			return n, rerr
		}
	}
}

func rangeHasHash(path string, off, size int64, want string) (bool, error) {
	f, err := os.Open(path)
	if err != nil {
		return false, err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, io.NewSectionReader(f, off, size)); err != nil {
		return false, err
	}
	return hex.EncodeToString(h.Sum(nil)) == want, nil
}

func markVerified(path, sum string) {
	if st, err := os.Stat(path); err == nil {
		os.WriteFile(path+".overeno", []byte(sum+" "+strconv.FormatInt(st.ModTime().UnixNano(), 10)), 0o644)
	}
}

func fileHasHash(path string, size int64, want string) (bool, error) {
	st, err := os.Stat(path)
	if err != nil || st.Size() != size {
		return false, err
	}
	// Rychlá cesta: soubor ověřený dřív (a od té doby nezměněný) se znovu nepočítá.
	if b, err := os.ReadFile(path + ".overeno"); err == nil &&
		string(b) == want+" "+strconv.FormatInt(st.ModTime().UnixNano(), 10) {
		return true, nil
	}
	ok, err := rangeHasHash(path, 0, size, want)
	if ok {
		markVerified(path, want)
	}
	return ok, err
}
