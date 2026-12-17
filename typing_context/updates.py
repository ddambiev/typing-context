from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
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
    with urlopen(request, timeout=8) as response:
        data = json.load(response)
    version = str(data["tag_name"]).removeprefix("v")
    version_number(version)
    installer_url = next(
        (asset["browser_download_url"] for asset in data.get("assets", [])
         if asset.get("name") == f"TypingContext-Setup-{version}.exe"),
        "",
    )
    return Release(version, data["html_url"], installer_url, data.get("body") or "")


def download_installer(release: Release) -> Path:
    if not release.installer_url.startswith("https://github.com/ddambiev/typing-context/"):
        raise ValueError("В релизе нет установщика Windows")
    request = Request(release.installer_url, headers={"User-Agent": USER_AGENT})
    target = Path(tempfile.gettempdir()) / f"TypingContext-Setup-{release.version}.exe"
    with urlopen(request, timeout=60) as response, target.open("wb") as stream:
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
