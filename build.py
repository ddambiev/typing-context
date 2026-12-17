from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

subprocess.run([sys.executable, str(ROOT / "scripts" / "create_icon.py")], check=True)
subprocess.run([
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "TypingContext", "--icon", str(ROOT / "assets" / "typing_context.ico"),
    "--paths", str(ROOT), str(ROOT / "run.py"),
], cwd=ROOT, check=True)
subprocess.run([
    sys.executable, str(ROOT / "scripts" / "smoke_windows.py"), str(ROOT / "dist" / "TypingContext.exe")
], cwd=ROOT, check=True)
