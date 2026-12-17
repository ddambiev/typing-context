from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

RELEASE_API = "https://api.github.com/repos/ddambiev/typing-context/releases/latest"
USER_AGENT = "TypingContext-Update-Checker"


@dataclass(frozen=True)
class Release:
    version: str
    page_url: str
    installer_url: str
    notes: str


def version_number(version: str) -> tuple[int, ...]:
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version.strip())
    if not match:
        raise ValueError(f"Некорректная версия: {version}")
    return tuple(int(part) for part in match.group(1).split("."))


def latest_release() -> Release:
    request = Request(RELEASE_API, headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=20) as response:
            data = json.load(response)
        version = str(data["tag_name"]).removeprefix("v")
        version_number(version)
        installer_url = next(
            (asset["browser_download_url"] for asset in data.get("assets", [])
             if asset.get("name") == f"TypingContext-Setup-{version}.exe"),
            "",
        )
        return Release(version, data["html_url"], installer_url, data.get("body") or "")
    except (URLError, TimeoutError):
        # В некоторых рабочих сетях api.github.com заблокирован, а обычный GitHub доступен.
        return _latest_release_from_page()


def _latest_release_from_page() -> Release:
    request = Request(
        "https://github.com/ddambiev/typing-context/releases/latest",
        headers={"User-Agent": USER_AGENT},
    )
    with urlopen(request, timeout=20) as response:
        page_url = response.geturl()
        response.read(128 * 1024)  # Подтверждаем доступность страницы; версия указана в URL.
    match = re.search(r"/releases/tag/v(\d+(?:\.\d+)*)$", page_url)
    if not match:
        raise ValueError("Не удалось определить последнюю версию на странице GitHub")
    version = match.group(1)
    filename = f"TypingContext-Setup-{version}.exe"
    installer_url = f"https://github.com/ddambiev/typing-context/releases/download/v{version}/{filename}"
    return Release(version, page_url, installer_url, "")


def download_installer(release: Release) -> Path:
    if not release.installer_url.startswith("https://github.com/ddambiev/typing-context/"):
        raise ValueError("В релизе нет установщика Windows")
    request = Request(release.installer_url, headers={"User-Agent": USER_AGENT})
    target = Path(tempfile.gettempdir()) / f"TypingContext-Setup-{release.version}.exe"
    with urlopen(request, timeout=120) as response, target.open("wb") as stream:
        size = 0
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > 100 * 1024 * 1024:
                target.unlink(missing_ok=True)
                raise ValueError("Установщик превышает допустимый размер")
            stream.write(chunk)
    if target.stat().st_size < 100_000:
        target.unlink(missing_ok=True)
        raise ValueError("Загруженный установщик повреждён")
    return target


def start_windows_installer(installer: Path) -> None:
    """Запускает отдельную копию приложения как отложенный помощник обновления."""
    executable = Path(sys.executable).resolve()
    command = [str(executable)]
    if getattr(sys, "frozen", False):
        cutoff = time.time() - 3600
        for old_helper in Path(tempfile.gettempdir()).glob("TypingContext-update-*.exe"):
            try:
                if old_helper.stat().st_mtime < cutoff:
                    old_helper.unlink()
            except OSError:
                pass
        with tempfile.NamedTemporaryFile(prefix="TypingContext-update-", suffix=".exe", delete=False) as helper:
            helper_path = Path(helper.name)
        shutil.copyfile(executable, helper_path)
        command = [str(helper_path)]
    else:
        command.append(str(Path(__file__).resolve().parents[1] / "run.py"))
    command.extend(["--install-update", str(installer.resolve()), str(os.getpid())])
    environment = os.environ.copy()
    # Помощник должен распаковаться отдельно и пережить временный каталог родителя.
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(
        command,
        env=environment,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
        close_fds=True,
    )


def wait_for_process_exit(pid: int | None) -> None:
    """Ждёт системный сигнал завершения процесса, а не приблизительную паузу."""
    if pid is None:
        return
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if handle:
        kernel32.WaitForSingleObject(handle, 60_000)
        kernel32.CloseHandle(handle)


def install_after_delay(installer: Path, parent_pid: int | None = None) -> None:
    """Выполняется в отдельном процессе после завершения основного приложения."""
    wait_for_process_exit(parent_pid)
    environment = os.environ.copy()
    # Наследуется установщиком и приложением, которое он запускает после обновления.
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(
        [str(installer.resolve()), "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS"],
        env=environment,
    )
