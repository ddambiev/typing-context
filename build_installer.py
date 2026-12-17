from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
subprocess.run([sys.executable, str(ROOT / "build.py")], cwd=ROOT, check=True)
candidates = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("PROGRAMFILES", "")) / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
]
compiler = next((path for path in candidates if path.is_file()), None)
if not compiler:
    raise SystemExit("Inno Setup 6 не найден. Установите его с https://jrsoftware.org/isdl.php")
subprocess.run([str(compiler), str(ROOT / "installer.iss")], cwd=ROOT, check=True)
