from __future__ import annotations

import ctypes
import ctypes.util
import os
from pathlib import Path

from ..models import LayoutInfo, WindowContext
from .base import PlatformAdapter


class XkbStateRec(ctypes.Structure):
    _fields_ = [
        ("group", ctypes.c_ubyte), ("locked_group", ctypes.c_ubyte),
        ("base_group", ctypes.c_ushort), ("latched_group", ctypes.c_ushort),
        ("mods", ctypes.c_ubyte), ("base_mods", ctypes.c_ubyte),
        ("latched_mods", ctypes.c_ubyte), ("locked_mods", ctypes.c_ubyte),
        ("ptr_buttons", ctypes.c_ubyte),
    ]


class LinuxAdapter(PlatformAdapter):
    def __init__(self):
        if os.environ.get("XDG_SESSION_TYPE", "").casefold() == "wayland" and not os.environ.get("DISPLAY"):
            raise RuntimeError("Wayland не даёт приложениям управлять раскладкой других окон. Запустите сеанс X11.")
        library = ctypes.util.find_library("X11")
        if not library:
            raise RuntimeError("Не найдена библиотека X11. Установите libX11.")
        self.x11 = ctypes.CDLL(library)
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XGetInputFocus.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int)]
        self.x11.XFetchName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_char_p)]
        self.x11.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        self.x11.XFree.argtypes = [ctypes.c_void_p]
        self.x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        self.x11.XInternAtom.restype = ctypes.c_ulong
        self.x11.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
            ctypes.c_int, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte)),
        ]
        self.x11.XkbGetState.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(XkbStateRec)]
        self.x11.XkbLockGroup.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Не удалось подключиться к X11. Проверьте переменную DISPLAY.")

    def _property(self, window: int, name: bytes, property_type: int = 0) -> bytes:
        atom = self.x11.XInternAtom(self.display, name, False)
        actual_type = ctypes.c_ulong()
        actual_format = ctypes.c_int()
        count = ctypes.c_ulong()
        remaining = ctypes.c_ulong()
        value = ctypes.POINTER(ctypes.c_ubyte)()
        ok = self.x11.XGetWindowProperty(
            self.display, window, atom, 0, 1024, False, property_type,
            ctypes.byref(actual_type), ctypes.byref(actual_format), ctypes.byref(count),
            ctypes.byref(remaining), ctypes.byref(value),
        )
        if ok != 0 or not value:
            return b""
        try:
            size = count.value * max(1, actual_format.value // 8)
            return ctypes.string_at(value, size)
        finally:
            self.x11.XFree(value)

    def active_window(self) -> WindowContext | None:
        window = ctypes.c_ulong()
        revert = ctypes.c_int()
        self.x11.XGetInputFocus(self.display, ctypes.byref(window), ctypes.byref(revert))
        if window.value in (0, 1):
            return None
        for _ in range(32):
            root = ctypes.c_ulong()
            parent = ctypes.c_ulong()
            children = ctypes.POINTER(ctypes.c_ulong)()
            count = ctypes.c_uint()
            if not self.x11.XQueryTree(
                self.display, window.value, ctypes.byref(root), ctypes.byref(parent),
                ctypes.byref(children), ctypes.byref(count),
            ):
                break
            if children:
                self.x11.XFree(children)
            if not parent.value or parent.value == root.value:
                break
            window.value = parent.value
        raw_title = self._property(window.value, b"_NET_WM_NAME")
        title = raw_title.split(b"\0", 1)[0].decode("utf-8", errors="replace")
        if not title:
            name = ctypes.c_char_p()
            if self.x11.XFetchName(self.display, window.value, ctypes.byref(name)) and name:
                title = name.value.decode("utf-8", errors="replace")
                self.x11.XFree(name)
        pid_data = self._property(window.value, b"_NET_WM_PID")
        pid = int.from_bytes(pid_data[:4], byteorder="little") if len(pid_data) >= 4 else 0
        app_id = f"window:{window.value}"
        app_name = title or app_id
        if pid:
            try:
                app_name = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
                app_id = app_name.casefold()
            except OSError:
                pass
        return WindowContext(app_id, app_name, title, str(window.value), pid)

    def current_layout(self) -> LayoutInfo | None:
        state = XkbStateRec()
        if self.x11.XkbGetState(self.display, 0x0100, ctypes.byref(state)) != 0:
            return None
        names = ("Раскладка 1", "Раскладка 2", "Раскладка 3", "Раскладка 4")
        return LayoutInfo(str(state.group), names[state.group] if state.group < 4 else f"Группа {state.group}")

    def available_layouts(self) -> list[LayoutInfo]:
        names = ("Раскладка 1", "Раскладка 2", "Раскладка 3", "Раскладка 4")
        return [LayoutInfo(str(group), name) for group, name in enumerate(names)]

    def set_layout(self, layout_id: str) -> bool:
        try:
            group = int(layout_id)
        except ValueError:
            return False
        return bool(self.x11.XkbLockGroup(self.display, 0x0100, group))

    def switch_language(self, language: str) -> bool:
        # В наиболее распространённой конфигурации en/ru группа 0 — английская, 1 — русская.
        current = self.current_layout()
        group = 0 if language == "en" else 1
        if current and current.id == str(group):
            return True
        return self.set_layout(str(group))
