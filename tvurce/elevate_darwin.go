//go:build darwin

package main

import (
	"errors"
	"os/exec"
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

func openBrowser(url string) { exec.Command("open", url).Start() }
