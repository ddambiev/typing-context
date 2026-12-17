from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.smoke_windows import smoke_test


@unittest.skipUnless(sys.platform == "win32", "Дымовой тест окон предназначен для Windows")
class SmokeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.executable = Path(self.temp.name) / "TypingContext.exe"
        self.executable.touch()
        self.process = Mock(pid=123)
        self.process.poll.return_value = None

    def tearDown(self):
        self.temp.cleanup()

    @patch("scripts.smoke_windows.subprocess.run")
    @patch("scripts.smoke_windows.subprocess.Popen")
    @patch("scripts.smoke_windows.visible_windows", side_effect=[{}, {1: "TypingContext"}])
    def test_main_window_is_required(self, windows, popen, run):
        popen.return_value = self.process
        smoke_test(self.executable)
        run.assert_called_once()

    @patch("scripts.smoke_windows.subprocess.run")
    @patch("scripts.smoke_windows.subprocess.Popen")
    @patch("scripts.smoke_windows.visible_windows", side_effect=[{}, {1: "Unhandled exception in script"}])
    def test_exception_dialog_fails_build(self, windows, popen, run):
        popen.return_value = self.process
        with self.assertRaisesRegex(RuntimeError, "необработанной ошибки"):
            smoke_test(self.executable)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
