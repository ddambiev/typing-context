from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from typing_context.autocorrect import AutoCorrector
from typing_context.dictionary import Dictionary, correction_for, read_dictionary, translate_layout, write_dictionary
from typing_context.hotkeys import Hotkey, key_name
from typing_context.storage import Store


class FakeController:
    def __init__(self):
        self.backspaces = 0
        self.typed = ""

    def press(self, key):
        self.backspaces += 1

    def release(self, key):
        pass

    def type(self, text):
        self.typed += text


class FakeAdapter:
    def __init__(self):
        self.languages = []

    def switch_language(self, language):
        self.languages.append(language)
        return True


class DictionaryTests(unittest.TestCase):
    def test_english_mistyping_becomes_russian(self):
        self.assertEqual(correction_for("ghbdtn"), ("привет", "ru"))

    def test_russian_mistyping_becomes_english(self):
        self.assertEqual(correction_for("руддщ"), ("hello", "en"))

    def test_case_is_preserved(self):
        self.assertEqual(translate_layout("Ghbdtn", "ru"), "Привет")
        self.assertEqual(translate_layout("РУДДЩ", "en"), "HELLO")

    def test_short_and_unknown_words_are_not_changed(self):
        self.assertIsNone(correction_for("gh"))
        self.assertIsNone(correction_for("yt"))
        self.assertIsNone(correction_for("qwertyuiop"))

    def test_default_dictionaries_have_no_one_or_two_letter_words(self):
        self.assertTrue(all(len(word) > 2 for word in Dictionary().russian))
        self.assertTrue(all(len(word) > 2 for word in Dictionary().english))

    def test_reported_words_are_corrected(self):
        expected = {
            "ghbdtn": "привет", "lj,hsq": "добрый", "ltym": "день", "djn": "вот",
            "'nb": "эти", "ckjdf": "слова", "jnrjhhtrnbhjdfkj": "откорректировало",
            "fdnjvfnjv": "автоматом", "x`v": "чём", "ghj,ktvf": "проблема",
        }
        for mistyped, word in expected.items():
            with self.subTest(word=word):
                self.assertEqual(correction_for(mistyped), (word, "ru"))

    def test_legacy_dictionary_receives_only_new_default_words(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dictionary.json"
            path.write_text(json.dumps({"ru": ["своё"], "en": ["custom"]}), encoding="utf-8")
            dictionary = Dictionary(path)
            self.assertIn("своё", dictionary.russian)
            self.assertIn("проблема", dictionary.russian)
            self.assertNotIn("привет", dictionary.russian)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 3)
            dictionary.russian.remove("проблема")
            dictionary.save(dictionary.russian, dictionary.english)
            dictionary.reload(force=True)
            self.assertNotIn("проблема", dictionary.russian)

    def test_json_dictionary_is_created_and_custom_words_work(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dictionary.json"
            dictionary = Dictionary(path)
            self.assertTrue(path.exists())
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("привет", data["ru"])
            data["en"].append("customword")
            path.write_text(json.dumps(data), encoding="utf-8")
            dictionary.reload(force=True)
            mistyped = translate_layout("customword", "ru")
            self.assertEqual(correction_for(mistyped, dictionary), ("customword", "en"))

    def test_editor_save_applies_words_immediately(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dictionary.json"
            dictionary = Dictionary(path)
            dictionary.save({"привет", "тестировка"}, {"hello", "testing"})
            self.assertIn("тестировка", Dictionary(path).russian)
            mistyped = translate_layout("тестировка", "en")
            self.assertEqual(correction_for(mistyped, dictionary), ("тестировка", "ru"))

    def test_export_and_import_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "export.json"
            write_dictionary(path, {"привет", "мир"}, {"hello", "world"})
            self.assertEqual(read_dictionary(path), ({"привет", "мир"}, {"hello", "world"}))

    def test_import_rejects_invalid_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text('{"ru": "not-a-list", "en": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                read_dictionary(path)

    def test_invalid_json_keeps_previous_dictionary(self):
        with tempfile.TemporaryDirectory() as directory:
            errors = []
            path = Path(directory) / "dictionary.json"
            dictionary = Dictionary(path, errors.append)
            path.write_text("{broken", encoding="utf-8")
            dictionary.reload(force=True)
            self.assertIn("привет", dictionary.russian)
            self.assertTrue(errors)

    def test_constructor_does_not_require_ui_to_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            def not_ready():
                raise NameError("UI is not ready")
            corrector = AutoCorrector(FakeAdapter(), store, not_ready, lambda text: None)
            self.assertIsNone(corrector._last_context)

    def test_migration_removes_default_short_words_but_preserves_custom_words(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dictionary.json"
            path.write_text(json.dumps({
                "version": 2, "ru": ["не", "своё", "кот"], "en": ["is", "custom", "ox"],
            }), encoding="utf-8")
            dictionary = Dictionary(path)
            self.assertEqual(dictionary.russian, {"своё", "кот"})
            self.assertEqual(dictionary.english, {"custom", "ox"})

    def test_replacement_erases_original_and_switches_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            adapter = FakeAdapter()
            corrector = AutoCorrector(adapter, store, lambda: None, lambda text: None)
            controller = FakeController()
            corrector._controller = controller
            corrector.buffer = "ghbdtn"
            self.assertTrue(corrector.correct_last_word(manual=False))
            self.assertEqual(controller.backspaces, 6)
            self.assertEqual(controller.typed, "привет")
            self.assertEqual(adapter.languages, ["ru"])

    def test_synthetic_input_after_replacement_is_ignored(self):
        from pynput.keyboard import KeyCode
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: ("editor", ""), lambda text: None)
            corrector._controller = FakeController()
            corrector.buffer = "ghbdtn"
            self.assertTrue(corrector.correct_last_word(manual=False))
            corrector._on_press(KeyCode.from_char("п"))
            self.assertEqual(corrector.buffer, "")
            self.assertEqual(len(corrector.history), 1)

    def test_repeated_correction_loop_disables_autocorrect(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            corrector._controller = FakeController()
            for word in ("ghbdtn", "руддщ", "ghbdtn"):
                corrector.buffer = word
                corrector.correct_last_word(manual=False)
            self.assertFalse(store.settings.autocorrect)
            self.assertEqual(len(corrector.history), 2)

    def test_history_and_undo_restore_original_word(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            adapter = FakeAdapter()
            corrector = AutoCorrector(adapter, store, lambda: ("editor", "main.py"), lambda text: None)
            controller = FakeController()
            corrector._controller = controller
            corrector.buffer = "ghbdtn"
            self.assertTrue(corrector.correct_last_word(manual=False))
            self.assertEqual(len(corrector.history), 1)
            record = corrector.history[0]
            self.assertEqual((record.original, record.replacement), ("ghbdtn", "привет"))
            self.assertTrue(corrector.request_undo(record.id))
            self.assertTrue(corrector.perform_pending_undo())
            self.assertTrue(record.undone)
            self.assertEqual(controller.typed, "приветghbdtn")
            self.assertEqual(controller.backspaces, 12)
            self.assertEqual(adapter.languages, ["ru", "en"])

    def test_only_latest_correction_can_be_undone(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            corrector._controller = FakeController()
            corrector.buffer = "ghbdtn"
            corrector.correct_last_word(manual=False)
            corrector.buffer = "руддщ"
            corrector.correct_last_word(manual=False)
            self.assertFalse(corrector.request_undo(corrector.history[0].id))
            self.assertTrue(corrector.request_undo(corrector.history[1].id))

    def test_shift_f8_immediately_undoes_latest_correction(self):
        from pynput.keyboard import Key
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            corrector._controller = FakeController()
            corrector.buffer = "ghbdtn"
            corrector.correct_last_word(manual=False)
            corrector._shift = True
            corrector._on_press(Key.f8)
            self.assertTrue(corrector.history[0].undone)
            self.assertIsNone(corrector._pending_undo)

    def test_custom_hotkeys_trigger_correction_and_undo(self):
        from pynput.keyboard import Key
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            corrector._controller = FakeController()
            corrector.update_hotkeys("ctrl+f9", "ctrl+shift+f9")
            corrector.buffer = "ghbdtn"
            corrector._ctrl = True
            corrector._on_press(Key.f9)
            self.assertEqual(corrector.history[0].replacement, "привет")
            corrector._shift = True
            corrector._on_press(Key.f9)
            self.assertTrue(corrector.history[0].undone)
            self.assertEqual(Store(store.path).settings.correct_hotkey, "ctrl+f9")

    def test_duplicate_hotkeys_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            with self.assertRaises(ValueError):
                corrector.update_hotkeys("ctrl+f9", "ctrl+f9")
            with self.assertRaises(ValueError):
                corrector.update_hotkeys("f8", "shift+f8", "f8")

    def test_pause_hotkey_suspends_and_resumes_correction(self):
        from pynput.keyboard import Key, KeyCode
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: ("editor", ""), lambda text: None)
            corrector._controller = FakeController()
            corrector._on_press(Key.f9)
            self.assertTrue(corrector.paused)
            corrector.buffer = "ghbdt"
            corrector._on_press(KeyCode.from_char("n"))
            self.assertEqual(corrector.history, [])
            corrector._on_press(Key.f9)
            self.assertFalse(corrector.paused)
            corrector._last_context = ("editor", "")
            corrector.buffer = "ghbdt"
            corrector._on_press(KeyCode.from_char("n"))
            self.assertEqual(corrector.history[0].replacement, "привет")

    def test_excluded_application_blocks_automatic_and_manual_correction(self):
        from pynput.keyboard import Key, KeyCode
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            context = [r"c:\tools\editor.exe"]
            store.settings.excluded_apps = [r"C:\Tools\Editor.exe".casefold()]
            corrector = AutoCorrector(FakeAdapter(), store, lambda: (context[0], ""), lambda text: None)
            corrector._controller = FakeController()
            corrector.buffer = "ghbdt"
            corrector._on_press(KeyCode.from_char("n"))
            corrector._on_press(Key.f8)
            self.assertEqual(corrector.history, [])
            context[0] = r"C:\Tools\Other.exe"
            corrector._last_context = (context[0], "")
            corrector.buffer = "ghbdt"
            corrector._on_press(KeyCode.from_char("n"))
            self.assertEqual(corrector.history[0].replacement, "привет")

    def test_control_character_is_normalized_to_letter(self):
        from pynput.keyboard import KeyCode
        self.assertEqual(key_name(KeyCode.from_char("\x01")), "a")

    def test_theme_is_persistent_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            self.assertEqual(store.settings.theme, "system")
            store.settings.theme = "dark"
            store.save()
            self.assertEqual(Store(store.path).settings.theme, "dark")
            store.path.write_text('{"settings": {"theme": "unknown"}}', encoding="utf-8")
            self.assertEqual(Store(store.path).settings.theme, "system")

    def test_hotkey_parsing_and_validation(self):
        self.assertEqual(Hotkey.parse("shift+Control_L+F8").text, "ctrl+shift+f8")
        with self.assertRaises(ValueError):
            Hotkey.parse("a")

    def test_new_settings_are_persistent_and_safe_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            store = Store(path)
            self.assertFalse(store.settings.autocorrect)
            self.assertFalse(store.settings.autostart)
            self.assertEqual(store.settings.notification_timeout_seconds, 10)
            store.settings.notification_timeout_seconds = 0
            store.settings.autocorrect = True
            store.settings.autostart = True
            store.settings.pause_hotkey = "ctrl+f9"
            store.settings.excluded_apps = [r"C:\Tools\Editor.exe".casefold()]
            store.save()
            loaded = Store(path)
            self.assertTrue(loaded.settings.autocorrect)
            self.assertTrue(loaded.settings.autostart)
            self.assertTrue(loaded.settings.close_to_tray)
            self.assertEqual(loaded.settings.notification_timeout_seconds, 0)
            self.assertEqual(loaded.settings.pause_hotkey, "ctrl+f9")
            self.assertEqual(loaded.settings.excluded_apps, [r"c:\tools\editor.exe"])

    def test_close_stops_and_joins_keyboard_listener(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "settings.json")
            corrector = AutoCorrector(FakeAdapter(), store, lambda: None, lambda text: None)
            listener = Mock()
            corrector._listener = listener
            corrector.close()
            listener.stop.assert_called_once_with()
            listener.join.assert_called_once_with(timeout=2)
            self.assertIsNone(corrector._listener)
            corrector.close()

    def test_notification_timeout_is_validated(self):
        from typing_context.models import Settings

        self.assertEqual(Settings.from_dict({"notification_timeout_seconds": 45}).notification_timeout_seconds, 45)
        for invalid in (-1, 3601, "30", True, None):
            self.assertEqual(Settings.from_dict({"notification_timeout_seconds": invalid}).notification_timeout_seconds, 10)


if __name__ == "__main__":
    unittest.main()
