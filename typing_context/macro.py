from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .hotkeys import Hotkey, key_name

ACTION_LABELS = {
    "delay": "Пауза",
    "key_press": "Клавиша: нажать",
    "key_release": "Клавиша: отпустить",
    "key_click": "Клавиша: нажать и отпустить",
    "mouse_move": "Мышь: переместить",
    "mouse_press": "Мышь: нажать кнопку",
    "mouse_release": "Мышь: отпустить кнопку",
    "mouse_click": "Мышь: клик",
    "mouse_double_click": "Мышь: двойной клик",
    "mouse_wheel": "Мышь: колесо",
    "type_text": "Ввод текста",
    "wait_color": "Условие: ждать цвет пикселя",
    "if_color": "IF: цвет пикселя",
    "branch_else": "ELSE (иначе)",
    "branch_end": "END (конец)",
}
BRANCH_MARKERS = ("branch_else", "branch_end")


def validate_branch_structure(actions):
    """Проверяет пары IF/ELSE/END. Возвращает (ок, сообщение, индекс_ошибки)."""
    stack = []
    for i, action in enumerate(actions):
        if action.type == "if_color":
            stack.append({"index": i, "else": False})
        elif action.type == "branch_else":
            if not stack:
                return False, f"ELSE без открывающего IF (строка {i + 1})", i
            if stack[-1]["else"]:
                return False, f"Повторный ELSE в одном блоке IF (строка {i + 1})", i
            stack[-1]["else"] = True
        elif action.type == "branch_end":
            if not stack:
                return False, f"END без открывающего IF (строка {i + 1})", i
            stack.pop()
    if stack:
        first_open = stack[-1]["index"]
        return False, f"IF без закрывающего END (открыт на строке {first_open + 1})", first_open
    return True, "", None


def compute_branch_targets(actions):
    """Для валидной структуры: IF -> (индекс ELSE или None, индекс END), ELSE -> индекс END."""
    stack = []
    if_targets, else_to_end = {}, {}
    for i, action in enumerate(actions):
        if action.type == "if_color":
            stack.append({"if": i, "else": None})
        elif action.type == "branch_else" and stack:
            stack[-1]["else"] = i
        elif action.type == "branch_end" and stack:
            frame = stack.pop()
            if_targets[frame["if"]] = (frame["else"], i)
            if frame["else"] is not None:
                else_to_end[frame["else"]] = i
    return if_targets, else_to_end


def compute_branch_labels(actions):
    """Подписи колонки «Вариант» для каждой строки (вложенность через /)."""
    labels, stack = [], []
    def outer() -> str:
        return "/".join(item["active"] for item in stack) or "—"
    for action in actions:
        if action.type == "if_color":
            labels.append(outer())
            t = action.branch_true.strip() or "A"
            f = action.branch_false.strip() or "B"
            stack.append({"t": t, "f": f, "active": t})
        elif action.type == "branch_else":
            if stack:
                stack[-1]["active"] = stack[-1]["f"]
            saved = stack.pop() if stack else None
            labels.append(outer())
            if saved is not None:
                stack.append(saved)
        elif action.type == "branch_end":
            if stack:
                stack.pop()
            labels.append(outer())
        else:
            labels.append(outer())
    return labels
BUTTONS = ("left", "middle", "right", "x1", "x2")
BUTTON_NAMES = {"left": "ЛКМ", "middle": "СКМ", "right": "ПКМ", "x1": "X1 (кн. 4)", "x2": "X2 (кн. 5)"}


@dataclass
class MacroAction:
    type: str = "delay"
    delay_ms: int = 100
    key: str = "a"
    button: str = "left"
    x: int = -1
    y: int = -1
    wheel: int = 1
    text: str = ""
    color: str = "#FFFFFF"
    tolerance: int = 10
    timeout_ms: int = 10000
    wait_mode: str = "match"
    on_timeout: str = "continue"
    branch_true: str = "A"
    branch_false: str = "B"

    def __post_init__(self):
        if self.type not in ACTION_LABELS:
            self.type = "delay"
        self.button = self.button if self.button in BUTTONS else "left"
        self.wait_mode = self.wait_mode if self.wait_mode in ("match", "differ") else "match"
        self.on_timeout = self.on_timeout if self.on_timeout in ("continue", "stop") else "continue"

    @property
    def label(self) -> str:
        return ACTION_LABELS[self.type]

    def describe(self) -> str:
        if self.type == "delay":
            return f"{self.delay_ms} мс"
        if self.type in ("key_press", "key_release", "key_click"):
            suffix = {"key_press": " ↓", "key_release": " ↑", "key_click": ""}[self.type]
            return self.key + suffix
        pos = "текущая позиция" if (self.x == -1 and self.y == -1) else f"({self.x}, {self.y})"
        if self.type == "if_color":
            return f"{pos} {self.color} ±{self.tolerance} → {self.branch_true}/{self.branch_false}"
        if self.type == "branch_else":
            return "ветка «иначе»"
        if self.type == "branch_end":
            return "конец блока IF"
        if self.type == "mouse_move":
            return pos
        if self.type.startswith("mouse_") and self.type != "mouse_wheel":
            button = BUTTON_NAMES[self.button]
            if self.type == "mouse_double_click":
                return f"{button} ×2 {pos}"
            suffix = " ↓" if self.type == "mouse_press" else " ↑" if self.type == "mouse_release" else ""
            return f"{button}{suffix} {pos}"
        if self.type == "mouse_wheel":
            return ("вверх " if self.wheel >= 0 else "вниз ") + str(abs(self.wheel))
        if self.type == "type_text":
            return self.text[:40] + ("…" if len(self.text) > 40 else "")
        mode = "пока совпадёт" if self.wait_mode == "match" else "пока изменится"
        outcome = "стоп" if self.on_timeout == "stop" else "дальше"
        return f"{mode} {pos} {self.color} ±{self.tolerance}, {self.timeout_ms} мс → {outcome}"


@dataclass
class Macro:
    name: str = "Новый макрос"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    actions: list[MacroAction] = field(default_factory=list)
    repeat_count: int = 1
    speed: float = 1.0
    delay_between_ms: int = 0

    @property
    def label(self) -> str:
        return self.name

    def copy(self, name: str) -> "Macro":
        return Macro(
            name=name, actions=[MacroAction(**asdict(action)) for action in self.actions],
            repeat_count=self.repeat_count, speed=self.speed, delay_between_ms=self.delay_between_ms,
        )


@dataclass
class MacroSettings:
    record_hotkey: str = "ctrl+shift+f9"
    play_hotkey: str = "ctrl+shift+f8"
    stop_hotkey: str = "ctrl+shift+f10"
    target_window: str = ""
    record_delay_ms: int = 0
    minimize_on_play: bool = True
    record_moves: bool = True


class MacroStore:
    def __init__(self, path: Path):
        self.path = path
        self.settings = MacroSettings()
        self.macros: list[Macro] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            settings = data.get("settings", {})
            valid = {}
            for name, default in asdict(MacroSettings()).items():
                value = settings.get(name, default)
                if name in ("minimize_on_play", "record_moves"):
                    valid[name] = bool(value)
                elif name == "record_delay_ms":
                    valid[name] = max(0, min(60000, int(value))) if isinstance(value, int) and not isinstance(value, bool) else 0
                else:
                    valid[name] = str(value)
            parsed_hotkeys = [Hotkey.parse(valid[key]) for key in ("record_hotkey", "play_hotkey", "stop_hotkey")]
            if len(set(parsed_hotkeys)) != 3:
                raise ValueError("Одинаковые сочетания клавиш")
            self.settings = MacroSettings(**valid)
            macros = []
            for item in data.get("macros", []):
                macro = Macro(
                    name=str(item.get("name") or "Без названия"), id=str(item.get("id") or uuid.uuid4()),
                    repeat_count=max(0, min(1000000, int(item.get("repeat_count", 1)))),
                    speed=max(0.1, min(10.0, float(item.get("speed", 1.0)))),
                    delay_between_ms=max(0, int(item.get("delay_between_ms", 0))),
                )
                for raw in item.get("actions", []):
                    values = {key: raw[key] for key in asdict(MacroAction()) if key in raw}
                    macro.actions.append(MacroAction(**values))
                macros.append(macro)
            self.macros = macros
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            self.settings = MacroSettings()
            self.macros = []
        if not self.macros:
            self.macros = [Macro("Мой первый макрос")]

    def save(self) -> None:
        payload = {"version": 1, "settings": asdict(self.settings), "macros": [asdict(macro) for macro in self.macros]}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix="macros-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def _key(key: str):
    from pynput.keyboard import Key, KeyCode
    try:
        return Key[key]
    except KeyError:
        return KeyCode.from_char(key)


def _button(button: str):
    from pynput.mouse import Button
    return {
        "left": Button.left, "middle": Button.middle, "right": Button.right,
        "x1": Button.x1, "x2": Button.x2,
    }.get(button, Button.left)


def _pixel_color(x: int, y: int) -> tuple[int, int, int]:
    from PIL import ImageGrab
    pixel = ImageGrab.grab(bbox=(x, y, x + 1, y + 1)).convert("RGB").getpixel((0, 0))
    return pixel[0], pixel[1], pixel[2]


def color_matches(actual: tuple[int, int, int], target_hex: str, tolerance: int) -> bool:
    value = target_hex.lstrip("#")
    try:
        target = tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return False
    return len(target) == 3 and all(abs(a - b) <= tolerance for a, b in zip(actual, target))


class MacroEngine:
    def __init__(self, path: Path, adapter, ui_has_focus: Callable[[], bool], on_event: Callable):
        self.store = MacroStore(path)
        self.adapter = adapter
        self.ui_has_focus = ui_has_focus
        self.on_event = on_event
        self.recording = False
        self.playing = False
        self.closed = False
        self.recorded: list[MacroAction] = []
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._keyboard_listener = None
        self._mouse_listener = None
        self._ctrl = self._alt = self._shift = False
        self._ignored_releases: set[str] = set()
        self._last_event = 0.0
        self._last_move = 0.0
        self._last_move_index = -1

    @property
    def busy(self) -> bool:
        return self.recording or self.playing

    def start(self) -> None:
        from pynput import keyboard, mouse
        if self._keyboard_listener is None:
            self._keyboard_listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
            self._keyboard_listener.start()
        if self._mouse_listener is None:
            self._mouse_listener = mouse.Listener(on_click=self._on_click, on_move=self._on_move, on_scroll=self._on_scroll)
            self._mouse_listener.start()

    def close(self) -> None:
        self.closed = True
        self.stop_playback()
        self.recording = False
        for listener in (self._keyboard_listener, self._mouse_listener):
            if listener:
                listener.stop()
        for listener in (self._keyboard_listener, self._mouse_listener):
            if listener and listener is not threading.current_thread():
                listener.join(timeout=2)
        self._keyboard_listener = self._mouse_listener = None
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=2)

    def save(self) -> None:
        self.store.save()

    def set_hotkeys(self, record: str, play: str, stop: str) -> None:
        values = [Hotkey.parse(value) for value in (record, play, stop)]
        if len(set(values)) != 3:
            raise ValueError("Сочетания записи, выполнения и стопа должны различаться")
        self.store.settings.record_hotkey = values[0].text
        self.store.settings.play_hotkey = values[1].text
        self.store.settings.stop_hotkey = values[2].text
        self.save()
        self.on_event("hotkeys", None)

    def _matches(self, key, modifiers: set[str], value: str) -> bool:
        try:
            return Hotkey.parse(value).matches(key, modifiers)
        except ValueError:
            return False

    def _on_release(self, key) -> None:
        name = key_name(key)
        if name == "ctrl":
            self._ctrl = False
        elif name == "alt":
            self._alt = False
        elif name == "shift":
            self._shift = False
        if name in self._ignored_releases:
            self._ignored_releases.discard(name)
            return
        self._on_key_release_record(name)

    def _on_press(self, key) -> None:
        name = key_name(key)
        if name == "ctrl":
            self._ctrl = True
        elif name == "alt":
            self._alt = True
        elif name == "shift":
            self._shift = True
        modifiers = {value for value, active in (("ctrl", self._ctrl), ("alt", self._alt), ("shift", self._shift)) if active}
        settings = self.store.settings
        if self._matches(key, modifiers, settings.stop_hotkey):
            self._ignored_releases.add(name)
            self.on_event("stop", None)
            return
        if self._matches(key, modifiers, settings.record_hotkey):
            self._ignored_releases.add(name)
            self.on_event("record_toggle", None)
            return
        if self._matches(key, modifiers, settings.play_hotkey):
            self._ignored_releases.add(name)
            self.on_event("play", None)
            return
        if self.recording and not self.playing and not self.ui_has_focus():
            self._record_action(MacroAction("key_press", key=name))

    def _record_action(self, action: MacroAction, name: str | None = None, release: bool = False) -> None:
        if release:
            action.type = "key_release"
        now = time.monotonic()
        delay = self.store.settings.record_delay_ms if self.store.settings.record_delay_ms else max(0, round((now - self._last_event) * 1000))
        self._last_event = now
        action.delay_ms = delay
        with self._lock:
            self.recorded.append(action)
            if action.type != "mouse_move":
                self._last_move_index = -1

    def _on_key_release_record(self, name: str) -> None:
        if self.recording and not self.playing and not self.ui_has_focus():
            self._record_action(MacroAction("key_release", key=name), release=True)

    def _on_move(self, x: int, y: int) -> None:
        if not self.recording or self.playing or self.ui_has_focus() or not self.store.settings.record_moves:
            return
        now = time.monotonic()
        with self._lock:
            if self._last_move_index >= 0 and now - self._last_move < 0.03 and self._last_move_index < len(self.recorded):
                action = self.recorded[self._last_move_index]
                action.x, action.y = x, y
                if not self.store.settings.record_delay_ms:
                    action.delay_ms += max(0, round((now - self._last_event) * 1000))
                self._last_event = self._last_move = now
                return
        self._record_action(MacroAction("mouse_move", x=x, y=y))
        with self._lock:
            self._last_move_index = len(self.recorded) - 1
        self._last_move = now

    def _on_click(self, x: int, y: int, button, pressed: bool) -> None:
        if self.recording and not self.playing and not self.ui_has_focus():
            name = getattr(button, "name", "left")
            self._record_action(MacroAction(
                "mouse_press" if pressed else "mouse_release", button=name, x=x, y=y,
            ))

    def _on_scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        if self.recording and not self.playing and not self.ui_has_focus():
            self._record_action(MacroAction("mouse_wheel", wheel=1 if dy > 0 else -1))

    def start_recording(self) -> list[MacroAction]:
        if self.playing or self.recording:
            return []
        self._stop.clear()
        with self._lock:
            self.recorded = []
        self._last_event = time.monotonic()
        self._last_move = 0.0
        self._last_move_index = -1
        self.recording = True
        return self.recorded

    def stop_recording(self) -> list[MacroAction]:
        with self._lock:
            actions = [MacroAction(**asdict(action)) for action in self.recorded]
        self.recording = False
        return actions

    def _record_release_listener(self, name: str) -> None:
        self._on_key_release_record(name)

    def on_key_release_for_recording(self, name: str) -> None:
        self._record_release_listener(name)

    def play(self, macro: Macro, keyboard_controller=None, mouse_controller=None, pixel_reader=None) -> bool:
        if self.busy:
            return False
        ok_structure, _, _ = validate_branch_structure(macro.actions)
        if not ok_structure:
            return False
        import copy
        from pynput import keyboard, mouse
        self.playing = True
        self._stop.clear()
        macro_copy = macro.copy(macro.name)
        key_ctrl = keyboard_controller or keyboard.Controller()
        mouse_ctrl = mouse_controller or mouse.Controller()

        def run():
            stopped = False
            try:
                repeat = 0
                if_targets, else_to_end = compute_branch_targets(macro_copy.actions)
                reader = pixel_reader or _pixel_color
                while not self._stop.is_set() and (macro_copy.repeat_count == 0 or repeat < macro_copy.repeat_count):
                    repeat += 1
                    pc = 0
                    while not self._stop.is_set() and pc < len(macro_copy.actions):
                        action = macro_copy.actions[pc]
                        self.on_event("action", (pc, action))
                        if action.type == "if_color":
                            matched = self._eval_if_color(action, macro_copy.speed, mouse_ctrl, reader)
                            if self._stop.is_set():
                                stopped = True
                                break
                            else_index, end_index = if_targets[pc]
                            if matched:
                                pc += 1
                            else:
                                pc = (else_index + 1) if else_index is not None else (end_index + 1)
                            continue
                        if action.type == "branch_else":
                            pc = else_to_end[pc] + 1
                            continue
                        if action.type == "branch_end":
                            pc += 1
                            continue
                        if not self._execute(action, macro_copy.speed, key_ctrl, mouse_ctrl, reader):
                            stopped = True
                            self._stop.set()
                            break
                        pc += 1
                    if not self._stop.is_set() and macro_copy.delay_between_ms:
                        self._sleep(macro_copy.delay_between_ms / macro_copy.speed)
            finally:
                self.playing = False
                if not self.closed:
                    self.on_event("finished", stopped)

        self._worker = threading.Thread(target=run, name="macro-player", daemon=True)
        self._worker.start()
        return True

    def stop_playback(self) -> None:
        self._stop.set()

    def _sleep(self, milliseconds: float) -> None:
        self._stop.wait(max(0, milliseconds) / 1000)

    def _eval_if_color(self, action: MacroAction, speed: float, mouse_ctrl, pixel_reader) -> bool:
        self._sleep(action.delay_ms / speed)
        if self._stop.is_set():
            return False
        x, y = action.x, action.y
        if x == -1 and y == -1:
            x, y = mouse_ctrl.position
        return color_matches(tuple(pixel_reader(x, y)), action.color, action.tolerance)

    def _execute(self, action: MacroAction, speed: float, key_ctrl, mouse_ctrl, pixel_reader) -> bool:
        self._sleep(action.delay_ms / speed)
        if self._stop.is_set():
            return False
        kind = action.type
        if kind in ("key_press", "key_click"):
            key_ctrl.press(_key(action.key))
            if kind == "key_click":
                key_ctrl.release(_key(action.key))
        elif kind == "key_release":
            key_ctrl.release(_key(action.key))
        elif kind == "type_text":
            key_ctrl.type(action.text)
        elif kind in ("mouse_move", "mouse_press", "mouse_release", "mouse_click", "mouse_double_click"):
            if not (action.x == -1 and action.y == -1):
                mouse_ctrl.position = (action.x, action.y)
            button = _button(action.button)
            for step in range(2 if kind == "mouse_double_click" else 1):
                if step and self._stop.wait(0.04):
                    return False
                if kind in ("mouse_press", "mouse_click", "mouse_double_click"):
                    mouse_ctrl.press(button)
                if kind in ("mouse_release", "mouse_click", "mouse_double_click"):
                    mouse_ctrl.release(button)
        elif kind == "mouse_wheel":
            mouse_ctrl.scroll(0, action.wheel)
        elif kind == "wait_color":
            deadline = time.monotonic() + action.timeout_ms / speed / 1000
            while not self._stop.is_set():
                x, y = (action.x, action.y)
                if x == -1 and y == -1:
                    x, y = mouse_ctrl.position
                matched = color_matches(tuple(pixel_reader(x, y)), action.color, action.tolerance)
                if (action.wait_mode == "match" and matched) or (action.wait_mode == "differ" and not matched):
                    return True
                if time.monotonic() >= deadline:
                    return action.on_timeout == "continue"
                self._sleep(40)
            return False
        return True
