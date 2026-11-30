// Golem Tvůrce – okno aplikace pro macOS.
//
// Tohle je jen obálka. V okně zobrazí webové rozhraní, které poskytuje engine
// (`golem-tvurce -okno`, leží vedle v balíčku aplikace). Engine se spustí jako podřízený
// proces a skončí spolu s oknem. Zápis na disk dělá engine, ne tato obálka.
//
// Dorozumění s enginem: engine píše na standardní výstup řádky
//   GOLEM_URL http://127.0.0.1:PORT/   adresa stránky, kterou se má okno načíst
//   GOLEM_BUSY 1 | 0                   právě začalo / skončilo stahování a zápis
// a končí, když se mu zavře standardní vstup (okno skončilo, i násilně).
//
// Přepínač --self-test (jen pro kontrolu při sestavení): okno otevře, počká na načtení stránky,
// vypíše výsledek a skončí s kódem 0 (v pořádku) nebo 1 (chyba).

import Cocoa
import WebKit

let selfTest = CommandLine.arguments.contains("--self-test")

// MARK: - Engine

final class Engine {
    private let process = Process()
    private let stdinPipe = Pipe()
    private let stdoutPipe = Pipe()
    private var buffer = Data()

    var onURL: ((URL) -> Void)?
    var onBusy: ((Bool) -> Void)?
    var onExit: ((Int32) -> Void)?

    func start() throws {
        let dir = Bundle.main.executableURL!.deletingLastPathComponent()
        process.executableURL = dir.appendingPathComponent("golem-tvurce")
        process.arguments = ["-okno"]
        process.standardInput = stdinPipe
        process.standardOutput = stdoutPipe
        process.standardError = FileHandle.nullDevice
        stdoutPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            self?.consume(data)
        }
        process.terminationHandler = { [weak self] p in
            DispatchQueue.main.async { self?.onExit?(p.terminationStatus) }
        }
        try process.run()
    }

    private func consume(_ data: Data) {
        buffer.append(data)
        while let newline = buffer.firstIndex(of: 10) {
            let line = String(decoding: buffer[buffer.startIndex..<newline], as: UTF8.self)
            buffer.removeSubrange(buffer.startIndex...newline)
            handle(line)
        }
    }

    private func handle(_ line: String) {
        DispatchQueue.main.async {
            if line.hasPrefix("GOLEM_URL "), let url = URL(string: String(line.dropFirst("GOLEM_URL ".count))) {
                self.onURL?(url)
            } else if line.hasPrefix("GOLEM_BUSY ") {
                self.onBusy?(line.hasSuffix("1"))
            }
        }
    }

    func stop() {
        try? stdinPipe.fileHandleForWriting.close()
        if process.isRunning { process.terminate() }
    }
}

// MARK: - Aplikace

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate {
    private let engine = Engine()
    private var window: NSWindow!
    private var web: WKWebView!
    private var baseURL: URL?
    private var busy = false
    private var engineGone = false
    private var quitConfirmed = false

    // MARK: start

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        buildMenu()
        buildWindow()

        engine.onURL = { [weak self] url in
            guard let self = self else { return }
            self.baseURL = url
            self.web.load(URLRequest(url: url))
        }
        engine.onBusy = { [weak self] value in self?.busy = value }
        engine.onExit = { [weak self] code in self?.engineExited(code) }

        do {
            try engine.start()
        } catch {
            engineGone = true
            let alert = NSAlert()
            alert.alertStyle = .critical
            alert.messageText = "Golem Tvůrce se nepodařilo spustit"
            alert.informativeText = "Součást aplikace se nespustila: \(error.localizedDescription)\n\nStáhni Golem Tvůrce znovu z bein.cz/golem."
            alert.runModal()
            finishSelfTest(false, "engine se nespustil: \(error.localizedDescription)")
            NSApp.terminate(nil)
            return
        }
        NSApp.activate(ignoringOtherApps: true)

        if selfTest {
            DispatchQueue.main.asyncAfter(deadline: .now() + 90) { [weak self] in
                self?.finishSelfTest(false, "časový limit")
            }
        }
    }

    private func buildWindow() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = WKWebsiteDataStore.nonPersistent() // nic se neukládá na disk
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.loadHTMLString(
            "<html><body style=\"margin:0;height:100vh;display:flex;align-items:center;justify-content:center;"
                + "font:15px -apple-system,sans-serif;color:#6b665e;background:#f2f0ea\">Spouštím Golem Tvůrce…</body></html>",
            baseURL: nil)

        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 880, height: 780),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered, defer: false)
        window.title = "Golem Tvůrce"
        window.contentView = web
        window.minSize = NSSize(width: 700, height: 620)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()
        window.makeKeyAndOrderFront(nil)
    }

    private func buildMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        main.addItem(appItem)
        let appMenu = NSMenu()
        appItem.submenu = appMenu
        appMenu.addItem(withTitle: "O aplikaci Golem Tvůrce",
                        action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Skrýt Golem Tvůrce", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Ukončit Golem Tvůrce", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")

        // Bez nabídky Úpravy by v okně nefungovalo ⌘C, ⌘V a ⌘A (jméno, heslo).
        let editItem = NSMenuItem()
        main.addItem(editItem)
        let edit = NSMenu(title: "Úpravy")
        editItem.submenu = edit
        edit.addItem(withTitle: "Vyjmout", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Kopírovat", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Vložit", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Vybrat vše", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")

        let windowItem = NSMenuItem()
        main.addItem(windowItem)
        let windowMenu = NSMenu(title: "Okno")
        windowItem.submenu = windowMenu
        windowMenu.addItem(withTitle: "Minimalizovat", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Zavřít okno", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.windowsMenu = windowMenu

        NSApp.mainMenu = main
    }

    // MARK: ukončení

    /// Když se právě stahuje nebo zapisuje, zeptáme se, než aplikaci ukončíme.
    private func allowQuit() -> Bool {
        if quitConfirmed || !busy || engineGone { return true }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Golem OS se právě stahuje nebo zapisuje"
        alert.informativeText = "Počkej prosím, až to skončí. Když Golem Tvůrce ukončíš teď, disk může zůstat zapsaný jen napůl a nebude fungovat. Stahování můžeš zrušit tlačítkem v okně."
        alert.addButton(withTitle: "Počkám")
        alert.addButton(withTitle: "Ukončit přesto")
        quitConfirmed = alert.runModal() == .alertSecondButtonReturn
        return quitConfirmed
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool { allowQuit() }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        allowQuit() ? .terminateNow : .terminateCancel
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) { engine.stop() }

    private func engineExited(_ code: Int32) {
        engineGone = true
        if code != 0 && !selfTest {
            let alert = NSAlert()
            alert.alertStyle = .critical
            alert.messageText = "Golem Tvůrce se neočekávaně ukončil"
            alert.informativeText = "Spusť ho prosím znovu. Kdyby se to opakovalo, napiš na bein.cz/golem."
            alert.runModal()
        }
        NSApp.terminate(nil) // normální konec = tlačítko „Zavřít Golem Tvůrce“ ve stránce
    }

    // MARK: navigace – okno smí zobrazit jen stránku vlastního enginu

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.cancel)
            return
        }
        if url.scheme == "about" || (url.host == baseURL?.host && url.port == baseURL?.port) {
            decisionHandler(.allow)
            return
        }
        if url.scheme == "http" || url.scheme == "https" { NSWorkspace.shared.open(url) } // cizí odkazy do prohlížeče
        decisionHandler(.cancel)
    }

    // MARK: kontrola při sestavení (--self-test)

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard selfTest, let base = baseURL, webView.url?.host == base.host, webView.url?.port == base.port else { return }
        // Skript stránky musí běžet a dosáhnout na engine: zavoláme /api/ping a za chvíli se zeptáme na výsledek.
        let ping = "window.__ping = 'čekám'; fetch('/api/ping', {headers: {'X-Golem-Token': TOKEN}})"
            + ".then(r => { window.__ping = String(r.status) }).catch(e => { window.__ping = 'chyba ' + e })"
        webView.evaluateJavaScript(ping, completionHandler: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let self = self else { return }
            webView.evaluateJavaScript("document.title + ' | ping=' + window.__ping") { value, error in
                let text = (value as? String) ?? "\(String(describing: value)) \(String(describing: error))"
                let ok = text.hasPrefix("Golem Tvůrce") && text.hasSuffix("ping=200")
                self.finishSelfTest(ok, "okno=\"\(self.window.title)\" stránka=\"\(text)\" adresa=\(base)")
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finishSelfTest(false, "stránku se nepodařilo načíst: \(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        finishSelfTest(false, "načtení stránky selhalo: \(error.localizedDescription)")
    }

    private func finishSelfTest(_ ok: Bool, _ message: String) {
        guard selfTest else { return }
        print(ok ? "SELFTEST OK \(message)" : "SELFTEST CHYBA \(message)")
        fflush(stdout)
        engine.stop()
        exit(ok ? 0 : 1)
    }
}

let application = NSApplication.shared
let appDelegate = App()
application.delegate = appDelegate
application.run()
