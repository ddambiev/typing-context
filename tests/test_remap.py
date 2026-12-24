from __future__ import annotations

import ctypes
import sys
import tempfile
import time
import unittest
from pathlib import Path

from typing_context.remap import (
    ALT, CTRL, RemapEngine, RemapRule, RemapStore, combo_text, parse_combo,
)


class Adapter:
    def __init__(self):
        self.matches = True

    def active_window(self):
        return None

    def window_matches(self, context, target):
        return self.matches


class Injector:
    def __init__(self):
        self.events = []

    def key_down(self, vk):
        self.events.append(("down", vk))

    def key_up(self, vk):
        self.events.append(("up", vk))

    def type_text(self, text):
        self.events.append(("text", text))

    def mouse_click(self, button):
        self.events.append(("click", button))


class RemapTests(unittest.TestCase):
    def make_engine(self, rules, adapter=None, injector=None):
        adapter = adapter or Adapter()
        injector = injector or Injector()
        return RemapEngine(lambda: rules, lambda: "", adapter, injector), adapter, injector

    @unittest.skipUnless(sys.platform == "win32", "Структура Win32 INPUT проверяется на Windows")
    def test_unicode_events_keep_cyrillic_and_supplementary_codes(self):
        from typing_context.remap import INPUT, unicode_input_events
        self.assertEqual(ctypes.sizeof(INPUT), 40)
        text = "Привет ё🐾"
        events = unicode_input_events(text)
        units = [events[index].ki.wScan for index in range(0, len(events), 2)]
        expected = list(text.encode("utf-16-le"))
        decoded_units = [expected[index] | expected[index + 1] << 8 for index in range(0, len(expected), 2)]
        self.assertEqual(units, decoded_units)
        self.assertIn(ord("П"), units)
        self.assertGreater(max(units), 255)

    def test_combo_parsing_and_labels(self):
        self.assertEqual(parse_combo("Alt + K"), (ord("K"), ALT))
        self.assertEqual(parse_combo("Ctrl + Shift + F10"), (0x79, CTRL | 1))
        self.assertEqual(parse_combo("a", allow_plain=True), (ord("A"), 0))
        self.assertEqual(combo_text(ALT, ord("K")), "Alt+K")
        with self.assertRaises(ValueError):
            parse_combo("Ctrl+UnknownKey")

    def test_combination_releases_trigger_modifiers_and_suppresses_repeat_and_release(self):
        rule = RemapRule(trigger_vk=ord("K"), trigger_mods=ALT, target_vk=ord("C"), target_mods=CTRL)
        engine, adapter, injector = self.make_engine([rule])
        engine.active = True
        self.assertFalse(engine.process_key(0xA4, True))
        self.assertTrue(engine.process_key(ord("K"), True))
        self.assertTrue(engine.process_key(ord("K"), True))
        self.assertIn(("up", 0xA4), injector.events)
        self.assertIn(("down", 0xA2), injector.events)
        self.assertIn(("down", ord("C")), injector.events)
        self.assertEqual(len([item for item in injector.events if item == ("down", ord("C"))]), 1)
        self.assertTrue(engine.process_key(ord("K"), False))
        self.assertFalse(engine.process_key(0xA4, False))
        self.assertIn(("up", ord("C")), injector.events)
        self.assertIn(("down", 0xA4), injector.events)

    def test_actions_text_mouse_macro_and_target_filter(self):
        fired = []
        rules = [
            RemapRule(trigger_vk=ord("A"), action_kind="text", text="привет"),
            RemapRule(trigger_vk=ord("B"), action_kind="mouse", mouse_button=2),
            RemapRule(trigger_vk=ord("C"), action_kind="macro", macro_id="m1"),
        ]
        engine, adapter, injector = self.make_engine(rules)
        engine.macro_trigger = fired.append
        engine.active = True
        for key in (ord("A"), ord("B"), ord("C")):
            self.assertTrue(engine.process_key(key, True))
            self.assertTrue(engine.process_key(key, False))
        self.assertIn(("text", "привет"), injector.events)
        self.assertIn(("click", 2), injector.events)
        self.assertEqual(fired, ["m1"])
        adapter.matches = False
        self.assertFalse(engine.process_key(ord("A"), True))

    def test_suspended_and_disabled_rules_pass_input(self):
        engine, _, injector = self.make_engine([RemapRule(enabled=False, trigger_vk=ord("A"), target_vk=ord("B"))])
        engine.active = True
        self.assertFalse(engine.process_key(ord("A"), True))
        self.assertEqual(injector.events, [])
        engine.suspended = True
        engine.rules_supplier()[0].enabled = True
        self.assertFalse(engine.process_key(ord("A"), True))

    def test_store_round_trip_and_invalid_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "remaps.json"
            store = RemapStore(path)
            store.active = True
            store.rules.append(RemapRule(trigger_vk=ord("X"), action_kind="macro", macro_id="m2"))
            store.save()
            loaded = RemapStore(path)
            self.assertTrue(loaded.active)
            self.assertEqual(loaded.rules[0].macro_id, "m2")
            path.write_text("broken", encoding="utf-8")
            loaded = RemapStore(path)
            self.assertFalse(loaded.active)
            self.assertEqual(loaded.rules, [])

    @unittest.skipUnless(sys.platform == "win32", "Низкоуровневый хук проверяется на Windows")
    def test_failed_hook_install_reverts_active_state(self):
        engine, _, _ = self.make_engine([])
        engine._start_hook = lambda: None
        with self.assertRaises(RuntimeError):
            engine.set_active(True)
        self.assertFalse(engine.active)
        self.assertIsNone(engine._hook_thread)

    @unittest.skipUnless(sys.platform == "win32", "Низкоуровневый хук проверяется на Windows")
    def test_real_windows_hook_installs_and_removes_cleanly(self):
        engine, _, _ = self.make_engine([])
        try:
            engine.set_active(True)
            deadline = time.monotonic() + 3
            while not engine._hook_handle and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertIsNotNone(engine._hook_handle)
        finally:
            engine.close()
        self.assertIsNone(engine._hook_thread)


if __name__ == "__main__":
    unittest.main()
