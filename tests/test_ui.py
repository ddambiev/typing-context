from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
            self.assertEqual([app.notebook.tab(tab, "text") for tab in app.notebook.tabs()], ["Раскладка", "макро +"])
            self.assertEqual([app.macro_workspace.tab(tab, "text") for tab in app.macro_workspace.tabs()], ["Макросы", "Подмена клавиш"])
            app.refresh_rules()
            remap_panel = app.remap_panel
            remap_panel.target_box.set("Все окна")
            remap_panel.save_target()
            self.assertEqual(app.macro_engine.store.settings.target_window, "")
            remap_panel.master_button.invoke()
            app.update()
            self.assertTrue(remap_panel.active_var.get())
            self.assertTrue(app.remap_engine.active)
            self.assertTrue(remap_panel.store.active)
            self.assertEqual(remap_panel.master_text_var.get(), "Подмена ВКЛЮЧЕНА")
            remap_panel.master_button.invoke()
            self.assertFalse(app.remap_engine.active)
            self.assertFalse(remap_panel.store.active)

            macro_panel = app.macro_panel
            macro_panel.add_type.set("Клавиша: нажать и отпустить (2 действия)")
            def fill_pair(dialog):
                dialog.vars["type"].set("Клавиша: нажать и отпустить (2 действия)")
                dialog.vars["key"].set("f5")
                dialog.vars["delay_ms"].set("40")
                dialog.save()
            with patch.object(app, "wait_window", side_effect=fill_pair):
                macro_panel.add_action()
            added = macro_panel.current_macro().actions[-2:]
            self.assertEqual([(a.type, a.key, a.delay_ms) for a in added], [
                ("key_press", "f5", 40), ("key_release", "f5", 40),
            ])
            selected_rows = macro_panel.tree.selection()
            self.assertEqual(len(selected_rows), 1)
            self.assertEqual(macro_panel.tree.index(selected_rows[0]), len(macro_panel.current_macro().actions) - 1)

            from typing_context.macro import MacroAction
            macro_panel.current_macro().actions = [MacroAction("delay", delay_ms=value) for value in (10, 20, 30, 40, 50)]
            macro_panel.refresh_actions()
            items = macro_panel.tree.get_children()
            macro_panel.tree.selection_set((items[1], items[3]))
            macro_panel.duplicate_row()
            self.assertEqual([a.delay_ms for a in macro_panel.current_macro().actions], [10, 20, 30, 40, 20, 40, 50])
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [4, 5])
            macro_panel.duplicate_row()
            self.assertEqual([a.delay_ms for a in macro_panel.current_macro().actions], [10, 20, 30, 40, 20, 40, 20, 40, 50])
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [6, 7])
            macro_panel.current_macro().actions = [MacroAction("key_press", key="a"), MacroAction("key_release", key="a")]
            macro_panel.refresh_actions()
            items = macro_panel.tree.get_children()
            macro_panel.tree.selection_set((items[0], items[1]))
            macro_panel.duplicate_row()
            macro_panel.duplicate_row()
            macro_panel.duplicate_row()
            self.assertEqual([(a.type, a.key) for a in macro_panel.current_macro().actions], [("key_press", "a"), ("key_release", "a")] * 4)
            macro_panel.current_macro().actions = [MacroAction("delay", delay_ms=value) for value in (10, 20, 30, 40, 50)]
            macro_panel.refresh_actions()
            items = macro_panel.tree.get_children()
            macro_panel.tree.selection_set((items[1], items[2]))
            app.update()
            self.assertIn("disabled", macro_panel.edit_button.state())
            macro_panel.move_row(-1)
            self.assertEqual([a.delay_ms for a in macro_panel.current_macro().actions], [20, 30, 10, 40, 50])
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [0, 1])
            macro_panel.move_row(1)
            self.assertEqual([a.delay_ms for a in macro_panel.current_macro().actions], [10, 20, 30, 40, 50])
            macro_panel.delete_rows()
            self.assertEqual([a.delay_ms for a in macro_panel.current_macro().actions], [10, 40, 50])
            selected = macro_panel.tree.selection()
            self.assertEqual(macro_panel.tree.index(selected[0]), 1)
            macro_panel.delete_rows()
            selected = macro_panel.tree.selection()
            selected_index = macro_panel.tree.index(selected[0])
            self.assertEqual(selected_index, 1)
            self.assertEqual(macro_panel.current_macro().actions[selected_index].delay_ms, 50)

            macro_panel.current_macro().actions = [MacroAction("delay", delay_ms=value) for value in (60, 70, 80, 90)]
            macro_panel.refresh_actions()
            app.notebook.select(1)
            app.macro_workspace.select(0)
            app.update()
            items = macro_panel.tree.get_children()
            bboxes = [macro_panel.tree.bbox(item) for item in items]
            start_y = bboxes[0][1] + bboxes[0][3] // 2
            end_y = bboxes[2][1] + bboxes[2][3] // 2
            macro_panel.begin_marquee(SimpleNamespace(x=20, y=start_y))
            macro_panel.move_marquee(SimpleNamespace(x=180, y=end_y))
            box = macro_panel._marquee["box"]
            self.assertTrue(box.winfo_exists())
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [0, 1, 2])
            macro_panel.end_marquee(SimpleNamespace(x=180, y=end_y))
            self.assertFalse(box.winfo_exists())
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [0, 1, 2])

            macro_panel.tree.focus(items[1])
            macro_panel.tree.selection_set(items[1])
            macro_panel._selection_anchor = 1
            macro_panel.extend_selection(1)
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [1, 2])
            macro_panel.extend_selection(1)
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [1, 2, 3])
            macro_panel.extend_selection(-1)
            self.assertEqual([macro_panel.tree.index(item) for item in macro_panel.tree.selection()], [1, 2])
            app.notebook.select(0)
            app.update()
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


@unittest.skipUnless(sys.platform == "win32", "Проверка Tk-стилей предназначена для Windows")
class ThemeTests(unittest.TestCase):
    def test_spinbox_has_contrasting_dark_theme_colors(self):
        import tkinter as tk
        from typing_context.theme import PALETTES, ThemeManager

        root = tk.Tk()
        self.addCleanup(root.destroy)
        theme = ThemeManager(root, "dark")
        palette = PALETTES["dark"]
        self.assertEqual(theme.style.lookup("TSpinbox", "fieldbackground"), palette["surface"])
        self.assertEqual(theme.style.lookup("TSpinbox", "foreground"), palette["text"])
        self.assertEqual(theme.style.lookup("TNotebook.Tab", "foreground", ("selected",)), palette["selected_text"])
        self.assertEqual(theme.style.lookup("TNotebook.Tab", "background", ("selected",)), palette["selected"])


@unittest.skipUnless(sys.platform == "win32", "Проверка Tk-диалога предназначена для Windows")
class MacroActionDialogTests(unittest.TestCase):
    def test_action_is_created_with_valid_parameters(self):
        import tkinter as tk
        from typing_context.macro_panel import ActionDialog

        root = tk.Tk()
        self.addCleanup(root.destroy)
        dialog = ActionDialog(root)
        dialog.vars["type"].set("Ввод текста")
        dialog.build_fields()
        dialog.vars["text"].set("Проверка")
        dialog.vars["delay_ms"].set("250")
        dialog.save()
        self.assertEqual(dialog.result.type, "type_text")
        self.assertEqual(dialog.result.text, "Проверка")
        self.assertEqual(dialog.result.delay_ms, 250)

    def test_mouse_wheel_and_extra_buttons(self):
        import tkinter as tk
        from typing_context.macro_panel import ActionDialog, BUTTON_LABELS

        root = tk.Tk()
        self.addCleanup(root.destroy)
        dialog = ActionDialog(root)
        try:
            dialog.vars["type"].set("Мышь: колесо")
            dialog.build_fields()
            dialog.vars["wheel"].set("Вниз")
            dialog.save()
            self.assertEqual((dialog.result.type, dialog.result.wheel), ("mouse_wheel", -1))

            dialog = ActionDialog(root)
            dialog.vars["type"].set("Мышь: колесо")
            dialog.build_fields()
            dialog.vars["wheel"].set("Нажатие колеса (СКМ)")
            dialog.save()
            self.assertEqual((dialog.result.type, dialog.result.button), ("mouse_click", "middle"))

            dialog = ActionDialog(root)
            dialog.vars["type"].set("Мышь: клик")
            dialog.build_fields()
            self.assertTrue(dialog._coord_active)
            dialog.vars["button"].set(BUTTON_LABELS["x1"])
            dialog.vars["x"].set("100")
            dialog.vars["y"].set("200")
            dialog.save()
            self.assertEqual((dialog.result.type, dialog.result.button), ("mouse_click", "x1"))
            self.assertIn("X1", dialog.result.describe())
            dialog._apply_detected_button("x2")
            self.assertEqual(dialog.vars["button"].get(), BUTTON_LABELS["x2"])
            dialog = ActionDialog(root)
            dialog.vars["type"].set("Мышь: клик")
            dialog.build_fields()
            from unittest.mock import patch
            def fake_use(d):
                d.vars["x"].set("321"); d.vars["y"].set("654")
            from pynput.keyboard import Key
            with patch("typing_context.macro_panel.ActionDialog.use_cursor", fake_use):
                dialog._on_global_key(Key.f6)
                dialog._poll_f6()
            self.assertEqual((dialog.vars["x"].get(), dialog.vars["y"].get()), ("321", "654"))
            dialog.vars["type"].set("Мышь: двойной клик")
            dialog.build_fields()
            dialog.save()
            self.assertEqual(dialog.result.type, "mouse_double_click")
            self.assertIn("×2", dialog.result.describe())
            dialog = ActionDialog(root)
            dialog.vars["type"].set("Условие: ждать цвет пикселя")
            dialog.build_fields()
            def fake_cc(d):
                d.vars["x"].set("12"); d.vars["y"].set("34"); d.vars["color"].set("#A1B2C3")
            with patch("typing_context.macro_panel.ActionDialog.capture_color", fake_cc):
                dialog._hotkey_queue.put(102)
                dialog._poll_f6()
            self.assertEqual((dialog.vars["x"].get(), dialog.vars["y"].get(), dialog.vars["color"].get()), ("12", "34", "#A1B2C3"))
            self.assertIn("#A1B2C3", dialog._color_hint.cget("text"))
            self.assertNotIn("#A1B2C3", dialog._capture_hint.cget("text"))
            dialog.destroy()
            dialog = ActionDialog(root)
            dialog.vars["type"].set("IF: цвет пикселя")
            dialog.build_fields()
            dialog.vars["x"].set("50"); dialog.vars["y"].set("60")
            dialog.vars["color"].set("#00FF00")
            dialog.vars["branch_true"].set("ok"); dialog.vars["branch_false"].set("no")
            dialog.save()
            self.assertEqual((dialog.result.type, dialog.result.branch_true, dialog.result.branch_false), ("if_color", "ok", "no"))
        finally:
            dialog.destroy()


class CorrectionContextTests(unittest.TestCase):
    def test_context_independent_of_dead_monitor_snapshot(self):
        import os
        import types
        from typing_context.models import WindowContext
        from typing_context.ui import App

        live = WindowContext("notepad++.exe", "notepad++.exe", "file", process_id=os.getpid() + 1000)
        service = types.SimpleNamespace(snapshot=types.SimpleNamespace(context=None))
        stub = types.SimpleNamespace(
            macro_engine=types.SimpleNamespace(busy=False),
            focus_displayof=lambda: None,
            adapter=types.SimpleNamespace(active_window=lambda: live),
            service=service,
        )
        self.assertEqual(App.correction_context(stub), live.key)
        # Даже если ОС не вернула окно, контекст не становится None (буфер не затирается).
        stub2 = types.SimpleNamespace(
            macro_engine=types.SimpleNamespace(busy=False),
            focus_displayof=lambda: None,
            adapter=types.SimpleNamespace(active_window=lambda: None),
            service=service,
        )
        self.assertIsNotNone(App.correction_context(stub2))
        # Фокус внутри окна самого TypingContext по-прежнему блокирует исправление.
        stub.focus_displayof = lambda: object()
        self.assertIsNone(App.correction_context(stub))


@unittest.skipUnless(sys.platform == "win32", "Проверка Tk-диалога предназначена для Windows")
class RemapDialogTests(unittest.TestCase):
    def test_macro_remap_rule_is_created(self):
        import tkinter as tk
        from typing_context.macro import Macro
        from typing_context.remap import RemapRule, ALT
        from typing_context.remap_panel import RuleDialog

        class Engine:
            suspended = False

            def set_suspended(self, value):
                self.suspended = value

        root = tk.Tk()
        self.addCleanup(root.destroy)
        rule = RemapRule(trigger_vk=ord("K"), trigger_mods=ALT, action_kind="key")
        macro = Macro("Проверка")
        dialog = RuleDialog(root, rule, Engine(), [macro])
        dialog.kind.set("Макрос")
        dialog.build_param()
        dialog.macro_choice.set(macro.name)
        dialog.save()
        self.assertTrue(dialog.result)
        self.assertEqual((rule.action_kind, rule.macro_id), ("macro", macro.id))


@unittest.skipUnless(sys.platform == "win32", "Проверка Tk-диалога предназначена для Windows")
class HotkeyDialogTests(unittest.TestCase):
    def test_current_hotkeys_and_edit_buttons_fit_inside_dialog(self):
        import tkinter as tk
        from tkinter import ttk
        from typing_context.hotkey_editor import HotkeyEditor
        from typing_context.hotkeys import Hotkey

        root = tk.Tk()
        self.addCleanup(root.destroy)
        corrector = SimpleNamespace(
            correct_hotkey=Hotkey.parse("f8"),
            undo_hotkey=Hotkey.parse("shift+f8"),
            pause_hotkey=Hotkey.parse("f9"),
        )
        root.corrector = corrector
        root.hotkey_editor = None
        editor = HotkeyEditor(root)
        self.addCleanup(editor.destroy)
        editor.deiconify()
        editor.update()

        self.assertEqual(editor.labels["correct"].get(), "F8")
        self.assertEqual(editor.labels["undo"].get(), "Shift + F8")
        self.assertEqual(editor.labels["pause"].get(), "F9")
        buttons = [button for row in editor.winfo_children()[0].winfo_children() if isinstance(row, ttk.Frame)
                   for button in row.winfo_children() if isinstance(button, ttk.Button) and button.cget("text") == "Изменить"]
        self.assertEqual(len(buttons), 3)
        for button in buttons:
            self.assertTrue(button.winfo_ismapped())
            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), editor.winfo_rootx() + editor.winfo_width())


if __name__ == "__main__":
    unittest.main()
