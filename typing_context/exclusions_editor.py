from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk


class ExclusionsEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Исключения автокоррекции — TypingContext")
        self.geometry("680x400")
        self.minsize(560, 320)
        self.transient(app)
        self.status_var = tk.StringVar(
            value="Добавьте приложения, в которых автоматические и ручные замены запрещены."
        )

        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Исключения автокоррекции", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(
            root, text="Список применяется сразу. Раскладка для этих приложений по-прежнему восстанавливается.",
            style="Secondary.TLabel", wraplength=620,
        ).pack(anchor="w", pady=(4, 12))

        columns = ("app", "path")
        self.tree = ttk.Treeview(root, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("app", text="Приложение")
        self.tree.heading("path", text="Исполняемый файл")
        self.tree.column("app", width=170, stretch=False)
        self.tree.column("path", width=430)
        scroll = ttk.Scrollbar(root, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")

        controls = ttk.Frame(self, padding=(16, 10, 16, 16))
        controls.pack(fill="x", side="bottom")
        ttk.Button(controls, text="Добавить текущее приложение", command=self.add_current).pack(side="left")
        ttk.Button(controls, text="Удалить выбранные", command=self.delete_selected).pack(side="left", padx=8)
        ttk.Button(controls, text="Закрыть", command=self.close).pack(side="right")
        ttk.Label(controls, textvariable=self.status_var, style="Secondary.TLabel", wraplength=620).pack(
            anchor="w", pady=(10, 0)
        )
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    @staticmethod
    def app_name(app_id: str) -> str:
        return app_id.replace("\\", "/").rsplit("/", 1)[-1]

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for app_id in sorted(self.app.service.store.settings.excluded_apps, key=self.app_name):
            self.tree.insert("", "end", iid=app_id, values=(self.app_name(app_id), app_id))

    def save(self) -> bool:
        try:
            self.app.service.store.save()
        except OSError as error:
            messagebox.showerror("Исключения", f"Не удалось сохранить настройки:\n{error}", parent=self)
            return False
        self.refresh()
        return True

    def add_current(self) -> None:
        context = self.app.service.snapshot.context
        if not context:
            self.status_var.set("Сначала переключитесь в нужное приложение, затем вернитесь к этому окну.")
            return
        app_id = context.app_id.casefold()
        if app_id in self.app.service.store.settings.excluded_apps:
            self.status_var.set(f"Уже в исключениях: {context.app_name}")
            return
        self.app.service.store.settings.excluded_apps.append(app_id)
        if self.save():
            self.status_var.set(f"Добавлено: {context.app_name}")

    def delete_selected(self) -> None:
        selected = set(self.tree.selection())
        if not selected:
            self.status_var.set("Выберите приложения для удаления из исключений.")
            return
        settings = self.app.service.store.settings
        settings.excluded_apps = [app_id for app_id in settings.excluded_apps if app_id not in selected]
        if self.save():
            self.status_var.set("Выбранные приложения удалены из исключений.")

    def close(self) -> None:
        self.app.exclusions_editor = None
        self.destroy()
