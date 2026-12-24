from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox, ttk

from .remap import ACTION_KINDS, RemapRule, combo_text, parse_combo, vk_from_keysym

LABEL_TO_KIND = {value: key for key, value in ACTION_KINDS.items()}


class ComboField(ttk.Frame):
    def __init__(self, master, dialog, value: str):
        super().__init__(master)
        self.dialog = dialog
        self.variable = tk.StringVar(value=value)
        self.entry = ttk.Entry(self, textvariable=self.variable, state="readonly", width=25)
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(self, text="Захват", command=self.start_capture).pack(side="left", padx=(5, 0))
        self.held: set[str] = set()
        self.capturing = False

    @staticmethod
    def modifier(keysym: str) -> str | None:
        key = keysym.casefold()
        if key.startswith(("control", "ctrl")):
            return "ctrl"
        if key.startswith("alt"):
            return "alt"
        if key.startswith("shift"):
            return "shift"
        if key.startswith(("super", "win")):
            return "win"
        return None

    def start_capture(self) -> None:
        if self.capturing:
            self.stop_capture()
            return
        self.capturing = True
        self.held.clear()
        self.entry.configure(state="normal")
        self.variable.set("Нажмите клавишу или комбинацию…")
        self.entry.configure(state="readonly")
        self.dialog.bind("<KeyPress>", self.key_press)
        self.dialog.bind("<KeyRelease>", self.key_release)

    def key_press(self, event):
        modifier = self.modifier(event.keysym)
        if modifier:
            self.held.add(modifier)
            names = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win"}
            self.entry.configure(state="normal")
            self.variable.set("+".join(names[item] for item in ("ctrl", "alt", "shift", "win") if item in self.held) or "Нажмите…")
            self.entry.configure(state="readonly")
            return "break"
        if event.keysym.casefold() == "escape":
            self.stop_capture()
            return "break"
        mask = {"ctrl": 2, "alt": 4, "shift": 1, "win": 8}
        mods = sum(mask[item] for item in self.held)
        self.variable.set(combo_text(mods, vk_from_keysym(event.keysym, event.keycode)))
        self.stop_capture()
        return "break"

    def key_release(self, event):
        modifier = self.modifier(event.keysym)
        if modifier:
            self.held.discard(modifier)
            return "break"
        return "break"

    def stop_capture(self) -> None:
        self.capturing = False
        self.held.clear()
        self.dialog.unbind("<KeyPress>")
        self.dialog.unbind("<KeyRelease>")

    def value(self) -> str:
        return self.variable.get()


class RuleDialog(tk.Toplevel):
    def __init__(self, parent, rule: RemapRule, remap_engine, macros: list):
        super().__init__(parent)
        self.result = False
        self.rule = rule
        self.remap_engine = remap_engine
        self.macros = macros
        self._was_suspended = remap_engine.suspended
        remap_engine.set_suspended(True)
        self.title("Правило подмены")
        self.resizable(False, False)
        self.transient(parent)
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="При нажатии:").grid(row=0, column=0, sticky="w", pady=5)
        self.trigger = ComboField(root, self, combo_text(rule.trigger_mods, rule.trigger_vk) if rule.trigger_vk else "")
        self.trigger.grid(row=0, column=1, sticky="ew", pady=5)
        ttk.Label(root, text="Вводить:").grid(row=1, column=0, sticky="w", pady=5)
        self.kind = tk.StringVar(value=ACTION_KINDS.get(rule.action_kind, "Клавиша"))
        kind_box = ttk.Combobox(root, textvariable=self.kind, values=list(ACTION_KINDS.values()), state="readonly", width=25)
        kind_box.grid(row=1, column=1, sticky="ew", pady=5)
        kind_box.bind("<<ComboboxSelected>>", lambda event: self.build_param())
        ttk.Label(root, text="Параметр:").grid(row=2, column=0, sticky="w", pady=5)
        self.param = ttk.Frame(root)
        self.param.grid(row=2, column=1, sticky="ew", pady=5)
        self.target = None
        self.target_value = combo_text(rule.target_mods, rule.target_vk) if rule.target_vk else ""
        self.button = tk.StringVar(value={1: "Левая кнопка", 2: "Средняя кнопка", 3: "Правая кнопка"}[rule.mouse_button])
        self.text = tk.StringVar(value=rule.text)
        self.macro_choice = tk.StringVar()
        self.macro_by_label = {macro.name: macro.id for macro in macros}
        initial_name = next((name for name, macro_id in self.macro_by_label.items() if macro_id == rule.macro_id), macros[0].name if macros else "")
        self.macro_choice.set(initial_name)
        self.build_param()

        buttons = ttk.Frame(root)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Сохранить", command=self.save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=self.close).pack(side="right", padx=(0, 8))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grab_set()

    def build_param(self) -> None:
        for child in self.param.winfo_children():
            child.destroy()
        kind = LABEL_TO_KIND[self.kind.get()]
        if kind == "key":
            self.target = ComboField(self.param, self, self.target_value)
            self.target.pack(fill="x")
        elif kind == "mouse":
            ttk.Combobox(self.param, textvariable=self.button, values=("Левая кнопка", "Средняя кнопка", "Правая кнопка"), state="readonly").pack(fill="x")
        elif kind == "text":
            ttk.Entry(self.param, textvariable=self.text).pack(fill="x")
        else:
            ttk.Combobox(self.param, textvariable=self.macro_choice, values=list(self.macro_by_label), state="readonly").pack(fill="x")

    def save(self) -> None:
        try:
            trigger_vk, trigger_mods = parse_combo(self.trigger.value(), allow_plain=True)
            kind = LABEL_TO_KIND[self.kind.get()]
            target_vk = target_mods = 0
            if kind == "key":
                self.target_value = self.target.value()
                target_vk, target_mods = parse_combo(self.target_value, allow_plain=True)
                if (trigger_vk, trigger_mods) == (target_vk, target_mods):
                    raise ValueError("Триггер и цель совпадают — такое правило бессмысленно")
            if kind == "macro" and self.macro_choice.get() not in self.macro_by_label:
                raise ValueError("Сначала создайте макрос на вкладке «Макросы»")
        except ValueError as error:
            messagebox.showerror("Правило подмены", str(error), parent=self)
            return
        self.rule.trigger_vk, self.rule.trigger_mods = trigger_vk, trigger_mods
        self.rule.action_kind = kind
        self.rule.target_vk, self.rule.target_mods = target_vk, target_mods
        self.rule.mouse_button = {"Левая кнопка": 1, "Средняя кнопка": 2, "Правая кнопка": 3}[self.button.get()]
        self.rule.text = self.text.get()
        self.rule.macro_id = self.macro_by_label.get(self.macro_choice.get(), "")
        self.result = True
        self.close()

    def close(self) -> None:
        self.trigger.stop_capture()
        if self.target is not None:
            self.target.stop_capture()
        self.remap_engine.set_suspended(self._was_suspended)
        self.destroy()


class RemapPanel(ttk.Frame):
    def __init__(self, master, app, engine, store):
        super().__init__(master, padding=12)
        self.app = app
        self.engine = engine
        self.store = store
        self.active_var = tk.BooleanVar(value=store.active and sys.platform == "win32")
        self.master_text_var = tk.StringVar()

        top = ttk.Frame(self)
        top.pack(fill="x")
        self.master_button = ttk.Checkbutton(top, variable=self.active_var, textvariable=self.master_text_var, command=self.toggle_active)
        self.master_button.pack(side="left")
        if sys.platform != "win32":
            self.master_button.state(["disabled"])
            self.active_var.set(False)
        ttk.Label(top, text="Правила работают глобально или в выбранном окне. Исходное нажатие подавляется.", style="Secondary.TLabel").pack(side="left", padx=12)
        self.status_var = tk.StringVar()

        target_row = ttk.Frame(self)
        target_row.pack(fill="x", pady=(8, 8))
        ttk.Label(target_row, text="Окно:").pack(side="left")
        self.target_box = ttk.Combobox(target_row, state="readonly")
        self.target_box.pack(side="left", fill="x", expand=True, padx=5)
        self.target_box.bind("<<ComboboxSelected>>", self.save_target)
        ttk.Button(target_row, text="⟳", command=self.refresh_targets).pack(side="left")

        columns = ("enabled", "trigger", "kind", "action")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", selectmode="extended")
        for key, title, width in (
            ("enabled", "Вкл.", 50), ("trigger", "Клавиша", 140), ("kind", "Действие", 120), ("action", "Подмена", 420),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda event: self.edit_rule())

        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(8, 4))
        for text, command in (
            ("Добавить правило", self.add_rule), ("Изменить", self.edit_rule), ("Удалить", self.delete_rules),
            ("Вкл./выкл. выбранные", self.toggle_rules), ("Все окна", self.all_windows),
        ):
            ttk.Button(controls, text=text, command=command).pack(side="left", padx=(0, 6))
        ttk.Label(self, textvariable=self.status_var, style="Secondary.TLabel", wraplength=800).pack(anchor="w")
        self.refresh_targets()
        self.refresh()
        self.update_master_text()

    def update_master_text(self) -> None:
        self.master_text_var.set("Подмена ВКЛЮЧЕНА" if self.active_var.get() else "Подмена выключена")

    def toggle_active(self) -> None:
        active = self.active_var.get()
        try:
            self.engine.set_active(active)
        except RuntimeError as error:
            self.active_var.set(False)
            self.store.active = False
            self.store.save()
            self.update_master_text()
            messagebox.showerror("Подмена клавиш", str(error), parent=self)
            return
        self.store.active = active
        self.store.save()
        self.update_master_text()
        self.status_var.set("Подмена включена, хук активен" if active else "Подмена выключена")

    def refresh_targets(self) -> None:
        current = self.store_target()
        values = ["Все окна"]
        self._targets = ["Все окна"]
        windows = self.app.service.adapter.list_windows() if hasattr(self.app.service.adapter, "list_windows") else []
        for window in windows:
            values.append(f"{window.window_title} ({window.app_name})")
            self._targets.append(window.app_name)
        if current and current not in self._targets:
            values.append(current)
            self._targets.append(current)
        self.target_box.configure(values=values)
        self.target_box.set(values[self._targets.index(current)] if current in self._targets else values[0])

    def store_target(self) -> str:
        return self.app.macro_engine.store.settings.target_window

    def save_target(self, event=None) -> None:
        index = max(0, self.target_box.current())
        settings = self.app.macro_engine.store.settings
        settings.target_window = "" if index == 0 else self._targets[index]
        self.app.macro_engine.save()
        if index == 0:
            self.status_var.set("Фильтр окна: все окна")

    def all_windows(self) -> None:
        self.target_box.set("Все окна")
        self.save_target()

    def macro_name(self, macro_id: str) -> str | None:
        return next((macro.name for macro in self.app.macro_engine.store.macros if macro.id == macro_id), None)

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for rule in self.store.rules:
            action = ""
            if rule.action_kind == "key":
                action = combo_text(rule.target_mods, rule.target_vk)
            elif rule.action_kind == "mouse":
                action = {1: "ЛКМ", 2: "СКМ", 3: "ПКМ"}[rule.mouse_button]
            elif rule.action_kind == "text":
                action = f'«{rule.text[:40]}»'
            else:
                name = self.macro_name(rule.macro_id)
                action = f"▶ «{name}»" if name else "⚠ макрос удалён"
            self.tree.insert("", "end", values=("Да" if rule.enabled else "Нет", combo_text(rule.trigger_mods, rule.trigger_vk), ACTION_KINDS[rule.action_kind], action))

    def selected_positions(self) -> list[int]:
        return sorted(self.tree.index(item) for item in self.tree.selection())

    def add_rule(self) -> None:
        rule = RemapRule()
        dialog = RuleDialog(self.app, rule, self.engine, self.app.macro_engine.store.macros)
        self.app.wait_window(dialog)
        if dialog.result:
            self.store.rules.append(rule)
            self.store.save()
            self.refresh()

    def edit_rule(self) -> None:
        positions = self.selected_positions()
        if not positions:
            return
        position = positions[0]
        dialog = RuleDialog(self.app, self.store.rules[position], self.engine, self.app.macro_engine.store.macros)
        self.app.wait_window(dialog)
        if dialog.result:
            self.store.save()
            self.refresh()

    def delete_rules(self) -> None:
        positions = self.selected_positions()
        for position in reversed(positions):
            del self.store.rules[position]
        self.store.save()
        self.refresh()

    def toggle_rules(self) -> None:
        for position in self.selected_positions():
            self.store.rules[position].enabled = not self.store.rules[position].enabled
        self.store.save()
        self.refresh()

    def close(self) -> None:
        self.engine.set_active(False)
