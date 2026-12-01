package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"time"
)

// Výchozí adresa manifestu. Jde přepsat přepínačem -manifest nebo proměnnou GOLEM_MANIFEST.
const defaultManifestURL = "https://golem.bein.cz/manifest.json"

type Part struct {
	URL    string `json:"url"`
	Size   int64  `json:"velikost"`
	SHA256 string `json:"sha256"`
}

type Image struct {
	Name          string `json:"nazev"`
	Compression   string `json:"komprese"` // "gzip" nebo "zadna"
	Size          int64  `json:"velikost"`
	SHA256        string `json:"sha256"`
	RawSize       int64  `json:"rozbalena_velikost"`
	RawSHA256     string `json:"rozbaleny_sha256"`
	Parts         []Part `json:"casti"`
	PlaceholderAt int64  `json:"vypln_offset,omitempty"` // nepovinné, jen informativní
}

type Manifest struct {
	Version     string `json:"verze"`
	Date        string `json:"datum"`
	Image       Image  `json:"obraz"`
	MinDiskSize int64  `json:"minimalni_velikost_disku"`
	MinApp      string `json:"min_verze_aplikace"`
	Message     string `json:"zprava"`

	base *url.URL
}

// PartURL vrátí absolutní adresu části (relativní adresy jsou vůči manifestu).
func (m *Manifest) PartURL(p Part) (string, error) {
	u, err := url.Parse(p.URL)
	if err != nil {
		return "", err
	}
	if m.base != nil {
		u = m.base.ResolveReference(u)
	}
	return u.String(), nil
}

func (m *Manifest) validate() error {
	im := m.Image
	if m.Version == "" || im.Name == "" || len(im.Parts) == 0 {
		return fmt.Errorf("manifest je neúplný (chybí verze, název nebo části obrazu)")
	}
	if im.Compression != "gzip" && im.Compression != "zadna" {
		return fmt.Errorf("neznámá komprese %q", im.Compression)
	}
	var sum int64
	for i, p := range im.Parts {
		if p.URL == "" || p.Size <= 0 || len(p.SHA256) != 64 {
			return fmt.Errorf("část %d obrazu je v manifestu popsaná neúplně", i+1)
		}
		sum += p.Size
	}
	if sum != im.Size {
		return fmt.Errorf("součet velikostí částí (%d) nesedí s velikostí obrazu (%d)", sum, im.Size)
	}
	if im.RawSize <= 0 || im.RawSize%4096 != 0 {
		return fmt.Errorf("neplatná velikost rozbaleného obrazu")
	}
	return nil
}

func fetchManifest(src string) (*Manifest, error) {
	client := &http.Client{Timeout: 30 * time.Second}
	req, err := http.NewRequest("GET", src, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "GolemTvurce/"+appVersion)
	req.Header.Set("Cache-Control", "no-cache")
	resp, err := client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("nepodařilo se spojit s %s – jsi připojený k internetu? (%v)", src, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return nil, fmt.Errorf("server %s vrátil chybu %d", src, resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return nil, err
	}
	var m Manifest
	if err := json.Unmarshal(data, &m); err != nil {
		return nil, fmt.Errorf("manifest není platný JSON: %v", err)
	}
	if err := m.validate(); err != nil {
		return nil, err
	}
	m.base, _ = url.Parse(src)
	return &m, nil
}
