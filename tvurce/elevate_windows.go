//go:build windows

package main

import (
	"errors"
	"os"
	"os/exec"
	"syscall"
	"unsafe"
)

var errCanceled = errors.New("zrušeno – bez oprávnění správce nelze na disk zapsat")

var (
	shell32       = syscall.NewLazyDLL("shell32.dll")
	shellExecuteW = shell32.NewProc("ShellExecuteW")
)

// runElevated spustí zapisovač přes UAC („Spustit jako správce“). Windows nečeká
// na jeho konec – průběh se sleduje přes soubor s průběhem.
func runElevated(job *Job, jobPath string) error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	verb, _ := syscall.UTF16PtrFromString("runas")
	file, _ := syscall.UTF16PtrFromString(exe)
	params, _ := syscall.UTF16PtrFromString(`zapis -uloha "` + jobPath + `"`)
	const swHide = 0
	r, _, _ := shellExecuteW.Call(0, uintptr(unsafe.Pointer(verb)), uintptr(unsafe.Pointer(file)),
		uintptr(unsafe.Pointer(params)), 0, swHide)
	if r <= 32 {
		if r == 5 { // SE_ERR_ACCESSDENIED – uživatel v UAC odmítl
			return errCanceled
		}
		return errors.New("nepodařilo se spustit zápis s oprávněním správce")
	}
	return errDetached
}

func openBrowser(url string) {
	cmd := exec.Command("rundll32", "url.dll,FileProtocolHandler", url)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	cmd.Start()
}
