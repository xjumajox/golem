package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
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

// download stáhne obraz (po částech) do jednoho souboru v mezipaměti.
// Přerušené stahování naváže: hotové a ověřené části se znovu nestahují
// a rozpracovaná část pokračuje od místa, kde skončila.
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
	stateFile := dst + ".overene-casti"
	verified := 0
	if b, err := os.ReadFile(stateFile); err == nil {
		verified, _ = strconv.Atoi(strings.TrimSpace(string(b)))
	}
	offsets := make([]int64, len(m.Image.Parts)+1)
	for i, p := range m.Image.Parts {
		offsets[i+1] = offsets[i] + p.Size
	}
	var have int64
	if st, err := os.Stat(tmp); err == nil {
		have = st.Size()
	}
	if verified > len(m.Image.Parts) || have < offsets[verified] || have > m.Image.Size {
		verified, have = 0, 0
		os.Remove(tmp)
	}

	for i := verified; i < len(m.Image.Parts); i++ {
		p := m.Image.Parts[i]
		start, end := offsets[i], offsets[i+1]
		u, err := m.PartURL(p)
		if err != nil {
			return "", err
		}
		for attempt := 0; ; attempt++ {
			if have > end {
				have = start
			}
			if err := os.Truncate(tmp, have); err != nil && !os.IsNotExist(err) {
				return "", err
			}
			n, err := fetchRange(ctx, u, tmp, have-start, start, func(n int64) { progress(n, m.Image.Size) })
			have += n
			if err == nil && have == end {
				if ok, _ := rangeHasHash(tmp, start, p.Size, p.SHA256); ok {
					break
				}
				err = fmt.Errorf("část %d je poškozená (kontrolní součet nesedí)", i+1)
				have = start
			}
			if ctx.Err() != nil {
				return "", ctx.Err()
			}
			if attempt >= 7 {
				if err == nil {
					err = fmt.Errorf("staženo jen %d z %d bajtů", have-start, p.Size)
				}
				return "", fmt.Errorf("stahování se nezdařilo: %v", err)
			}
			select {
			case <-ctx.Done():
				return "", ctx.Err()
			case <-time.After(time.Duration(attempt+1) * 3 * time.Second):
			}
		}
		os.WriteFile(stateFile, []byte(strconv.Itoa(i+1)), 0o644)
		progress(end, m.Image.Size)
	}
	if ok, _ := rangeHasHash(tmp, 0, m.Image.Size, m.Image.SHA256); !ok {
		os.Remove(tmp)
		os.Remove(stateFile)
		return "", fmt.Errorf("stažený obraz je poškozený (kontrolní součet nesedí), zkus to znovu")
	}
	if err := os.Rename(tmp, dst); err != nil {
		return "", err
	}
	os.Remove(stateFile)
	markVerified(dst, m.Image.SHA256)
	return dst, nil
}

// fetchRange stáhne data od pozice partOffset v rámci jedné části a připíše je na konec souboru.
// fileOffset je začátek části v souboru (jen kvůli hlášení průběhu).
func fetchRange(ctx context.Context, u, path string, partOffset, fileOffset int64, progress func(int64)) (int64, error) {
	req, err := http.NewRequestWithContext(ctx, "GET", u, nil)
	if err != nil {
		return 0, err
	}
	req.Header.Set("User-Agent", "GolemTvurce/"+appVersion)
	if partOffset > 0 {
		req.Header.Set("Range", "bytes="+strconv.FormatInt(partOffset, 10)+"-")
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	switch {
	case partOffset > 0 && resp.StatusCode == http.StatusPartialContent:
	case resp.StatusCode == http.StatusOK:
		if partOffset > 0 {
			// Server neumí navazovat – přeskočíme, co už máme.
			if _, err := io.CopyN(io.Discard, resp.Body, partOffset); err != nil {
				return 0, err
			}
		}
	default:
		return 0, fmt.Errorf("server vrátil chybu %d pro %s", resp.StatusCode, u)
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return 0, err
	}
	defer f.Close()
	buf := make([]byte, 1<<20)
	var n int64
	for {
		k, rerr := resp.Body.Read(buf)
		if k > 0 {
			if _, werr := f.Write(buf[:k]); werr != nil {
				return n, fmt.Errorf("nelze zapisovat do mezipaměti (dost místa na disku?): %v", werr)
			}
			n += int64(k)
			progress(fileOffset + partOffset + n)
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
