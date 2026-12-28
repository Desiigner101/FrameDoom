"""
FrameDoom launcher - the PyInstaller entry point.

Why this file exists: the GUI module (framedoom.ui.app) uses relative imports
(``from ..core import ...``). Those only resolve when the module is run as part
of the ``framedoom`` package (e.g. ``python -m framedoom.ui.app``). When
PyInstaller freezes a module AS the entry point, it runs it as the top-level
``__main__`` script, so the relative imports fail with:

    ImportError: attempted relative import with no known parent package

This launcher sidesteps that: it imports the GUI through its ABSOLUTE package
path (``framedoom.ui.app``), so the package context exists and every relative
import inside the app resolves correctly - both from source and when frozen.
"""

from __future__ import annotations

import sys


def _is_admin() -> bool:
    """True if the current process already has administrator rights."""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _relaunch_as_admin() -> bool:
    """
    Re-launch this program elevated via the UAC prompt, then return True so the
    caller can exit. Returns False if elevation could not be requested (e.g. the
    user declined UAC, or we're not frozen) so the app runs normally un-elevated.

    Why we elevate: the live-FPS feature reads frame timing through ETW
    (PresentMon), which Windows only exposes to an elevated process. Everything
    else (CPU/GPU/VRAM via NVML + psutil) works fine without admin, so if the
    user declines, the app still runs - just without FPS.
    """
    try:
        import ctypes

        # Only meaningful for the frozen .exe; running from source, the "program"
        # is python.exe and re-launching it elevated is surprising. In that case
        # we skip elevation and let FPS be optional.
        if not getattr(sys, "frozen", False):
            return False

        params = " ".join(f'"{a}"' for a in sys.argv[1:])
        # ShellExecuteW with "runas" triggers the UAC elevation prompt.
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, params, None, 1)
        # Return codes > 32 mean the elevated process was launched.
        return int(rc) > 32
    except Exception:
        return False


def main() -> int:
    # Ask for elevation once, up front, so live FPS works. If the user declines
    # or it isn't applicable, we fall through and run normally (no FPS).
    if sys.platform.startswith("win") and not _is_admin():
        if _relaunch_as_admin():
            return 0  # elevated instance took over; this one exits quietly

    # Prefer the modern web UI (pywebview). If pywebview or its WebView2 runtime
    # isn't available for any reason, fall back to the classic Tkinter UI so the
    # app always launches.
    try:
        from framedoom.ui.webapp import main as web_main
        return web_main()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"Web UI unavailable ({exc}); falling back to classic UI.",
              file=sys.stderr)
        from framedoom.ui.app import main as app_main
        return app_main()


if __name__ == "__main__":
    sys.exit(main())
