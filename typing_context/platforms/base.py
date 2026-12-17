from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import LayoutInfo, WindowContext


class PlatformAdapter(ABC):
    warning: str = ""

    @abstractmethod
    def active_window(self) -> WindowContext | None:
        pass

    @abstractmethod
    def current_layout(self) -> LayoutInfo | None:
        pass

    @abstractmethod
    def set_layout(self, layout_id: str) -> bool:
        pass

    def switch_language(self, language: str) -> bool:
        return False

    def available_layouts(self) -> list[LayoutInfo]:
        current = self.current_layout()
        return [current] if current else []
