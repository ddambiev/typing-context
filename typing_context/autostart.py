from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path

APP_ID = "local.typingcontext"
LEGACY_APP_ID = "local.layoutkeeper"


def launch_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    return [sys.executable, str(Path(__file__).resolve().parent.parent / "run.py"), "--minimized"]


def set_autostart(enabled: bool) -> None:
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "TypingContext", 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command()))
            for name in ("TypingContext", "LayoutKeeper"):
                if enabled and name == "TypingContext":
                    continue
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
        return
    if sys.platform == "darwin":
        path = Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist"
        path.with_name(f"{LEGACY_APP_ID}.plist").unlink(missing_ok=True)
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"Label": APP_ID, "ProgramArguments": launch_command(), "RunAtLoad": True}
            path.write_bytes(plistlib.dumps(payload))
        else:
            path.unlink(missing_ok=True)
        return
    directory = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart"
    path = directory / "typing-context.desktop"
    (directory / "layout-keeper.desktop").unlink(missing_ok=True)
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "[Desktop Entry]\nType=Application\nName=TypingContext\n"
            f"Exec={shlex.join(launch_command())}\nX-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
    else:
        path.unlink(missing_ok=True)
