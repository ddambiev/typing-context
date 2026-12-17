from __future__ import annotations

import sys

from .base import PlatformAdapter


def create_adapter() -> PlatformAdapter:
    if sys.platform == "win32":
        from .windows import WindowsAdapter
        return WindowsAdapter()
    if sys.platform == "darwin":
        from .macos import MacOSAdapter
        return MacOSAdapter()
    from .linux import LinuxAdapter
    return LinuxAdapter()


__all__ = ["PlatformAdapter", "create_adapter"]
