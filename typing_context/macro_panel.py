from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .macro import ACTION_LABELS, BRANCH_MARKERS, BUTTONS, Macro, MacroAction, compute_branch_labels, validate_branch_structure
from .hotkeys import Hotkey

ALL_WINDOWS = "Все окна"
COMBO_TYPES = {}
for _key, _label in ACTION_LABELS.items():
    if _key == "key_click":
        COMBO_TYPES["key_pair"] = "Клавиша: нажать и отпустить (2 действия)"
    else:
        COMBO_TYPES[_key] = _label
LABEL_TO_TYPE = {value: key for key, value in COMBO_TYPES.items()}
LABEL_TO_TYPE[ACTION_LABELS["key_click"]] = "key_click"
BUTTON_LABELS = {
    "left": "ЛКМ (левая)", "middle": "СКМ (колесо)", "right": "ПКМ (правая)",
    "x1": "Кнопка 4 (X1 / назад)", "x2": "Кнопка 5 (X2 / вперёд)",
}
BUTTON_VALUES = {value: key for key, value in BUTTON_LABELS.items()}
WHEEL_CHOICES = ("Вверх", "Вниз", "Нажатие колеса (СКМ)")


class _NativeFunctionHotkey:
    """Регистрирует F6 и F7 через Win32 RegisterHotKey в отдельном потоке, минуя WH_KEYBOARD_LL."""

    def __init__(self, on_press, on_reg):
        self.on_press = on_press
        self.on_reg = on_reg
        self.thread_id = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="macro-f6-hotkey", daemon=True)

    def start(self) -> None:
        self.thread.start()
        self.ready.wait(2)

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self.thread_id = kernel32.GetCurrentThreadId()
        f6 = user32.RegisterHotKey(None, 101, 0, 0x75)
        f7 = user32.RegisterHotKey(None, 102, 0, 0x76)
        self.on_reg(bool(f6 and f7))
        self.ready.set()
        msg = wintypes.MSG()
        try:
            while True:
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                if msg.message == 0x0312 and msg.wParam in (101, 102):
                    try:
                        self.on_press(msg.wParam)
                    except Exception:
                        pass
        finally:
            if f6:
                user32.UnregisterHotKey(None, 101)
            if f7:
                user32.UnregisterHotKey(None, 102)

    def stop(self) -> None:
        if self.thread.is_alive() and self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
            self.thread.join(1.5)


class ActionDialog(tk.Toplevel):
    def __init__(self, parent, action: MacroAction | None = None, type_override: str | None = None):
        super().__init__(parent)
        self.result: MacroAction | None = None
        self.results: list[MacroAction] = []
        self.title("Действие макроса")
        self.resizable(False, False)
        self.transient(parent)
        self.action = MacroAction(**vars(action)) if action else MacroAction()
        self.vars = {
            "type": tk.StringVar(value=COMBO_TYPES.get(type_override or self.action.type, self.action.label)),
            "delay_ms": tk.StringVar(value=str(self.action.delay_ms)),
            "key": tk.StringVar(value=self.action.key),
            "button": tk.StringVar(value=BUTTON_LABELS.get(self.action.button, BUTTON_LABELS["left"])),
            "x": tk.StringVar(value=str(self.action.x)),
            "y": tk.StringVar(value=str(self.action.y)),
            "wheel": tk.StringVar(value="Вверх" if self.action.wheel >= 0 else "Вниз"),
            "text": tk.StringVar(value=self.action.text),
            "color": tk.StringVar(value=self.action.color),
            "tolerance": tk.StringVar(value=str(self.action.tolerance)),
            "timeout_ms": tk.StringVar(value=str(self.action.timeout_ms)),
            "wait_mode": tk.StringVar(value=self.action.wait_mode),
            "on_timeout": tk.StringVar(value=self.action.on_timeout),
            "branch_true": tk.StringVar(value=self.action.branch_true),
            "branch_false": tk.StringVar(value=self.action.branch_false),
        }
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Тип действия").grid(row=0, column=0, sticky="w", pady=3)
        combo = ttk.Combobox(
            root, textvariable=self.vars["type"], values=list(COMBO_TYPES.values()),
            state="readonly", width=32,
        )
        combo.grid(row=0, column=1, sticky="ew", pady=3)
        combo.bind("<<ComboboxSelected>>", lambda event: self.build_fields())
        self.form = ttk.Frame(root)
        self.form.grid(row=1, column=0, columnspan=2, sticky="ew")
        buttons = ttk.Frame(root)
        buttons.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Сохранить", command=self.save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=self.destroy).pack(side="right", padx=(0, 8))
        self._key_listener = None
        self._native_hotkey = None
        self._native_reg_ok = True
        self._mouse_listener = None
        self._detect_window = None
        self._capture_hint = None
        self._color_hint = None
        self._coord_active = False
        self._f6_requested = False
        self._f7_requested = False
        self._hotkey_queue = queue.Queue()
        self._hotkey_reg_failed = queue.Queue()
        self._closed = False
        self._poll_job = None
        self.build_fields()
        self.bind("<F6>", self._local_capture_key)
        self.bind("<F7>", self._local_capture_color_key)
        self.bind("<Destroy>", self._on_destroy)
        self.grab_set()

    def _on_destroy(self, event=None) -> None:
        if event is not None and event.widget is not self:
            return
        self._coord_active = False
        self._closed = True
        self._f6_requested = False
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None
        self.stop_detect_button()
        if self._native_hotkey is not None:
            self._native_hotkey.stop()
            self._native_hotkey = None
        for name in ("_key_listener", "_mouse_listener"):
            listener = getattr(self, name, None)
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
                setattr(self, name, None)

    def _ensure_key_listener(self) -> None:
        if self._poll_job is None and not self._closed:
            self._poll_job = self.after(60, self._poll_f6)
        if self._native_hotkey is not None or self._key_listener is not None:
            return
        if sys.platform == "win32":
            self._native_hotkey = _NativeFunctionHotkey(self._hotkey_queue.put, self._hotkey_reg_failed.put)
            self._native_hotkey.start()
            return
        try:
            from pynput import keyboard
            self._key_listener = keyboard.Listener(on_press=self._on_global_key)
            self._key_listener.start()
        except Exception:
            self._key_listener = None

    def _on_native_hotkey(self, hotkey_id: int = 101) -> None:
        if hotkey_id == 102:
            self._f7_requested = True
        else:
            self._f6_requested = True

    def _on_native_reg(self, ok: bool) -> None:
        self._hotkey_reg_failed.put(not ok)

    def _show_hotkey_conflict(self) -> None:
        if not self._closed and self._capture_hint is not None and self._capture_hint.winfo_exists():
            self._capture_hint.config(text="F6 занята другой программой — используйте «Захват через 3 с»", foreground="#c08000")

    def _local_capture_key(self, event=None):
        if not self._native_reg_ok:
            self.capture_cursor()
        return "break"

    def _local_capture_color_key(self, event=None):
        if not self._native_reg_ok and self._is_color_kind():
            self.capture_color_hotkey()
        return "break"

    def _is_color_kind(self) -> bool:
        try:
            return LABEL_TO_TYPE[self.vars["type"].get()] in ("wait_color", "if_color")
        except Exception:
            return False

    def _poll_f6(self) -> None:
        self._poll_job = None
        if self._closed or not self.winfo_exists():
            return
        while True:
            try:
                hotkey_id = self._hotkey_queue.get_nowait()
            except queue.Empty:
                break
            if hotkey_id == 101:
                self._f6_requested = True
            elif hotkey_id == 102:
                self._f7_requested = True
        try:
            reg_failed = self._hotkey_reg_failed.get_nowait()
        except queue.Empty:
            reg_failed = False
        if reg_failed:
            self._native_reg_ok = False
            self._show_hotkey_conflict()
        if self._f6_requested:
            self._f6_requested = False
            self.capture_cursor()
        if self._f7_requested:
            self._f7_requested = False
            if self._is_color_kind():
                self.capture_color_hotkey()
        self._poll_job = self.after(60, self._poll_f6)

    def _on_global_key(self, key) -> None:
        from .hotkeys import key_name
        try:
            name = key_name(key)
            if name == "f6":
                self._f6_requested = True
            elif name == "f7":
                self._f7_requested = True
        except Exception:
            pass

    def capture_cursor(self) -> None:
        if not self._coord_active or not self.winfo_exists():
            return
        try:
            self.use_cursor()
            text = f"Захвачено {time.strftime('%H:%M:%S')}: ({self.vars['x'].get()}, {self.vars['y'].get()})"
            color = "#1a7f37"
        except Exception as error:
            text = f"Ошибка захвата: {error}"
            color = "#c0392b"
        if self._capture_hint is not None and self._capture_hint.winfo_exists():
            self._capture_hint.config(text=text, foreground=color)

    def capture_delayed(self) -> None:
        if self._capture_hint is not None and self._capture_hint.winfo_exists():
            self._capture_hint.config(text="Переведите курсор на точку — захват через 3 с…")
        self.after(3000, self.capture_cursor)

    def detect_button(self) -> None:
        if self._mouse_listener is not None:
            return
        from pynput import mouse
        box = tk.Toplevel(self)
        box.title("Определение кнопки мыши")
        box.transient(self)
        box.attributes("-topmost", True)
        ttk.Label(box, padding=16, text="Нажмите нужную кнопку на мыши…\nПоддерживаются ЛКМ, ПКМ, СКМ и боковые X1/X2.\nEsc — отмена.").pack()
        box.bind("<Escape>", lambda event: self.stop_detect_button())
        box.protocol("WM_DELETE_WINDOW", self.stop_detect_button)
        box.geometry(f"+{self.winfo_rootx() + 30}+{self.winfo_rooty() + 60}")
        self._detect_window = box
        self._mouse_listener = mouse.Listener(on_click=self._on_detect_click)
        self._mouse_listener.start()

    def _on_detect_click(self, x, y, button, pressed) -> None:
        name = getattr(button, "name", "")
        if pressed and name in BUTTONS:
            try:
                self.after(0, lambda value=name: self._apply_detected_button(value))
            except RuntimeError:
                pass

    def _apply_detected_button(self, name: str) -> None:
        self.vars["button"].set(BUTTON_LABELS[name])
        self.stop_detect_button()

    def stop_detect_button(self) -> None:
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None
        if self._detect_window is not None:
            try:
                if self._detect_window.winfo_exists():
                    self._detect_window.destroy()
            except Exception:
                pass
            self._detect_window = None

    def build_fields(self) -> None:
        for child in self.form.winfo_children():
            child.destroy()
        self._color_hint = None
        kind = LABEL_TO_TYPE[self.vars["type"].get()]
        fields = []
        self._coord_active = kind in ("mouse_move", "mouse_click", "mouse_double_click", "mouse_press", "mouse_release", "wait_color", "if_color")
        if self._coord_active:
            self._ensure_key_listener()
        if kind == "mouse_move":
            fields = [("X (−1 = текущий)", "x"), ("Y (−1 = текущий)", "y")]
        elif kind in ("mouse_click", "mouse_double_click", "mouse_press", "mouse_release"):
            fields = [("Кнопка мыши", "button"), ("X (−1 = текущий)", "x"), ("Y (−1 = текущий)", "y")]
        elif kind == "mouse_wheel":
            fields = [("Действие колеса", "wheel")]
        elif kind == "type_text":
            fields = [("Текст", "text")]
        elif kind == "wait_color":
            fields = [
                ("X (−1 = курсор)", "x"), ("Y", "y"), ("Цвет #RRGGBB", "color"),
                ("Допуск 0–255", "tolerance"), ("Таймаут, мс", "timeout_ms"),
                ("Условие", "wait_mode"), ("По таймауту", "on_timeout"),
            ]
        elif kind == "if_color":
            fields = [
                ("X (−1 = курсор)", "x"), ("Y", "y"), ("Цвет #RRGGBB", "color"),
                ("Допуск 0–255", "tolerance"),
                ("Имя ветки «совпало»", "branch_true"), ("Имя ветки «не совпало»", "branch_false"),
            ]
        elif kind in BRANCH_MARKERS:
            fields = []
        if kind not in BRANCH_MARKERS:
            fields.append(("Задержка перед действием, мс", "delay_ms"))
        for row, (label, name) in enumerate(fields):
            ttk.Label(self.form, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))
            if name == "button":
                widget = ttk.Combobox(self.form, textvariable=self.vars[name], values=list(BUTTON_LABELS.values()), state="readonly", width=27)
            elif name == "wheel":
                widget = ttk.Combobox(self.form, textvariable=self.vars[name], values=WHEEL_CHOICES, state="readonly", width=27)
            elif name == "wait_mode":
                widget = ttk.Combobox(self.form, textvariable=self.vars[name], values=("match", "differ"), state="readonly", width=27)
            elif name == "on_timeout":
                widget = ttk.Combobox(self.form, textvariable=self.vars[name], values=("continue", "stop"), state="readonly", width=27)
            else:
                widget = ttk.Entry(self.form, textvariable=self.vars[name], width=30)
            widget.grid(row=row, column=1, sticky="ew", pady=3)
        next_row = len(fields)
        if "button" in [name for _, name in fields]:
            ttk.Button(self.form, text="Определить кнопку мыши нажатием…", command=self.detect_button).grid(
                row=next_row, column=0, columnspan=2, sticky="w", pady=(4, 2)
            )
            next_row += 1
        if self._coord_active:
            row_buttons = ttk.Frame(self.form)
            row_buttons.grid(row=next_row, column=0, columnspan=2, sticky="w", pady=(6, 2))
            ttk.Button(row_buttons, text="Координаты текущего курсора", command=self.use_cursor).pack(side="left")
            ttk.Button(row_buttons, text="Захват через 3 с", command=self.capture_delayed).pack(side="left", padx=(6, 0))
            hint_text = "F6 — захват только координат курсора (без клика)" if kind in ("wait_color", "if_color") else "Наведите курсор на точку и нажмите F6 — клик не нужен"
            self._capture_hint = ttk.Label(self.form, text=hint_text)
            self._capture_hint.grid(row=next_row + 1, column=0, columnspan=2, sticky="w", pady=(0, 2))
            next_row += 2
        if kind in ("wait_color", "if_color"):
            ttk.Button(self.form, text="Цвет под курсором", command=self.capture_color).grid(
                row=next_row, column=0, columnspan=2, sticky="w", pady=2
            )
            self._color_hint = ttk.Label(self.form, text="F7 — захват цвета и координат под курсором (без клика)")
            self._color_hint.grid(row=next_row + 1, column=0, columnspan=2, sticky="w", pady=(0, 2))
        self.form.columnconfigure(1, weight=1)

    def use_cursor(self) -> None:
        from pynput.mouse import Controller
        self.vars["x"].set(str(Controller().position[0]))
        self.vars["y"].set(str(Controller().position[1]))

    def capture_color(self) -> None:
        from pynput.mouse import Controller
        from PIL import ImageGrab
        x, y = Controller().position
        rgb = ImageGrab.grab(bbox=(x, y, x + 1, y + 1)).convert("RGB").getpixel((0, 0))
        self.vars["x"].set(str(x))
        self.vars["y"].set(str(y))
        self.vars["color"].set(f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}")

    def capture_color_hotkey(self) -> None:
        if not self._is_color_kind() or not self.winfo_exists():
            return
        try:
            self.capture_color()
            text = f"Цвет захвачен {time.strftime('%H:%M:%S')}: ({self.vars['x'].get()}, {self.vars['y'].get()}) {self.vars['color'].get()}"
            color = "#1a7f37"
        except Exception as error:
            text = f"Ошибка захвата цвета: {error}"
            color = "#c0392b"
        if self._color_hint is not None and self._color_hint.winfo_exists():
            self._color_hint.config(text=text, foreground=color)

    def save(self) -> None:
        kind = LABEL_TO_TYPE[self.vars["type"].get()]
        try:
            values = {name: var.get() for name, var in self.vars.items() if name != "type"}
            values["button"] = BUTTON_VALUES.get(values["button"], values["button"])
            wheel_click = kind == "mouse_wheel" and values["wheel"] == "Нажатие колеса (СКМ)"
            if kind == "mouse_wheel":
                if values["wheel"] in ("Вверх", "1"):
                    values["wheel"] = "1"
                else:
                    values["wheel"] = "1" if wheel_click else "-1"
            else:
                values["wheel"] = "1"
            ints = ("delay_ms", "x", "y", "wheel", "tolerance", "timeout_ms")
            for name in ints:
                values[name] = int(values[name])
            if not 0 <= values["delay_ms"] <= 3600000 or not 0 <= values["timeout_ms"] <= 3600000:
                raise ValueError("Задержки должны быть от 0 до 3600000 мс")
            if not 0 <= values["tolerance"] <= 255:
                raise ValueError("Допуск цвета должен быть от 0 до 255")
            color = values["color"].lstrip("#")
            if len(color) != 6 or any(char not in "0123456789abcdefABCDEF" for char in color):
                raise ValueError("Цвет укажите в формате #RRGGBB")
            values["color"] = "#" + color.upper()
            if kind == "if_color":
                values["branch_true"] = values["branch_true"].strip()
                values["branch_false"] = values["branch_false"].strip()
                if not values["branch_true"] or not values["branch_false"]:
                    raise ValueError("Укажите названия обеих веток")
                if values["branch_true"] == values["branch_false"]:
                    raise ValueError("Ветки «совпало» и «не совпало» должны называться по-разному")
            if kind in ("key_press", "key_release", "key_click", "key_pair") and not values["key"].strip():
                raise ValueError("Укажите клавишу")
        except (ValueError, TypeError) as error:
            messagebox.showerror("Действие макроса", str(error), parent=self)
            return
        if kind == "key_pair":
            self.results = [MacroAction(type="key_press", **values), MacroAction(type="key_release", **values)]
            self.result = self.results[0]
        elif wheel_click:
            self.result = MacroAction(type="mouse_click", button="middle", delay_ms=values["delay_ms"])
            self.results = [self.result]
        else:
            self.result = MacroAction(type=kind, **values)
            self.results = [self.result]
        self.destroy()


class MacroPanel(ttk.Frame):
    def __init__(self, master, app, engine):
        super().__init__(master, padding=10)
        self.app = app
        self.engine = engine
        self.store = engine.store
        self._selected_id = self.store.macros[0].id
        self._loading = False
        self._restore_after_play = False

        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        self.macro_box = ttk.Combobox(top, state="readonly", width=28)
        self.macro_box.pack(side="left", fill="x", expand=True)
        self.macro_box.bind("<<ComboboxSelected>>", self.select_macro)
        for text, command in (
            ("Новый", self.new_macro), ("Дублировать", self.duplicate_macro),
            ("Переименовать", self.rename_macro), ("Удалить", self.delete_macro),
        ):
            ttk.Button(top, text=text, command=command).pack(side="left", padx=(4, 0))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(body, padding=(8, 0, 0, 0))
        right.pack(side="right", fill="y")

        columns = ("number", "type", "branch", "details", "delay")
        self.tree = ttk.Treeview(left, columns=columns, show="headings", selectmode="extended")
        for key, title, width in (
            ("number", "#", 38), ("type", "Действие", 145), ("branch", "Вариант", 62),
            ("details", "Параметры", 265), ("delay", "мс", 58),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda event: self.edit_action())
        self.tree.bind("<<TreeviewSelect>>", lambda event: self.update_row_buttons())
        self._selection_anchor: int | None = 0
        self._marquee = None
        self._marquee_restore: tuple = ()
        self.tree.bind("<Shift-Up>", lambda event: self.extend_selection(-1))
        self.tree.bind("<Shift-Down>", lambda event: self.extend_selection(1))
        self.tree.bind("<ButtonPress-1>", self.begin_marquee, add="+")
        self.tree.bind("<B1-Motion>", self.move_marquee, add="+")
        self.tree.bind("<ButtonRelease-1>", self.end_marquee, add="+")
        self.tree.bind("<Escape>", self.cancel_marquee, add="+")

        add_row = ttk.Frame(left)
        add_row.pack(fill="x", pady=(6, 0))
        self.add_type = tk.StringVar(value=ACTION_LABELS["delay"])
        ttk.Combobox(add_row, textvariable=self.add_type, values=list(COMBO_TYPES.values()), state="readonly").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(add_row, text="Добавить…", command=self.add_action).pack(side="left", padx=(5, 0))

        repeat = ttk.LabelFrame(right, text="Повторение", padding=6)
        repeat.pack(fill="x")
        self.repeat_var = tk.StringVar(value="1")
        self.speed_var = tk.StringVar(value="1.0")
        self.between_var = tk.StringVar(value="0")
        for row, (label, var, kwargs) in enumerate((
            ("Повторы (0 = ∞)", self.repeat_var, {"from_": 0, "to": 1000000}),
            ("Скорость ×", self.speed_var, {"from_": 0.1, "to": 10, "increment": 0.25}),
            ("Пауза, мс", self.between_var, {"from_": 0, "to": 3600000}),
        )):
            ttk.Label(repeat, text=label).grid(row=row, column=0, sticky="w", pady=2)
            spin = ttk.Spinbox(repeat, textvariable=var, width=8, command=self.apply_macro_options, **kwargs)
            spin.grid(row=row, column=1, padx=(6, 0), pady=2)
            spin.bind("<FocusOut>", lambda event: self.apply_macro_options())

        rows = ttk.LabelFrame(right, text="Строки", padding=4)
        rows.pack(fill="x", pady=(6, 0))
        self.edit_button = None
        for index, (text, command) in enumerate((
            ("Изменить", self.edit_action), ("Дублировать", self.duplicate_row),
            ("Удалить", self.delete_rows), ("↑", lambda: self.move_row(-1)), ("↓", lambda: self.move_row(1)),
        )):
            button = ttk.Button(rows, text=text, command=command)
            button.grid(row=index // 2, column=index % 2, sticky="ew", padx=2, pady=2)
            if text == "Изменить":
                self.edit_button = button
        ttk.Label(rows, text="Ctrl/Shift или рамка — выбор строк", style="Secondary.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w", padx=2, pady=(3, 0)
        )
        rows.columnconfigure(0, weight=1)
        rows.columnconfigure(1, weight=1)

        recording = ttk.LabelFrame(right, text="Запись и окно", padding=6)
        recording.pack(fill="x", pady=(6, 0))
        settings = self.store.settings
        self.moves_var = tk.BooleanVar(value=settings.record_moves)
        ttk.Checkbutton(recording, text="Движения мыши", variable=self.moves_var, command=self.save_options).pack(anchor="w")
        self.delay_mode = tk.StringVar(value="Фикс." if settings.record_delay_ms else "Реальные")
        delay_combo = ttk.Combobox(recording, textvariable=self.delay_mode, values=("Реальные", "Фикс."), state="readonly", width=10)
        delay_combo.pack(anchor="w", pady=2)
        delay_combo.bind("<<ComboboxSelected>>", lambda event: self.save_options())
        self.fixed_delay = tk.StringVar(value=str(settings.record_delay_ms or 100))
        ttk.Entry(recording, textvariable=self.fixed_delay, width=8).pack(anchor="w")
        ttk.Label(recording, text="мс при режиме «Фикс.»", style="Secondary.TLabel").pack(anchor="w")
        self.minimize_var = tk.BooleanVar(value=settings.minimize_on_play)
        ttk.Checkbutton(recording, text="Сворачивать при запуске", variable=self.minimize_var, command=self.save_options).pack(anchor="w", pady=(4, 0))

        target_row = ttk.Frame(self)
        target_row.pack(fill="x", pady=(6, 0))
        ttk.Label(target_row, text="Окно:").pack(side="left")
        self.target_box = ttk.Combobox(target_row, state="readonly")
        self.target_box.pack(side="left", fill="x", expand=True, padx=5)
        self.target_box.bind("<<ComboboxSelected>>", self.save_target)
        ttk.Button(target_row, text="⟳", command=self.refresh_window_targets).pack(side="left")
        self.refresh_window_targets()

        hotkeys = ttk.LabelFrame(self, text="Глобальные клавиши", padding=5)
        hotkeys.pack(fill="x", pady=(5, 0))
        self.record_key = tk.StringVar(value=settings.record_hotkey)
        self.play_key = tk.StringVar(value=settings.play_hotkey)
        self.stop_key = tk.StringVar(value=settings.stop_hotkey)
        for column, (label, var) in enumerate((
            ("Запись", self.record_key), ("Выполнить", self.play_key), ("Стоп", self.stop_key),
        )):
            ttk.Label(hotkeys, text=label).grid(row=0, column=column * 2, sticky="w")
            ttk.Entry(hotkeys, textvariable=var, width=19).grid(row=0, column=column * 2 + 1, padx=(4, 10))
        ttk.Button(hotkeys, text="Сохранить", command=self.save_hotkeys).grid(row=0, column=6, padx=5)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(6, 0))
        self.record_button = ttk.Button(bottom, command=self.toggle_recording)
        self.play_button = ttk.Button(bottom, text="▶ Выполнить", command=self.play_macro)
        self.stop_button = ttk.Button(bottom, text="■ Стоп", command=self.stop_all)
        self.record_button.pack(side="left")
        self.play_button.pack(side="left", padx=5)
        self.stop_button.pack(side="left")
        self.status_var = tk.StringVar(value="Готово к записи")
        ttk.Label(self, textvariable=self.status_var, style="Secondary.TLabel", wraplength=700).pack(anchor="w", pady=(4, 0))
        self.refresh_macros()
        self.refresh_actions()
        self.update_buttons()

    def current_macro(self) -> Macro:
        return next((macro for macro in self.store.macros if macro.id == self._selected_id), self.store.macros[0])

    def refresh_macros(self) -> None:
        self._loading = True
        self.macro_box.configure(values=[macro.name for macro in self.store.macros])
        macro = self.current_macro()
        self._selected_id = macro.id
        self.macro_box.set(macro.name)
        self.repeat_var.set(str(macro.repeat_count))
        self.speed_var.set(str(macro.speed))
        self.between_var.set(str(macro.delay_between_ms))
        self._loading = False
        self.refresh_actions()

    def select_macro(self, event=None) -> None:
        if self._loading or self.macro_box.current() < 0:
            return
        self.apply_macro_options()
        self._selected_id = self.store.macros[self.macro_box.current()].id
        self.refresh_macros()

    def apply_macro_options(self) -> None:
        if self._loading:
            return
        macro = self.current_macro()
        try:
            macro.repeat_count = max(0, min(1000000, int(self.repeat_var.get())))
            macro.speed = max(0.1, min(10.0, float(self.speed_var.get())))
            macro.delay_between_ms = max(0, int(self.between_var.get()))
            self.store.save()
        except (ValueError, OSError):
            pass

    def save_options(self) -> None:
        settings = self.store.settings
        settings.record_moves = self.moves_var.get()
        settings.minimize_on_play = self.minimize_var.get()
        try:
            fixed = max(1, min(60000, int(self.fixed_delay.get())))
        except ValueError:
            fixed = 100
        settings.record_delay_ms = fixed if self.delay_mode.get() == "Фикс." else 0
        self.store.save()

    def refresh_window_targets(self) -> None:
        current = self.store.settings.target_window
        self._targets = ["Все окна"]
        values = [ALL_WINDOWS]
        windows = self.engine.adapter.list_windows() if hasattr(self.engine.adapter, "list_windows") else []
        for window in windows:
            label = f"{window.window_title} ({window.app_name})"
            values.append(label)
            self._targets.append(window.app_name)
        if current and current not in self._targets:
            values.append(current)
            self._targets.append(current)
        self.target_box.configure(values=values)
        self.target_box.set(values[self._targets.index(current)] if current in self._targets else values[0])

    def save_target(self, event=None) -> None:
        index = max(0, self.target_box.current())
        self.store.settings.target_window = "" if index == 0 else self._targets[index]
        self.store.save()

    def save_hotkeys(self) -> None:
        try:
            self.engine.set_hotkeys(self.record_key.get(), self.play_key.get(), self.stop_key.get())
            self.status_var.set("Горячие клавиши сохранены")
        except (ValueError, OSError) as error:
            messagebox.showerror("Макро +", str(error), parent=self)

    def new_macro(self) -> None:
        name = simpledialog.askstring("Новый макрос", "Имя макроса:", parent=self)
        if name and name.strip():
            macro = Macro(name.strip())
            self.store.macros.append(macro)
            self._selected_id = macro.id
            self.save_store()
            self.refresh_macros()

    def duplicate_macro(self) -> None:
        self.apply_macro_options()
        macro = self.current_macro().copy(self.current_macro().name + " (копия)")
        self.store.macros.append(macro)
        self._selected_id = macro.id
        self.save_store()
        self.refresh_macros()

    def rename_macro(self) -> None:
        macro = self.current_macro()
        name = simpledialog.askstring("Переименовать", "Новое имя:", initialvalue=macro.name, parent=self)
        if name and name.strip():
            macro.name = name.strip()
            self.save_store()
            self.refresh_macros()

    def delete_macro(self) -> None:
        if not messagebox.askyesno("Удалить макрос", f"Удалить «{self.current_macro().name}»?", parent=self):
            return
        self.store.macros = [macro for macro in self.store.macros if macro.id != self._selected_id]
        if not self.store.macros:
            self.store.macros.append(Macro())
        self._selected_id = self.store.macros[0].id
        self.save_store()
        self.refresh_macros()

    def save_store(self) -> None:
        try:
            self.store.save()
        except OSError as error:
            messagebox.showerror("Макро +", f"Не удалось сохранить макросы:\n{error}", parent=self)

    def refresh_actions(self, selected: int | list[int] | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        actions = self.current_macro().actions
        branch_labels = compute_branch_labels(actions)
        for index, action in enumerate(actions):
            delay = "" if action.type in BRANCH_MARKERS else action.delay_ms
            self.tree.insert("", "end", values=(index + 1, action.label, branch_labels[index], action.describe(), delay))
        positions = [selected] if isinstance(selected, int) else selected or []
        valid = [position for position in positions if 0 <= position < len(self.current_macro().actions)]
        items = self.tree.get_children()
        if valid:
            chosen = [items[position] for position in valid]
            self.tree.selection_set(chosen)
            self.tree.focus(chosen[-1])
            self.tree.see(chosen[-1])
        self.update_row_buttons()

    def extend_selection(self, offset: int) -> str:
        items = self.tree.get_children()
        if not items:
            return "break"
        focused = self.tree.focus()
        current = self.tree.index(focused) if focused else 0
        target = max(0, min(len(items) - 1, current + offset))
        if self._selection_anchor is None:
            self._selection_anchor = current
        start, end = sorted((self._selection_anchor, target))
        self.tree.selection_set(items[start:end + 1])
        self.tree.focus(items[target])
        self.tree.see(items[target])
        self.update_row_buttons()
        return "break"

    def _row_at_y(self, y: int) -> int | None:
        item = self.tree.identify_row(y)
        return self.tree.index(item) if item else None

    def begin_marquee(self, event) -> None:
        self._marquee = {"x": event.x, "y": event.y, "active": False}
        self._marquee_restore = tuple(self.tree.selection())
        row = self._row_at_y(event.y)
        if row is not None:
            self._selection_anchor = row

    def move_marquee(self, event) -> None:
        if not self._marquee:
            return None
        start_x, start_y = self._marquee["x"], self._marquee["y"]
        if not self._marquee["active"] and abs(event.x - start_x) + abs(event.y - start_y) < 6:
            return None
        if not self._marquee["active"]:
            box = tk.Toplevel(self)
            box.overrideredirect(True)
            box.attributes("-topmost", True)
            try:
                box.attributes("-alpha", 0.2)
            except tk.TclError:
                pass
            box.configure(background="#4C8DFF")
            box.bind("<ButtonPress-1>", lambda _event: "break")
            self._marquee["box"] = box
            self._marquee["active"] = True
        x0, x1 = sorted((start_x, event.x))
        y0, y1 = sorted((start_y, event.y))
        self._marquee["box"].geometry(f"{max(1, x1 - x0)}x{max(1, y1 - y0)}+{self.tree.winfo_rootx() + x0}+{self.tree.winfo_rooty() + y0}")
        self.select_vertical_range(start_y, event.y)
        return "break"

    def select_vertical_range(self, first_y: int, last_y: int) -> None:
        top, bottom = sorted((first_y, last_y))
        chosen = []
        for index, item in enumerate(self.tree.get_children()):
            box = self.tree.bbox(item)
            if box and box[1] <= bottom and box[1] + box[3] >= top:
                chosen.append(item)
        if chosen:
            self.tree.selection_set(chosen)
            self.update_row_buttons()

    def end_marquee(self, event) -> None:
        if not self._marquee:
            return None
        was_active = self._marquee["active"]
        box = self._marquee.get("box")
        if box is not None and box.winfo_exists():
            box.destroy()
        self._marquee = None
        if not was_active:
            row = self._row_at_y(event.y)
            if row is not None and not (event.state & 0x0004):
                self._selection_anchor = row
        else:
            selected = [self.tree.index(item) for item in self.tree.selection()]
            if selected:
                self._selection_anchor = min(selected)
        return None

    def cancel_marquee(self, event=None) -> str:
        if self._marquee:
            box = self._marquee.get("box")
            if box is not None and box.winfo_exists():
                box.destroy()
            self._marquee = None
            self.tree.selection_set(self._marquee_restore)
            self.update_row_buttons()
        return "break"

    def update_row_buttons(self) -> None:
        if self.edit_button is not None:
            if len(self.tree.selection()) == 1:
                self.edit_button.state(["!disabled"])
            else:
                self.edit_button.state(["disabled"])

    def add_action(self) -> None:
        kind = LABEL_TO_TYPE[self.add_type.get()]
        default = MacroAction("key_press" if kind == "key_pair" else kind, delay_ms=500 if kind == "delay" else 100)
        dialog = ActionDialog(self.app, default, type_override=kind if kind == "key_pair" else None)
        self.app.wait_window(dialog)
        if dialog.results:
            macro = self.current_macro()
            selected = self.tree.selection()
            position = self.tree.index(selected[0]) + 1 if selected else len(macro.actions)
            macro.actions[position:position] = dialog.results
            self.save_store()
            self.refresh_actions(position + len(dialog.results) - 1)

    def edit_action(self) -> None:
        selected = self.tree.selection()
        if len(selected) != 1:
            return
        position = self.tree.index(selected[0])
        macro = self.current_macro()
        dialog = ActionDialog(self.app, macro.actions[position])
        self.app.wait_window(dialog)
        if dialog.result:
            macro.actions[position] = dialog.result
            self.save_store()
            self.refresh_actions(position)

    def duplicate_row(self) -> None:
        positions = sorted(self.tree.index(item) for item in self.tree.selection())
        if not positions:
            return
        macro = self.current_macro()
        block = [MacroAction(**vars(macro.actions[position])) for position in positions]
        end = positions[-1] + 1
        macro.actions[end:end] = block
        duplicated_positions = list(range(end, end + len(block)))
        self.save_store()
        self.refresh_actions(duplicated_positions)

    def delete_rows(self) -> None:
        positions = sorted((self.tree.index(item) for item in self.tree.selection()))
        if not positions:
            return
        first_deleted = positions[0]
        actions = self.current_macro().actions
        for position in reversed(positions):
            del actions[position]
        self.save_store()
        next_position = min(first_deleted, len(actions) - 1) if actions else None
        self.refresh_actions(next_position)

    def move_row(self, offset: int) -> None:
        selected = self.tree.selection()
        if not selected or offset not in (-1, 1):
            return
        actions = self.current_macro().actions
        moving = [actions[position] for position in sorted(self.tree.index(item) for item in selected)]
        order = reversed(moving) if offset > 0 else moving
        for item in order:
            current = next(index for index, action in enumerate(actions) if action is item)
            target = current + offset
            if 0 <= target < len(actions) and all(actions[target] is not other for other in moving):
                actions.pop(current)
                actions.insert(target, item)
        new_positions = sorted(next(index for index, action in enumerate(actions) if action is item) for item in moving)
        self.save_store()
        self.refresh_actions(new_positions)

    def update_buttons(self) -> None:
        settings = self.store.settings
        self.record_button.configure(text="■ Остановить запись" if self.engine.recording else f"● Запись ({self.key_label(settings.record_hotkey)})")
        self.play_button.configure(text=f"▶ Выполнить ({self.key_label(settings.play_hotkey)})")
        self.stop_button.configure(text=f"■ Стоп ({self.key_label(settings.stop_hotkey)})")
        self.record_button.state(["disabled"] if self.engine.playing else ["!disabled"])
        self.play_button.state(["disabled"] if self.engine.busy else ["!disabled"])
        self.stop_button.state(["!disabled"] if self.engine.busy else ["disabled"])

    @staticmethod
    def key_label(value: str) -> str:
        try:
            return Hotkey.parse(value).label
        except ValueError:
            return value

    def handle_engine_event(self, event: str, payload) -> None:
        def apply():
            if event == "record_toggle":
                self.toggle_recording()
            elif event == "play":
                self.play_macro(from_hotkey=True)
            elif event == "stop":
                self.stop_all()
            elif event == "hotkeys":
                settings = self.store.settings
                self.record_key.set(settings.record_hotkey)
                self.play_key.set(settings.play_hotkey)
                self.stop_key.set(settings.stop_hotkey)
                self.update_buttons()
            elif event == "action" and payload:
                index, action = payload
                if index < len(self.current_macro().actions):
                    self.refresh_actions(index)
                    self.status_var.set(f"Выполняется: {action.describe()}")
            elif event == "finished":
                self.finish_playback(bool(payload))
        self.app.after(0, apply)

    def toggle_recording(self) -> None:
        if self.engine.playing:
            return
        if self.engine.recording:
            self.finish_recording()
            return
        self.save_options()
        self.apply_macro_options()
        self.engine.start_recording()
        if hasattr(self.app, "remap_engine"):
            self.app.remap_engine.set_suspended(True)
        self.status_var.set("Идёт запись. Переключитесь в рабочее окно; окно TypingContext не записывается.")
        self.update_buttons()

    def finish_recording(self) -> None:
        actions = self.engine.stop_recording()
        if hasattr(self.app, "remap_engine"):
            self.app.remap_engine.set_suspended(False)
        self.update_buttons()
        if not actions:
            self.status_var.set("Запись остановлена, действий нет")
            return
        replace = messagebox.askyesnocancel(
            "Запись завершена",
            f"Записано действий: {len(actions)}.\n\nДа — заменить действия макроса\nНет — добавить в конец\nОтмена — отменить запись",
            parent=self,
        )
        if replace is True:
            self.current_macro().actions = actions
        elif replace is False:
            self.current_macro().actions.extend(actions)
        else:
            self.status_var.set("Запись отменена")
            return
        self.save_store()
        self.refresh_actions()
        self.status_var.set(f"В макрос добавлено действий: {len(actions)}")

    def play_macro_by_id(self, macro_id: str) -> None:
        macro = next((item for item in self.store.macros if item.id == macro_id), None)
        if macro:
            self.play_macro(macro=macro)

    def play_macro(self, from_hotkey: bool = False, macro=None) -> None:
        macro = macro or self.current_macro()
        self.apply_macro_options()
        self.save_options()
        if macro is None or not macro.actions or self.engine.busy:
            self.status_var.set("Добавьте действия в макрос перед выполнением" if not macro.actions else "Макрос уже выполняется")
            return
        ok_structure, structure_error, bad_index = validate_branch_structure(macro.actions)
        if not ok_structure:
            self.status_var.set(f"Структура условий нарушена: {structure_error}")
            self.refresh_actions(bad_index)
            return
        target = self.store.settings.target_window
        note = ""
        if target and not self.engine.adapter.window_matches(self.engine.adapter.active_window(), target):
            if self.engine.adapter.activate_window(target):
                time.sleep(0.3)
                note = " Целевое окно активировано."
            else:
                self.status_var.set(f"Окно «{target}» не найдено")
                return
        elif self.minimize_var.get():
            self.app.iconify()
            self._restore_after_play = True
            time.sleep(0.3)
        if hasattr(self.app, "remap_engine"):
            self.app.remap_engine.set_suspended(True)
        self.engine.play(macro)
        self.status_var.set(f"Выполняется «{macro.name}»…{note}")
        self.update_buttons()

    def stop_all(self) -> None:
        if self.engine.recording:
            self.finish_recording()
        self.engine.stop_playback()

    def finish_playback(self, stopped: bool) -> None:
        if hasattr(self.app, "remap_engine"):
            self.app.remap_engine.set_suspended(False)
        if self._restore_after_play:
            self.app.deiconify()
            self.app.lift()
            self._restore_after_play = False
        self.update_buttons()
        self.refresh_actions()
        self.status_var.set("Выполнение остановлено" if stopped else "Выполнение завершено")
