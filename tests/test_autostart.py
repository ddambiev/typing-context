from __future__ import annotations

import sys
import unittest
from unittest.mock import patch

from typing_context.autostart import launch_command


class AutostartTests(unittest.TestCase):
    def test_source_launch_starts_minimized(self):
        with patch.object(sys, "frozen", False, create=True):
            command = launch_command()
        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith("run.py"))
        self.assertEqual(command[-1], "--minimized")

    def test_frozen_launch_starts_minimized(self):
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(launch_command(), [sys.executable, "--minimized"])


if __name__ == "__main__":
    unittest.main()
