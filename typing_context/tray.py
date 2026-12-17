from __future__ import annotations

import sys
from typing import Callable

from .icon import create_app_image


class TrayIcon:
    def __init__(self, on_show: Callable, on_exit: Callable, on_status: Callable[[str], None]):
        self.on_show = on_show
        self.on_exit = on_exit
        self.on_status = on_status
        self.icon = None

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
            pystray.MenuItem("Выход", lambda: self.on_exit()),
        )
        self.icon = pystray.Icon("TypingContext", image, "TypingContext", menu)
        self.icon.run_detached()
        return True

    def close(self) -> None:
        if self.icon:
            self.icon.stop()
            self.icon = None
