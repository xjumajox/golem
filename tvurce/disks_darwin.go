//go:build darwin

package main

import (
	"bytes"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
)

// isTranslated: běží aplikace přes Rosettu na Macu s Apple Silicon?
func isTranslated() bool {
	out, err := exec.Command("sysctl", "-n", "sysctl.proc_translated").Output()
	return err == nil && strings.TrimSpace(string(out)) == "1"
}

func info(dev string) (map[string]any, error) {
	out, err := exec.Command("diskutil", "info", "-plist", dev).Output()
	if err != nil {
		msg := err.Error()
		if ee, ok := err.(*exec.ExitError); ok && len(bytes.TrimSpace(ee.Stderr)) > 0 {
			msg += ": " + string(bytes.TrimSpace(ee.Stderr))
		}
		return nil, fmt.Errorf("diskutil info %s: %s", dev, msg)
	}
	v, err := parsePlist(bytes.NewReader(out))
	if err != nil {
		return nil, err
	}
	m, _ := v.(map[string]any)
	return m, nil
}

// bootPhysicalDisk najde fyzický disk, ze kterého běží macOS (přes APFS kontejner).
func bootPhysicalDisks() map[string]bool {
	res := map[string]bool{}
	root, err := info("/")
	if err != nil {
		return res
	}
	parent := plistString(root, "ParentWholeDisk")
	res[parent] = true
	if p, err := info(parent); err == nil {
		if stores, ok := p["APFSPhysicalStores"].([]any); ok {
			for _, s := range stores {
				if sm, ok := s.(map[string]any); ok {
					st := plistString(sm, "APFSPhysicalStore")
					if i := strings.LastIndex(st, "s"); i > 4 {
						st = st[:i]
					}
					res[st] = true
				}
			}
		}
	}
	return res
}

func listDisks() ([]Disk, error) {
	out, err := exec.Command("diskutil", "list", "-plist", "physical").Output()
	if err != nil {
		return nil, fmt.Errorf("diskutil list: %v", err)
	}
	v, err := parsePlist(bytes.NewReader(out))
	if err != nil {
		return nil, err
	}
	top, _ := v.(map[string]any)
	whole, _ := top["WholeDisks"].([]any)
	boot := bootPhysicalDisks()
	var res []Disk
	for _, w := range whole {
		id, _ := w.(string)
		m, err := info(id)
		if err != nil {
			continue
		}
		if plistString(m, "VirtualOrPhysical") == "Virtual" {
			continue
		}
		name := plistString(m, "MediaName")
		if name == "" {
			name = plistString(m, "IORegistryEntryName")
		}
		bus := plistString(m, "BusProtocol")
		internal := plistBool(m, "Internal")
		ext := !internal || plistBool(m, "RemovableMedia") || plistBool(m, "Removable") || bus == "USB" || bus == "Thunderbolt"
		res = append(res, Disk{
			ID:       id,
			Path:     "/dev/r" + id,
			Name:     strings.TrimSpace(name),
			Size:     plistInt(m, "TotalSize", "Size"),
			Bus:      bus,
			External: ext,
			System:   boot[id],
		})
	}
	return res, nil
}

func prepareDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	_, err := run("diskutil", "unmountDisk", "force", "/dev/"+d.ID)
	return err
}

// authopen je systémový nástroj Applu, který otevře zařízení a předá nám otevřený soubor.
const authopenPath = "/usr/libexec/authopen"

// openRaw otevře zařízení. Surový disk (/dev/…) otevírá přes authopen: ten se sám zeptá na heslo
// správce a macOS ho k disku pustí, i když vlastní proces ne („operation not permitted“).
// Tak to dělá i Raspberry Pi Imager. authopen spouštíme přímo z aplikace, takže se na zápis
// vztahuje povolení, které uživatel aplikaci dal (Úplný přístup k disku). Obyčejný soubor
// (zkušební „disk“) a proces běžící jako root otevíráme napřímo, authopen je až záloha.
func openRaw(path string, flag int) (*os.File, error) {
	if os.Geteuid() != 0 && strings.HasPrefix(path, "/dev/") {
		f, err := openViaHelper(authopenPath, path, flag)
		if err != nil && isCanceled(err) {
			return nil, errCanceled
		}
		return f, err
	}
	f, err := os.OpenFile(path, flag, 0)
	if err == nil || !errors.Is(err, syscall.EPERM) {
		return f, err
	}
	af, aerr := openViaHelper(authopenPath, path, flag)
	if aerr != nil {
		return nil, fmt.Errorf("%w; authopen: %v", err, aerr)
	}
	return af, nil
}

// isCanceled: uživatel v okně s heslem zvolil „Zrušit“ (chyba -60006, errAuthorizationCanceled).
func isCanceled(err error) bool {
	s := strings.ToLower(err.Error())
	return strings.Contains(s, "-60006") || strings.Contains(s, "cancel")
}

func isPermission(err error) bool {
	return errors.Is(err, syscall.EPERM) || strings.Contains(strings.ToLower(err.Error()), "not permitted")
}

// Zápisový popisovač získaný přes authopen si necháme i na kontrolní čtení. Surový disk se
// nekešuje, takže čtení tím samým popisovačem zápis opravdu ověří, a uživatel nemusí zadávat
// heslo podruhé.
var (
	rwMu    sync.Mutex
	rwCache *os.File
)

// openDiskWrite otevře surový disk k zápisu. Když ani authopen nepomůže, je to skoro jistě
// chybějící Úplný přístup k disku – uživateli k tomu dáme návod, samotná hláška mu nic neřekne.
func openDiskWrite(d *Disk) (*os.File, error) {
	f, err := openRaw(d.Path, os.O_RDWR)
	if err != nil && !isTest(d) {
		// prepareDisk disk odpojil. Když se na něj nepodaří zapsat, vrať ho zpátky do Finderu,
		// ať uživateli nezůstane „zmizelý“ (zatím se na něj nic nezapsalo).
		exec.Command("diskutil", "mountDisk", "/dev/"+d.ID).Run()
	}
	if err == nil {
		if !isTest(d) {
			if c, derr := dupFile(f); derr == nil {
				rwMu.Lock()
				rwCache = c
				rwMu.Unlock()
			}
		}
		return f, nil
	}
	if errors.Is(err, errCanceled) {
		return nil, err
	}
	if isPermission(err) {
		return nil, fmt.Errorf("macOS nepustilo Golem Tvůrce zapisovat na disk (%v). "+
			"Povol mu Úplný přístup k disku: přesuň Golem Tvůrce do složky Aplikace, otevři "+
			"Předvolby systému → Zabezpečení a soukromí → Soukromí → Úplný přístup k disku "+
			"(na novějším macOS Nastavení systému → Soukromí a zabezpečení), odemkni zámek, "+
			"klikni na + a přidej Golem Tvůrce. Pak ho úplně zavři, spusť znovu a zkus to ještě jednou", err)
	}
	return nil, err
}

func openDiskRead(d *Disk) (*os.File, error) {
	rwMu.Lock()
	c := rwCache
	rwMu.Unlock()
	if c != nil {
		return dupFile(c)
	}
	return openRaw(d.Path, os.O_RDONLY)
}

// syncDisk vyprázdní zápisovou vyrovnávací paměť disku. Surové zařízení /dev/rdiskN ale
// F_FULLFSYNC (kterým Go na macOS Sync dělá) nezná a vrací ENOTTY („inappropriate ioctl for
// device“). Surový zápis je beze vyrovnávací paměti systému, takže to není chyba. Zbytek
// paměti disku se vyprázdní odpojením (ejectDisk).
func syncDisk(f *os.File) error {
	err := f.Sync()
	if errors.Is(err, syscall.ENOTTY) || errors.Is(err, syscall.ENOTSUP) || errors.Is(err, syscall.EINVAL) {
		return nil
	}
	return err
}

// ejectDisk odpojí hotový disk, ať ho uživatel může rovnou vytáhnout a macOS si nestěžuje.
// Selhání nevadí, zápis je v tu chvíli hotový a zkontrolovaný.
func ejectDisk(d *Disk) {
	if isTest(d) {
		return
	}
	run("diskutil", "unmountDisk", "/dev/"+d.ID)
	run("diskutil", "eject", "/dev/"+d.ID)
}

// releaseDisk zavře popisovač disku, který si zapisovač nechal na kontrolní čtení.
func releaseDisk() {
	rwMu.Lock()
	defer rwMu.Unlock()
	if rwCache != nil {
		rwCache.Close()
		rwCache = nil
	}
}

func finishDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	exec.Command("sync").Run()
	return nil
}

var (
	t2Once sync.Once
	t2     bool
)

// macIsT2: má tento Mac čip Apple T2 (Mac 2018–2020)? Jen ty potřebují firmware pro Wi-Fi a mají
// zvláštní zabezpečené spouštění (externí disk se bez povolení v nabídce vůbec neukáže).
func macIsT2() bool {
	t2Once.Do(func() {
		out, err := exec.Command("system_profiler", "SPiBridgeDataType").Output()
		t2 = err == nil && bytes.Contains(out, []byte("T2"))
	})
	return t2
}

// Jen Mac s čipem T2 potřebuje firmware, který se kopíruje na disk (Wi-Fi a Bluetooth pod Linuxem).
func macFirmwareAvailable() bool {
	if runtime.GOARCH != "amd64" || isTranslated() || !macIsT2() {
		return false
	}
	st, err := os.Stat("/usr/share/firmware/wifi")
	return err == nil && st.IsDir()
}

// copyMacFirmware zkopíruje firmware Wi-Fi a Bluetooth z tohoto Macu na EFI oddíl
// nového disku. Linux ho při startu na Macu s čipem T2 načte (viz nix/portable.nix).
// EFI oddíl obyčejnému uživateli macOS nepřipojí (kDAReturnNotPermitted), proto se vlastní
// kopírování dělá v podprocesu s právy správce (zapis firmware, ještě jedno zadání hesla).
func copyMacFirmware(d *Disk, log func(string)) error {
	if isTest(d) || !macFirmwareAvailable() {
		return nil
	}
	esp := d.ID + "s1"
	// Po zavření disku macOS teprve načítá nové oddíly, trvá to i několik vteřin.
	var err error
	for i := 0; i < 60; i++ {
		if _, err = info(esp); err == nil {
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	if err != nil {
		return fmt.Errorf("macOS po zápisu nenačetl EFI oddíl nového disku: %v", err)
	}
	return runFirmwareElevated(d.ID)
}

var diskIDRe = regexp.MustCompile(`^disk[0-9]+$`)

// cmdFirmware: `golem-tvurce firmware -disk diskN`, běží s právy správce (viz copyMacFirmware).
func cmdFirmware(args []string) int {
	fs := flag.NewFlagSet("firmware", flag.ExitOnError)
	id := fs.String("disk", "", "identifikátor disku, např. disk2")
	fs.Parse(args)
	if err := copyFirmwareRoot(*id); err != nil {
		fmt.Fprintln(os.Stderr, "Chyba:", err)
		return 1
	}
	return 0
}

// copyFirmwareRoot připojí EFI oddíl disku, zkopíruje firmware a disk odpojí. Běží jako root, takže
// nejdřív znovu ověří, že jde o existující, nesystémový disk (stejně jako zapisovač).
func copyFirmwareRoot(id string) error {
	if !diskIDRe.MatchString(id) {
		return fmt.Errorf("neplatný disk %q", id)
	}
	d, err := findDisk(id)
	if err != nil {
		return err
	}
	if d.System {
		return errors.New("tohle je systémový disk tohoto počítače – na něj Golem Tvůrce nikdy nezapisuje")
	}
	esp := d.ID + "s1"
	if out, err := run("diskutil", "mount", esp); err != nil {
		return fmt.Errorf("EFI oddíl nového disku se nepodařilo připojit: %v (%s)", err, strings.TrimSpace(out))
	}
	m, err := info(esp)
	if err != nil {
		return err
	}
	mp := plistString(m, "MountPoint")
	if mp == "" {
		return fmt.Errorf("EFI oddíl nového disku se nepodařilo připojit")
	}
	dst := filepath.Join(mp, "golem", "apple-firmware")
	for _, sub := range []string{"wifi", "bluetooth"} {
		src := filepath.Join("/usr/share/firmware", sub)
		if _, err := os.Stat(src); err != nil {
			continue
		}
		if err := copyTree(src, filepath.Join(dst, sub)); err != nil {
			return err
		}
	}
	// Na disku s firmwarem z Macu T2 musí být vidět nabídka zavaděče (výběr jádra mac-t2).
	if conf := filepath.Join(mp, "loader", "loader.conf"); fileExists(conf) {
		if b, err := os.ReadFile(conf); err == nil {
			os.WriteFile(conf, []byte(withBootMenu(string(b), 4)), 0o644)
		}
	}
	exec.Command("sync").Run()
	run("diskutil", "unmountDisk", "/dev/"+d.ID)
	return nil
}

func fileExists(p string) bool {
	st, err := os.Stat(p)
	return err == nil && st.Mode().IsRegular()
}

func copyTree(src, dst string) error {
	return filepath.Walk(src, func(p string, fi os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(src, p)
		target := filepath.Join(dst, rel)
		if fi.IsDir() {
			return os.MkdirAll(target, 0o755)
		}
		if !fi.Mode().IsRegular() {
			return nil
		}
		in, err := os.Open(p)
		if err != nil {
			return err
		}
		defer in.Close()
		out, err := os.Create(target)
		if err != nil {
			return err
		}
		if _, err := io.Copy(out, in); err != nil {
			out.Close()
			return err
		}
		return out.Close()
	})
}
