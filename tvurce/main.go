// Golem Tvůrce – vytvoří přenosnou verzi Golem OS na externí SSD.
//
// Aplikace je malá: samotný systém (obraz disku) stáhne z bein.cz/golem podle
// manifestu, ověří kontrolní součty, zapíše na vybraný disk a zkontroluje zápis.
// Ovládá se v prohlížeči (lokální stránka na 127.0.0.1).
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"time"
)

func main() {
	if len(os.Args) > 1 {
		switch os.Args[1] {
		case "zapis":
			os.Exit(cmdWrite(os.Args[2:]))
		case "firmware":
			os.Exit(cmdFirmware(os.Args[2:]))
		case "disky":
			list, err := disks()
			if err != nil {
				fmt.Fprintln(os.Stderr, err)
				os.Exit(1)
			}
			out, _ := json.MarshalIndent(list, "", "  ")
			fmt.Println(string(out))
			return
		case "verze", "-verze", "--version":
			fmt.Println("Golem Tvůrce", appVersion, "(sestavení "+buildCommit+" "+buildTime+")")
			return
		}
	}

	manifestURL := flag.String("manifest", envOr("GOLEM_MANIFEST", defaultManifestURL), "adresa manifest.json")
	port := flag.Int("port", 0, "port lokální stránky (0 = libovolný volný)")
	noBrowser := flag.Bool("bez-prohlizece", false, "neotevírat prohlížeč automaticky")
	idle := flag.Duration("necinnost", 5*time.Minute, "po jak dlouhé době bez okna prohlížeče se aplikace sama ukončí")
	embedded := flag.Bool("okno", false, "režim vloženého okna aplikace: neotevírá prohlížeč, adresu a stav zápisu píše na standardní výstup a skončí, když se zavře standardní vstup")
	windowTest := flag.String("zkouska-okna", "", "Windows: otevře okno, ověří stránku a výsledek zapíše do tohoto souboru (kontrola při sestavení)")
	flag.Parse()

	srv := newServer(*manifestURL)
	ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", *port))
	if err != nil {
		fmt.Fprintln(os.Stderr, "Nelze spustit lokální stránku:", err)
		os.Exit(1)
	}
	url := fmt.Sprintf("http://127.0.0.1:%d/", ln.Addr().(*net.TCPAddr).Port)
	httpSrv := &http.Server{Handler: srv.routes(), ReadHeaderTimeout: 10 * time.Second}
	serveErr := make(chan error, 1)
	go func() { serveErr <- httpSrv.Serve(ln) }()
	if *embedded {
		// Okno aplikace (na macOS nativní obálka s WKWebView) si adresu a stav přečte odsud
		// a řídí život enginu: zavře-li se vstup (okno skončilo, i násilně), končíme taky.
		srv.onBusy = func(b bool) {
			v := 0
			if b {
				v = 1
			}
			fmt.Printf("GOLEM_BUSY %d\n", v)
		}
		fmt.Printf("GOLEM_URL %s\n", url)
		go exitWhenStdinCloses()
	} else {
		// Windows: vlastní okno aplikace (Edge WebView2) ve stejném procesu; zavření okna = konec.
		// Jinde nebo bez WebView2 se stránka otevře v prohlížeči.
		if !*noBrowser && openWindow(url, srv, *windowTest) {
			os.Exit(0)
		}
		fmt.Println("Golem Tvůrce běží na", url)
		fmt.Println("Ukončíš ho tlačítkem v okně nebo zavřením tohoto okna. Když zavřeš jen okno prohlížeče, ukončí se sám asi za", *idle)
		if !*noBrowser {
			go func() { time.Sleep(300 * time.Millisecond); openBrowser(url) }()
		}
		go srv.idleExit(*idle)
	}
	if err := <-serveErr; err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

// exitWhenStdinCloses ukončí aplikaci, až rodič (okno aplikace) zavře standardní vstup nebo skončí.
func exitWhenStdinCloses() {
	io.Copy(io.Discard, os.Stdin)
	os.Exit(0)
}

func envOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func cmdWrite(args []string) int {
	fs := flag.NewFlagSet("zapis", flag.ExitOnError)
	jobPath := fs.String("uloha", "", "soubor s úlohou (JSON)")
	fs.Parse(args)
	job, err := readJob(*jobPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "Nelze načíst úlohu:", err)
		return 2
	}
	if err := runJob(job); err != nil {
		fmt.Fprintln(os.Stderr, "Chyba:", err)
		return 1
	}
	return 0
}
