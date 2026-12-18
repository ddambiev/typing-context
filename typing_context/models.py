from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

Scope = Literal["app", "window"]


@dataclass(frozen=True)
class WindowContext:
    app_id: str
    app_name: str
    window_title: str
    window_id: str = ""
    process_id: int = 0

    @property
    def key(self) -> tuple[str, str]:
        return self.app_id.casefold(), self.window_title


@dataclass(frozen=True)
class LayoutInfo:
    id: str
    name: str


@dataclass(frozen=True)
class LayoutRule:
    scope: Scope
    app_id: str
    app_name: str
    layout_id: str
    layout_name: str
    window_title: str = ""

    @property
    def rule_id(self) -> str:
        suffix = self.window_title if self.scope == "window" else ""
        return f"{self.scope}:{self.app_id.casefold()}:{suffix}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LayoutRule":
        scope = data.get("scope")
        if scope not in ("app", "window"):
            raise ValueError("Неизвестный тип правила")
        return cls(
            scope=scope,
            app_id=str(data["app_id"]),
            app_name=str(data.get("app_name") or data["app_id"]),
            layout_id=str(data["layout_id"]),
            layout_name=str(data.get("layout_name") or data["layout_id"]),
            window_title=str(data.get("window_title", "")) if scope == "window" else "",
        )


@dataclass
class Settings:
    monitoring: bool = True
    notifications: bool = True
    notification_timeout_seconds: int = 10
    poll_interval_ms: int = 500
    autocorrect: bool = False
    autostart: bool = False
    close_to_tray: bool = True
    correct_hotkey: str = "f8"
    undo_hotkey: str = "shift+f8"
    pause_hotkey: str = "f9"
    excluded_apps: list[str] = field(default_factory=list)
    theme: str = "system"

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        interval = data.get("poll_interval_ms", 500)
        if not isinstance(interval, int) or not 200 <= interval <= 5000:
            interval = 500
        timeout = data.get("notification_timeout_seconds", 10)
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 0 <= timeout <= 3600:
            timeout = 10
        theme = data.get("theme", "system")
        if theme not in ("system", "light", "dark"):
            theme = "system"
        excluded = data.get("excluded_apps", [])
        if not isinstance(excluded, list):
            excluded = []
        excluded_apps = list(dict.fromkeys(
            item.strip().casefold() for item in excluded if isinstance(item, str) and item.strip()
        ))[:200]
        return cls(
            monitoring=bool(data.get("monitoring", True)),
            notifications=bool(data.get("notifications", True)),
            notification_timeout_seconds=timeout,
            poll_interval_ms=interval,
            autocorrect=bool(data.get("autocorrect", False)),
            autostart=bool(data.get("autostart", False)),
            close_to_tray=bool(data.get("close_to_tray", True)),
            correct_hotkey=str(data.get("correct_hotkey", "f8")),
            undo_hotkey=str(data.get("undo_hotkey", "shift+f8")),
            pause_hotkey=str(data.get("pause_hotkey", "f9")),
            excluded_apps=excluded_apps,
            theme=theme,
        )
