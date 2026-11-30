package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestIsIdle(t *testing.T) {
	s := &server{lastSeen: time.Now().Add(-10 * time.Minute)}
	if !s.isIdle(5 * time.Minute) {
		t.Fatal("bez hlášení déle než 5 minut a bez zápisu má být nečinný")
	}
	s.busy = true
	if s.isIdle(5 * time.Minute) {
		t.Fatal("při zápisu na disk se aplikace nesmí sama ukončit")
	}
	s.busy = false
	s.lastSeen = time.Now()
	if s.isIdle(5 * time.Minute) {
		t.Fatal("čerstvě hlášené okno není nečinné")
	}
}

func TestPingKeepsServerAlive(t *testing.T) {
	s := newServer("http://127.0.0.1:1/manifest.json")
	s.mu.Lock()
	s.lastSeen = time.Now().Add(-10 * time.Minute)
	s.mu.Unlock()
	ui := httptest.NewServer(s.routes())
	defer ui.Close()

	ping := func(token string) int {
		req, _ := http.NewRequest("GET", ui.URL+"/api/ping", nil)
		req.Header.Set("X-Golem-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		return resp.StatusCode
	}

	if code := ping("spatny"); code != http.StatusForbidden {
		t.Fatalf("ping bez správného tokenu má být 403, je %d", code)
	}
	if !s.isIdle(5 * time.Minute) {
		t.Fatal("zamítnutý ping nesmí obnovit čas posledního hlášení")
	}
	if code := ping(s.token); code != http.StatusOK {
		t.Fatalf("ping se správným tokenem má být 200, je %d", code)
	}
	if s.isIdle(5 * time.Minute) {
		t.Fatal("po pingu už aplikace nesmí být nečinná")
	}
}

func TestStatusReportsBuild(t *testing.T) {
	oldC, oldT := buildCommit, buildTime
	buildCommit, buildTime = "abc1234", "2026-11-30T13:37:00Z"
	defer func() { buildCommit, buildTime = oldC, oldT }()

	s := newServer("http://127.0.0.1:1/manifest.json")
	ui := httptest.NewServer(s.routes())
	defer ui.Close()
	req, _ := http.NewRequest("GET", ui.URL+"/api/stav", nil)
	req.Header.Set("X-Golem-Token", s.token)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var st struct {
		Verze    string            `json:"verze_aplikace"`
		Sestavni map[string]string `json:"sestaveni"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&st); err != nil {
		t.Fatal(err)
	}
	if st.Verze != appVersion || st.Sestavni["commit"] != "abc1234" || st.Sestavni["cas"] != "2026-11-30T13:37:00Z" {
		t.Fatalf("stav nehlásí sestavení: %+v", st)
	}
}

func TestProgressWarningJSON(t *testing.T) {
	b, _ := json.Marshal(Progress{Phase: "hotovo", Finished: true})
	if strings.Contains(string(b), "upozorneni") {
		t.Fatalf("prázdné upozornění se nemá posílat: %s", b)
	}
	b, _ = json.Marshal(Progress{Phase: "hotovo", Warning: "něco", Finished: true})
	if !strings.Contains(string(b), `"upozorneni":"něco"`) {
		t.Fatalf("upozornění chybí v JSONu (UI ho čte jako upozorneni): %s", b)
	}
}
