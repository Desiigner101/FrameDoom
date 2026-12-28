"""
FrameDoom - in-app updater (GitHub Releases).

Lets the packaged app check for, download, and apply a newer release straight
from GitHub, so users never have to hunt for the download page.

How it works (all read-only until the user chooses to update):
  1. check_for_update()  - ask GitHub for the latest release, compare its tag to
     the running app's __version__. Returns an UpdateInfo (or None if current).
  2. download_update()   - fetch the new FrameDoom.exe asset to a temp file.
  3. apply_update()      - because a running .exe can't overwrite itself on
     Windows, we write a tiny .bat helper that waits for this process to exit,
     backs up the current exe (for a future rollback), swaps in the new one, and
     relaunches. We then exit so the swap can happen.

Design rules (same as the rest of FrameDoom):
  - Safe + optional: every network call is wrapped; failures return None / False
    and the app keeps running unchanged. No auto-updating behind the user's back.
  - Only meaningful in a frozen build (an installed .exe). From source we report
    that updating isn't applicable.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .. import __version__

# Point this at the public repo that publishes releases.
GITHUB_OWNER = "Desiigner101"
GITHUB_REPO = "FrameDoom"
_API_LATEST = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
_RELEASES_PAGE = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"

_UA = {"User-Agent": "FrameDoom-Updater"}


@dataclass
class UpdateInfo:
    version: str            # latest release version (tag without leading 'v')
    current: str            # the running app version
    notes: str              # release notes / changelog body
    asset_url: str | None   # direct download URL of the FrameDoom.exe asset
    page_url: str           # human release page (fallback)
    is_newer: bool          # True if version > current


def releases_page() -> str:
    return _RELEASES_PAGE


def is_frozen() -> bool:
    """True when running as a packaged .exe (PyInstaller)."""
    return getattr(sys, "frozen", False)


def _parse_version(v: str) -> tuple:
    """'v1.2.3' / '1.2.3' -> (1, 2, 3) for safe comparison."""
    v = v.strip().lstrip("vV")
    parts = []
    for chunk in v.split("."):
        num = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def check_for_update(timeout: float = 6.0) -> UpdateInfo | None:
    """
    Ask GitHub for the latest release. Returns UpdateInfo, or None on any error
    (offline, rate-limited, no releases yet). Never raises.
    """
    try:
        req = urllib.request.Request(_API_LATEST, headers=_UA)
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    tag = str(data.get("tag_name", "")).strip()
    if not tag:
        return None
    latest = tag.lstrip("vV")
    notes = str(data.get("body", "") or "").strip() or "No release notes provided."

    asset_url = None
    for asset in data.get("assets", []):
        name = str(asset.get("name", ""))
        if name.lower().endswith(".exe") and "framedoom" in name.lower():
            asset_url = asset.get("browser_download_url")
            break

    is_newer = _parse_version(latest) > _parse_version(__version__)
    return UpdateInfo(
        version=latest, current=__version__, notes=notes,
        asset_url=asset_url, page_url=_RELEASES_PAGE, is_newer=is_newer)


def download_update(info: UpdateInfo, timeout: float = 120.0,
                    progress=None) -> Path | None:
    """
    Download the new exe to a temp file. `progress(frac)` is called 0..1 if
    given. Returns the temp path, or None on failure.
    """
    if not info.asset_url:
        return None
    try:
        tmp = Path(tempfile.gettempdir()) / f"FrameDoom-{info.version}.exe"
        req = urllib.request.Request(info.asset_url, headers=_UA)
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            total = int(resp.headers.get("Content-Length", 0))
            got = 0
            with open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if progress and total:
                        progress(min(1.0, got / total))
        return tmp
    except Exception:
        return None


def apply_update(new_exe: Path) -> bool:
    """
    Replace the running exe with `new_exe` and relaunch.

    Only valid in a frozen build. Writes a .bat that waits for us to exit, backs
    up the current exe to FrameDoom_prev.exe (for future rollback), swaps in the
    new one, relaunches, and cleans itself up. Returns True if the swap was
    launched (the caller should then exit the app immediately).
    """
    if not is_frozen():
        return False
    try:
        cur = Path(sys.executable).resolve()
        backup = cur.with_name(cur.stem + "_prev.exe")
        bat = Path(tempfile.gettempdir()) / "framedoom_update.bat"
        # /t 2 gives the app ~2s to fully exit before we move files.
        script = f"""@echo off
ping 127.0.0.1 -n 3 >nul
if exist "{backup}" del /q "{backup}"
move /y "{cur}" "{backup}" >nul
move /y "{new_exe}" "{cur}" >nul
start "" "{cur}"
del "%~f0"
"""
        bat.write_text(script, encoding="utf-8")
        subprocess.Popen(["cmd", "/c", str(bat)],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False


def restart_app() -> None:
    """Exit so the update .bat can swap the file. Called right after apply."""
    os._exit(0)
