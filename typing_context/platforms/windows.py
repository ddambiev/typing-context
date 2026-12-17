from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path

from ..models import LayoutInfo, WindowContext
from .base import PlatformAdapter

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_size_t
user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
user32.GetKeyboardLayoutList.restype = ctypes.c_int
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_size_t
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def layout_name(hkl: int) -> str:
    language = hkl & 0xFFFF
    names = {
        0x0409: "Английский (США)", 0x0419: "Русский", 0x0422: "Украинский",
        0x0407: "Немецкий", 0x040C: "Французский", 0x0410: "Итальянский",
        0x0C0A: "Испанский", 0x0415: "Польский",
    }
    return names.get(language, f"Раскладка {hkl & 0xFFFFFFFF:08X}")


class WindowsAdapter(PlatformAdapter):
    def active_window(self) -> WindowContext | None:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        executable = f"pid:{pid.value}"
        app_name = executable
        if process:
            try:
                size = wintypes.DWORD(32768)
                buffer = ctypes.create_unicode_buffer(size.value)
                if kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
                    executable = str(Path(buffer.value))
                    app_name = Path(buffer.value).name
            finally:
                kernel32.CloseHandle(process)
        length = user32.GetWindowTextLengthW(hwnd)
        title_buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, length + 1)
        return WindowContext(executable, app_name, title_buffer.value, str(hwnd), pid.value)

    def current_layout(self) -> LayoutInfo | None:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        thread = user32.GetWindowThreadProcessId(hwnd, None)
        hkl = user32.GetKeyboardLayout(thread)
        if not hkl:
            return None
        layout_id = f"{hkl:016X}"
        return LayoutInfo(layout_id, layout_name(hkl))

    def available_layouts(self) -> list[LayoutInfo]:
        count = user32.GetKeyboardLayoutList(0, None)
        layouts = (ctypes.c_size_t * count)()
        user32.GetKeyboardLayoutList(count, layouts)
        result = []
        for hkl in layouts:
            result.append(LayoutInfo(f"{hkl:016X}", layout_name(hkl)))
        return result

    def set_layout(self, layout_id: str) -> bool:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        result = ctypes.c_size_t()
        sent = user32.SendMessageTimeoutW(
            hwnd, 0x0050, 0, int(layout_id, 16),  # WM_INPUTLANGCHANGEREQUEST
            0x0002, 300, ctypes.byref(result),  # SMTO_ABORTIFHUNG
        )
        return bool(sent)

    def switch_language(self, language: str) -> bool:
        target = 0x0419 if language == "ru" else 0x0409
        count = user32.GetKeyboardLayoutList(0, None)
        layouts = (ctypes.c_size_t * count)()
        user32.GetKeyboardLayoutList(count, layouts)
        for hkl in layouts:
            if hkl & 0xFFFF == target:
                return self.set_layout(f"{hkl:016X}")
        return False
