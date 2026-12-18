from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .models import LayoutRule, Settings


def default_config_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "TypingContext"


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or default_config_dir() / "settings.json"
        if path is None:
            self._migrate_legacy_config()
        self.settings = Settings()
        self.rules: dict[str, LayoutRule] = {}
        self.load()

    def _migrate_legacy_config(self) -> None:
        if self.path.exists():
            return
        legacy = self.path.parent.with_name("LayoutKeeper")
        for name in ("settings.json", "dictionary.json"):
            source = legacy / name
            if source.is_file() and not (self.path.parent / name).exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, self.path.parent / name)

    @property
    def dictionary_path(self) -> Path:
        return self.path.with_name("dictionary.json")

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError):
            return
        self.settings = Settings.from_dict(data.get("settings", {}))
        rules = {}
        for item in data.get("rules", []):
            try:
                rule = LayoutRule.from_dict(item)
                rules[rule.rule_id] = rule
            except (KeyError, TypeError, ValueError):
                continue
        self.rules = rules

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "settings": {
                "monitoring": self.settings.monitoring,
                "notifications": self.settings.notifications,
                "notification_timeout_seconds": self.settings.notification_timeout_seconds,
                "poll_interval_ms": self.settings.poll_interval_ms,
                "autocorrect": self.settings.autocorrect,
                "autostart": self.settings.autostart,
                "close_to_tray": self.settings.close_to_tray,
                "correct_hotkey": self.settings.correct_hotkey,
                "undo_hotkey": self.settings.undo_hotkey,
                "pause_hotkey": self.settings.pause_hotkey,
                "excluded_apps": self.settings.excluded_apps,
                "theme": self.settings.theme,
            },
            "rules": [rule.to_dict() for rule in self.rules.values()],
        }
        fd, temporary = tempfile.mkstemp(prefix="settings-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def find_rule(self, app_id: str, title: str) -> LayoutRule | None:
        window_id = f"window:{app_id.casefold()}:{title}"
        app_rule_id = f"app:{app_id.casefold()}:"
        return self.rules.get(window_id) or self.rules.get(app_rule_id)
