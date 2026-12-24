import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

VOICE = runpy.run_path(str(Path(__file__).parents[1] / "bin" / "idasen-voice"))
interpret = VOICE["interpret"]
sanitize_heard = VOICE["sanitize_heard"]
result_message = VOICE["result_message"]
transcribe_argv = VOICE["transcribe_argv"]
command_for = VOICE["command_for"]
pasted_desk_command = VOICE["pasted_desk_command"]
own_command_wav = VOICE["own_command_wav"]
MOVE_TIMEOUT_S = VOICE["MOVE_TIMEOUT_S"]
RECORD_MAX_S = VOICE["RECORD_MAX_S"]
erase_pasted = VOICE["erase_pasted"]
halt_move = VOICE["halt_move"]


class InterpretTest(unittest.TestCase):
    def test_the_phrases_the_desk_hears(self):
        self.assertEqual(interpret("set desk to stand"), "stand")
        self.assertEqual(interpret("Set the desk to stand."), "stand")
        self.assertEqual(interpret("set desk to sit"), "sit")
        self.assertEqual(interpret("please set my desk to sitting position"), "sit")
        self.assertEqual(interpret("stand"), "stand")
        self.assertEqual(interpret("sit"), "sit")
        self.assertEqual(interpret("stand up"), "stand")
        self.assertEqual(interpret("sit down please"), "sit")
        self.assertEqual(interpret("stop"), "stop")
        self.assertEqual(interpret("desk stop"), "stop")
        self.assertEqual(interpret("raise the desk"), "up")
        self.assertEqual(interpret("lower"), "down")

    def test_a_sentence_is_not_a_command(self):
        self.assertIsNone(interpret("I can't stand this"))
        self.assertIsNone(interpret("set desk to banana"))
        self.assertIsNone(interpret("set the desk to sit and stand"))
        self.assertIsNone(interpret(""))
        self.assertIsNone(interpret("please tell me a long story about the desk in the office today"))

    def test_a_misheard_seat_is_sit(self):
        self.assertEqual(interpret("set desk to seat"), "sit")

    def test_a_pasted_desk_phrase_is_removed(self):
        action, erase = pasted_desk_command(
            {"text": "set desk to sit", "inserted_text": "set desk to sit", "delivery": "paste_sent"}
        )
        self.assertEqual(action, "sit")
        self.assertEqual(erase, "set desk to sit")

    def test_a_pasted_sentence_stays_typed(self):
        action, erase = pasted_desk_command(
            {
                "text": "I can't stand this",
                "inserted_text": "I can't stand this",
                "delivery": "paste_sent",
            }
        )
        self.assertIsNone(action)
        self.assertEqual(erase, "")

    def test_a_command_that_was_not_typed_is_not_erased(self):
        action, erase = pasted_desk_command(
            {"text": "stand", "inserted_text": "", "delivery": "clipboard"}
        )
        self.assertEqual(action, "stand")
        self.assertEqual(erase, "")


class SafetyTest(unittest.TestCase):
    def test_heard_text_loses_markup(self):
        clean = sanitize_heard("<img src='https://evil.example/x'>&\nstand")
        self.assertNotIn("<", clean)
        self.assertNotIn(">", clean)
        self.assertNotIn("&", clean)
        self.assertNotIn("\n", clean)
        self.assertIn("stand", clean)

    def test_transcribe_does_not_paste(self):
        argv = transcribe_argv("/tmp/desk.wav")
        self.assertNotIn("--insert", argv)
        self.assertEqual(argv[0], "superwhisper")
        self.assertEqual(argv[1], "transcribe")

    def test_desk_commands_are_argv_arrays(self):
        for action in ("stand", "sit", "up", "down"):
            argv = command_for(action)
            self.assertIsInstance(argv, list)
            self.assertTrue(all(isinstance(item, str) for item in argv))
            self.assertNotIn(";", " ".join(argv))

    def test_failure_messages(self):
        self.assertEqual(result_message("stand", {"ok": True, "busy": False}), "Standing")
        self.assertEqual(
            result_message("sit", {"ok": False, "error": "bleak-missing"}),
            "Install python-bleak to move the desk.",
        )
        self.assertEqual(
            result_message("sit", {"ok": False, "error": "no-preset"}),
            "Save that height from the desk card first.",
        )
        self.assertEqual(result_message("stop", None), "The desk did not respond.")

    def test_move_timeout_covers_slow_connect(self):
        self.assertGreaterEqual(MOVE_TIMEOUT_S, 60)

    def test_recording_has_a_maximum_length(self):
        self.assertGreater(RECORD_MAX_S, 0)
        self.assertLessEqual(RECORD_MAX_S, 30)

    def test_only_plugin_command_wav_is_owned(self):
        with tempfile.TemporaryDirectory() as runtime:
            os.chmod(runtime, 0o700)
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime}):
                own = Path(runtime) / "io.github.ne0vo1d.idasen" / "command.wav"
                own.parent.mkdir(mode=0o700)
                own.write_bytes(b"RIFF")
                other = Path(runtime) / "other.wav"
                other.write_bytes(b"RIFF")
                self.assertTrue(own_command_wav(str(own)))
                self.assertFalse(own_command_wav(str(other)))
                self.assertFalse(own_command_wav("/tmp/command.wav"))

    def test_erase_skips_when_focus_changed(self):
        calls = []

        def fake_run(argv, **_kwargs):
            calls.append(argv)
            return None

        globals_map = erase_pasted.__globals__
        original_focus = globals_map["focused_window"]
        sequence = iter(["0x1", "0x2"])
        globals_map["focused_window"] = lambda: next(sequence)
        try:
            with patch.object(globals_map["shutil"], "which", return_value="/usr/bin/wtype"):
                with patch.object(globals_map["subprocess"], "run", side_effect=fake_run):
                    erase_pasted("stand")
        finally:
            globals_map["focused_window"] = original_focus
        self.assertEqual(calls, [])

    def test_halt_uses_ctl_stop(self):
        seen = []

        class Result:
            stdout = '{"ok":true,"error":""}\n'

        def fake_run(argv, **_kwargs):
            seen.append(argv)
            return Result()

        globals_map = halt_move.__globals__
        original_ctl = globals_map["ctl_path"]
        original_notify = globals_map["notify"]
        fake = Path("/tmp/idasen-ctl-fake")
        globals_map["ctl_path"] = lambda: fake
        globals_map["notify"] = lambda *_a, **_k: None
        try:
            with patch.object(Path, "is_file", return_value=True):
                with patch.object(globals_map["subprocess"], "run", side_effect=fake_run):
                    code = halt_move()
        finally:
            globals_map["ctl_path"] = original_ctl
            globals_map["notify"] = original_notify
        self.assertEqual(code, 0)
        self.assertEqual(seen[0][-1], "stop")


if __name__ == "__main__":
    unittest.main()
