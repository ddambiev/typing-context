from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class JournalWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Журнал замен — TypingContext")
        self.geometry("700x430")
        self.minsize(560, 320)
        self.status_var = tk.StringVar(value="Журнал хранится только до выхода из приложения")

        controls = ttk.Frame(self, padding=(14, 0, 14, 14))
        controls.pack(fill="x", side="bottom")
        ttk.Label(controls, textvariable=self.status_var, style="Secondary.TLabel", wraplength=430).pack(side="left")
        ttk.Button(controls, text="Закрыть", command=self.close).pack(side="right")
        ttk.Button(controls, text="Отменить выбранную", command=self.undo).pack(side="right", padx=(0, 8))

        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Журнал автозамен", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(
            root,
            text="Для отмены выберите последнюю запись и вернитесь в исходное окно в течение 15 секунд.",
            style="Secondary.TLabel", wraplength=650,
        ).pack(anchor="w", pady=(3, 12))
        columns = ("time", "original", "replacement", "state")
        self.tree = ttk.Treeview(root, columns=columns, show="headings", selectmode="browse")
        for key, title, width in (
            ("time", "Время", 80), ("original", "Исходное слово", 190),
            ("replacement", "Исправлено", 190), ("state", "Состояние", 130),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(root, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda event: self.undo())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def refresh(self) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for record in reversed(self.app.corrector.history):
            item = self.tree.insert("", "end", iid=str(record.id), values=(
                record.time, record.original, record.replacement, "Отменено" if record.undone else "Применено",
            ))
            if str(record.id) in selected:
                self.tree.selection_set(item)

    def undo(self) -> None:
        selected = self.tree.selection()
        if not selected:
            self.status_var.set("Выберите последнюю запись")
            return
        if self.app.corrector.request_undo(int(selected[0])):
            self.status_var.set("Ожидание возврата в исходное окно…")

    def close(self) -> None:
        self.app.journal_window = None
        self.destroy()
