from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox

from .autocorrect import AutoCorrector
from .autostart import set_autostart
from .platforms import create_adapter
from .service import MonitorService
from .storage import Store
from .tray import TrayIcon
from .ui import App


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    try:
        adapter = create_adapter()
    except Exception as error:
        messagebox.showerror("TypingContext", f"Не удалось запустить системный адаптер:\n\n{error}")
        root.destroy()
        return 1
    root.destroy()
    store = Store()
    if store.settings.autostart:
        try:
            set_autostart(True)  # Обновляет команду старых версий, добавляя --minimized.
        except OSError:
            pass  # Не мешаем запуску, если система запретила изменение автозагрузки.
    service = MonitorService(adapter, store, lambda event, snapshot: None)
    corrector = AutoCorrector(
        adapter, store,
        lambda: app.correction_context(),
        lambda text: app.set_status(text),
    )
    tray = TrayIcon(
        lambda: app.show_from_tray(), lambda: app.quit_from_tray(), lambda text: app.set_status(text),
        on_pause=lambda: app.pause_from_tray(),
    )
    app = App(service, corrector, tray, adapter.warning)
    service.on_event = app.handle_event
    if "--minimized" in sys.argv and tray.icon:
        app.withdraw()
    app.mainloop()
    return 0
