from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

TIMEOUT_SECONDS = 30


def visible_windows() -> dict[int, str]:
    user32 = ctypes.windll.user32
    windows: dict[int, str] = {}
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def collect(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value:
                windows[int(hwnd)] = buffer.value
        return True

    user32.EnumWindows(collect, 0)
    return windows


def smoke_test(executable: Path) -> None:
    if sys.platform != "win32":
        print("Smoke test пропущен: проверка окна доступна только в Windows")
        return
    if not executable.is_file():
        raise RuntimeError(f"EXE не найден: {executable}")
    baseline = set(visible_windows())
    process = subprocess.Popen([str(executable)])
    try:
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            current = visible_windows()
            new_titles = {title for hwnd, title in current.items() if hwnd not in baseline}
            if "Unhandled exception in script" in new_titles:
                raise RuntimeError("Собранное приложение открыло диалог необработанной ошибки")
            if "TypingContext" in new_titles:
                print("Smoke test: главное окно TypingContext открыто успешно")
                return
            if process.poll() is not None:
                raise RuntimeError(f"Приложение завершилось до открытия окна: {process.returncode}")
            time.sleep(0.25)
        raise RuntimeError(f"Главное окно не появилось за {TIMEOUT_SECONDS} секунд")
    finally:
        subprocess.run(
            ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True, check=False,
        )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Использование: python scripts/smoke_windows.py path/to/TypingContext.exe")
    smoke_test(Path(sys.argv[1]).resolve())
