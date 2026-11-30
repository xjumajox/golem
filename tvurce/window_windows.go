//go:build windows

package main

import (
	"fmt"
	"os"
	"strings"
	"time"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
	"github.com/jchv/go-webview2/webviewloader"
	"golang.org/x/sys/windows"
)

// Okno aplikace pro Windows: stránku enginu zobrazí Microsoft Edge WebView2 (je součástí
// Windows 11 a aktualizovaného Windows 10). Okno je ve stejném procesu jako engine, takže
// zavření okna ukončí celou aplikaci.

var (
	user32                = windows.NewLazySystemDLL("user32.dll")
	procCallWindowProcW   = user32.NewProc("CallWindowProcW")
	procSetWindowLongPtrW = user32.NewProc("SetWindowLongPtrW")
	procSendMessageW      = user32.NewProc("SendMessageW")
	procLoadImageW        = user32.NewProc("LoadImageW")
	procMessageBoxW       = user32.NewProc("MessageBoxW")
	procGetDpiForSystem   = user32.NewProc("GetDpiForSystem")
	procGetSystemMetrics  = user32.NewProc("GetSystemMetrics")
	kernel32              = windows.NewLazySystemDLL("kernel32.dll")
	procGetModuleHandleW  = kernel32.NewProc("GetModuleHandleW")
)

const (
	wmClose       = 0x0010
	wmSetIcon     = 0x0080
	iconSmall     = 0
	iconBig       = 1
	imageIcon     = 1
	lrDefaultSize = 0x00000040
	lrShared      = 0x00008000
	smCxSmIcon    = 49
	smCySmIcon    = 50
	mbYesNo       = 0x00000004
	mbIconWarning = 0x00000030
	mbDefButton2  = 0x00000100
	idYes         = 6
)

// webview2Available: je v počítači nainstalovaný Edge WebView2 Runtime?
func webview2Available() (string, bool) {
	v, err := webviewloader.GetInstalledVersion()
	return v, err == nil && v != ""
}

func systemDPI() int {
	if procGetDpiForSystem.Find() != nil {
		return 96
	}
	dpi, _, _ := procGetDpiForSystem.Call()
	if dpi < 96 {
		return 96
	}
	return int(dpi)
}

func wstr(s string) *uint16 {
	p, _ := windows.UTF16PtrFromString(s)
	return p
}

// setWindowIcon dá oknu (a tím i tlačítku na hlavním panelu) ikonu z prostředků programu.
func setWindowIcon(hwnd uintptr) bool {
	hinst, _, _ := procGetModuleHandleW.Call(0)
	name := wstr("APP") // název skupiny ikon, kterou vkládá tools/winres
	big, _, _ := procLoadImageW.Call(hinst, uintptr(unsafe.Pointer(name)), imageIcon, 0, 0, lrDefaultSize|lrShared)
	cx, _, _ := procGetSystemMetrics.Call(smCxSmIcon)
	cy, _, _ := procGetSystemMetrics.Call(smCySmIcon)
	small, _, _ := procLoadImageW.Call(hinst, uintptr(unsafe.Pointer(name)), imageIcon, cx, cy, lrShared)
	if big != 0 {
		procSendMessageW.Call(hwnd, wmSetIcon, iconBig, big)
	}
	if small != 0 {
		procSendMessageW.Call(hwnd, wmSetIcon, iconSmall, small)
	}
	return big != 0
}

// guardClose zachytí zavření okna: když se právě stahuje nebo zapisuje, nejdřív se zeptá.
func guardClose(hwnd uintptr, srv *server) {
	gwlpWndProc := ^uintptr(3) // -4
	var original uintptr
	proc := windows.NewCallback(func(h, msg, wp, lp uintptr) uintptr {
		if msg == wmClose && srv.isBusy() && !confirmQuit(h) {
			return 0
		}
		r, _, _ := procCallWindowProcW.Call(original, h, msg, wp, lp)
		return r
	})
	original, _, _ = procSetWindowLongPtrW.Call(hwnd, gwlpWndProc, proc)
}

func confirmQuit(hwnd uintptr) bool {
	text := wstr("Golem OS se právě stahuje nebo zapisuje.\n\nPočkej prosím, až to skončí. Když Golem Tvůrce ukončíš teď, disk může zůstat zapsaný jen napůl a nebude fungovat. Stahování můžeš zrušit tlačítkem v okně.\n\nChceš ho přesto ukončit?")
	title := wstr("Golem Tvůrce")
	r, _, _ := procMessageBoxW.Call(hwnd, uintptr(unsafe.Pointer(text)), uintptr(unsafe.Pointer(title)),
		mbYesNo|mbIconWarning|mbDefButton2)
	return r == idYes
}

// openWindow otevře okno aplikace a čeká na jeho zavření. Vrací false, když okno nejde otevřít
// (chybí WebView2) – pak volající použije prohlížeč. Při selfTestFile jen zkontroluje, že okno
// stránku načte a engine odpovídá, výsledek zapíše do souboru a skončí.
func openWindow(url string, srv *server, selfTestFile string) bool {
	version, ok := webview2Available()
	if !ok {
		if selfTestFile != "" {
			os.WriteFile(selfTestFile, []byte("CHYBA Edge WebView2 Runtime není nainstalovaný\n"), 0o644)
			os.Exit(1)
		}
		return false
	}

	dpi := systemDPI()
	scale := func(v int) int { return v * dpi / 96 }
	dataDir, _ := os.MkdirTemp("", "golem-tvurce-")
	if dataDir != "" {
		defer os.RemoveAll(dataDir) // nic se z okna neukládá
	}

	w := webview2.NewWithOptions(webview2.WebViewOptions{
		AutoFocus: true,
		DataPath:  dataDir,
		WindowOptions: webview2.WindowOptions{
			Title:  "Golem Tvůrce",
			Width:  uint(scale(880)),
			Height: uint(scale(780)),
			Center: true,
		},
	})
	if w == nil {
		if selfTestFile != "" {
			os.WriteFile(selfTestFile, []byte("CHYBA okno WebView2 se nepodařilo vytvořit\n"), 0o644)
			os.Exit(1)
		}
		return false
	}
	defer w.Destroy()

	hwnd := uintptr(w.Window())
	w.SetSize(scale(700), scale(620), webview2.HintMin)
	iconOK := setWindowIcon(hwnd)
	guardClose(hwnd, srv)

	if selfTestFile != "" {
		finish := func(ok bool, msg string) {
			line := "CHYBA " + msg
			code := 1
			if ok {
				line, code = "OK "+msg, 0
			}
			os.WriteFile(selfTestFile, []byte(line+"\n"), 0o644)
			os.Exit(code)
		}
		w.Bind("golemSelfTest", func(msg string) {
			good := strings.HasPrefix(msg, "Golem Tvůrce") && strings.HasSuffix(msg, "ping=200") && iconOK
			finish(good, fmt.Sprintf("WebView2 %s | %s | ikona z prostředků=%v", version, msg, iconOK))
		})
		// Stránka se načte, skript zavolá engine (/api/ping) a výsledek pošle zpátky do programu.
		w.Init(`window.addEventListener('load', function () {
			setTimeout(function () {
				fetch('/api/ping', {headers: {'X-Golem-Token': TOKEN}})
					.then(function (r) { return golemSelfTest(document.title + ' | ping=' + r.status); })
					.catch(function (e) { return golemSelfTest('chyba ' + e); });
			}, 800);
		});`)
		time.AfterFunc(60*time.Second, func() { finish(false, "časový limit") })
	}

	w.Navigate(url)
	w.Run()
	return true
}
