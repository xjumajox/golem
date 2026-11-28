//go:build darwin

package main

import (
	"errors"
	"os"
	"os/exec"
	"strings"
)

var errCanceled = errors.New("zrušeno – bez hesla správce nelze na disk zapsat")

func shQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

func appleQuote(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

// runElevated spustí zapisovač s právy správce (macOS se zeptá na heslo) a počká na konec.
func runElevated(job *Job, jobPath string) error {
	if os.Geteuid() == 0 {
		return runJob(job)
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	cmd := shQuote(exe) + " zapis -uloha " + shQuote(jobPath)
	script := "do shell script " + appleQuote(cmd) + " with administrator privileges with prompt " +
		appleQuote("Golem Tvůrce potřebuje heslo správce, aby mohl zapsat Golem OS na vybraný disk.")
	out, err := exec.Command("osascript", "-e", script).CombinedOutput()
	if err != nil {
		if strings.Contains(string(out), "-128") {
			return errCanceled
		}
		return errors.New(strings.TrimSpace(string(out)))
	}
	return nil
}

func openBrowser(url string) { exec.Command("open", url).Start() }
