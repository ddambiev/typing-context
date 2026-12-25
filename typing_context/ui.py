from __future__ import annotations

import os
import subprocess
import sys
import time
import threading
import webbrowser
import tkinter as tk
from tkinter import messagebox, ttk

from . import __release_date__, __version__
from .autocorrect import AutoCorrector
from .autostart import set_autostart
from .dictionary_editor import DictionaryEditor
from .exclusions_editor import ExclusionsEditor
from .hotkey_editor import HotkeyEditor
from .icon import create_app_image
from .journal import JournalWindow
from .macro import MacroEngine
from .macro_panel import MacroPanel
from .remap import RemapEngine, RemapStore
from .remap_panel import RemapPanel
from .service import MonitorService, Snapshot
from .theme import ThemeManager
from .tray import TrayIcon
from .updates import Release, download_installer, latest_release, start_windows_installer, version_number


class Toast(tk.Toplevel):
    def __init__(self, app: "App", snapshot: Snapshot):
        super().__init__(app)
        self.title("TypingContext")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.configure(bg="#20242b")
        frame = tk.Frame(self, bg="#20242b", padx=14, pady=12)
        frame.pack(fill="both", expand=True)
        name = snapshot.context.app_name if snapshot.context else "этого окна"
        tk.Label(
            frame, text=f"Для «{name}» раскладка ещё не сохранена.",
            bg="#20242b", fg="white", wraplength=330, justify="left",
        ).pack(anchor="w")
        buttons = tk.Frame(frame, bg="#20242b")
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Запомнить для окна", command=lambda: app.save_rule("window")).pack(side="left")
        ttk.Button(buttons, text="Для приложения", command=lambda: app.save_rule("app")).pack(side="left", padx=6)
        ttk.Button(buttons, text="Закрыть", command=self.destroy).pack(side="right")
        timeout = app.service.store.settings.notification_timeout_seconds
        if timeout > 0:
            self.after(timeout * 1000, self.destroy)
        self.update_idletasks()
        x = self.winfo_screenwidth() - self.winfo_reqwidth() - 20
        y = self.winfo_screenheight() - self.winfo_reqheight() - 60
        self.geometry(f"+{max(0, x)}+{max(0, y)}")


class App(tk.Tk):
    def __init__(self, service: MonitorService, corrector: AutoCorrector, tray: TrayIcon, platform_warning: str = ""):
        super().__init__()
        self.service = service
        self.corrector = corrector
        self.tray = tray
        self._transient_until = 0.0
        self._update_checking = False
        self.title("TypingContext")
        from PIL import ImageTk
        self.app_icon = ImageTk.PhotoImage(create_app_image(64), master=self)
        self.iconphoto(True, self.app_icon)
        self.geometry("760x650")
        self.minsize(650, 550)
        self.toast: Toast | None = None
        self.dictionary_editor: DictionaryEditor | None = None
        self.journal_window: JournalWindow | None = None
        self.hotkey_editor: HotkeyEditor | None = None
        self.exclusions_editor: ExclusionsEditor | None = None
        self.theme = ThemeManager(self, service.store.settings.theme)
        self.hotkey_hint_var = tk.StringVar()
        self.theme_icon = None
        self.monitoring_var = tk.BooleanVar(value=service.store.settings.monitoring)
        self.notifications_var = tk.BooleanVar(value=service.store.settings.notifications)
        self.notification_timeout_var = tk.StringVar(value=str(service.store.settings.notification_timeout_seconds))
        self.macro_engine = MacroEngine(
            service.store.path.with_name("macros.json"), service.adapter,
            self.is_macro_ui_focused, lambda event, payload: (
                self.macro_panel.handle_engine_event(event, payload) if self.macro_panel else None
            ),
        )
        self.macro_panel: MacroPanel | None = None
        self.remap_store = RemapStore(service.store.path.with_name("remaps.json"))
        self.remap_engine = RemapEngine(
            lambda: self.remap_store.rules,
            lambda: self.macro_engine.store.settings.target_window,
            service.adapter,
        )
        self.remap_engine.set_macro_trigger(
            lambda macro_id: self.after(0, lambda: self.macro_panel.play_macro_by_id(macro_id) if self.macro_panel else None)
        )
        self.autocorrect_var = tk.BooleanVar(value=service.store.settings.autocorrect)
        self.autostart_var = tk.BooleanVar(value=service.store.settings.autostart)
        self.close_to_tray_var = tk.BooleanVar(value=service.store.settings.close_to_tray)
        self.app_var = tk.StringVar(value="Переключитесь в нужное окно…")
        self.window_var = tk.StringVar()
        self.layout_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Отслеживание запущено")
        self._build(platform_warning)
        self.update_idletasks()
        minimum_width = max(650, self.winfo_reqwidth())
        minimum_height = max(650, self.winfo_reqheight())
        self.minsize(minimum_width, minimum_height)
        self.geometry(f"{max(minimum_width, self.winfo_width())}x{max(minimum_height, self.winfo_height())}")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.tray.start()
        if self.autocorrect_var.get():
            self.after(0, self.enable_initial_autocorrect)
        self.service.start()
        self.macro_engine.start()
        if self.remap_store.active and sys.platform == "win32":
            try:
                self.remap_engine.set_active(True)
                self.remap_panel.active_var.set(True)
                self.remap_panel.update_master_text()
            except RuntimeError:
                self.remap_store.active = False
                self.remap_store.save()
        self.refresh_hotkey_hint()
        self.after(100, self._update_snapshot)
        self.after(2500, self.check_updates)

    def _build(self, platform_warning: str) -> None:
        root = ttk.Frame(self, padding=16)
        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="TypingContext", font=("TkDefaultFont", 18, "bold")).pack(side="left")
        self.theme_button = ttk.Button(header, command=self.cycle_theme, width=3)
        self.theme_button.pack(side="right", padx=(10, 0))
        self.update_theme_icon()
        ttk.Checkbutton(
            header, text="Отслеживать окна", variable=self.monitoring_var,
            command=lambda: self.service.set_monitoring(self.monitoring_var.get()),
        ).pack(side="right")

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, pady=(10, 0))
        layout_tab = ttk.Frame(self.notebook, padding=(0, 4))
        macro_tab = ttk.Frame(self.notebook)
        self.notebook.add(layout_tab, text="Раскладка")
        self.notebook.add(macro_tab, text="макро +")

        current = ttk.LabelFrame(layout_tab, text="Последнее активное окно", padding=12)
        current.pack(fill="x", pady=(4, 10))
        ttk.Label(current, textvariable=self.app_var, font=("TkDefaultFont", 11, "bold")).pack(anchor="w")
        ttk.Label(current, textvariable=self.window_var, wraplength=690).pack(anchor="w", pady=(3, 6))
        ttk.Label(current, textvariable=self.layout_var).pack(anchor="w")
        actions = ttk.Frame(current)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="Запомнить для окна", command=lambda: self.save_rule("window")).pack(side="left")
        ttk.Button(actions, text="Запомнить для приложения", command=lambda: self.save_rule("app")).pack(side="left", padx=8)

        rules_header = ttk.Frame(layout_tab)
        rules_header.pack(fill="x", pady=(8, 6))
        ttk.Label(rules_header, text="Сохранённые правила", font=("TkDefaultFont", 11, "bold")).pack(side="left")
        ttk.Button(rules_header, text="Удалить выбранное", command=self.delete_rule).pack(side="right")
        table_holder = ttk.Frame(layout_tab)
        table_holder.pack(fill="both", expand=True)
        columns = ("scope", "app", "window", "layout")
        self.tree = ttk.Treeview(table_holder, columns=columns, show="headings", selectmode="browse")
        for key, title, width in (
            ("scope", "Область", 100), ("app", "Приложение", 150),
            ("window", "Окно", 245), ("layout", "Раскладка", 165),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(table_holder, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<Double-1>", self.edit_rule)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.macro_workspace = ttk.Notebook(macro_tab)
        self.macro_workspace.pack(fill="both", expand=True)
        macro_page = ttk.Frame(self.macro_workspace)
        remap_page = ttk.Frame(self.macro_workspace)
        self.macro_workspace.add(macro_page, text="Макросы")
        self.macro_workspace.add(remap_page, text="Подмена клавиш")
        self.macro_panel = MacroPanel(macro_page, self, self.macro_engine)
        self.macro_panel.pack(fill="both", expand=True)
        self.remap_panel = RemapPanel(remap_page, self, self.remap_engine, self.remap_store)
        self.remap_panel.pack(fill="both", expand=True)
        self.macro_workspace.bind("<<NotebookTabChanged>>", lambda event: self.remap_panel.refresh(), add="+")
        self.refresh_rules()

        footer = ttk.Frame(self, padding=(16, 8, 16, 14))
        footer.pack(fill="x", side="bottom")
        self.refresh_hotkey_hint()
        correction_options = ttk.Frame(footer)
        correction_options.pack(fill="x")
        ttk.Checkbutton(
            correction_options, textvariable=self.hotkey_hint_var,
            variable=self.autocorrect_var, command=self.toggle_autocorrect,
        ).pack(side="left")
        ttk.Button(correction_options, text="Пауза 10 мин", command=self.toggle_autocorrect_pause).pack(side="right")
        correction_tools = ttk.Frame(footer)
        correction_tools.pack(fill="x", pady=(4, 0))
        ttk.Button(correction_tools, text="Редактор словаря", command=self.open_dictionary_editor).pack(side="right")
        ttk.Button(correction_tools, text="Журнал замен", command=self.open_journal).pack(side="right", padx=(0, 8))
        ttk.Button(correction_tools, text="Исключения", command=self.open_exclusions_editor).pack(side="right", padx=(0, 8))
        system_options = ttk.Frame(footer)
        system_options.pack(fill="x", pady=(4, 0))
        ttk.Button(system_options, text="Обновления", command=lambda: self.check_updates(True)).pack(side="right", padx=(0, 8))
        ttk.Button(system_options, text="Настроить клавиши", command=self.open_hotkey_editor).pack(side="right", padx=(0, 18))
        ttk.Checkbutton(
            system_options, text="Запускать при входе в систему",
            variable=self.autostart_var, command=self.toggle_autostart,
        ).pack(side="left")
        notification_options = ttk.Frame(footer)
        notification_options.pack(fill="x")
        ttk.Checkbutton(
            notification_options, text="Предлагать сохранить раскладку для новых окон",
            variable=self.notifications_var, command=self.toggle_notifications,
        ).pack(side="left")
        ttk.Label(notification_options, text="Автоскрытие, сек (0 — вручную):").pack(side="left", padx=(14, 5))
        timeout_input = ttk.Spinbox(
            notification_options, from_=0, to=3600, width=5,
            textvariable=self.notification_timeout_var, command=self.save_notification_timeout,
        )
        timeout_input.pack(side="left")
        timeout_input.bind("<Return>", lambda _event: self.save_notification_timeout())
        timeout_input.bind("<FocusOut>", lambda _event: self.save_notification_timeout())
        tray_check = ttk.Checkbutton(
            system_options, text="Сворачивать в трей",
            variable=self.close_to_tray_var, command=self.toggle_close_to_tray,
        )
        tray_check.pack(side="left", padx=(18, 0))
        if not self.tray.available:
            tray_check.state(["disabled"])
        ttk.Label(footer, textvariable=self.status_var, style="Secondary.TLabel", wraplength=700).pack(anchor="w", pady=(5, 0))
        if platform_warning:
            ttk.Label(footer, text=platform_warning, style="Warning.TLabel", wraplength=700).pack(anchor="w", pady=(3, 0))
        meta = ttk.Frame(footer)
        meta.pack(fill="x")
        version_link = ttk.Label(
            meta, text=f"v{__version__} · {__release_date__} · GitHub",
            style="Secondary.TLabel", cursor="hand2",
        )
        version_link.pack(side="right", pady=(5, 0))
        version_link.bind("<Button-1>", lambda _event: webbrowser.open(
            f"https://github.com/ddambiev/typing-context/releases/tag/v{__version__}"
        ))
        # Сначала резервируем место под нижнюю панель, иначе растянутый список скрывает её.
        root.pack(fill="both", expand=True)

    def _update_snapshot(self) -> None:
        snapshot = self.service.snapshot
        if snapshot.context:
            self.app_var.set(snapshot.context.app_name)
            self.window_var.set(snapshot.context.window_title or "Без названия")
            layout = snapshot.layout.name if snapshot.layout else "неизвестна"
            rule = "правило окна" if snapshot.active_rule and snapshot.active_rule.scope == "window" else (
                "правило приложения" if snapshot.active_rule else "без сохранённого правила"
            )
            self.layout_var.set(f"Раскладка: {layout} · {rule}")
        if self.service.store.settings.monitoring and (
            self.service._thread is None or not self.service._thread.is_alive()
        ):
            self.service.start()
        if time.monotonic() >= self._transient_until:
            self.status_var.set(snapshot.error or ("Отслеживание запущено" if snapshot.running else "Отслеживание приостановлено"))
        self.after(200, self._update_snapshot)

    def set_status(self, text: str) -> None:
        def apply() -> None:
            self._transient_until = time.monotonic() + 5
            self.autocorrect_var.set(self.service.store.settings.autocorrect)
            self.status_var.set(text)
            if self.journal_window and self.journal_window.winfo_exists():
                self.journal_window.refresh()
        self.after(0, apply)

    def handle_event(self, event: str, snapshot: Snapshot) -> None:
        def apply() -> None:
            self.corrector.perform_pending_undo()
            if event == "rules":
                self.refresh_rules()
            elif event == "restored":
                self.status_var.set(f"Восстановлено: {snapshot.layout.name if snapshot.layout else ''}")
            elif event == "missing_rule" and self.notifications_var.get():
                if self.toast and self.toast.winfo_exists():
                    self.toast.destroy()
                self.toast = Toast(self, snapshot)
        try:
            self.after(0, apply)
        except Exception:
            pass

    def save_rule(self, scope: str) -> None:
        try:
            rule = self.service.save_current_rule(scope)
        except ValueError as error:
            messagebox.showwarning("TypingContext", str(error), parent=self)
            return
        if self.toast and self.toast.winfo_exists():
            self.toast.destroy()
        self.status_var.set(f"Сохранено: {rule.layout_name}")

    def refresh_rules(self) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for rule in sorted(self.service.store.rules.values(), key=lambda item: (item.app_name, item.scope, item.window_title)):
            self.tree.insert("", "end", iid=rule.rule_id, values=(
                "Окно" if rule.scope == "window" else "Приложение",
                rule.app_name, rule.window_title or "Все окна", rule.layout_name,
            ))
        for item in selected:
            if self.tree.exists(item):
                self.tree.selection_set(item)

    def edit_rule(self, event) -> None:
        if self.tree.identify_region(event.x, event.y) != "cell" or self.tree.identify_column(event.x) != "#4":
            return
        rule_id = self.tree.identify_row(event.y)
        rule = self.service.store.rules.get(rule_id)
        if not rule:
            return
        layouts = self.service.adapter.available_layouts()
        if all(layout.id != rule.layout_id for layout in layouts):
            from .models import LayoutInfo
            layouts.insert(0, LayoutInfo(rule.layout_id, rule.layout_name))
        dialog = tk.Toplevel(self)
        dialog.title("Раскладка для правила — TypingContext")
        dialog.resizable(False, False)
        dialog.transient(self)
        root = ttk.Frame(dialog, padding=18)
        root.pack(fill="both", expand=True)
        scope = "окна" if rule.scope == "window" else "приложения"
        ttk.Label(root, text=f"Раскладка для {scope} «{rule.app_name}»", wraplength=360).pack(anchor="w")
        selected = tk.StringVar(value=rule.layout_name)
        choices = [layout.name for layout in layouts]
        combo = ttk.Combobox(root, textvariable=selected, values=choices, state="readonly", width=42)
        combo.pack(fill="x", pady=(12, 16))
        selected_index = next(index for index, layout in enumerate(layouts) if layout.id == rule.layout_id)
        combo.current(selected_index)
        # На Windows ttk очищает readonly-поле при первой отрисовке нового Toplevel.
        dialog.after_idle(lambda: (combo.current(selected_index), combo.set(layouts[selected_index].name)))

        def save() -> None:
            layout = layouts[combo.current()]
            self.service.update_rule_layout(rule_id, layout)
            self.set_status(f"Для правила выбрано: {layout.name}")
            dialog.destroy()

        ttk.Button(root, text="Сохранить", command=save).pack(side="right")
        ttk.Button(root, text="Отмена", command=dialog.destroy).pack(side="right", padx=(0, 8))
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.grab_set()
        combo.focus_set()

    def delete_rule(self) -> None:
        for rule_id in self.tree.selection():
            self.service.delete_rule(rule_id)

    def is_macro_ui_focused(self) -> bool:
        return self.focus_displayof() is not None

    def correction_context(self):
        if self.macro_engine.busy or self.focus_displayof() is not None:
            return None  # Не исправлять ввод внутри настроек и редактора словаря.
        now = time.monotonic()
        cached_at, cached_key = getattr(self, "_ctx_cache", (0.0, None))
        if cached_key is not None and now - cached_at < 0.25:
            return cached_key
        key = None
        try:
            context = self.adapter.active_window()
            if context and context.process_id != os.getpid():
                key = context.key
        except Exception:
            key = None
        if key is None and self.service.snapshot.context is not None:
            key = self.service.snapshot.context.key
        if key is None:
            key = ("", "")  # Работа автокоррекции не должна зависеть от потока мониторинга окон.
        self._ctx_cache = (now, key)
        return key

    def refresh_hotkey_hint(self) -> None:
        self.hotkey_hint_var.set(
            f"Автокоррекция · {self.corrector.correct_hotkey.label} — исправить · "
            f"{self.corrector.undo_hotkey.label} — отменить · {self.corrector.pause_hotkey.label} — пауза"
        )

    def open_hotkey_editor(self) -> None:
        if self.hotkey_editor and self.hotkey_editor.winfo_exists():
            self.hotkey_editor.lift()
            return
        self.hotkey_editor = HotkeyEditor(self)

    def open_journal(self) -> None:
        if self.journal_window and self.journal_window.winfo_exists():
            self.journal_window.lift()
            self.journal_window.focus_set()
            return
        self.journal_window = JournalWindow(self)

    def open_dictionary_editor(self) -> None:
        if self.dictionary_editor and self.dictionary_editor.winfo_exists():
            self.dictionary_editor.lift()
            self.dictionary_editor.focus_set()
            return
        self.dictionary_editor = DictionaryEditor(self)

    def open_exclusions_editor(self) -> None:
        if self.exclusions_editor and self.exclusions_editor.winfo_exists():
            self.exclusions_editor.lift()
            self.exclusions_editor.focus_set()
            return
        self.exclusions_editor = ExclusionsEditor(self)

    def open_dictionary(self) -> None:
        path = self.service.store.dictionary_path
        self.corrector.dictionary.reload()
        try:
            if sys.platform == "win32":
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            self.set_status("Изменения словаря применяются автоматически после сохранения файла")
        except OSError as error:
            messagebox.showerror("TypingContext", f"Не удалось открыть словарь:\n{path}\n\n{error}", parent=self)

    def update_theme_icon(self) -> None:
        from PIL import Image, ImageDraw, ImageTk

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        color = self.theme.palette["text"]
        background = self.theme.palette["surface"]
        mode = self.theme.preference
        if mode == "light":
            draw.ellipse((20, 20, 44, 44), fill=color)
            for x1, y1, x2, y2 in ((32, 5, 32, 14), (32, 50, 32, 59), (5, 32, 14, 32), (50, 32, 59, 32), (13, 13, 19, 19), (45, 45, 51, 51), (45, 13, 51, 19), (13, 45, 19, 51)):
                draw.line((x1, y1, x2, y2), fill=color, width=5)
        elif mode == "dark":
            draw.ellipse((12, 8, 51, 49), fill=color)
            draw.ellipse((27, 3, 57, 39), fill=background)
        else:
            draw.rounded_rectangle((4, 13, 60, 51), radius=6, outline=color, width=4)
            # Буквы SYS остаются читаемыми без зависимости от системных шрифтов.
            draw.arc((10, 21, 24, 32), 65, 290, fill=color, width=3)
            draw.arc((10, 29, 24, 41), 235, 110, fill=color, width=3)
            draw.line((28, 21, 34, 31, 40, 21), fill=color, width=3)
            draw.line((34, 31, 34, 41), fill=color, width=3)
            draw.arc((43, 21, 57, 32), 65, 290, fill=color, width=3)
            draw.arc((43, 29, 57, 41), 235, 110, fill=color, width=3)
        self.theme_icon = ImageTk.PhotoImage(image.resize((24, 24), Image.Resampling.LANCZOS), master=self)
        self.theme_button.configure(image=self.theme_icon)

    def cycle_theme(self) -> None:
        order = ("system", "light", "dark")
        preference = order[(order.index(self.theme.preference) + 1) % len(order)]
        self.theme.set_preference(preference)
        self.service.store.settings.theme = preference
        self.service.store.save()
        self.update_theme_icon()
        label = {"system": "системная", "light": "светлая", "dark": "тёмная"}[preference]
        self.set_status(f"Тема: {label}")

    def check_updates(self, manual: bool = False) -> None:
        if self._update_checking:
            return
        self._update_checking = True
        self.set_status("Проверка обновлений…")

        def worker() -> None:
            try:
                release = latest_release()
                newer = version_number(release.version) > version_number(__version__)
                self.after(0, lambda: self._update_check_finished(release, newer, manual))
            except Exception as error:
                self.after(0, lambda error=str(error): self._update_check_failed(error, manual))

        threading.Thread(target=worker, name="update-check", daemon=True).start()

    def _update_check_finished(self, release: Release, newer: bool, manual: bool) -> None:
        self._update_checking = False
        if not newer:
            self.set_status(f"Установлена актуальная версия {__version__}")
            if manual:
                messagebox.showinfo("Обновления", f"У вас актуальная версия {__version__}.", parent=self)
            return
        if not messagebox.askyesno(
            "Доступно обновление",
            f"Доступна версия {release.version} (установлена {__version__}).\n\nСкачать обновление?",
            parent=self,
        ):
            self.set_status(f"Доступна версия {release.version}")
            return
        if sys.platform != "win32":
            webbrowser.open(release.page_url)
            self.set_status("Страница новой версии открыта в браузере")
            return
        self.set_status(f"Загрузка TypingContext {release.version}…")

        def worker() -> None:
            try:
                installer = download_installer(release)
                self.after(0, lambda: self._offer_install(release, installer))
            except Exception as error:
                self.after(0, lambda error=str(error): self._update_check_failed(error, True))

        threading.Thread(target=worker, name="update-download", daemon=True).start()

    def _offer_install(self, release: Release, installer) -> None:
        if messagebox.askyesno(
            "Установка обновления",
            f"TypingContext {release.version} загружен.\n\nУстановить сейчас? Приложение будет закрыто.",
            parent=self,
        ):
            start_windows_installer(installer)
            self.quit_app()
        else:
            self.set_status(f"Установщик сохранён: {installer}")

    def _update_check_failed(self, error: str, manual: bool) -> None:
        self._update_checking = False
        self.set_status("Не удалось проверить обновления")
        if manual:
            if messagebox.askyesno(
                "Обновления",
                f"Не удалось получить обновление:\n{error}\n\nОткрыть страницу релизов в браузере?",
                parent=self,
            ):
                webbrowser.open("https://github.com/ddambiev/typing-context/releases/latest")

    def enable_initial_autocorrect(self) -> None:
        if not self.corrector.set_enabled(True):
            self.autocorrect_var.set(False)

    def toggle_autocorrect(self) -> None:
        enabled = self.autocorrect_var.get()
        if not self.corrector.set_enabled(enabled):
            self.autocorrect_var.set(False)

    def toggle_autocorrect_pause(self) -> None:
        self.corrector.toggle_pause()

    def pause_from_tray(self) -> None:
        self.after(0, self.toggle_autocorrect_pause)

    def toggle_autostart(self) -> None:
        enabled = self.autostart_var.get()
        try:
            set_autostart(enabled)
        except OSError as error:
            self.autostart_var.set(not enabled)
            messagebox.showerror("TypingContext", f"Не удалось изменить автозапуск:\n{error}", parent=self)
            return
        self.service.store.settings.autostart = enabled
        self.service.store.save()

    def toggle_notifications(self) -> None:
        enabled = self.notifications_var.get()
        self.service.set_notifications(enabled)
        if not enabled and self.toast and self.toast.winfo_exists():
            self.toast.destroy()

    def save_notification_timeout(self) -> None:
        try:
            timeout = int(self.notification_timeout_var.get().strip())
            if not 0 <= timeout <= 3600:
                raise ValueError
        except ValueError:
            self.notification_timeout_var.set(str(self.service.store.settings.notification_timeout_seconds))
            return
        self.notification_timeout_var.set(str(timeout))
        self.service.store.settings.notification_timeout_seconds = timeout
        self.service.store.save()

    def toggle_close_to_tray(self) -> None:
        self.service.store.settings.close_to_tray = self.close_to_tray_var.get()
        self.service.store.save()

    def show_from_tray(self) -> None:
        self.after(0, lambda: (self.deiconify(), self.lift()))

    def close(self) -> None:
        if self.close_to_tray_var.get() and self.tray.icon:
            self.withdraw()
        else:
            self.quit_app()

    def quit_from_tray(self) -> None:
        self.after(0, self.quit_app)

    def quit_app(self) -> None:
        self.remap_engine.close()
        self.macro_engine.close()
        self.corrector.close()
        self.service.close()
        self.tray.close()
        self.destroy()
