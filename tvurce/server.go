package main

import (
	"context"
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"net"
	"net/http"
	"os"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

//go:embed ui
var uiFiles embed.FS

// errDetached: zapisovač běží samostatně (Windows UAC), průběh sledujeme přes soubor.
var errDetached = errors.New("zapisovač běží samostatně")

var userRe = regexp.MustCompile(`^[a-z_][a-z0-9_-]{0,30}$`)

type server struct {
	mu          sync.Mutex
	token       string
	manifestURL string
	manifest    *Manifest
	manifestErr string
	busy        bool
	st          Progress
	speed       float64
	cancel      context.CancelFunc
	lastSeen    time.Time
	onBusy      func(bool) // v režimu -okno hlásí oknu aplikace, že začal/skončil zápis
}

func (s *server) notifyBusy(b bool) {
	if s.onBusy != nil {
		s.onBusy(b)
	}
}

type createReq struct {
	DiskID    string `json:"disk"`
	DiskSize  int64  `json:"velikost"`
	FullName  string `json:"jmeno"`
	User      string `json:"uzivatel"`
	Password  string `json:"heslo"`
	Firmware  bool   `json:"firmware"`
	Autologin bool   `json:"autologin"`
}

func newServer(manifestURL string) *server {
	b := make([]byte, 16)
	rand.Read(b)
	s := &server{token: hex.EncodeToString(b), manifestURL: manifestURL, lastSeen: time.Now()}
	go s.loadManifest()
	go macFirmwareAvailable() // pomalé zjištění čipu T2 na Macu předem, ať nezdrží první obrazovku
	return s
}

func (s *server) loadManifest() {
	m, err := fetchManifest(s.manifestURL)
	s.mu.Lock()
	defer s.mu.Unlock()
	if err != nil {
		s.manifestErr = err.Error()
		return
	}
	s.manifest, s.manifestErr = m, ""
}

func (s *server) setProgress(p Progress) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.st = p
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

func fail(w http.ResponseWriter, code int, msg string) {
	writeJSON(w, code, map[string]string{"chyba": msg})
}

// guard chrání API před jinými weby v prohlížeči (CSRF, DNS rebinding).
func (s *server) guard(h http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		host, _, _ := net.SplitHostPort(r.Host)
		if host != "127.0.0.1" && host != "localhost" {
			http.Error(w, "zakázáno", http.StatusForbidden)
			return
		}
		if r.Header.Get("X-Golem-Token") != s.token {
			http.Error(w, "zakázáno", http.StatusForbidden)
			return
		}
		s.mu.Lock()
		s.lastSeen = time.Now()
		s.mu.Unlock()
		h(w, r)
	}
}

func (s *server) routes() http.Handler {
	mux := http.NewServeMux()
	static, _ := fs.Sub(uiFiles, "ui")
	files := http.FileServer(http.FS(static))
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" && r.URL.Path != "/index.html" {
			files.ServeHTTP(w, r)
			return
		}
		page, _ := fs.ReadFile(static, "index.html")
		html := strings.Replace(string(page), "{{TOKEN}}", s.token, 1)
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
		w.Write([]byte(html))
	})
	mux.HandleFunc("/api/stav", s.guard(s.handleStatus))
	mux.HandleFunc("/api/disky", s.guard(s.handleDisks))
	mux.HandleFunc("/api/vytvorit", s.guard(s.handleCreate))
	mux.HandleFunc("/api/prubeh", s.guard(s.handleProgress))
	mux.HandleFunc("/api/zrusit", s.guard(s.handleCancel))
	mux.HandleFunc("/api/znovu-nacist", s.guard(func(w http.ResponseWriter, r *http.Request) {
		s.loadManifest()
		s.handleStatus(w, r)
	}))
	// Okno prohlížeče se sem pravidelně hlásí, dokud je otevřené (guard si zapamatuje čas).
	// Když se hlášení přestane ozývat, aplikace se sama ukončí – viz idleExit.
	mux.HandleFunc("/api/ping", s.guard(func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]bool{"ok": true})
	}))
	mux.HandleFunc("/api/konec", s.guard(func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]bool{"ok": true})
		go func() { time.Sleep(300 * time.Millisecond); os.Exit(0) }()
	}))
	return mux
}

func (s *server) handleStatus(w http.ResponseWriter, r *http.Request) {
	// Zjištění čipu T2 (system_profiler) trvá na Macu i několik vteřin, proto mimo zámek serveru;
	// spouští se už při startu aplikace (warmUp), takže sem obvykle přijde hotové.
	firmware, t2 := macFirmwareAvailable(), macIsT2()
	s.mu.Lock()
	defer s.mu.Unlock()
	resp := map[string]any{
		"verze_aplikace":   appVersion,
		"sestaveni":        map[string]string{"commit": buildCommit, "cas": buildTime},
		"system":           runtime.GOOS,
		"mac_firmware":     firmware,
		"mac_t2":           t2,
		"chyba_manifestu":  s.manifestErr,
		"pracuji":          s.busy,
		"adresa_manifestu": s.manifestURL,
	}
	if m := s.manifest; m != nil {
		_, statErr := os.Stat(imagePath(m))
		resp["manifest"] = map[string]any{
			"verze": m.Version, "datum": m.Date, "velikost": m.Image.Size,
			"rozbalena_velikost": m.Image.RawSize, "minimalni_velikost_disku": m.minDisk(),
			"zprava": m.Message, "stazeno": statErr == nil,
		}
	}
	writeJSON(w, 200, resp)
}

func (m *Manifest) minDisk() int64 {
	if m.MinDiskSize > 0 {
		return m.MinDiskSize
	}
	return m.Image.RawSize + minFreeTail
}

func (s *server) handleDisks(w http.ResponseWriter, r *http.Request) {
	list, err := disks()
	if err != nil {
		fail(w, 500, "Disky se nepodařilo zjistit: "+err.Error())
		return
	}
	if list == nil {
		list = []Disk{}
	}
	writeJSON(w, 200, list)
}

func (s *server) handleProgress(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	writeJSON(w, 200, map[string]any{"pracuji": s.busy, "prubeh": s.st, "rychlost": s.speed})
}

func (s *server) handleCancel(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.st.Phase != "stahovani" && s.st.Phase != "overovani" {
		fail(w, 409, "Zápis na disk už běží a nejde bezpečně přerušit.")
		return
	}
	if s.cancel != nil {
		s.cancel()
	}
	writeJSON(w, 200, map[string]bool{"ok": true})
}

func validateCreate(req *createReq) error {
	if !userRe.MatchString(req.User) || req.User == "root" {
		return errors.New("Uživatelské jméno smí obsahovat jen malá písmena bez diakritiky, číslice, - a _.")
	}
	if utf8.RuneCountInString(req.Password) < 4 {
		return errors.New("Heslo musí mít aspoň 4 znaky.")
	}
	if utf8.RuneCountInString(req.FullName) > 80 || strings.ContainsAny(req.FullName, ":\n\r") {
		return errors.New("Celé jméno je příliš dlouhé nebo obsahuje nepovolené znaky.")
	}
	return nil
}

func (s *server) handleCreate(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		fail(w, 405, "Použij POST.")
		return
	}
	var req createReq
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<16)).Decode(&req); err != nil {
		fail(w, 400, "Neplatný požadavek.")
		return
	}
	if err := validateCreate(&req); err != nil {
		fail(w, 400, err.Error())
		return
	}
	s.mu.Lock()
	m := s.manifest
	if s.busy {
		s.mu.Unlock()
		fail(w, 409, "Golem Tvůrce už pracuje.")
		return
	}
	if m == nil {
		s.mu.Unlock()
		fail(w, 503, "Informace o Golem OS se ještě nenačetly: "+s.manifestErr)
		return
	}
	s.mu.Unlock()

	d, err := findDisk(req.DiskID)
	if err != nil {
		fail(w, 404, err.Error())
		return
	}
	switch {
	case d.System:
		fail(w, 400, "Na systémový disk tohoto počítače Golem OS nezapíšu.")
		return
	case d.Size != req.DiskSize:
		fail(w, 409, "Disk se mezitím změnil, vyber ho prosím znovu.")
		return
	case d.Size < m.minDisk():
		fail(w, 400, fmt.Sprintf("Disk je příliš malý. Golem OS potřebuje aspoň %s.", humanSize(m.minDisk())))
		return
	}

	ctx, cancel := context.WithCancel(context.Background())
	s.mu.Lock()
	s.busy, s.cancel, s.speed = true, cancel, 0
	s.st = Progress{Phase: "stahovani", Message: "Stahuji Golem OS"}
	s.mu.Unlock()
	s.notifyBusy(true)
	go s.work(ctx, m, d, &req)
	writeJSON(w, 202, map[string]bool{"ok": true})
}

func (s *server) work(ctx context.Context, m *Manifest, d *Disk, req *createReq) {
	defer func() {
		s.mu.Lock()
		s.busy, s.cancel = false, nil
		s.mu.Unlock()
		s.notifyBusy(false)
	}()
	failWith := func(err error) {
		msg := err.Error()
		if errors.Is(err, context.Canceled) {
			msg = "Zrušeno. Stažená část zůstala uložená, příště se naváže."
		}
		s.setProgress(Progress{Phase: "chyba", Error: msg, Finished: true})
	}

	// 1) Stažení obrazu (nebo použití uloženého)
	var lastT = time.Now()
	var lastN int64
	img, err := download(ctx, m, func(done, total int64) {
		now := time.Now()
		s.mu.Lock()
		if dt := now.Sub(lastT).Seconds(); dt >= 1 {
			v := float64(done-lastN) / dt
			if s.speed == 0 {
				s.speed = v
			} else {
				s.speed = 0.7*s.speed + 0.3*v
			}
			lastT, lastN = now, done
		}
		phase := "stahovani"
		if done == total {
			phase = "overovani"
		}
		s.st = Progress{Phase: phase, Message: "Stahuji Golem OS", Done: done, Total: total}
		s.mu.Unlock()
	})
	if err != nil {
		failWith(err)
		return
	}

	// 2) Úloha pro zapisovač
	setupPath := tempPath("nastaveni.json")
	setup := Setup{User: req.User, FullName: strings.TrimSpace(req.FullName), PwHash: sha512Crypt(req.Password, randomSalt(16)), Autologin: req.Autologin}
	data, _ := json.Marshal(setup)
	if err := os.WriteFile(setupPath, data, 0o600); err != nil {
		failWith(err)
		return
	}
	progressPath := tempPath("prubeh.json")
	os.Remove(progressPath)
	job := &Job{
		Image: img, Compression: m.Image.Compression, RawSize: m.Image.RawSize, RawSHA256: m.Image.RawSHA256,
		DiskID: d.ID, DiskSize: d.Size, SetupFile: setupPath, ProgressFile: progressPath,
		MacFirmware: req.Firmware && macFirmwareAvailable(),
	}
	jobPath := tempPath("uloha.json")
	jd, _ := json.Marshal(job)
	if err := os.WriteFile(jobPath, jd, 0o600); err != nil {
		failWith(err)
		return
	}
	defer os.Remove(jobPath)
	defer os.Remove(setupPath)
	s.setProgress(Progress{Phase: "priprava", Message: "Čekám na oprávnění správce"})

	// 3) Zápis (Windows a Linux s právy správce, macOS přes authopen); průběh čteme ze souboru
	done := make(chan error, 1)
	go func() { done <- runElevated(job, jobPath) }()
	ticker := time.NewTicker(400 * time.Millisecond)
	defer ticker.Stop()
	exited := false
	var exitErr error
	for {
		select {
		case exitErr = <-done:
			exited = true
			if errors.Is(exitErr, errDetached) {
				exitErr, exited = nil, false
			}
		case <-ticker.C:
		}
		if b, err := os.ReadFile(progressPath); err == nil {
			var p Progress
			if json.Unmarshal(b, &p) == nil {
				s.setProgress(p)
				if p.Finished {
					os.Remove(progressPath)
					return
				}
			}
		}
		if exited {
			if exitErr == nil {
				exitErr = errors.New("zápis skončil bez výsledku")
			}
			failWith(exitErr)
			return
		}
	}
}

// isBusy: právě se stahuje nebo zapisuje.
func (s *server) isBusy() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.busy
}

// isIdle: nikdo se neozval déle než `after` a neprobíhá zápis na disk.
func (s *server) isIdle(after time.Duration) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return !s.busy && time.Since(s.lastSeen) > after
}

// idleExit ukončí aplikaci, když je okno prohlížeče zavřené (přestalo se hlásit) a nic se neděje.
// Během zápisu na disk se aplikace nikdy sama neukončí.
func (s *server) idleExit(after time.Duration) {
	for range time.Tick(10 * time.Second) {
		if s.isIdle(after) {
			os.Exit(0)
		}
	}
}
