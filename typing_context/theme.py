from __future__ import annotations

import tkinter as tk
from tkinter import ttk

PALETTES = {
    "light": {
        "background": "#f4f6f8", "surface": "#ffffff", "text": "#18212b",
        "secondary": "#59636e", "border": "#d4dbe3", "selected": "#dce7ff",
        "selected_text": "#18212b", "accent": "#3457d5",
    },
    "dark": {
        "background": "#171b21", "surface": "#222832", "text": "#edf1f7",
        "secondary": "#a9b4c2", "border": "#3a4452", "selected": "#3457d5",
        "selected_text": "#ffffff", "accent": "#82a1ff",
    },
}


def system_theme() -> str:
    try:
        import darkdetect
        return "dark" if darkdetect.isDark() else "light"
    except (ImportError, OSError):
        return "light"


class ThemeManager:
    def __init__(self, root: tk.Tk, preference: str):
        self.root = root
        self.preference = preference if preference in ("system", "light", "dark") else "system"
        self.resolved = "light"
        self.style = ttk.Style(root)
        self.apply()
        self._watch_system()

    @property
    def palette(self) -> dict[str, str]:
        return PALETTES[self.resolved]

    def set_preference(self, preference: str) -> None:
        self.preference = preference
        self.apply()

    def apply(self) -> None:
        self.resolved = system_theme() if self.preference == "system" else self.preference
        p = self.palette
        self.style.theme_use("clam")
        self.root.configure(background=p["background"])
        self.root.option_add("*TCombobox*Listbox.background", p["surface"])
        self.root.option_add("*TCombobox*Listbox.foreground", p["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", p["selected"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", p["selected_text"])
        self.style.configure(".", background=p["background"], foreground=p["text"], bordercolor=p["border"])
        self.style.configure("TFrame", background=p["background"])
        self.style.configure("TLabel", background=p["background"], foreground=p["text"])
        self.style.configure("Secondary.TLabel", foreground=p["secondary"])
        self.style.configure("Warning.TLabel", foreground="#e3a82b" if self.resolved == "dark" else "#8a5a00")
        self.style.configure("TLabelframe", background=p["background"], bordercolor=p["border"])
        self.style.configure("TLabelframe.Label", background=p["background"], foreground=p["text"])
        self.style.configure("TCheckbutton", background=p["background"], foreground=p["text"])
        self.style.map("TCheckbutton", background=[("active", p["background"])])
        self.style.configure("TButton", background=p["surface"], foreground=p["text"], bordercolor=p["border"], padding=5)
        self.style.map("TButton", background=[("active", p["selected"]), ("pressed", p["selected"])])
        self.style.configure("TEntry", fieldbackground=p["surface"], foreground=p["text"], bordercolor=p["border"])
        self.style.configure(
            "TSpinbox", fieldbackground=p["surface"], foreground=p["text"],
            background=p["surface"], arrowcolor=p["text"], bordercolor=p["border"],
        )
        self.style.configure("TCombobox", fieldbackground=p["surface"], background=p["surface"], foreground=p["text"], arrowcolor=p["text"])
        self.style.map("TCombobox", fieldbackground=[("readonly", p["surface"])], foreground=[("readonly", p["text"])])
        self.style.configure(
            "TNotebook", background=p["background"], bordercolor=p["border"],
        )
        self.style.configure(
            "TNotebook.Tab", background=p["surface"], foreground=p["text"], padding=(12, 6),
        )
        self.style.map(
            "TNotebook.Tab", background=[("selected", p["selected"]), ("active", p["selected"])],
            foreground=[("selected", p["selected_text"]), ("active", p["text"])],
        )
        self.style.configure(
            "Treeview", background=p["surface"], fieldbackground=p["surface"],
            foreground=p["text"], bordercolor=p["border"],
        )
        self.style.map("Treeview", background=[("selected", p["selected"])], foreground=[("selected", p["selected_text"])])
        self.style.configure("Treeview.Heading", background=p["surface"], foreground=p["text"])
        self.style.configure("Vertical.TScrollbar", background=p["surface"], troughcolor=p["background"], arrowcolor=p["text"])
        if getattr(self.root, "theme_button", None) is not None:
            self.root.update_theme_icon()

    def _watch_system(self) -> None:
        if self.preference == "system":
            current = system_theme()
            if current != self.resolved:
                self.apply()
        self.root.after(2000, self._watch_system)
