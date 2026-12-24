import json
import os
import runpy
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CTL = runpy.run_path(str(Path(__file__).parents[1] / "bin" / "idasen-ctl"))
decode_height = CTL["decode_height"]
encode_target = CTL["encode_target"]
sanitize_name = CTL["sanitize_name"]
valid_mac = CTL["valid_mac"]
cm_to_meters = CTL["cm_to_meters"]
main = CTL["main"]
load_state = CTL["load_state"]
safe_read = CTL["safe_read"]
safe_write = CTL["safe_write"]
state_dfd = CTL["state_dfd"]
write_move_pid = CTL["write_move_pid"]
read_move_pid = CTL["read_move_pid"]
stop_running_move = CTL["stop_running_move"]
clear_move_pid = CTL["clear_move_pid"]
STALL_GRACE_S = CTL["STALL_GRACE_S"]


class HeightCodecTest(unittest.TestCase):
    def test_bottom_and_top(self):
        self.assertAlmostEqual(decode_height(bytes(4))[0], 0.62)
        raw = (6500).to_bytes(2, "little") + bytes(2)
        self.assertAlmostEqual(decode_height(raw)[0], 1.27)

    def test_round_trip(self):
        encoded = encode_target(1.10)
        offset = int.from_bytes(encoded, "little")
        self.assertAlmostEqual((offset / 10000) + 0.62, 1.10, places=4)

    def test_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            encode_target(0.50)
        with self.assertRaises(ValueError):
            cm_to_meters(200)
        with self.assertRaises(ValueError):
            cm_to_meters("74;rm")


class SanitizeTest(unittest.TestCase):
    def test_strips_markup_and_controls(self):
        dirty = "<img src='https://evil.example/x'>&\nDesk"
        clean = sanitize_name(dirty)
        self.assertNotIn("<", clean)
        self.assertNotIn(">", clean)
        self.assertNotIn("&", clean)
        self.assertNotIn("\n", clean)
        self.assertIn("Desk", clean)

    def test_caps_length(self):
        self.assertEqual(len(sanitize_name("A" * 80)), 40)

    def test_mac(self):
        self.assertTrue(valid_mac("aa:bb:cc:dd:ee:ff"))
        self.assertFalse(valid_mac("aa:bb:cc:dd:ee:ff;id"))
        self.assertFalse(valid_mac("not-a-mac"))


class SafeIoTest(unittest.TestCase):
    def test_safe_write_and_read_round_trip(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                dfd = state_dfd(create=True)
                try:
                    safe_write(dfd, "desk.json", b'{"version":1}\n')
                    raw = safe_read(dfd, "desk.json")
                finally:
                    os.close(dfd)
                self.assertEqual(raw, b'{"version":1}\n')
                path = Path(home) / "io.github.ne0vo1d.idasen" / "desk.json"
                self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
                self.assertEqual(oct(path.parent.stat().st_mode & 0o777), "0o700")

    def test_safe_read_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as home:
            plugin = Path(home) / "io.github.ne0vo1d.idasen"
            plugin.mkdir(mode=0o700)
            target = Path(home) / "outside.json"
            target.write_text('{"evil":true}\n')
            link = plugin / "desk.json"
            link.symlink_to(target)
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                dfd = state_dfd(create=False)
                try:
                    with self.assertRaises(OSError):
                        safe_read(dfd, "desk.json")
                finally:
                    os.close(dfd)

    def test_safe_read_rejects_oversized(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                dfd = state_dfd(create=True)
                try:
                    safe_write(dfd, "desk.json", b"x" * 100)
                    with self.assertRaises(RuntimeError):
                        safe_read(dfd, "desk.json", limit=16)
                finally:
                    os.close(dfd)


class MovePidTest(unittest.TestCase):
    def test_stop_signals_recorded_pid(self):
        with tempfile.TemporaryDirectory() as runtime:
            os.chmod(runtime, 0o700)
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime}):
                globals_map = read_move_pid.__globals__
                original = globals_map["cmdline_has"]
                globals_map["cmdline_has"] = lambda pid, needle: True
                try:
                    write_move_pid()
                    self.assertEqual(read_move_pid(), os.getpid())
                    got = []
                    real_kill = globals_map["os"].kill

                    def capture(pid, sig):
                        if sig == 0:
                            return real_kill(pid, sig)
                        got.append((pid, sig))

                    globals_map["os"].kill = capture
                    try:
                        self.assertTrue(stop_running_move())
                    finally:
                        globals_map["os"].kill = real_kill
                    self.assertEqual(got, [(os.getpid(), signal.SIGTERM)])
                    clear_move_pid()
                    self.assertIsNone(read_move_pid())
                finally:
                    globals_map["cmdline_has"] = original

    def test_stop_command_reports_idle_without_pid(self):
        with tempfile.TemporaryDirectory() as state_home, tempfile.TemporaryDirectory() as runtime:
            os.chmod(runtime, 0o700)
            with patch.dict(os.environ, {"XDG_STATE_HOME": state_home, "XDG_RUNTIME_DIR": runtime}):
                with patch("sys.stdout") as stdout:
                    chunks = []
                    stdout.write.side_effect = chunks.append
                    code = main(["stop"])
            body = json.loads("".join(chunks))
            self.assertEqual(code, 0)
            self.assertTrue(body["ok"])
            self.assertEqual(body["error"], "idle")


class CommandTest(unittest.TestCase):
    def run_main(self, argv):
        with tempfile.TemporaryDirectory() as state_home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": state_home}):
                with patch("sys.stdout") as stdout:
                    chunks = []
                    stdout.write.side_effect = chunks.append
                    code = main(argv)
            text = "".join(chunks)
            return code, json.loads(text) if text.strip() else None, state_home

    def test_cached_is_empty_without_bluetooth(self):
        code, body, _home = self.run_main(["cached"])
        self.assertEqual(code, 0)
        self.assertTrue(body["ok"])
        self.assertIsNone(body["heightCm"])

    def test_remember_stores_a_safe_name(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                with patch("sys.stdout") as stdout:
                    chunks = []
                    stdout.write.side_effect = chunks.append
                    code = main([
                        "remember",
                        "--address",
                        "AA:BB:CC:DD:EE:FF",
                        "--name",
                        "<img src='https://evil.example/x'>Office",
                    ])
                body = json.loads("".join(chunks))
                saved_path = Path(home) / "io.github.ne0vo1d.idasen" / "desk.json"
                saved = json.loads(saved_path.read_text())
                mode = oct(saved_path.stat().st_mode & 0o777)
        self.assertEqual(code, 0)
        self.assertEqual(body["address"], "AA:BB:CC:DD:EE:FF")
        self.assertNotIn("<", body["name"])
        self.assertEqual(saved["name"], body["name"])
        self.assertEqual(mode, "0o600")

    def test_remember_takes_the_lock(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                lock = CTL["DeskLock"]()
                self.assertTrue(lock.acquire())
                try:
                    with patch("sys.stdout") as stdout:
                        chunks = []
                        stdout.write.side_effect = chunks.append
                        code = main([
                            "remember",
                            "--address",
                            "AA:BB:CC:DD:EE:FF",
                            "--name",
                            "Desk",
                        ])
                    body = json.loads("".join(chunks))
                finally:
                    lock.release()
        self.assertEqual(code, 1)
        self.assertEqual(body["error"], "busy")

    def test_move_rejects_shell_noise_before_bluetooth(self):
        code, body, _home = self.run_main(["move", "cm", "74;rm -rf /"])
        self.assertEqual(code, 1)
        self.assertEqual(body["error"], "out-of-range")

    def test_move_rejects_a_bad_address(self):
        code, body, _home = self.run_main(["--address", "nope", "status"])
        self.assertEqual(code, 1)
        self.assertEqual(body["error"], "bad-address")

    def test_sit_without_a_desk_does_not_connect(self):
        code, body, _home = self.run_main(["move", "sit"])
        self.assertEqual(code, 1)
        self.assertEqual(body["error"], "no-address")

    def test_sit_without_a_preset_does_not_connect(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": home}):
                with patch("sys.stdout"):
                    self.assertEqual(main([
                        "remember", "--address", "AA:BB:CC:DD:EE:FF", "--name", "Desk",
                    ]), 0)
                with patch("sys.stdout") as stdout:
                    chunks = []
                    stdout.write.side_effect = chunks.append
                    code = main(["move", "sit"])
        body = json.loads("".join(chunks))
        self.assertEqual(code, 1)
        self.assertEqual(body["error"], "no-preset")

    def test_saved_preset_reloads(self):
        with tempfile.TemporaryDirectory() as state_home:
            with patch.dict(os.environ, {"XDG_STATE_HOME": state_home}):
                path = Path(state_home) / "io.github.ne0vo1d.idasen" / "desk.json"
                path.parent.mkdir(mode=0o700, parents=True)
                path.write_text(json.dumps({
                    "version": 1,
                    "address": "aa:bb:cc:dd:ee:ff",
                    "name": "Desk <b>",
                    "sitCm": 72,
                    "standCm": 200,
                    "heightCm": 73.2,
                }))
                os.chmod(path, 0o600)
                state = load_state()
        self.assertEqual(state["address"], "AA:BB:CC:DD:EE:FF")
        self.assertNotIn("<", state["name"])
        self.assertEqual(state["sitCm"], 72)
        self.assertIsNone(state["standCm"])
        self.assertEqual(state["heightCm"], 73.2)

    def test_stall_grace_is_positive(self):
        self.assertGreaterEqual(STALL_GRACE_S, 1.0)


if __name__ == "__main__":
    unittest.main()
