package main

import (
	"fmt"
	"os"
	"os/exec"
	"strings"
)

// Disk je fyzický disk, na který lze zapsat Golem OS.
type Disk struct {
	ID       string `json:"id"`        // disk4 / 2 / sdb
	Path     string `json:"cesta"`     // /dev/rdisk4, \\.\PhysicalDrive2, /dev/sdb
	Name     string `json:"nazev"`     // výrobce a model
	Size     int64  `json:"velikost"`  // bajty
	Bus      string `json:"sbernice"`  // USB, Thunderbolt, NVMe…
	External bool   `json:"externi"`   // připojený zvenku (USB/Thunderbolt/SD)
	System   bool   `json:"systemovy"` // disk, ze kterého běží tento počítač – na ten se nikdy nezapisuje
}

// testDisk umožňuje vyzkoušet celý zápis na obyčejný soubor (GOLEM_TEST_DISK=/cesta/soubor).
func testDisk() (*Disk, bool) {
	p := os.Getenv("GOLEM_TEST_DISK")
	if p == "" {
		return nil, false
	}
	st, err := os.Stat(p)
	if err != nil {
		return nil, false
	}
	return &Disk{ID: "test", Path: p, Name: "Testovací soubor " + p, Size: st.Size(), Bus: "soubor", External: true}, true
}

func disks() ([]Disk, error) {
	if d, ok := testDisk(); ok {
		return []Disk{*d}, nil
	}
	return listDisks()
}

func findDisk(id string) (*Disk, error) {
	all, err := disks()
	if err != nil {
		return nil, err
	}
	for i := range all {
		if all[i].ID == id {
			return &all[i], nil
		}
	}
	return nil, fmt.Errorf("disk %s už není připojený", id)
}

func isTest(d *Disk) bool { return d.Bus == "soubor" && d.ID == "test" }

func run(name string, args ...string) (string, error) {
	out, err := exec.Command(name, args...).CombinedOutput()
	if err != nil {
		return string(out), fmt.Errorf("%s %s: %v: %s", name, strings.Join(args, " "), err, strings.TrimSpace(string(out)))
	}
	return string(out), nil
}

func humanSize(n int64) string {
	const gb = 1000 * 1000 * 1000
	if n >= 1000*gb {
		return fmt.Sprintf("%.1f TB", float64(n)/1000/gb)
	}
	return fmt.Sprintf("%.0f GB", float64(n)/gb)
}

// withBootMenu vrátí loader.conf systemd-boot s viditelnou nabídkou (timeout v sekundách). Disk vytvořený
// na Macu s čipem T2 ji potřebuje: položka mac-t2 (jádro s klávesnicí a touchpadem) se vybírá ručně.
// Běžný disk má timeout 0, tedy tichý start bez nabídky.
func withBootMenu(conf string, seconds int) string {
	line := fmt.Sprintf("timeout %d", seconds)
	lines := strings.Split(conf, "\n")
	for i, l := range lines {
		if strings.HasPrefix(strings.TrimSpace(l), "timeout") {
			lines[i] = line
			return strings.Join(lines, "\n")
		}
	}
	return line + "\n" + conf
}
