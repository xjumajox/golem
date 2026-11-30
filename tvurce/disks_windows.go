//go:build windows

package main

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
)

func powershell(script string) (string, error) {
	cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	out, err := cmd.CombinedOutput()
	if err != nil {
		return string(out), fmt.Errorf("PowerShell: %v: %s", err, strings.TrimSpace(string(out)))
	}
	return string(out), nil
}

type winDisk struct {
	Number       int    `json:"Number"`
	FriendlyName string `json:"FriendlyName"`
	Size         int64  `json:"Size"`
	BusType      any    `json:"BusType"`
	IsBoot       bool   `json:"IsBoot"`
	IsSystem     bool   `json:"IsSystem"`
}

// Číselné hodnoty BusType z WMI (MSFT_Disk), když PowerShell vrátí číslo místo názvu.
var busNames = map[int]string{1: "SCSI", 2: "ATAPI", 3: "ATA", 4: "1394", 5: "SSA", 6: "Fibre Channel", 7: "USB",
	8: "RAID", 9: "iSCSI", 10: "SAS", 11: "SATA", 12: "SD", 13: "MMC", 15: "File Backed Virtual", 16: "Storage Spaces", 17: "NVMe"}

func listDisks() ([]Disk, error) {
	out, err := powershell("Get-Disk | Select-Object Number,FriendlyName,Size,@{n='BusType';e={[string]$_.BusType}},IsBoot,IsSystem | ConvertTo-Json -Compress")
	if err != nil {
		return nil, err
	}
	out = strings.TrimSpace(out)
	if out == "" {
		return nil, nil
	}
	var list []winDisk
	if strings.HasPrefix(out, "{") {
		var one winDisk
		if err := json.Unmarshal([]byte(out), &one); err != nil {
			return nil, err
		}
		list = []winDisk{one}
	} else if err := json.Unmarshal([]byte(out), &list); err != nil {
		return nil, err
	}
	var res []Disk
	for _, d := range list {
		bus := ""
		switch b := d.BusType.(type) {
		case string:
			bus = b
		case float64:
			bus = busNames[int(b)]
		}
		if n, err := strconv.Atoi(bus); err == nil {
			bus = busNames[n]
		}
		ext := bus == "USB" || bus == "SD" || bus == "MMC" || bus == "1394"
		res = append(res, Disk{
			ID:       strconv.Itoa(d.Number),
			Path:     `\\.\PhysicalDrive` + strconv.Itoa(d.Number),
			Name:     strings.TrimSpace(d.FriendlyName),
			Size:     d.Size,
			Bus:      bus,
			External: ext,
			System:   d.IsBoot || d.IsSystem,
		})
	}
	return res, nil
}

func prepareDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	// Smazat oddíly (Windows pak nedrží žádné svazky) a disk dočasně odpojit od systému.
	powershell(fmt.Sprintf("Clear-Disk -Number %s -RemoveData -RemoveOEM -Confirm:$false -ErrorAction SilentlyContinue", d.ID))
	_, err := powershell(fmt.Sprintf("Set-Disk -Number %s -IsOffline $true", d.ID))
	return err
}

func openDiskWrite(d *Disk) (*os.File, error) { return os.OpenFile(d.Path, os.O_RDWR, 0) }
func openDiskRead(d *Disk) (*os.File, error)  { return os.Open(d.Path) }

func finishDisk(d *Disk) error {
	if isTest(d) {
		return nil
	}
	powershell(fmt.Sprintf("Set-Disk -Number %s -IsOffline $false; Update-Disk -Number %s", d.ID, d.ID))
	return nil
}

func copyMacFirmware(d *Disk, log func(string)) error { return nil }

func releaseDisk() {}

func macIsT2() bool { return false }

func cmdFirmware(args []string) int { return 2 }

func syncDisk(f *os.File) error { return f.Sync() }

func ejectDisk(d *Disk) {}

func macFirmwareAvailable() bool { return false }
