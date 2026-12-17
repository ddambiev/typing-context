from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .dictionary import read_dictionary, write_dictionary


class DictionaryEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.dictionary = app.corrector.dictionary
        self.words = {"ru": set(self.dictionary.russian), "en": set(self.dictionary.english)}
        self.dirty = False
        self.title("Словарь — TypingContext")
        self.geometry("740x570")
        self.minsize(640, 420)
        self.search_var = tk.StringVar()
        self.word_var = tk.StringVar()
        self.language_var = tk.StringVar(value="Русский")
        self.status_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh())

        controls = ttk.Frame(self, padding=(14, 0, 14, 14))
        controls.pack(fill="x", side="bottom")
        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Слова для автокоррекции", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(
            root, text="Поиск работает по обоим языкам. Изменения вступят в силу после сохранения.",
            style="Secondary.TLabel", wraplength=540,
        ).pack(anchor="w", pady=(3, 12))
        search = ttk.Entry(root, textvariable=self.search_var)
        search.pack(fill="x")
        search.focus_set()

        columns = ("language", "word")
        self.tree = ttk.Treeview(root, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("language", text="Язык")
        self.tree.heading("word", text="Слово")
        self.tree.column("language", width=110, stretch=False)
        self.tree.column("word", width=400)
        scroll = ttk.Scrollbar(root, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True, pady=10)
        scroll.pack(side="left", fill="y", pady=10)

        addition = ttk.Frame(controls)
        addition.pack(fill="x")
        ttk.Combobox(
            addition, textvariable=self.language_var, values=("Русский", "English"),
            state="readonly", width=12,
        ).pack(side="left")
        entry = ttk.Entry(addition, textvariable=self.word_var)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        entry.bind("<Return>", lambda event: self.add_word())
        ttk.Button(addition, text="Добавить", command=self.add_word).pack(side="left")
        ttk.Button(addition, text="Удалить выбранные", command=self.delete_selected).pack(side="left", padx=(8, 0))
        actions = ttk.Frame(controls)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Label(actions, textvariable=self.status_var, style="Secondary.TLabel").pack(side="left")
        ttk.Button(actions, text="Сохранить", command=self.save).pack(side="right")
        ttk.Button(actions, text="Закрыть", command=self.close).pack(side="right", padx=(0, 8))
        ttk.Button(actions, text="Экспорт", command=self.export_file).pack(side="right", padx=(0, 8))
        ttk.Button(actions, text="Импорт", command=self.import_file).pack(side="right", padx=(0, 8))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def refresh(self) -> None:
        query = self.search_var.get().strip().casefold()
        selected_words = {self.tree.item(item, "values")[1] for item in self.tree.selection()}
        self.tree.delete(*self.tree.get_children())
        count = 0
        for language in ("ru", "en"):
            for word in sorted(self.words[language]):
                if query and query not in word.casefold():
                    continue
                item = self.tree.insert("", "end", values=("Русский" if language == "ru" else "English", word))
                if word in selected_words:
                    self.tree.selection_add(item)
                count += 1
        self.status_var.set(f"Показано: {count} · всего: {len(self.words['ru']) + len(self.words['en'])}")

    def add_word(self) -> None:
        word = self.word_var.get().strip().casefold()
        if not word or not word.isalpha():
            self.status_var.set("Введите одно слово из букв, без пробелов и знаков")
            return
        language = "ru" if self.language_var.get() == "Русский" else "en"
        if word in self.words[language]:
            self.status_var.set("Такое слово уже есть в списке")
            return
        self.words[language].add(word)
        self.word_var.set("")
        self.dirty = True
        self.refresh()
        self.status_var.set(f"Добавлено: {word}")

    def delete_selected(self) -> None:
        selected = self.tree.selection()
        if not selected:
            self.status_var.set("Сначала выберите слова")
            return
        for item in selected:
            language_label, word = self.tree.item(item, "values")
            language = "ru" if language_label == "Русский" else "en"
            self.words[language].discard(word)
        self.dirty = True
        self.refresh()
        self.status_var.set(f"Удалено: {len(selected)}")

    def import_file(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self, title="Импорт словаря",
            filetypes=(("Словарь JSON", "*.json"), ("Все файлы", "*.*")),
        )
        if not filename:
            return
        try:
            russian, english = read_dictionary(Path(filename))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Импорт словаря", f"Файл не импортирован:\n{error}", parent=self)
            return
        answer = messagebox.askyesnocancel(
            "Импорт словаря", "Объединить импортированные слова с текущими?\n\nДа — объединить\nНет — заменить текущий словарь",
            parent=self,
        )
        if answer is None:
            return
        if answer:
            self.words["ru"].update(russian)
            self.words["en"].update(english)
        else:
            self.words = {"ru": russian, "en": english}
        self.dirty = True
        self.refresh()
        self.status_var.set(f"Импортировано: {len(russian) + len(english)} · нажмите «Сохранить»")

    def export_file(self) -> None:
        filename = filedialog.asksaveasfilename(
            parent=self, title="Экспорт словаря", defaultextension=".json",
            initialfile="typing-context-dictionary.json",
            filetypes=(("Словарь JSON", "*.json"),),
        )
        if not filename:
            return
        path = Path(filename)
        if self.dictionary.path and path.resolve() == self.dictionary.path.resolve():
            self.save()
            return
        try:
            write_dictionary(path, self.words["ru"], self.words["en"])
        except OSError as error:
            messagebox.showerror("Экспорт словаря", f"Не удалось сохранить файл:\n{error}", parent=self)
            return
        self.status_var.set(f"Экспортировано: {len(self.words['ru']) + len(self.words['en'])} слов")

    def save(self) -> bool:
        try:
            self.dictionary.save(self.words["ru"], self.words["en"])
        except OSError as error:
            messagebox.showerror("Словарь", f"Не удалось сохранить файл:\n{error}", parent=self)
            return False
        self.dirty = False
        self.refresh()
        self.status_var.set("Сохранено и применено")
        self.app.set_status("Словарь обновлён")
        return True

    def close(self) -> None:
        if self.dirty:
            answer = messagebox.askyesnocancel("Словарь", "Сохранить изменения?", parent=self)
            if answer is None:
                return
            if answer and not self.save():
                return
        self.app.dictionary_editor = None
        self.destroy()
