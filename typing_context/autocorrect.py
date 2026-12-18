from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .dictionary import EN_RU, Dictionary, correction_for, translate_layout
from .hotkeys import Hotkey
from .platforms.base import PlatformAdapter
from .storage import Store


@dataclass
class CorrectionRecord:
    id: int
    time: str
    original: str
    replacement: str
    language: str
    context: tuple[str, str] | None
    created: float
    undone: bool = False


class AutoCorrector:
    def __init__(
        self, adapter: PlatformAdapter, store: Store,
        context_key: Callable[[], tuple[str, str] | None],
        on_status: Callable[[str], None],
    ):
        self.adapter = adapter
        self.store = store
        self.context_key = context_key
        self.on_status = on_status
        self.dictionary = Dictionary(store.dictionary_path, on_status)
        self.buffer = ""
        self._last_context = None  # Интерфейс может быть ещё не создан; контекст появится при первом событии.
        self._listener = None
        self._controller = None
        self._replacing = False
        self._suppress_until = 0.0
        self._recent_corrections: list[float] = []
        self._ctrl = False
        self._alt = False
        self._shift = False
        self._lock = threading.Lock()
        self.history: list[CorrectionRecord] = []
        self._next_record_id = 1
        self._pending_undo: int | None = None
        self._undo_deadline = 0.0
        self.correct_hotkey = self._valid_hotkey(store.settings.correct_hotkey, "f8")
        self.undo_hotkey = self._valid_hotkey(store.settings.undo_hotkey, "shift+f8")
        self.pause_hotkey = self._valid_hotkey(store.settings.pause_hotkey, "f9")
        self._pause_until = 0.0

    @staticmethod
    def _valid_hotkey(value: str, fallback: str) -> Hotkey:
        try:
            return Hotkey.parse(value)
        except ValueError:
            return Hotkey.parse(fallback)

    @property
    def running(self) -> bool:
        return bool(self._listener and self._listener.running)

    @property
    def paused(self) -> bool:
        return time.monotonic() < self._pause_until

    def toggle_pause(self, minutes: int = 10) -> bool:
        self._pause_until = 0.0 if self.paused else time.monotonic() + minutes * 60
        self.buffer = ""
        self.on_status(
            f"Автокоррекция приостановлена на {minutes} минут · {self.pause_hotkey.label} — возобновить"
            if self.paused else "Автокоррекция возобновлена"
        )
        return self.paused

    def is_excluded(self, context: tuple[str, str] | None) -> bool:
        if not context:
            return False
        app_id = context[0].casefold()
        app_name = app_id.replace("\\", "/").rsplit("/", 1)[-1]
        excluded = {item.casefold() for item in self.store.settings.excluded_apps}
        return app_id in excluded or app_name in excluded

    def set_enabled(self, enabled: bool) -> bool:
        if enabled:
            try:
                from pynput import keyboard
            except ImportError:
                self.on_status("Для автокоррекции установите зависимости: python -m pip install -r requirements.txt")
                return False
            if self.running:
                return True
            try:
                self._controller = keyboard.Controller()
                self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
                self._listener.start()
            except Exception as error:
                self.on_status(f"Автокоррекция недоступна: {error}")
                self._listener = None
                return False
        elif self._listener:
            self._stop_listener()
            self.buffer = ""
        self.store.settings.autocorrect = enabled
        self.store.save()
        self.on_status(
            f"Автокоррекция включена · {self.correct_hotkey.label} — исправить, {self.undo_hotkey.label} — отменить"
            if enabled else "Автокоррекция выключена"
        )
        return True

    def close(self) -> None:
        self._stop_listener()

    def _stop_listener(self) -> None:
        listener = self._listener
        self._listener = None
        if listener:
            listener.stop()
            if listener is not threading.current_thread():
                listener.join(timeout=2)

    def _on_release(self, key) -> None:
        from pynput.keyboard import Key
        if key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r):
            self._ctrl = False
        elif key in (Key.alt, Key.alt_l, Key.alt_r, Key.alt_gr):
            self._alt = False
        elif key in (Key.shift, Key.shift_l, Key.shift_r):
            self._shift = False

    def _on_press(self, key) -> None:
        from pynput.keyboard import Key
        if self._replacing:
            return
        if key in (Key.shift, Key.shift_l, Key.shift_r):
            self._shift = True
            return
        if key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r):
            self._ctrl = True
            return
        if key in (Key.alt, Key.alt_l, Key.alt_r, Key.alt_gr):
            self._alt = True
            return
        modifiers = {name for name, active in (("ctrl", self._ctrl), ("alt", self._alt), ("shift", self._shift)) if active}
        if self.pause_hotkey.matches(key, modifiers):
            self.toggle_pause()
            return
        if self.paused:
            self.buffer = ""
            return
        context = self.context_key()
        excluded = self.is_excluded(context)
        if self.undo_hotkey.matches(key, modifiers):
            if not excluded and self.history and self.request_undo(self.history[-1].id):
                self.perform_pending_undo()
            return
        if self.correct_hotkey.matches(key, modifiers):
            if excluded:
                self.on_status("Автокоррекция отключена для этого приложения")
            else:
                self.correct_last_word(manual=True)
            return
        if self._ctrl or self._alt:
            self.buffer = ""
            return
        if excluded:
            self.buffer = ""
            return
        if time.monotonic() < self._suppress_until:
            return
        char = getattr(key, "char", None)
        if not char or len(char) != 1:
            if key in (Key.backspace, Key.delete):
                self.buffer = self.buffer[:-1] if key == Key.backspace else ""
            elif key not in (Key.shift, Key.shift_l, Key.shift_r, Key.caps_lock):
                self.buffer = ""
            return
        if context is None:
            self.buffer = ""
            self._last_context = None
            return
        if context != self._last_context:
            self.buffer = ""
            self._last_context = context
        if char.isalpha():
            self.buffer = (self.buffer + char)[-64:]
            self.correct_last_word(manual=False)
        else:
            self.buffer = ""

    def correct_last_word(self, manual: bool) -> bool:
        self.dictionary.reload()
        with self._lock:
            word = self.buffer
            if len(word) < 2:
                return False
            correction = correction_for(word, self.dictionary)
            if correction:
                replacement, language = correction
            elif manual:
                source = "en" if word.casefold() in self.dictionary.russian else "ru"
                if not all(char.casefold() in EN_RU for char in word):
                    source = "en"
                replacement = translate_layout(word, source)
                language = source
            else:
                return False
            if replacement == word or not self._controller:
                return False
            now = time.monotonic()
            self._recent_corrections = [stamp for stamp in self._recent_corrections if now - stamp < 0.75]
            if len(self._recent_corrections) >= 2:
                self.set_enabled(False)
                self.buffer = ""
                self.on_status("Автокоррекция аварийно остановлена: обнаружены слишком частые замены")
                return False
            self._recent_corrections.append(now)
            self._replacing = True
            self._suppress_until = now + 0.2
            try:
                from pynput.keyboard import Key
                for _ in word:
                    self._controller.press(Key.backspace)
                    self._controller.release(Key.backspace)
                self._controller.type(replacement)
                self.adapter.switch_language(language)
                self.buffer = ""
                self.history.append(CorrectionRecord(
                    self._next_record_id, datetime.now().strftime("%H:%M:%S"), word, replacement,
                    language, self.context_key(), time.monotonic(),
                ))
                self._next_record_id += 1
                self.history = self.history[-100:]
                self.on_status(f"Исправлено: {word} → {replacement}")
                return True
            except Exception as error:
                self.on_status(f"Не удалось исправить текст: {error}")
                return False
            finally:
                # События введённых контроллером символов могут прийти уже после type().
                self._suppress_until = time.monotonic() + 0.15
                self._replacing = False

    def update_hotkeys(self, correct: str, undo: str, pause: str | None = None) -> None:
        correct_key, undo_key = Hotkey.parse(correct), Hotkey.parse(undo)
        pause_key = Hotkey.parse(pause) if pause is not None else self.pause_hotkey
        if len({correct_key, undo_key, pause_key}) != 3:
            raise ValueError("Для исправления, отмены и паузы нужны разные сочетания")
        self.store.settings.correct_hotkey = correct_key.text
        self.store.settings.undo_hotkey = undo_key.text
        self.store.settings.pause_hotkey = pause_key.text
        self.store.save()
        self.correct_hotkey, self.undo_hotkey, self.pause_hotkey = correct_key, undo_key, pause_key
        self.on_status(f"Сочетания сохранены: {correct_key.label}, {undo_key.label} и {pause_key.label}")

    def request_undo(self, record_id: int) -> bool:
        if not self.history or self.history[-1].id != record_id or self.history[-1].undone:
            self.on_status("Можно отменить только последнюю ещё не отменённую замену")
            return False
        if not self._controller:
            self.on_status("Сначала включите автокоррекцию")
            return False
        self._pending_undo = record_id
        self._undo_deadline = time.monotonic() + 15
        self.on_status("Вернитесь в исходное окно в течение 15 секунд — замена будет отменена")
        return True

    def perform_pending_undo(self) -> bool:
        if self._pending_undo is None:
            return False
        if time.monotonic() > self._undo_deadline:
            self._pending_undo = None
            self.on_status("Время отмены истекло")
            return False
        record = next((item for item in self.history if item.id == self._pending_undo), None)
        if not record or record.undone or self.context_key() != record.context:
            return False
        with self._lock:
            self._replacing = True
            self._suppress_until = time.monotonic() + 0.2
            try:
                from pynput.keyboard import Key
                for _ in record.replacement:
                    self._controller.press(Key.backspace)
                    self._controller.release(Key.backspace)
                self._controller.type(record.original)
                self.adapter.switch_language("en" if record.language == "ru" else "ru")
                record.undone = True
                self.buffer = record.original
                self._pending_undo = None
                self.on_status(f"Отменено: {record.replacement} → {record.original}")
                return True
            except Exception as error:
                self.on_status(f"Не удалось отменить замену: {error}")
                return False
            finally:
                self._suppress_until = time.monotonic() + 0.15
                self._replacing = False

