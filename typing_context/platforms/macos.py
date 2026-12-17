from __future__ import annotations

import ctypes
import ctypes.util
import subprocess

from ..models import LayoutInfo, WindowContext
from .base import PlatformAdapter


class MacOSAdapter(PlatformAdapter):
    warning = "Для имени окна macOS может запросить доступ к «Универсальному доступу»."

    def __init__(self):
        self.cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        self.his = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Frameworks/HIToolbox.framework/HIToolbox")
        self.cf.CFStringGetCStringPtr.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.cf.CFStringGetCStringPtr.restype = ctypes.c_char_p
        self.cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self.cf.CFStringGetCString.restype = ctypes.c_bool
        self.cf.CFRelease.argtypes = [ctypes.c_void_p]
        self.his.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
        self.his.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.his.TISGetInputSourceProperty.restype = ctypes.c_void_p
        self.his.TISSelectInputSource.argtypes = [ctypes.c_void_p]
        self.his.TISSelectInputSource.restype = ctypes.c_int
        self.his.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        self.his.TISCreateInputSourceList.restype = ctypes.c_void_p
        self.cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
        self.cf.CFArrayGetCount.restype = ctypes.c_long
        self.cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
        self.cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
        self._source_id_key = ctypes.c_void_p.in_dll(self.his, "kTISPropertyInputSourceID")

    @staticmethod
    def _script(source: str) -> str:
        try:
            result = subprocess.run(
                ["osascript", "-e", source], capture_output=True, text=True, timeout=0.35, check=False
            )
            return result.stdout.strip() if result.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def active_window(self) -> WindowContext | None:
        app = self._script('tell application "System Events" to get name of first application process whose frontmost is true')
        if not app:
            return None
        title = self._script(
            'tell application "System Events" to tell first application process whose frontmost is true '
            'to get name of front window'
        )
        pid_text = self._script(
            'tell application "System Events" to get unix id of first application process whose frontmost is true'
        )
        try:
            pid = int(pid_text)
        except ValueError:
            pid = 0
        return WindowContext(app.casefold(), app, title, process_id=pid)

    def _cf_string(self, value: int) -> str:
        if not value:
            return ""
        pointer = self.cf.CFStringGetCStringPtr(value, 0x08000100)  # UTF-8
        if pointer:
            return pointer.decode("utf-8", errors="replace")
        buffer = ctypes.create_string_buffer(1024)
        if self.cf.CFStringGetCString(value, buffer, len(buffer), 0x08000100):
            return buffer.value.decode("utf-8", errors="replace")
        return ""

    def current_layout(self) -> LayoutInfo | None:
        source = self.his.TISCopyCurrentKeyboardInputSource()
        if not source:
            return None
        try:
            value = self.his.TISGetInputSourceProperty(source, self._source_id_key)
            layout_id = self._cf_string(value)
            return LayoutInfo(layout_id, layout_id) if layout_id else None
        finally:
            self.cf.CFRelease(source)

    def available_layouts(self) -> list[LayoutInfo]:
        sources = self.his.TISCreateInputSourceList(None, True)
        if not sources:
            return []
        try:
            result = []
            for index in range(self.cf.CFArrayGetCount(sources)):
                source = self.cf.CFArrayGetValueAtIndex(sources, index)
                value = self.his.TISGetInputSourceProperty(source, self._source_id_key)
                layout_id = self._cf_string(value)
                if layout_id:
                    result.append(LayoutInfo(layout_id, layout_id))
            return result
        finally:
            self.cf.CFRelease(sources)

    def set_layout(self, layout_id: str) -> bool:
        sources = self.his.TISCreateInputSourceList(None, True)
        if not sources:
            return False
        try:
            for index in range(self.cf.CFArrayGetCount(sources)):
                source = self.cf.CFArrayGetValueAtIndex(sources, index)
                value = self.his.TISGetInputSourceProperty(source, self._source_id_key)
                if self._cf_string(value) == layout_id:
                    return self.his.TISSelectInputSource(source) == 0
            return False
        finally:
            self.cf.CFRelease(sources)

    def switch_language(self, language: str) -> bool:
        sources = self.his.TISCreateInputSourceList(None, True)
        if not sources:
            return False
        needles = ("russian", "ru-win") if language == "ru" else (".us", ".abc", "british")
        try:
            for index in range(self.cf.CFArrayGetCount(sources)):
                source = self.cf.CFArrayGetValueAtIndex(sources, index)
                value = self.his.TISGetInputSourceProperty(source, self._source_id_key)
                layout_id = self._cf_string(value).casefold()
                if any(needle in layout_id for needle in needles):
                    return self.his.TISSelectInputSource(source) == 0
            return False
        finally:
            self.cf.CFRelease(sources)
