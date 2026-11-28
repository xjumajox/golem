//go:build linux

package main

import (
	"errors"
	"os"
	"os/exec"
	"strings"
)

var errCanceled = errors.New("zrušeno – bez oprávnění správce nelze na disk zapsat")

func runElevated(job *Job, jobPath string) error {
	if os.Geteuid() == 0 {
		return runJob(job)
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	if _, err := exec.LookPath("pkexec"); err != nil {
		return errors.New("chybí pkexec – spusť Golem Tvůrce příkazem: sudo " + exe)
	}
	out, err := exec.Command("pkexec", exe, "zapis", "-uloha", jobPath).CombinedOutput()
	if err != nil {
		if ee, ok := err.(*exec.ExitError); ok && (ee.ExitCode() == 126 || ee.ExitCode() == 127) {
			return errCanceled
		}
		msg := strings.TrimSpace(string(out))
		if msg == "" {
			msg = err.Error()
		}
		return errors.New(msg)
	}
	return nil
}

func openBrowser(url string) {
	for _, b := range []string{"xdg-open", "sensible-browser", "firefox"} {
		if p, err := exec.LookPath(b); err == nil {
			exec.Command(p, url).Start()
			return
		}
	}
}
