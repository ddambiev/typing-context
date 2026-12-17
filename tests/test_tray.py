from __future__ import annotations

import threading
import unittest

from typing_context.tray import TrayIcon


class TrayIconTests(unittest.TestCase):
    def test_close_stops_daemon_thread(self):
        stopped = threading.Event()

        class FakeIcon:
            def run(self):
                stopped.wait(5)

            def stop(self):
                stopped.set()

        tray = TrayIcon(lambda: None, lambda: None, lambda text: None)
        tray.icon = FakeIcon()
        tray._thread = threading.Thread(target=tray.icon.run, daemon=True)
        tray._thread.start()
        thread = tray._thread

        tray.close()

        self.assertFalse(thread.is_alive())
        self.assertIsNone(tray.icon)
        self.assertIsNone(tray._thread)
        tray.close()


if __name__ == "__main__":
    unittest.main()
