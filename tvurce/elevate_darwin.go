//go:build darwin

package main

import (
	"errors"
	"os"
	"os/exec"
	"strings"
)

var errCanceled = errors.New("zrušeno – bez hesla správce nelze na disk zapsat")

// runElevated na macOS zapisuje přímo v tomto procesu, jako běžný uživatel. Právo otevřít surový
// disk si vyžádá systémový authopen (viz openRaw): sám se zeptá na heslo správce a otevřený disk
// nám předá. Dřívější spuštění zapisovače přes osascript („with administrator privileges“) nešlo:
// macOS ho spouští mimo naši aplikaci, takže se na něj nevztahovalo povolení Úplného přístupu
// k disku, které uživatel aplikaci dal, a zápis končil „operation not permitted“.
func runElevated(job *Job, jobPath string) error {
	return runJob(job)
}

func shQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

func appleQuote(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

// runFirmwareElevated spustí `zapis firmware` s právy správce přes osascript (macOS se zeptá na heslo).
// Na surový disk to nestačí (viz výše), ale připojit EFI oddíl a zapsat soubory na něj ano.
func runFirmwareElevated(diskID string) error {
	if os.Geteuid() == 0 {
		return copyFirmwareRoot(diskID)
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	cmd := shQuote(exe) + " firmware -disk " + shQuote(diskID)
	script := "do shell script " + appleQuote(cmd) + " with administrator privileges with prompt " +
		appleQuote("Golem Tvůrce potřebuje ještě jednou heslo správce, aby na disk přidal firmware pro Wi-Fi z tohoto Macu.")
	out, err := exec.Command("osascript", "-e", script).CombinedOutput()
	if err != nil {
		if strings.Contains(string(out), "-128") {
			return errors.New("zadání hesla bylo zrušeno")
		}
		return errors.New(strings.TrimSpace(string(out)))
	}
	return nil
}

func openBrowser(url string) { exec.Command("open", url).Start() }
