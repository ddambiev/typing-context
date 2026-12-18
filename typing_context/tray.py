from __future__ import annotations

import sys
import threading
from typing import Callable

from .icon import create_app_image


class TrayIcon:
    def __init__(
        self, on_show: Callable, on_exit: Callable, on_status: Callable[[str], None],
        on_pause: Callable | None = None,
    ):
        self.on_show = on_show
        self.on_exit = on_exit
        self.on_status = on_status
        self.on_pause = on_pause
        self.icon = None
        self._thread: threading.Thread | None = None

    @property
    def available(self) -> bool:
        # pystray на macOS требует главный поток, который уже занят Tkinter.
        return sys.platform != "darwin"

    def start(self) -> bool:
        if not self.available:
            return False
        try:
            import pystray
        except ImportError:
            self.on_status("Для системного трея установите: python -m pip install -r requirements.txt")
            return False
        image = create_app_image(64)
        menu = pystray.Menu(
            pystray.MenuItem("Открыть TypingContext", lambda: self.on_show(), default=True),
            pystray.MenuItem("Автокоррекция: пауза / продолжить", lambda: self.on_pause and self.on_pause()),
            pystray.MenuItem("Выход", lambda: self.on_exit()),
        )
        self.icon = pystray.Icon("TypingContext", image, "TypingContext", menu)
        self._thread = threading.Thread(target=self.icon.run, name="tray-icon", daemon=True)
        self._thread.start()
        return True

    def close(self) -> None:
        if self.icon:
            self.icon.stop()
            self.icon = None
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
