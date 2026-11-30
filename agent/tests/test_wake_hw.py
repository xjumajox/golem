import json
import math
import os
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _env import TMP  # noqa: E402

from golem import firstboot, hardware, wake  # noqa: E402
from golem.policy import Risk  # noqa: E402


def tone(seconds: float, amp: int = 3000) -> bytes:
    n = int(16000 * seconds)
    return b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * 300 * i / 16000))) for i in range(n))


def silence(seconds: float) -> bytes:
    return b"\0\0" * int(16000 * seconds)


class WakeLogicTest(unittest.TestCase):
    def test_find_wake(self):
        res = json.dumps({"result": [{"word": "golem", "conf": 0.93, "start": 0.4, "end": 0.9},
                                     {"word": "[unk]", "conf": 1, "start": 1.0, "end": 1.5}], "text": "golem [unk]"})
        self.assertEqual(wake.find_wake(res, ["golem"], 0.5), 0.9)
        self.assertIsNone(wake.find_wake(res, ["golem"], 0.95))
        self.assertIsNone(wake.find_wake('{"text": ""}', ["golem"], 0.5))
        self.assertIsNone(wake.find_wake("nesmysl", ["golem"], 0.5))

    def test_strip_wake(self):
        self.assertEqual(wake.strip_wake("Golem, kolik je hodin?"), "kolik je hodin?")
        self.assertEqual(wake.strip_wake("Hej Golem kolik je hodin"), "kolik je hodin")
        self.assertEqual(wake.strip_wake("Golemе! Otevři Firefox."), "Otevři Firefox.")
        self.assertEqual(wake.strip_wake("otevři golema"), "otevři golema")

    def test_yes_no(self):
        self.assertTrue(wake.parse_yes_no("ano"))
        self.assertTrue(wake.parse_yes_no("jo jasně"))
        self.assertFalse(wake.parse_yes_no("ne"))
        self.assertFalse(wake.parse_yes_no("ano ne"))
        self.assertIsNone(wake.parse_yes_no("[unk]"))

    def test_endpointer(self):
        ep = wake.Endpointer(threshold=500)
        self.assertIsNone(ep.feed(silence(0.5)))
        self.assertIsNone(ep.feed(tone(1.0)))
        self.assertEqual(ep.feed(silence(1.5)), "done")
        ep = wake.Endpointer(threshold=500, no_speech_timeout=2)
        self.assertEqual(ep.feed(silence(3)), "nothing")

    def test_speech_seconds_and_beep(self):
        self.assertAlmostEqual(wake.speech_seconds(tone(1.0) + silence(1.0), 500), 1.0, delta=0.1)
        p = Path(TMP) / "b.wav"
        wake.beep_wav(p)
        self.assertGreater(p.stat().st_size, 3000)


class FakeRecognizer:
    """Napodobí Vosk: po zadaném počtu bloků vrátí připravený výsledek."""
    script: list = []

    def __init__(self, model, rate, grammar):
        self.grammar = json.loads(grammar)
        self.count = 0
        self.plan = FakeRecognizer.script.pop(0) if FakeRecognizer.script else (10 ** 9, "{}")

    def SetWords(self, v): pass

    def AcceptWaveform(self, chunk):
        self.count += 1
        return self.count >= self.plan[0]

    def Result(self):
        return self.plan[1]

    def FinalResult(self):
        return self.plan[1]


class FakeMic:
    def __init__(self, streams):
        self.streams = streams

    def open(self):
        self.current = self.streams.pop(0)

    def chunks(self):
        data = self.current
        for i in range(0, len(data), 8000):
            yield data[i:i + 8000]
        raise StopIteration_

    def close(self): pass


class StopIteration_(Exception):
    pass


class FakeVoice:
    def __init__(self):
        self.said = []

    def transcribe(self, wav):
        return "Golem, nainstaluj VLC"

    def speak(self, text):
        self.said.append(text)

    def missing(self):
        return []


class FakeSession:
    def __init__(self):
        self.got = None

    def run(self, text, ui):
        self.got = text
        approved = ui.confirm("nainstalovat: vlc (systém se přestaví)")
        ui.on_tool("install_packages", "x", Risk.CONFIRM)
        return "Hotovo, VLC je nainstalované." if approved else "Neinstaluji."


class WakePipelineTest(unittest.TestCase):
    def test_full_interaction_with_voice_confirmation(self):
        fake_vosk = types.SimpleNamespace(Model=lambda p: object(), KaldiRecognizer=FakeRecognizer,
                                          SetLogLevel=lambda n: None)
        sys.modules["vosk"] = fake_vosk
        wake_result = json.dumps({"result": [{"word": "golem", "conf": 0.9, "start": 0.0, "end": 0.2}]})
        FakeRecognizer.script = [(4, wake_result), (2, json.dumps({"text": "ano"}))]
        session = FakeSession()
        cfg = {"vosk_model": "x", "wake_words": ["golem"], "wake_confidence": 0.5, "play_bin": "true",
               "record_bin": "x", "whisper_bin": "x", "whisper_model": "x", "piper_bin": "x", "piper_voice": "x"}
        listener = wake.WakeListener(cfg, session_factory=lambda: session)
        listener.voice = FakeVoice()
        listener.play = lambda p: None
        # 1) naslouchání: „Golem“ + hned plynule pokračuje řečí, 2) dokončení věty, 3) „ano“
        listener.mic = FakeMic([tone(0.5) + tone(1.5), tone(0.5) + silence(2.0), tone(1.0)])
        with self.assertRaises(IndexError):  # po interakci chce mikrofon znovu – v testu už není
            listener.run()
        self.assertEqual(session.got, "nainstaluj VLC")
        self.assertTrue(any("svolení" in s for s in listener.voice.said))
        self.assertIn("Hotovo, VLC je nainstalované.", listener.voice.said)


class HardwareTest(unittest.TestCase):
    LOG = (
        'level=INFO source=types.go:130 msg="inference compute" id=0 library=Vulkan '
        'name=Vulkan0 description="AMD Radeon RX 7800 XT (RADV NAVI32)" type=discrete total="16.0 GiB" available="15.2 GiB"\n'
        'level=INFO msg="inference compute" id=1 library=Vulkan description="Intel(R) UHD Graphics 630" total="12.0 GiB"\n'
    )

    def test_ollama_log(self):
        vram, name = hardware.vram_from_ollama_log(self.LOG)
        self.assertEqual(vram, 16.0)
        self.assertIn("Radeon", name)
        self.assertEqual(hardware.vram_from_ollama_log('msg="inference compute" library=cpu total="64 GiB"')[0], 0)

    def test_ram(self):
        self.assertAlmostEqual(hardware.ram_gb("MemTotal:       16303144 kB\n"), 15.5, delta=0.1)

    def test_choose(self):
        self.assertEqual(hardware.choose_tier({"vram_gb": 24, "ram_gb": 32}), "velky")
        self.assertEqual(hardware.choose_tier({"vram_gb": 16, "ram_gb": 16}), "stredni")
        self.assertEqual(hardware.choose_tier({"vram_gb": 8, "ram_gb": 16}), "maly")
        self.assertEqual(hardware.choose_tier({"vram_gb": 4, "ram_gb": 8}), "mini")
        self.assertEqual(hardware.choose_tier({"vram_gb": 0, "ram_gb": 64}), "mini")  # na procesoru max „mini“
        self.assertEqual(hardware.choose_tier({"vram_gb": 0, "ram_gb": 16}), "mini")
        self.assertEqual(hardware.choose_tier({"vram_gb": 0, "ram_gb": 8}), "mini")
        self.assertEqual(hardware.choose_tier({"vram_gb": 0, "ram_gb": 4}), "nano")

    def test_fallback(self):
        tiers = {"velky": "qwen3.8:27b", "stredni": "gemma4:12b", "maly": "qwen3.5:9b", "mini": "qwen3.5:4b", "nano": "qwen3.5:2b"}
        self.assertEqual(hardware.fallback_model("velky", tiers, ["qwen3.5:4b", "gemma4:12b"]), "gemma4:12b")
        self.assertEqual(hardware.fallback_model("mini", tiers, ["gemma4:12b"]), None)

    def test_best_installed(self):
        tiers = {"nano": "a:2b", "mini": "a:4b", "maly": "a:9b", "stredni": "g:12b", "velky": "q:27b"}
        # Doporučený model chybí, vezme se největší nainstalovaný do úrovně.
        self.assertEqual(hardware.best_installed("stredni", tiers, ["a:2b", "a:9b"]), "a:9b")
        # Žádný nižší model, ale je nainstalovaný vyšší: lepší než nic.
        self.assertEqual(hardware.best_installed("nano", tiers, ["g:12b"]), "g:12b")
        self.assertIsNone(hardware.best_installed("mini", tiers, []))

    def test_sysfs(self):
        d = Path(TMP) / "drm/card1/device"
        d.mkdir(parents=True)
        (d / "mem_info_vram_total").write_text(str(8 * 1024 ** 3))
        self.assertEqual(hardware.vram_from_sysfs(Path(TMP) / "drm"), 8.0)


class FirstbootTest(unittest.TestCase):
    def test_placeholder(self):
        block = firstboot.placeholder_block()
        self.assertEqual(len(block), 4096)
        self.assertIsNone(firstboot.parse_setup(block))
        # Stejná výplň musí vzniknout v Nixu a v aplikaci Golem Tvůrce (viz testy Go a modul).
        self.assertEqual(block[:21], b"GOLEM-PRVNI-START-v1\n")

    def test_parse(self):
        js = json.dumps({"uzivatel": "petr", "jmeno": "Petr Novák", "heslo_hash": "$6$abcdefgh$" + "x" * 86})
        data = js.encode() + b"\n" + b" " * (4096 - len(js.encode()) - 1)
        s = firstboot.parse_setup(data)
        self.assertEqual(s["uzivatel"], "petr")
        self.assertEqual(s["jmeno"], "Petr Novák")
        for bad in [{"uzivatel": "root", "heslo_hash": "$6$abcdefgh$x"},
                    {"uzivatel": "Petr", "heslo_hash": "$6$abcdefghij"},
                    {"uzivatel": "petr", "heslo_hash": "heslo123"},
                    {"uzivatel": "petr;rm", "heslo_hash": "$6$abcdefghij"}]:
            with self.assertRaises(ValueError):
                firstboot.parse_setup(json.dumps(bad).encode())


if __name__ == "__main__":
    unittest.main()
