from __future__ import annotations

from dataclasses import dataclass

MODIFIERS = ("ctrl", "alt", "shift")
ALIASES = {
    "control": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl", "control_l": "ctrl", "control_r": "ctrl",
    "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "shift_l": "shift", "shift_r": "shift",
}
LABELS = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift"}


def key_name(key) -> str:
    name = getattr(key, "name", None) or getattr(key, "char", None) or str(key)
    if len(name) == 1 and 1 <= ord(name) <= 26:
        name = chr(ord(name) + 96)  # Ctrl+A некоторые ОС передают как управляющий символ.
    name = name.casefold().replace("key.", "")
    return ALIASES.get(name, name)


@dataclass(frozen=True)
class Hotkey:
    key: str
    modifiers: frozenset[str] = frozenset()

    @classmethod
    def parse(cls, value: str) -> "Hotkey":
        parts = [part.strip().casefold() for part in value.split("+") if part.strip()]
        if not parts:
            raise ValueError("Сочетание не задано")
        modifiers = frozenset(ALIASES.get(part, part) for part in parts[:-1])
        if not modifiers <= frozenset(MODIFIERS):
            raise ValueError("Поддерживаются только Ctrl, Alt и Shift")
        key = ALIASES.get(parts[-1], parts[-1])
        if key in MODIFIERS or (len(key) == 1 and not modifiers):
            raise ValueError("Для обычной клавиши нужен Ctrl, Alt или Shift")
        return cls(key, modifiers)

    @property
    def text(self) -> str:
        return "+".join([*[m for m in MODIFIERS if m in self.modifiers], self.key])

    @property
    def label(self) -> str:
        return " + ".join([*(LABELS[m] for m in MODIFIERS if m in self.modifiers), self.key.upper()])

    def matches(self, key, active_modifiers: set[str]) -> bool:
        return key_name(key) == self.key and frozenset(active_modifiers) == self.modifiers
