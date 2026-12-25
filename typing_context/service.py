from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .models import LayoutInfo, LayoutRule, Scope, WindowContext
from .platforms.base import PlatformAdapter
from .storage import Store


@dataclass(frozen=True)
class Snapshot:
    context: WindowContext | None = None
    layout: LayoutInfo | None = None
    active_rule: LayoutRule | None = None
    error: str = ""
    running: bool = True


class MonitorService:
    def __init__(self, adapter: PlatformAdapter, store: Store, on_event: Callable[[str, Snapshot], None]):
        self.adapter = adapter
        self.store = store
        self.on_event = on_event
        self.snapshot = Snapshot(running=store.settings.monitoring)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._notified: set[tuple[str, str]] = set()
        self._lock = threading.Lock()
        self.last_tick_at = time.monotonic()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="layout-monitor", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2)

    def set_monitoring(self, enabled: bool) -> None:
        if enabled:
            self.start()
        self.store.settings.monitoring = enabled
        self.store.save()
        with self._lock:
            self.snapshot = Snapshot(
                None if enabled else self.snapshot.context,
                self.snapshot.layout, None, running=enabled
            )
        self._wake.set()
        self._emit("changed", self.snapshot)

    def set_notifications(self, enabled: bool) -> None:
        self.store.settings.notifications = enabled
        self.store.save()
        if not enabled:
            self._notified.clear()

    def save_current_rule(self, scope: Scope) -> LayoutRule:
        current = self.snapshot
        if not current.context or not current.layout:
            raise ValueError("Не удалось определить активное окно или раскладку")
        context, layout = current.context, current.layout
        rule = LayoutRule(
            scope=scope, app_id=context.app_id, app_name=context.app_name,
            layout_id=layout.id, layout_name=layout.name,
            window_title=context.window_title if scope == "window" else "",
        )
        self.store.rules[rule.rule_id] = rule
        self.store.save()
        self._notified.discard(context.key)
        with self._lock:
            self.snapshot = Snapshot(context, layout, rule, running=self.store.settings.monitoring)
        self._emit("rules", self.snapshot)
        return rule

    def update_rule_layout(self, rule_id: str, layout: LayoutInfo) -> None:
        rule = self.store.rules[rule_id]
        updated = LayoutRule(
            rule.scope, rule.app_id, rule.app_name, layout.id, layout.name, rule.window_title,
        )
        self.store.rules[rule_id] = updated
        self.store.save()
        current = self.snapshot
        if current.active_rule and current.active_rule.rule_id == rule_id:
            with self._lock:
                self.snapshot = Snapshot(current.context, current.layout, updated, current.error, current.running)
        self._emit("rules", self.snapshot)

    def delete_rule(self, rule_id: str) -> None:
        self.store.rules.pop(rule_id, None)
        self.store.save()
        current = self.snapshot
        if current.active_rule and current.active_rule.rule_id == rule_id:
            with self._lock:
                self.snapshot = Snapshot(current.context, current.layout, running=current.running)
        self._emit("rules", self.snapshot)

    def _publish(self, event: str, snapshot: Snapshot) -> None:
        with self._lock:
            self.snapshot = snapshot
        self._emit(event, snapshot)

    def _emit(self, event: str, snapshot: Snapshot) -> None:
        try:
            self.on_event(event, snapshot)
        except Exception:
            pass  # Ошибка коллбека интерфейса не должна останавливать фоновый опрос.

    def tick(self) -> None:
        previous = self.snapshot
        if not self.store.settings.monitoring:
            return
        try:
            context = self.adapter.active_window()
            layout = self.adapter.current_layout()
            if not context:
                self._publish("changed", Snapshot(error="Активное окно не найдено"))
                return
            if context.process_id == os.getpid() and context.process_id:
                return  # Кнопки настройки должны относиться к предыдущему внешнему окну.
            changed = previous.context is None or previous.context.key != context.key
            rule = self.store.find_rule(context.app_id, context.window_title) if changed else previous.active_rule
            restored = False
            if changed and rule and layout and rule.layout_id != layout.id:
                restored = self.adapter.set_layout(rule.layout_id)
                if restored:
                    layout = LayoutInfo(rule.layout_id, rule.layout_name)
            current = Snapshot(context, layout, rule, running=True)
            self._publish("restored" if restored else "changed", current)
            if changed and not rule and self.store.settings.notifications and context.key not in self._notified:
                self._notified.add(context.key)
                self._emit("missing_rule", current)
        except Exception as error:  # Системные API не должны останавливать фоновый цикл.
            self._publish("error", Snapshot(previous.context, previous.layout, error=str(error)))

    def _run(self) -> None:
        self.last_tick_at = time.monotonic()
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                pass  # Поток не должен завершаться из-за единичной ошибки.
            self.last_tick_at = time.monotonic()
            self._wake.wait(max(0.05, self.store.settings.poll_interval_ms / 1000))
            self._wake.clear()
