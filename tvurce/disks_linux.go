//go:build linux

package main

import (
	"encoding/json"
	"os"
	"os/exec"
	"strings"
	"syscall"
)

type lsblkDev struct {
	Name     string      `json:"name"`
	Path     string      `json:"path"`
	Size     json.Number `json:"size"`
	Model    string      `json:"model"`
	Vendor   string      `json:"vendor"`
	Tran     string      `json:"tran"`
	Rm       any         `json:"rm"`
	Hotplug  any         `json:"hotplug"`
	Type     string      `json:"type"`
	Children []lsblkDev  `json:"children"`
}

func truthy(v any) bool {
	switch x := v.(type) {
	case bool:
		return x
	case string:
		return x == "1" || x == "true"
	case float64:
		return x == 1
	}
	return false
}

// systemDisks vrátí disky, na kterých leží důležité oddíly běžícího systému.
func systemDisks() map[string]bool {
	res := map[string]bool{}
	for _, mp := range []string{"/", "/boot", "/boot/efi", "/efi", "/home", "/nix", "/usr", "/var"} {
		src, err := exec.Command("findmnt", "-n", "-o", "SOURCE", "--target", mp).Output()
		if err != nil {
			continue
		}
		s := strings.TrimSpace(strings.SplitN(string(src), "[", 2)[0])
		out, err := exec.Command("lsblk", "-s", "-l", "-n", "-p", "-o", "NAME,TYPE", s).Output()
		if err != nil {
			continue
		}
		for _, ln := range strings.Split(string(out), "\n") {
			f := strings.Fields(ln)
			if len(f) == 2 && f[1] == "disk" {
				res[f[0]] = true
			}
		}
	}
	return res
}

func listDisks() ([]Disk, error) {
	out, err := exec.Command("lsblk", "-J", "-b", "-d", "-o", "NAME,PATH,SIZE,MODEL,VENDOR,TRAN,RM,HOTPLUG,TYPE").Output()
	if err != nil {
		return nil, err
	}
	var data struct {
		Devs []lsblkDev `json:"blockdevices"`
	}
	if err := json.Unmarshal(out, &data); err != nil {
		return nil, err
	}
	sys := systemDisks()
	var res []Disk
	for _, d := range data.Devs {
		if d.Type != "disk" || strings.HasPrefix(d.Name, "zram") || strings.HasPrefix(d.Name, "loop") {
			continue
		}
		size, _ := d.Size.Int64()
		if size == 0 {
			continue
		}
		bus := strings.ToUpper(d.Tran)
		ext := truthy(d.Rm) || truthy(d.Hotplug) || d.Tran == "usb" || d.Tran == "mmc"
		name := strings.TrimSpace(strings.TrimSpace(d.Vendor) + " " + strings.TrimSpace(d.Model))
		if name == "" {
			name = d.Name
		}
		res = append(res, Disk{ID: d.Name, Path: d.Path, Name: name, Size: size, Bus: bus, External: ext, System: sys[d.Path]})
	}
	return res, nil
}

func prepareDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	out, _ := exec.Command("lsblk", "-l", "-n", "-p", "-o", "NAME,MOUNTPOINT", d.Path).Output()
	for _, ln := range strings.Split(string(out), "\n") {
		f := strings.Fields(ln)
		if len(f) >= 2 && f[1] != "" {
			if _, err := run("umount", f[0]); err != nil {
				return err
			}
		}
	}
	return nil
}

func openDiskWrite(d *Disk) (*os.File, error) {
	if isTest(d) {
		return os.OpenFile(d.Path, os.O_RDWR, 0)
	}
	return os.OpenFile(d.Path, os.O_RDWR|syscall.O_EXCL, 0)
}

func openDiskRead(d *Disk) (*os.File, error) { return os.Open(d.Path) }

func finishDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	exec.Command("sync").Run()
	exec.Command("blockdev", "--rereadpt", d.Path).Run()
	return nil
}

func copyMacFirmware(d *Disk, log func(string)) error { return nil }

func releaseDisk() {}

func macIsT2() bool { return false }

func cmdFirmware(args []string) int { return 2 }

func syncDisk(f *os.File) error { return f.Sync() }

func ejectDisk(d *Disk) {}

func macFirmwareAvailable() bool { return false }
