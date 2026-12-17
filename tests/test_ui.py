from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from typing_context.autocorrect import AutoCorrector
from typing_context.models import LayoutInfo, LayoutRule
from typing_context.service import MonitorService
from typing_context.storage import Store


@unittest.skipUnless(sys.platform == "win32", "Проверка Tk-диалога предназначена для Windows")
class LayoutDialogTests(unittest.TestCase):
    def test_saved_layout_is_preselected_after_dialog_is_drawn(self):
        import tkinter as tk
        from tkinter import ttk
        from typing_context.ui import App

        class Adapter:
            warning = ""

            def active_window(self):
                return None

            def current_layout(self):
                return LayoutInfo("en", "Английский (США)")

            def available_layouts(self):
                return [LayoutInfo("en", "Английский (США)"), LayoutInfo("ru", "Русский")]

        class Tray:
            icon = None
            available = False

            def start(self):
                return False

            def close(self):
                pass

        def descendants(root, kind):
            for child in root.winfo_children():
                if isinstance(child, kind):
                    yield child
                yield from descendants(child, kind)

        with tempfile.TemporaryDirectory() as directory:
            adapter = Adapter()
            store = Store(Path(directory) / "settings.json")
            rule = LayoutRule("app", "notepad.exe", "notepad.exe", "en", "Английский (США)")
            store.rules[rule.rule_id] = rule
            service = MonitorService(adapter, store, lambda event, snapshot: None)
            corrector = AutoCorrector(adapter, store, lambda: None, lambda text: None)
            app = App(service, corrector, Tray())
            self.addCleanup(app.quit_app)
            app.check_updates = lambda: None
            app.refresh_rules()
            app.tree.see(rule.rule_id)
            app.update()
            _, y, _, height = app.tree.bbox(rule.rule_id, "#4")
            self.assertGreater(height, 0)
            x = next(x for x in range(app.tree.winfo_width()) if app.tree.identify_column(x) == "#4")

            app.edit_rule(SimpleNamespace(x=x + 2, y=y + 2))
            app.update()

            dialog = next(child for child in app.winfo_children() if isinstance(child, tk.Toplevel))
            combo = next(descendants(dialog, ttk.Combobox))
            self.assertEqual(combo.get(), rule.layout_name)
            self.assertEqual(combo.current(), 0)


if __name__ == "__main__":
    unittest.main()
