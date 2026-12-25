from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typing_context.models import LayoutInfo, LayoutRule, WindowContext
from typing_context.service import MonitorService, Snapshot
from typing_context.storage import Store


class FakeAdapter:
    warning = ""

    def __init__(self):
        self.context = WindowContext("editor", "Editor", "main.py", process_id=42)
        self.layout = LayoutInfo("en", "English")
        self.set_calls = []
        self.set_result = True

    def active_window(self):
        return self.context

    def current_layout(self):
        return self.layout

    def set_layout(self, layout_id):
        self.set_calls.append(layout_id)
        if self.set_result:
            self.layout = LayoutInfo(layout_id, layout_id)
        return self.set_result


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "settings.json")
        self.adapter = FakeAdapter()
        self.events = []
        self.service = MonitorService(self.adapter, self.store, lambda event, snap: self.events.append(event))

    def tearDown(self):
        self.temp.cleanup()

    def rule(self, scope="app", title=""):
        return LayoutRule(scope, "editor", "Editor", "ru", "Russian", title)

    def test_no_rule_keeps_current_layout_and_notifies_once(self):
        self.service.tick()
        self.service.tick()
        self.assertEqual(self.adapter.set_calls, [])
        self.assertEqual(self.events.count("missing_rule"), 1)

    def test_app_rule_is_restored_on_focus_change(self):
        self.store.rules["app:editor:"] = self.rule()
        self.service.tick()
        self.assertEqual(self.adapter.set_calls, ["ru"])
        self.assertIn("restored", self.events)

    def test_window_rule_has_priority(self):
        self.store.rules["app:editor:"] = self.rule()
        self.store.rules["window:editor:main.py"] = self.rule("window", "main.py")
        self.store.rules["window:editor:main.py"] = LayoutRule(
            "window", "editor", "Editor", "de", "German", "main.py"
        )
        self.service.tick()
        self.assertEqual(self.adapter.set_calls, ["de"])

    def test_notifications_can_be_disabled(self):
        self.service.set_notifications(False)
        self.service.tick()
        self.assertNotIn("missing_rule", self.events)

    def test_save_rule_and_reload(self):
        self.service.tick()
        rule = self.service.save_current_rule("window")
        self.assertEqual(rule.rule_id, "window:editor:main.py")
        loaded = Store(self.store.path)
        self.assertEqual(loaded.rules[rule.rule_id].layout_id, "en")
        self.assertFalse(loaded.settings.notifications is False)

    def test_own_window_does_not_replace_target(self):
        self.service.tick()
        self.adapter.context = WindowContext("python", "Python", "TypingContext", process_id=os.getpid())
        self.service.tick()
        self.assertEqual(self.service.snapshot.context.app_id, "editor")

    def test_saved_rule_layout_can_be_changed(self):
        self.store.rules["app:editor:"] = self.rule()
        self.service.update_rule_layout("app:editor:", LayoutInfo("en", "English"))
        loaded = Store(self.store.path)
        self.assertEqual(loaded.rules["app:editor:"].layout_id, "en")
        self.assertEqual(loaded.rules["app:editor:"].layout_name, "English")

    def test_monitoring_pause_does_not_restore(self):
        self.store.rules["app:editor:"] = self.rule()
        self.service.set_monitoring(False)
        self.service.tick()
        self.assertEqual(self.adapter.set_calls, [])

    def test_invalid_stored_rule_is_ignored(self):
        self.store.path.write_text('{"rules": [{"scope": "bad"}], "settings": {}}', encoding="utf-8")
        loaded = Store(self.store.path)
        self.assertEqual(loaded.rules, {})

    def test_legacy_settings_and_dictionary_are_copied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "LayoutKeeper"
            legacy.mkdir()
            (legacy / "settings.json").write_text('{"settings": {"notifications": false}}', encoding="utf-8")
            (legacy / "dictionary.json").write_text('{"ru": ["тест"]}', encoding="utf-8")
            with patch("typing_context.storage.default_config_dir", return_value=root / "TypingContext"):
                store = Store()
            self.assertFalse(store.settings.notifications)
            self.assertEqual(store.dictionary_path.read_text(encoding="utf-8"), '{"ru": ["тест"]}')
            self.assertTrue((legacy / "settings.json").exists())
            self.assertTrue((legacy / "dictionary.json").exists())


    def test_monitor_loop_survives_callback_errors_and_restarts(self):
        import time as _time
        self.store.settings.poll_interval_ms = 20
        self.service.on_event = lambda event, snap: (_ for _ in ()).throw(RuntimeError("ui callback failed"))
        self.service.start()
        first_tick = self.service.last_tick_at
        _time.sleep(0.25)
        self.assertTrue(self.service._thread.is_alive())
        self.assertGreater(self.service.last_tick_at, first_tick)
        # Имитация умершего потока: set_monitoring(True) должен поднять новый.
        self.service._stop.set()
        self.service._thread.join(2)
        self.assertFalse(self.service._thread.is_alive())
        self.service._stop.clear()
        self.service.set_monitoring(True)
        _time.sleep(0.15)
        self.assertTrue(self.service._thread.is_alive())
        self.service.close()


if __name__ == "__main__":
    unittest.main()
