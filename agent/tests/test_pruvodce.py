"""Testy úvodního průvodce: zabezpečení stránky, stav AI, zkouška modelu, stahování a nastavení."""
import hashlib
import http.client
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import _env  # noqa: F401  (nastaví domovskou složku a konfiguraci na dočasné)
from _env import TMP
from mock_ollama import MockOllama

from golem import config as gconfig
from golem import firstboot, katalog, pruvodce

HW = {"ram_gb": 15.5, "vram_gb": 0.0, "gpu": ""}


class Server:
    def __init__(self, ollama: MockOllama) -> None:
        cfg = gconfig.load()
        cfg.update(ollama_url=ollama.url, model="test", bundled_model="test",
                   tier_models={"nano": "test", "mini": "mini:4b", "maly": "maly:9b", "stredni": "s:12b", "velky": "v:27b"})
        for k in ("whisper_model", "piper_voice", "vosk_model"):
            cfg[k] = str(Path(TMP) / k)
            Path(cfg[k]).write_text("x")
        # Konfigurace zůstává podvržená po celou dobu, i když průvodce ve stavu volá reload().
        self._cfg_patch = mock.patch.object(gconfig, "load", return_value=cfg)
        self._cfg_patch.start()
        self.st = pruvodce.State("tajne")
        self.cfg = cfg
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), pruvodce.make_handler(self.st))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def req(self, method, path, body=None, token="tajne", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if token is not None:
            headers["X-Golem-Token"] = token
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, raw

    def api(self, method, path, body=None):
        code, raw = self.req(method, path, body)
        return code, json.loads(raw)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self._cfg_patch.stop()


def patched():
    """Pevný hardware a okolí, ať testy nezávisí na stroji, kde běží."""
    return [
        mock.patch.object(pruvodce.hardware, "detect", return_value=HW),
        mock.patch.object(pruvodce, "has_microphone", return_value=True),
        mock.patch.object(pruvodce, "has_bluetooth", return_value=True),
        mock.patch.object(pruvodce, "firewall_active", return_value=True),
        mock.patch.object(pruvodce.hardware, "online", return_value=True),
        mock.patch.object(pruvodce, "free_gb", return_value=100.0),
    ]


class PruvodceTest(unittest.TestCase):
    def setUp(self):
        pruvodce._HW["v"] = None
        self.ollama = MockOllama([{"content": "Ahoj, jsem Golem."}])
        self.srv = Server(self.ollama)
        self.patches = patched()
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.srv.close()
        self.ollama.close()

    def test_static_and_security(self):
        code, raw = self.srv.req("GET", "/", token=None)
        self.assertEqual(code, 200)
        self.assertIn(b'content="tajne"', raw)  # token se vloží do stránky
        self.assertNotIn(b"{{TOKEN}}", raw)
        self.assertEqual(self.srv.req("GET", "/../pruvodce.py", token=None)[0], 404)  # mimo složku s UI
        self.assertEqual(self.srv.req("GET", "/", token=None, host="evil.example")[0], 403)
        self.assertEqual(self.srv.req("GET", "/api/stav", token=None)[0], 403)
        self.assertEqual(self.srv.req("GET", "/api/stav", token="spatny")[0], 403)
        self.assertEqual(self.srv.req("POST", "/api/hotovo", {}, token="spatny")[0], 403)

    def test_status_is_truthful(self):
        code, s = self.srv.api("GET", "/api/stav")
        self.assertEqual(code, 200)
        self.assertTrue(s["pripraven"])
        self.assertEqual({k["id"] for k in s["kontroly"]}, {"ollama", "model", "whisper", "piper", "vosk", "mikrofon"})
        self.assertEqual([u["id"] for u in s["urovne"]], ["nano", "mini", "maly", "stredni", "velky"])
        nano = s["urovne"][0]
        self.assertTrue(nano["vestaveny"] and nano["aktivni"] and nano["nainstalovan"])
        self.assertEqual(s["hardware"]["doporucena_uroven"], "mini")  # bez grafiky největší „mini“
        self.assertTrue([u for u in s["urovne"] if u["doporuceny"]][0]["id"] == "mini")
        self.assertFalse(s["urovne"][1]["nainstalovan"])
        # Ollama neběží: stav se nesmí tvářit, že je připraveno.
        self.ollama.close()
        code, s = self.srv.api("GET", "/api/stav")
        self.assertFalse(s["pripraven"])
        self.assertFalse(s["kontroly"][0]["ok"])
        self.ollama = MockOllama([])  # pro tearDown

    def test_try_model(self):
        code, r = self.srv.api("POST", "/api/vyzkouset", {"otazka": "Ahoj"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["odpoved"], "Ahoj, jsem Golem.")
        self.assertEqual(self.ollama.requests[-1]["messages"][-1]["content"], "Ahoj")
        self.assertFalse(self.ollama.requests[-1]["think"])

    def _wait_job(self, job, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            _, s = self.srv.api("GET", "/api/stav")
            j = s["stahovani"].get(job)
            if j and j["stav"] != "bezi":
                return j
            time.sleep(0.1)
        self.fail("stahování neskončilo")

    def test_download_model(self):
        code, r = self.srv.api("POST", "/api/stahnout", {"id": "model:mini"})
        self.assertTrue(r["ok"])
        j = self._wait_job("model:mini")
        self.assertEqual(j["stav"], "hotovo")
        self.assertEqual(self.ollama.pulls, ["mini:4b"])
        # Neznámé položky a málo místa
        self.assertFalse(self.srv.api("POST", "/api/stahnout", {"id": "model:neexistuje"})[1]["ok"])
        self.assertFalse(self.srv.api("POST", "/api/stahnout", {"id": "cokoli"})[1]["ok"])
        with mock.patch.object(pruvodce, "free_gb", return_value=1.0):
            r = self.srv.api("POST", "/api/stahnout", {"id": "model:velky"})[1]
            self.assertFalse(r["ok"])
            self.assertIn("Málo místa", r["chyba"])
        self.assertEqual(self.ollama.pulls, ["mini:4b"])

    def test_use_model_needs_installed(self):
        r = self.srv.api("POST", "/api/pouzit", {"id": "model:mini"})[1]
        self.assertFalse(r["ok"])  # mini není nainstalované
        self.ollama.close()
        self.ollama = MockOllama([])

    def test_use_installed_model_saves_config(self):
        with mock.patch.object(pruvodce, "restart_agent") as rs, \
             mock.patch.object(pruvodce, "installed_models", return_value=["test", "mini:4b"]):
            r = self.srv.api("POST", "/api/pouzit", {"id": "model:mini"})[1]
        self.assertTrue(r["ok"])
        self.assertEqual(json.loads(gconfig.user_config_path().read_text())["model"], "mini:4b")
        gconfig.user_config_path().unlink()

    def test_settings_allowlist(self):
        with mock.patch.object(pruvodce, "launch_detached", return_value=True) as ld:
            self.assertTrue(self.srv.api("POST", "/api/nastaveni", {"kam": "bluetooth"})[1]["ok"])
            ld.assert_called_once_with(["systemsettings", "kcm_bluetooth"])
            self.assertFalse(self.srv.api("POST", "/api/nastaveni", {"kam": "rm -rf /"})[1]["ok"])
            self.assertEqual(ld.call_count, 1)

    def test_finish_marker(self):
        done = pruvodce.marker_done()
        done.unlink(missing_ok=True)
        self.srv.api("POST", "/api/hotovo", {"dokonceno": False})
        self.assertFalse(done.exists())
        # Server nejdřív odpoví a až potom ohlásí konec (ať prohlížeč odpověď dostane), proto chvíli počkat.
        self.assertTrue(self.srv.st.done.wait(2))
        self.srv.st.done.clear()
        self.srv.api("POST", "/api/hotovo", {"dokonceno": True})
        self.assertTrue(done.exists())
        done.unlink()


class FileDownloadTest(unittest.TestCase):
    """Stažení souboru s hlasem: ověření kontrolního součtu a zápis do konfigurace."""

    def setUp(self):
        payload = b"model-hlasu" * 1000
        self.payload = payload

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/m.bin"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def _run(self, sha):
        jobs = pruvodce.Jobs()
        dest = Path(TMP) / "stazeny.bin"
        dest.unlink(missing_ok=True)
        done = []
        jobs.start_file("hlas:x", self.url, dest, sha, lambda: done.append(1))
        end = time.time() + 10
        while jobs.running("hlas:x") and time.time() < end:
            time.sleep(0.05)
        return jobs.snapshot()["hlas:x"], dest, done

    def test_good_checksum(self):
        j, dest, done = self._run(hashlib.sha256(self.payload).hexdigest())
        self.assertEqual(j["stav"], "hotovo")
        self.assertTrue(dest.exists())
        self.assertEqual(done, [1])

    def test_bad_checksum_discards_file(self):
        j, dest, done = self._run("0" * 64)
        self.assertEqual(j["stav"], "chyba")
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_suffix(".bin.part").exists())
        self.assertEqual(done, [])


class InputTest(unittest.TestCase):
    POWER = ('I: Bus=0019 Vendor=0000 Product=0001 Version=0000\nN: Name="Power Button"\n'
             'H: Handlers=kbd event0\nB: EV=3\nB: KEY=10000000000000 0\n')
    KBD = ('I: Bus=0003 Vendor=05ac Product=0250 Version=0111\nN: Name="Apple Keyboard"\n'
           'H: Handlers=sysrq kbd event3 leds\nB: EV=120013\nB: KEY=1000000000007 ff9f207ac14057ff\n')
    MOUSE = ('I: Bus=0003 Vendor=046d Product=c077 Version=0111\nN: Name="USB Optical Mouse"\n'
             'H: Handlers=mouse0 event4\nB: EV=17\nB: KEY=70000 0 0 0 0\n')

    def test_nothing_attached(self):
        self.assertEqual(pruvodce.input_devices(self.POWER), {"klavesnice": False, "mys": False})

    def test_keyboard_and_mouse(self):
        txt = "\n\n".join([self.POWER, self.KBD, self.MOUSE])
        self.assertEqual(pruvodce.input_devices(txt), {"klavesnice": True, "mys": True})
        self.assertEqual(pruvodce.input_devices(self.POWER + "\n" + self.MOUSE), {"klavesnice": False, "mys": True})


class CatalogTest(unittest.TestCase):
    def test_whisper_hash_is_hex(self):
        h = katalog.HLAS[0]["sha256"]
        self.assertEqual(len(h), 64)
        int(h, 16)

    def test_levels_match_config_defaults(self):
        self.assertEqual({u["id"] for u in katalog.UROVNE}, set(gconfig.DEFAULTS["tier_models"]))

    def test_settings_are_fixed_commands(self):
        for cmd in katalog.NASTAVENI.values():
            self.assertEqual(cmd[0], "systemsettings")


class AutologinTest(unittest.TestCase):
    def test_parse_autologin_flag(self):
        base = {"uzivatel": "petr", "jmeno": "Petr", "heslo_hash": "$6$abcdefgh$" + "x" * 86}
        self.assertFalse(firstboot.parse_setup(json.dumps(base).encode())["autologin"])
        self.assertTrue(firstboot.parse_setup(json.dumps({**base, "autologin": True}).encode())["autologin"])
        # jen pravdivá logická hodnota, ne řetězec „false“
        self.assertFalse(firstboot.parse_setup(json.dumps({**base, "autologin": "ano"}).encode())["autologin"])

    def test_write_autologin(self):
        d = Path(TMP) / "sddm.conf.d"
        self.assertFalse(firstboot.write_autologin("petr", d))  # SDDM není
        d.mkdir()
        self.assertTrue(firstboot.write_autologin("petr", d))
        text = (d / "50-golem-autologin.conf").read_text()
        self.assertIn("User=petr", text)
        self.assertIn("Session=plasma.desktop", text)


if __name__ == "__main__":
    unittest.main()
