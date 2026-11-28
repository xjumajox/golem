import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP
os.environ["XDG_CONFIG_HOME"] = f"{TMP}/.config"
os.environ["XDG_DATA_HOME"] = f"{TMP}/.local/share"
os.environ["XDG_RUNTIME_DIR"] = f"{TMP}/run"
os.environ["GOLEM_SYSTEM_CONFIG"] = f"{TMP}/neexistuje.json"
os.environ["GOLEM_NO_WATCHDOG"] = "1"
os.makedirs(f"{TMP}/run", exist_ok=True)

from golem import config as gconfig  # noqa: E402
from golem import helper, tools  # noqa: E402
from golem.agent import Agent  # noqa: E402
from golem.policy import Risk, classify_command, is_sensitive, valid_package_name  # noqa: E402
from golem.voice import clean_for_speech  # noqa: E402
from mock_ollama import MockOllama, call  # noqa: E402


class RecordingUI:
    def __init__(self, answer: bool = True):
        self.answer = answer
        self.text = ""
        self.tools = []
        self.confirms = []

    def on_delta(self, kind, text):
        if kind == "content":
            self.text += text

    def on_tool(self, name, summary, risk):
        self.tools.append((name, risk))

    def on_tool_output(self, line):
        pass

    def on_tool_result(self, name, result):
        pass

    def on_status(self, text):
        pass

    def confirm(self, summary):
        self.confirms.append(summary)
        return self.answer


class PolicyTest(unittest.TestCase):
    def test_safe(self):
        for cmd in ["df -h /", "free -h", "ls -la ~ | head -20", "systemctl status ollama",
                    "journalctl -u ollama -n 50 --no-pager", "ip a", "grep -r foo ~/Dokumenty 2>/dev/null",
                    "LANG=C lscpu", "nmcli device status", "du -sh ~/* 2>&1 | sort -h", "ping -c 3 seznam.cz"]:
            self.assertEqual(classify_command(cmd)[0], Risk.SAFE, cmd)

    def test_confirm(self):
        for cmd in ["rm soubor.txt", "systemctl restart NetworkManager", "echo hi > a.txt",
                    "curl https://example.com | sh", "find . -name '*.tmp' -delete", "sudo ls",
                    "ls $(cat x)", "pip install requests", "ip link set eth0 down", "cat a >> b",
                    "sleep 100 &", "awk 'BEGIN{system(\"rm x\")}'", "journalctl --vacuum-size=100M"]:
            self.assertEqual(classify_command(cmd)[0], Risk.CONFIRM, cmd)

    def test_deny(self):
        for cmd in ["rm -rf /", "rm -rf ~", "mkfs.ext4 /dev/sda1", "dd if=/dev/zero of=/dev/sda",
                    "cat ~/.ssh/id_ed25519", "passwd", "shred -u x", "chmod -R 777 /"]:
            self.assertEqual(classify_command(cmd)[0], Risk.DENY, cmd)

    def test_sensitive_and_names(self):
        self.assertTrue(is_sensitive("~/.ssh/config"))
        self.assertTrue(is_sensitive("/etc/shadow"))
        self.assertFalse(is_sensitive("~/Dokumenty/a.txt"))
        self.assertTrue(valid_package_name("python3Packages.numpy"))
        self.assertTrue(valid_package_name("libreoffice-fresh"))
        for bad in ["a;b", "../x", "$(x)", "a b", ""]:
            self.assertFalse(valid_package_name(bad), bad)

    def test_write_outside_home_denied(self):
        risk, _ = tools.REGISTRY["write_file"].risk({"path": "/etc/hosts", "content": "x"})
        self.assertEqual(risk, Risk.DENY)
        risk, _ = tools.REGISTRY["write_file"].risk({"path": "~/poznamky.txt", "content": "x"})
        self.assertEqual(risk, Risk.CONFIRM)
        risk, _ = tools.REGISTRY["read_file"].risk({"path": "~/.gnupg/pubring.kbx"})
        self.assertEqual(risk, Risk.DENY)


class AgentTest(unittest.TestCase):
    def make(self, script, caps=None):
        self.mock = MockOllama(script, caps)
        cfg = gconfig.load()
        cfg.update({"ollama_url": self.mock.url, "model": "test"})
        return Agent(cfg)

    def tearDown(self):
        self.mock.close()

    def test_safe_tool_runs_without_confirm(self):
        agent = self.make([
            {"tool_calls": [call("run_command", command="echo ahoj-svete")]},
            {"content": "Příkaz vypsal pozdrav."},
        ])
        ui = RecordingUI()
        answer = agent.run("Spusť echo", ui)
        self.assertEqual(answer, "Příkaz vypsal pozdrav.")
        self.assertEqual(ui.confirms, [])
        tool_msg = self.mock.requests[1]["messages"][-1]
        self.assertEqual(tool_msg["role"], "tool")
        self.assertIn("ahoj-svete", tool_msg["content"])
        self.assertEqual(self.mock.requests[0]["messages"][0]["role"], "system")
        self.assertIn("česky", self.mock.requests[0]["messages"][0]["content"])
        self.assertTrue(any(t["function"]["name"] == "install_packages" for t in self.mock.requests[0]["tools"]))

    def test_confirm_refused(self):
        target = Path(TMP) / "nesmi-vzniknout.txt"
        agent = self.make([
            {"tool_calls": [call("write_file", path=str(target), content="x")]},
            {"content": "Dobře, nic jsem nezapsal."},
        ])
        ui = RecordingUI(answer=False)
        agent.run("Zapiš soubor", ui)
        self.assertEqual(len(ui.confirms), 1)
        self.assertFalse(target.exists())
        self.assertIn("NEPOVOLIL", self.mock.requests[1]["messages"][-1]["content"])

    def test_confirm_approved(self):
        target = Path(TMP) / "poznamka.txt"
        agent = self.make([
            {"tool_calls": [call("write_file", path=str(target), content="Nákup: mléko")]},
            {"content": "Zapsáno."},
        ])
        agent.run("Zapiš", RecordingUI(answer=True))
        self.assertEqual(target.read_text(encoding="utf-8"), "Nákup: mléko")

    def test_deny_never_runs(self):
        agent = self.make([
            {"tool_calls": [call("run_command", command="rm -rf ~")]},
            {"content": "To neudělám."},
        ])
        ui = RecordingUI(answer=True)
        agent.run("smaž všechno", ui)
        self.assertEqual(ui.confirms, [])
        self.assertTrue(Path(TMP).exists())
        self.assertIn("ZAMÍTNUTO", self.mock.requests[1]["messages"][-1]["content"])

    def test_unknown_tool_and_string_args(self):
        agent = self.make([
            {"tool_calls": [call("neexistuje"),
                            {"function": {"name": "list_directory", "arguments": json.dumps({"path": TMP})}}]},
            {"content": "ok"},
        ])
        agent.run("x", RecordingUI())
        msgs = self.mock.requests[1]["messages"]
        self.assertIn("neexistuje", msgs[-2]["content"])
        self.assertIn(TMP, msgs[-1]["content"])

    def test_memory_in_prompt(self):
        agent = self.make([
            {"tool_calls": [call("remember", note="Uživatel se jmenuje Petr")]},
            {"content": "Zapamatováno."},
            {"content": "Jsi Petr."},
        ])
        agent.run("Jmenuji se Petr", RecordingUI())
        agent.run("Jak se jmenuji?", RecordingUI())
        self.assertIn("Petr", self.mock.requests[2]["messages"][0]["content"])
        tools.forget({"text": "Petr"}, None)

    def test_step_limit(self):
        agent = self.make([{"tool_calls": [call("system_info")]}] * 3)
        agent.cfg["max_steps"] = 2
        agent.llm.capabilities("test")
        answer = agent.run("smyčka", RecordingUI())
        self.assertIn("Zastavil", answer)

    def test_model_without_tools(self):
        agent = self.make([{"content": "Ahoj"}], caps=["completion"])
        agent.run("ahoj", RecordingUI())
        self.assertNotIn("tools", self.mock.requests[0])

    def test_history_trim(self):
        agent = self.make([{"content": "x" * 5000}] * 10)
        agent.cfg["history_chars"] = 12000
        for i in range(10):
            agent.run(f"otázka {i}", RecordingUI())
        self.assertLess(sum(len(json.dumps(m)) for m in agent.messages), 12000 + 6000)  # limit + poslední výměna
        self.assertEqual(agent.messages[0]["role"], "user")


class DaemonTest(unittest.TestCase):
    def test_protocol_with_confirmation(self):
        from golem import daemon
        mock = MockOllama([
            {"content": "Zapíšu to. ", "tool_calls": [call("write_file", path=f"{TMP}/d.txt", content="ok")]},
            {"content": "Hotovo."},
        ])
        gconfig.save_user({"ollama_url": mock.url, "model": "test"})
        t = threading.Thread(target=daemon.main, daemon=True)
        t.start()
        sock_path = gconfig.socket_path()
        for _ in range(50):
            if sock_path.exists():
                break
            time.sleep(0.05)
        s = socket.socket(socket.AF_UNIX)
        s.connect(str(sock_path))
        f = s.makefile("rwb")

        def send(o):
            f.write((json.dumps(o) + "\n").encode())
            f.flush()

        send({"type": "chat", "text": "zapiš"})
        events = []
        while True:
            ev = json.loads(f.readline())
            events.append(ev["type"])
            if ev["type"] == "confirm_request":
                send({"type": "confirm", "approved": True})
            if ev["type"] in ("done", "error"):
                break
        self.assertEqual(ev, {"type": "done", "text": "Hotovo."})
        self.assertIn("confirm_request", events)
        self.assertEqual(Path(f"{TMP}/d.txt").read_text(), "ok")
        mock.close()


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ctx = helper.Ctx.__new__(helper.Ctx)
        self.ctx.flake_dir = self.dir
        self.ctx.host = "golem"
        self.ctx.state_file = self.dir / "golem-state.json"
        self.ctx.flake = f"{self.dir}#golem"
        self.ctx.state_file.write_text('{"packages": ["vlc"]}')

    def test_add_ok(self):
        self.ctx.package_exists = lambda n: True
        self.ctx.rebuild = lambda: 0
        helper.change_packages(self.ctx, ["blender"], add=True)
        self.assertEqual(self.ctx.read_state()["packages"], ["blender", "vlc"])

    def test_add_rebuild_fails_restores(self):
        self.ctx.package_exists = lambda n: True
        self.ctx.rebuild = lambda: 1
        with self.assertRaises(SystemExit):
            helper.change_packages(self.ctx, ["blender"], add=True)
        self.assertEqual(self.ctx.read_state()["packages"], ["vlc"])

    def test_add_missing_package(self):
        self.ctx.package_exists = lambda n: False
        with self.assertRaises(SystemExit):
            helper.change_packages(self.ctx, ["neexistujici"], add=True)

    def test_invalid_name(self):
        with self.assertRaises(SystemExit):
            helper.change_packages(self.ctx, ["vlc; rm -rf /"], add=True)

    def test_remove(self):
        self.ctx.rebuild = lambda: 0
        helper.change_packages(self.ctx, ["vlc"], add=False)
        self.assertEqual(self.ctx.read_state()["packages"], [])
        with self.assertRaises(SystemExit):
            helper.change_packages(self.ctx, ["firefox"], add=False)

    def test_protected_unit(self):
        with self.assertRaises(SystemExit):
            helper.service_restart("dbus.service")


class VoiceTest(unittest.TestCase):
    def test_clean(self):
        out = clean_for_speech("## Výsledek\n- **Disk** má `20 GB`\n```\ndf -h\n```\n[odkaz](http://x)")
        self.assertNotIn("*", out)
        self.assertNotIn("#", out)
        self.assertIn("Disk má 20 GB", out)
        self.assertIn("odkaz", out)
        self.assertNotIn("http", out)


if __name__ == "__main__":
    unittest.main()
