from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import threading
import time
import uuid
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

SHIFT, CTRL, ALT, WIN = 1, 2, 4, 8
MOD_GROUPS = (CTRL, ALT, SHIFT, WIN)
GROUP_NAMES = {CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift", WIN: "Win"}
MOD_NAMES = {0x10: SHIFT, 0xA0: SHIFT, 0xA1: SHIFT, 0x11: CTRL, 0xA2: CTRL, 0xA3: CTRL,
             0x12: ALT, 0xA4: ALT, 0xA5: ALT, 0x5B: WIN, 0x5C: WIN}
MOD_VKS = {CTRL: [0xA2], ALT: [0xA4], SHIFT: [0xA0], WIN: [0x5B]}

SPECIAL_VK = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "pause": 0x13,
    "caps_lock": 0x14, "escape": 0x1B, "esc": 0x1B, "space": 0x20, "pageup": 0x21,
    "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27,
    "down": 0x28, "insert": 0x2D, "delete": 0x2E, "menu": 0x5D, "numlock": 0x90,
    "scrolllock": 0x91, "printscreen": 0x2C, "divide": 0x6F, "multiply": 0x6A,
    "subtract": 0x6D, "add": 0x6B, "decimal": 0x6E, "comma": 0xBC, "period": 0xBE,
    "slash": 0xBF, "semicolon": 0xBA, "quote": 0xDE, "bracketleft": 0xDB,
    "bracketright": 0xDD, "backslash": 0xDC, "grave": 0xC0, "minus": 0xBD, "equal": 0xBB,
}
VK_NAMES = {value: key for key, value in SPECIAL_VK.items() if key not in ("return", "esc")}

ACTION_KINDS = {
    "key": "Клавиша",
    "mouse": "Клик мыши",
    "text": "Текст",
    "macro": "Макрос",
}


@dataclass
class RemapRule:
    enabled: bool = True
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    trigger_vk: int = 0
    trigger_mods: int = 0
    action_kind: str = "key"
    target_vk: int = 0
    target_mods: int = 0
    mouse_button: int = 1
    text: str = ""
    macro_id: str = ""

    def __post_init__(self):
        if self.action_kind not in ACTION_KINDS:
            self.action_kind = "key"
        self.mouse_button = self.mouse_button if self.mouse_button in (1, 2, 3) else 1


class RemapStore:
    def __init__(self, path: Path):
        self.path = path
        self.active = False
        self.rules: list[RemapRule] = []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.active = bool(data.get("active", False))
            for raw in data.get("rules", []):
                values = {key: raw[key] for key in asdict(RemapRule()) if key in raw}
                self.rules.append(RemapRule(**values))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            self.active = False
            self.rules = []

    def save(self) -> None:
        payload = {"version": 1, "active": self.active, "rules": [asdict(rule) for rule in self.rules]}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix="remaps-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def vk_from_keysym(keysym: str, keycode: int = 0) -> int:
    value = keysym.casefold()
    aliases = {"control_l": "ctrl", "control_r": "ctrl", "alt_l": "alt", "alt_r": "alt",
               "shift_l": "shift", "shift_r": "shift", "super_l": "win", "super_r": "win",
               "win_l": "win", "win_r": "win"}
    value = aliases.get(value, value)
    if value in ("ctrl", "alt", "shift", "win"):
        return {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "win": 0x5B}[value]
    if len(value) == 1 and value.isalnum():
        return ord(value.upper())
    if value.startswith("f") and value[1:].isdigit() and 1 <= int(value[1:]) <= 24:
        return 0x6F + int(value[1:])
    return SPECIAL_VK.get(value, keycode if 0 < keycode < 256 else 0)


def parse_combo(text: str, allow_plain: bool = True) -> tuple[int, int]:
    parts = [part.strip().casefold() for part in text.replace(" + ", "+").split("+") if part.strip()]
    if not parts:
        raise ValueError("Сочетание не задано")
    mods = 0
    names = {"ctrl": CTRL, "control": CTRL, "alt": ALT, "shift": SHIFT, "win": WIN, "windows": WIN}
    for part in parts[:-1]:
        if part not in names:
            raise ValueError(f"Неизвестный модификатор: {part}")
        mods |= names[part]
    key_text = parts[-1]
    if key_text in names:
        raise ValueError("Основной клавишей не может быть только модификатор")
    if key_text in ("ctrl", "alt", "shift", "win"):
        raise ValueError("Укажите основную клавишу")
    vk = vk_from_keysym(key_text)
    if not vk:
        raise ValueError(f"Неизвестная клавиша: {key_text}")
    if not mods and not allow_plain and len(key_text) == 1:
        raise ValueError("Для обычной клавиши укажите модификатор")
    return vk, mods


def combo_text(mods: int, vk: int) -> str:
    parts = [GROUP_NAMES[group] for group in (CTRL, ALT, SHIFT, WIN) if mods & group]
    key = chr(vk) if 0x41 <= vk <= 0x5A else str(vk - 0x30) if 0x30 <= vk <= 0x39 else f"F{vk - 0x70}" if 0x70 <= vk <= 0x87 else VK_NAMES.get(vk, f"VK {vk}")
    parts.append(key.upper())
    return "+".join(parts)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


def unicode_input_events(text: str) -> list[INPUT]:
    encoded = text.encode("utf-16-le")
    events = []
    for offset in range(0, len(encoded), 2):
        unit = int.from_bytes(encoded[offset:offset + 2], "little")
        events.append(INPUT(type=1, ki=KEYBDINPUT(0, unit, 4, 0, 0)))
        events.append(INPUT(type=1, ki=KEYBDINPUT(0, unit, 4 | 2, 0, 0)))
    return events


class Win32Injector:
    @staticmethod
    def key_down(vk: int) -> None:
        if sys.platform != "win32":
            return
        flags = 1 if vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0xA3, 0xA5) else 0
        ctypes.windll.user32.keybd_event(vk, 0, flags, 0)

    @staticmethod
    def key_up(vk: int) -> None:
        if sys.platform != "win32":
            return
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)

    @staticmethod
    def type_text(text: str) -> None:
        if sys.platform != "win32" or not text:
            return
        user32 = ctypes.windll.user32
        user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        user32.SendInput.restype = wintypes.UINT
        events = unicode_input_events(text)
        for start in range(0, len(events), 100):
            chunk = events[start:start + 100]
            array_type = INPUT * len(chunk)
            array = array_type(*chunk)
            sent = user32.SendInput(len(chunk), array, ctypes.sizeof(INPUT))
            if sent != len(chunk):
                raise RuntimeError(f"SendInput вставил только {sent} из {len(chunk)} событий")

    @staticmethod
    def mouse_click(button: int) -> None:
        if sys.platform != "win32":
            return
        down, up = {1: (2, 4), 2: (32, 64), 3: (8, 16)}[button]
        ctypes.windll.user32.mouse_event(down, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(up, 0, 0, 0, 0)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class RemapEngine:
    def __init__(self, rules_supplier, target_supplier, adapter, injector=None):
        self.rules_supplier = rules_supplier
        self.target_supplier = target_supplier
        self.adapter = adapter
        self.injector = injector or Win32Injector()
        self.active = False
        self.suspended = False
        self.pressed_mods: dict[int, int] = {}
        self.active_remaps: dict[int, tuple] = {}
        self.macro_trigger = None
        self._hook_thread: threading.Thread | None = None
        self._hook_id = 0
        self._hook_handle = None
        self._ready = threading.Event()
        self._callback = None

    def set_macro_trigger(self, callback) -> None:
        self.macro_trigger = callback

    def set_active(self, active: bool) -> None:
        self.active = bool(active)
        self.pressed_mods.clear()
        self.active_remaps.clear()
        if sys.platform == "win32":
            if self.active and not self._hook_thread:
                self._start_hook()
                if not self._hook_handle:
                    self.active = False
                    self._stop_hook()
                    raise RuntimeError("Windows не установил низкоуровневый клавиатурный хук")
            elif not self.active:
                self._stop_hook()

    def set_suspended(self, suspended: bool) -> None:
        self.suspended = bool(suspended)
        if suspended:
            self.pressed_mods.clear()
            self.active_remaps.clear()

    def close(self) -> None:
        self.active = False
        self._stop_hook()

    def current_mask(self) -> int:
        mask = 0
        for group in self.pressed_mods:
            mask |= group
        return mask

    def _matches_window(self) -> bool:
        try:
            return self.adapter.window_matches(self.adapter.active_window(), self.target_supplier())
        except Exception:
            return True

    def process_key(self, vk: int, down: bool, injected: bool = False) -> bool:
        if not self.active or self.suspended or injected or not self._matches_window():
            return False
        group = MOD_NAMES.get(vk, 0)
        if down:
            rule = next((item for item in self.rules_supplier() if item.enabled and item.trigger_vk == vk and item.trigger_mods == self.current_mask()), None)
            if rule:
                if vk not in self.active_remaps:
                    suspended = self._suspend_mods(rule)
                    self.active_remaps[vk] = (rule, suspended)
                    self._fire(rule)
                return True
            if group:
                self.pressed_mods[group] = vk
            return False
        active = self.active_remaps.pop(vk, None)
        if active:
            rule, suspended = active
            self._release_target(rule)
            for mod_vk in suspended:
                if group or self.pressed_mods.get(MOD_NAMES.get(mod_vk, 0)) == mod_vk:
                    self.injector.key_down(mod_vk)
            return True
        if group:
            self.pressed_mods.pop(group, None)
        return False

    def _suspend_mods(self, rule: RemapRule) -> list[int]:
        result = []
        for group in MOD_GROUPS:
            if rule.trigger_mods & group and group in self.pressed_mods:
                vk = self.pressed_mods[group]
                self.injector.key_up(vk)
                result.append(vk)
        return result

    def _fire(self, rule: RemapRule) -> None:
        if rule.action_kind == "key":
            for mod_vk in [vk for group in MOD_GROUPS if rule.target_mods & group for vk in MOD_VKS[group]]:
                self.injector.key_down(mod_vk)
            self.injector.key_down(rule.target_vk)
        elif rule.action_kind == "mouse":
            self.injector.mouse_click(rule.mouse_button)
        elif rule.action_kind == "text":
            self.injector.type_text(rule.text)
        elif rule.action_kind == "macro" and self.macro_trigger:
            self.macro_trigger(rule.macro_id)

    def _release_target(self, rule: RemapRule) -> None:
        if rule.action_kind == "key":
            self.injector.key_up(rule.target_vk)
            for group in reversed(MOD_GROUPS):
                if rule.target_mods & group:
                    for vk in reversed(MOD_VKS[group]):
                        self.injector.key_up(vk)

    def _start_hook(self) -> None:
        self._ready.clear()
        self._hook_thread = threading.Thread(target=self._hook_loop, name="remap-keyboard-hook", daemon=True)
        self._hook_thread.start()
        self._ready.wait(3)

    def _hook_loop(self) -> None:
        user32 = ctypes.windll.user32
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_type, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_long
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

        def callback(n_code, w_param, l_param):
            swallow = False
            if n_code >= 0:
                data = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                down = w_param in (0x100, 0x104)
                if self.process_key(data.vkCode, down, bool(data.flags & 1)):
                    swallow = True
            return 1 if swallow else user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._callback = proc_type(callback)
        self._hook_handle = user32.SetWindowsHookExW(13, self._callback, None, 0)
        self._hook_id = kernel32_thread_id()
        self._ready.set()
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        finally:
            if self._hook_handle:
                user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None

    def _stop_hook(self) -> None:
        if self._hook_thread:
            if self._hook_id:
                ctypes.windll.user32.PostThreadMessageW(self._hook_id, 0x12, 0, 0)
            self._hook_thread.join(timeout=3)
        self._hook_thread = None
        self._hook_id = 0


def kernel32_thread_id() -> int:
    if sys.platform != "win32":
        return 0
    return ctypes.windll.kernel32.GetCurrentThreadId()
