from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from pynput.keyboard import KeyCode
from pynput.mouse import Button

from typing_context.macro import Macro, MacroAction, MacroEngine, MacroStore, color_matches


class FakeAdapter:
    def list_windows(self):
        return []


class FakeKeyboard:
    def __init__(self):
        self.events = []

    def press(self, key):
        self.events.append(("down", str(key)))

    def release(self, key):
        self.events.append(("up", str(key)))

    def type(self, text):
        self.events.append(("text", text))


class FakeMouse:
    def __init__(self):
        self.position = (10, 20)
        self.events = []

    def press(self, button):
        self.events.append(("down", str(button)))

    def release(self, button):
        self.events.append(("up", str(button)))

    def scroll(self, dx, dy):
        self.events.append(("scroll", dx, dy))


def make_engine(directory, on_event=lambda event, payload: None):
    return MacroEngine(Path(directory) / "macros.json", FakeAdapter(), lambda: False, on_event)


class MacroTests(unittest.TestCase):
    def test_store_round_trip_and_independent_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = make_engine(directory)
            macro = Macro("Тест", actions=[MacroAction("type_text", text="Привет", delay_ms=50)], repeat_count=3, speed=1.5)
            engine.store.macros = [macro]
            engine.store.settings.target_window = "notepad.exe"
            engine.store.save()
            loaded = MacroStore(Path(directory) / "macros.json")
            self.assertEqual(loaded.macros[0].name, "Тест")
            self.assertEqual(loaded.macros[0].actions[0].text, "Привет")
            self.assertEqual(loaded.macros[0].repeat_count, 3)
            self.assertEqual(loaded.settings.target_window, "notepad.exe")
            copy = loaded.macros[0].copy("Копия")
            copy.actions[0].text = "Другое"
            self.assertEqual(loaded.macros[0].actions[0].text, "Привет")

    def test_recording_saves_key_press_and_release_and_respects_ui_focus(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = make_engine(directory)
            focus = [False]
            engine.ui_has_focus = lambda: focus[0]
            engine.store.settings.record_delay_ms = 25
            engine.start_recording()
            engine._on_press(KeyCode.from_char("a"))
            engine._on_release(KeyCode.from_char("a"))
            focus[0] = True
            engine._on_press(KeyCode.from_char("b"))
            actions = engine.stop_recording()
            self.assertEqual([(a.type, a.key, a.delay_ms) for a in actions], [
                ("key_press", "a", 25), ("key_release", "a", 25),
            ])

    def test_playback_repeats_types_and_uses_mouse(self):
        with tempfile.TemporaryDirectory() as directory:
            finished = threading.Event()
            results = []
            engine = make_engine(directory, lambda event, data: (results.append(data), finished.set()) if event == "finished" else None)
            keys, mouse = FakeKeyboard(), FakeMouse()
            macro = Macro(actions=[
                MacroAction("type_text", text="ок", delay_ms=0),
                MacroAction("mouse_click", button="right", x=5, y=6, delay_ms=0),
            ], repeat_count=2)
            self.assertTrue(engine.play(macro, keys, mouse))
            self.assertTrue(finished.wait(3))
            self.assertEqual(results, [False])
            self.assertEqual([event for event in keys.events if event[0] == "text"], [("text", "ок"), ("text", "ок")])
            self.assertEqual(len([event for event in mouse.events if event[0] == "down"]), 2)
            self.assertFalse(engine.playing)

    def test_side_mouse_buttons_and_wheel_down_execute(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = make_engine(directory)
            mouse = FakeMouse()
            for kind in ("mouse_press", "mouse_release", "mouse_click"):
                action = MacroAction(kind, button="x2", delay_ms=0)
                self.assertEqual(action.button, "x2")
                self.assertTrue(engine._execute(action, 1, FakeKeyboard(), mouse, lambda x, y: (0, 0, 0)))
            self.assertTrue(engine._execute(MacroAction("mouse_wheel", wheel=-1, delay_ms=0), 1, FakeKeyboard(), mouse, lambda x, y: (0, 0, 0)))
            self.assertEqual(mouse.events[-1], ("scroll", 0, -1))
            self.assertIn("Button.x2", str(mouse.events[0]))
            before = len(mouse.events)
            self.assertTrue(engine._execute(MacroAction("mouse_double_click", button="left", delay_ms=0), 1, FakeKeyboard(), mouse, lambda x, y: (0, 0, 0)))
            self.assertEqual(len(mouse.events) - before, 4)
            engine._execute(MacroAction("mouse_move", x=-1200, y=450, delay_ms=0), 1, FakeKeyboard(), mouse, lambda x, y: (0, 0, 0))
            self.assertEqual(mouse.position, (-1200, 450))
            engine._execute(MacroAction("mouse_move", x=-1, y=-1, delay_ms=0), 1, FakeKeyboard(), mouse, lambda x, y: (0, 0, 0))
            self.assertEqual(mouse.position, (-1200, 450))

    def test_color_wait_can_continue_or_stop(self):
        self.assertTrue(color_matches((10, 20, 30), "#0A141E", 0))
        self.assertFalse(color_matches((10, 20, 31), "#0A141E", 0))
        for on_timeout, expected in (("continue", True), ("stop", False)):
            with tempfile.TemporaryDirectory() as directory:
                engine = make_engine(directory)
                engine.playing = True
                engine._stop.clear()
                action = MacroAction("wait_color", timeout_ms=20, tolerance=0, on_timeout=on_timeout, x=1, y=2)
                self.assertEqual(
                    engine._execute(action, 1, FakeKeyboard(), FakeMouse(), lambda x, y: (0, 0, 0)),
                    expected,
                )
                engine.playing = False

    def test_duplicate_macro_hotkeys_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = make_engine(directory)
            with self.assertRaises(ValueError):
                engine.set_hotkeys("f7", "f7", "f10")
            self.assertNotEqual(engine.store.settings.record_hotkey, engine.store.settings.play_hotkey)


if __name__ == "__main__":
    unittest.main()


class BranchTests(unittest.TestCase):
    def run_macro(self, actions, green=True):
        with tempfile.TemporaryDirectory() as directory:
            finished = threading.Event()
            engine = make_engine(directory, lambda event, data: finished.set() if event == "finished" else None)
            keyboard, mouse = FakeKeyboard(), FakeMouse()
            macro = Macro("branch", actions=actions)
            self.assertTrue(engine.play(macro, keyboard, mouse, pixel_reader=lambda x, y: (0, 255, 0) if green else (255, 0, 0)))
            self.assertTrue(finished.wait(3))
            typed = "".join(data for kind, data in keyboard.events if kind == "text")
            return typed

    def test_instant_if_else_end_and_without_else(self):
        from typing_context.macro import compute_branch_labels
        actions = [
            MacroAction("type_text", text="s", delay_ms=0),
            MacroAction("if_color", color="#00FF00", x=1, y=2, delay_ms=0),
            MacroAction("type_text", text="A", delay_ms=0),
            MacroAction("branch_else", delay_ms=0),
            MacroAction("type_text", text="B", delay_ms=0),
            MacroAction("branch_end", delay_ms=0),
            MacroAction("type_text", text="z", delay_ms=0),
        ]
        self.assertEqual(compute_branch_labels(actions), ["—", "—", "A", "—", "B", "—", "—"])
        self.assertEqual(self.run_macro(actions, green=True), "sAz")
        self.assertEqual(self.run_macro(actions, green=False), "sBz")

        no_else = [
            MacroAction("if_color", color="#00FF00", x=1, y=2, delay_ms=0),
            MacroAction("type_text", text="Y", delay_ms=0),
            MacroAction("branch_end", delay_ms=0),
            MacroAction("type_text", text="z", delay_ms=0),
        ]
        self.assertEqual(self.run_macro(no_else, green=True), "Yz")
        self.assertEqual(self.run_macro(no_else, green=False), "z")

    def test_nested_if_and_custom_branch_names(self):
        from typing_context.macro import compute_branch_labels, validate_branch_structure
        actions = [
            MacroAction("if_color", color="#00FF00", branch_true="ok", branch_false="no", x=1, y=2, delay_ms=0),
            MacroAction("if_color", color="#00FF00", x=1, y=2, delay_ms=0),
            MacroAction("type_text", text="1", delay_ms=0),
            MacroAction("branch_else", delay_ms=0),
            MacroAction("type_text", text="2", delay_ms=0),
            MacroAction("branch_end", delay_ms=0),
            MacroAction("branch_else", delay_ms=0),
            MacroAction("type_text", text="3", delay_ms=0),
            MacroAction("branch_end", delay_ms=0),
            MacroAction("type_text", text="z", delay_ms=0),
        ]
        self.assertEqual(validate_branch_structure(actions), (True, "", None))
        self.assertEqual(compute_branch_labels(actions)[2], "ok/A")
        self.assertEqual(self.run_macro(actions, green=True), "1z")
        self.assertEqual(self.run_macro(actions, green=False), "3z")

    def test_invalid_structures_rejected_before_play(self):
        from typing_context.macro import validate_branch_structure
        cases = [
            [MacroAction("if_color"), MacroAction("type_text", text="a")],
            [MacroAction("branch_else")],
            [MacroAction("branch_end")],
            [MacroAction("if_color"), MacroAction("branch_else"), MacroAction("branch_else"), MacroAction("branch_end")],
        ]
        for actions in cases:
            ok, message, index = validate_branch_structure(actions)
            self.assertFalse(ok)
            self.assertTrue(message)
            with tempfile.TemporaryDirectory() as directory:
                engine = make_engine(directory)
                self.assertFalse(engine.play(Macro("bad", actions=actions), FakeKeyboard(), FakeMouse()))
                self.assertFalse(engine.playing)
