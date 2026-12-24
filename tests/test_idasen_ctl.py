import json
import os
import runpy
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
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps({
                    "version": 1,
                    "address": "aa:bb:cc:dd:ee:ff",
                    "name": "Desk <b>",
                    "sitCm": 72,
                    "standCm": 200,
                    "heightCm": 73.2,
                }))
                state = load_state()
        self.assertEqual(state["address"], "AA:BB:CC:DD:EE:FF")
        self.assertNotIn("<", state["name"])
        self.assertEqual(state["sitCm"], 72)
        self.assertIsNone(state["standCm"])
        self.assertEqual(state["heightCm"], 73.2)


if __name__ == "__main__":
    unittest.main()
