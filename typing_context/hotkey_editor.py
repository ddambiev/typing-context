from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .hotkeys import Hotkey, MODIFIERS


class HotkeyEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Горячие клавиши — TypingContext")
        self.geometry("510x350")
        self.resizable(False, False)
        self.transient(app)
        self.values = {
            "correct": app.corrector.correct_hotkey.text,
            "undo": app.corrector.undo_hotkey.text,
            "pause": app.corrector.pause_hotkey.text,
        }
        self.labels = {target: tk.StringVar() for target in self.values}
        self.status_var = tk.StringVar(value="Обычной букве требуется Ctrl, Alt или Shift")
        self.capture_target = ""
        self.pressed_modifiers: set[str] = set()
        self._update_labels()

        root = ttk.Frame(self, padding=18)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Горячие клавиши", font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        ttk.Label(
            root, text="Нажмите «Изменить», затем желаемое сочетание. Esc отменяет ввод.",
            style="Secondary.TLabel", wraplength=460,
        ).pack(anchor="w", pady=(4, 16))
        for target, title in (
            ("correct", "Исправить последнее слово"),
            ("undo", "Отменить последнюю замену"),
            ("pause", "Пауза / возобновление на 10 минут"),
        ):
            row = ttk.Frame(root)
            row.pack(fill="x", pady=5)
            ttk.Label(row, text=title).pack(side="left", fill="x", expand=True)
            ttk.Label(row, textvariable=self.labels[target], width=18, anchor="center").pack(side="left", padx=8)
            ttk.Button(row, text="Изменить", command=lambda item=target: self.start_capture(item)).pack(side="right")
        ttk.Label(root, textvariable=self.status_var, style="Secondary.TLabel", wraplength=460).pack(anchor="w", pady=(12, 16))
        buttons = ttk.Frame(root)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="По умолчанию", command=self.defaults).pack(side="left")
        ttk.Button(buttons, text="Сохранить", command=self.save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=self.close).pack(side="right", padx=(0, 8))
        self.bind("<KeyPress>", self.key_press)
        self.bind("<KeyRelease>", self.key_release)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grab_set()
        self.focus_set()

    def _update_labels(self) -> None:
        for target, value in self.values.items():
            self.labels[target].set(Hotkey.parse(value).label)

    def start_capture(self, target: str) -> None:
        self.capture_target = target
        self.pressed_modifiers.clear()
        self.status_var.set("Нажмите новое сочетание…")

    @staticmethod
    def _modifier(keysym: str) -> str | None:
        key = keysym.casefold()
        if key.startswith("control") or key.startswith("ctrl"):
            return "ctrl"
        if key.startswith("alt"):
            return "alt"
        if key.startswith("shift"):
            return "shift"
        return None

    def key_press(self, event):
        if not self.capture_target:
            return None
        modifier = self._modifier(event.keysym)
        if modifier:
            self.pressed_modifiers.add(modifier)
            return "break"
        if event.keysym.casefold() == "escape" and not self.pressed_modifiers:
            self.capture_target = ""
            self.status_var.set("Ввод отменён")
            return "break"
        candidate = "+".join([*[m for m in MODIFIERS if m in self.pressed_modifiers], event.keysym.casefold()])
        try:
            hotkey = Hotkey.parse(candidate)
        except ValueError as error:
            self.status_var.set(str(error))
            return "break"
        self.values[self.capture_target] = hotkey.text
        self.capture_target = ""
        self.pressed_modifiers.clear()
        self._update_labels()
        self.status_var.set("Сочетание задано. Сохраните изменения.")
        return "break"

    def key_release(self, event):
        modifier = self._modifier(event.keysym)
        if modifier:
            self.pressed_modifiers.discard(modifier)
        if self.capture_target:
            return "break"
        return None

    def defaults(self) -> None:
        self.values = {"correct": "f8", "undo": "shift+f8", "pause": "f9"}
        self._update_labels()
        self.status_var.set("Восстановлены стандартные сочетания")

    def save(self) -> None:
        try:
            self.app.corrector.update_hotkeys(self.values["correct"], self.values["undo"], self.values["pause"])
        except (ValueError, OSError) as error:
            messagebox.showerror("Горячие клавиши", str(error), parent=self)
            return
        self.app.refresh_hotkey_hint()
        self.close()

    def close(self) -> None:
        self.capture_target = ""
        self.app.hotkey_editor = None
        self.destroy()
