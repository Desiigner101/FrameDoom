"""
FrameDoom web UI launcher (v0.2.0 modern UI).

Creates a native, frameless window hosting the HTML/CSS/JS frontend
(ui/web/index.html) via pywebview, backed by the Python Api bridge
(ui/bridge.py). This replaces the old Tkinter view while reusing the entire
engine underneath.

Why pywebview: a real OS window rendering HTML gives VODKA-level polish
(gradients, animated meters, smooth toggles) that Tkinter can't match, while
staying a small native app that ships inside the same PyInstaller .exe (it uses
the Edge WebView2 runtime already present on Windows 11).

Frozen vs source: the web assets load from the package directory normally, and
from sys._MEIPASS when frozen by PyInstaller.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .bridge import Api


def _web_dir() -> Path:
    """Locate the bundled web assets (source tree or frozen bundle)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = Path(meipass) / "framedoom" / "ui" / "web"
        if p.is_dir():
            return p
        p2 = Path(meipass) / "web"
        if p2.is_dir():
            return p2
    return Path(__file__).resolve().parent / "web"


class WindowApi(Api):
    """Api plus window-control methods the titlebar buttons call."""

    def attach(self, window) -> None:
        self._win = window
        self._overlay_win = None

    # --- F5 mini overlay (always-on-top HUD over the game) -----------------
    def toggle_overlay(self) -> dict:
        """Show/hide the floating HUD. Called by global F5 and the UI button.

        The overlay is a second frameless, always-on-top pywebview window that
        reads the SAME get_state() snapshot this bridge already produces, so it
        needs no new data plumbing. It only makes sense while monitoring, since
        it shows live numbers; otherwise it tells the user to start first.
        """
        try:
            import webview
        except Exception:
            return {"ok": False, "error": "no webview"}

        existing = getattr(self, "_overlay_win", None)
        if existing is not None:
            # Hide it.
            try:
                existing.destroy()
            except Exception:
                pass
            self._overlay_win = None
            return {"ok": True, "shown": False}

        if not self._monitoring:
            return {"ok": False, "shown": False,
                    "error": "Start monitoring first, then press F5."}

        ov_html = _web_dir() / "overlay.html"
        if not ov_html.is_file():
            return {"ok": False, "error": "overlay asset missing"}

        try:
            win = webview.create_window(
                "FrameDoom HUD",
                url=str(ov_html),
                js_api=self,          # same bridge -> same get_state()
                width=360, height=120,
                x=20, y=20,
                frameless=True, easy_drag=False,
                on_top=True, focus=False,
                background_color="#0c0d10",
                text_select=False, resizable=False,
            )
            self._overlay_win = win

            def _clear():
                self._overlay_win = None
            try:
                win.events.closed += _clear
            except Exception:
                pass
            return {"ok": True, "shown": True}
        except Exception as exc:
            self._overlay_win = None
            return {"ok": False, "error": str(exc)}

    def window_control(self, action: str) -> None:
        w = self._win
        if w is None:
            return
        try:
            if action == "minimize":
                w.minimize()
            elif action == "maximize":
                w.toggle_fullscreen() if False else self._toggle_max(w)
            elif action == "close":
                w.destroy()
        except Exception:
            pass

    def move_window(self, x: int, y: int) -> None:
        """Move the window to an absolute screen position (JS titlebar drag).

        pywebview's Window exposes move(x, y) but not readable x/y, so the JS
        side computes the target absolute position from the pointer and the grab
        offset, and we just apply it here.
        """
        w = self._win
        if w is None:
            return
        try:
            w.move(int(x), int(y))
        except Exception:
            pass

    def _toggle_max(self, w) -> None:
        # pywebview exposes maximize/restore on most backends
        try:
            if getattr(self, "_maxed", False):
                w.restore()
                self._maxed = False
            else:
                w.maximize()
                self._maxed = True
        except Exception:
            pass


def main() -> int:
    try:
        import webview
    except Exception as exc:  # pragma: no cover
        print(f"pywebview not available: {exc}", file=sys.stderr)
        return 1

    web = _web_dir()
    index = web / "index.html"
    if not index.is_file():
        print(f"Web assets missing at {index}", file=sys.stderr)
        return 1

    api = WindowApi()
    window = webview.create_window(
        "FrameDoom - PC Performance Doctor",
        url=str(index),
        js_api=api,
        width=1120, height=760, min_size=(820, 560),
        background_color="#0c0d10",
        # frameless with a CSS drag region on the titlebar (-webkit-app-region).
        # easy_drag would make the whole window drag (can't click controls), so
        # we keep it off and rely on the titlebar drag region in the CSS.
        frameless=True, easy_drag=False,
        text_select=False,
    )
    api.attach(window)

    # Global F5 hotkey: toggles the overlay even while the GAME is foreground
    # (an in-page keydown only fires when FrameDoom itself has focus, which is
    # useless for a gaming HUD). Needs the optional 'keyboard' package and admin
    # rights (the app already relaunches elevated). If either is missing we skip
    # it silently - the in-app F5 and the overlay button still work.
    _hotkey = _install_global_f5(api)

    try:
        # gui='edgechromium' uses the Windows 11 WebView2 runtime.
        webview.start(gui="edgechromium")
    finally:
        if _hotkey is not None:
            try:
                import keyboard
                keyboard.remove_hotkey(_hotkey)
            except Exception:
                pass
    return 0


def _install_global_f5(api: "WindowApi"):
    """Register a system-wide F5 that toggles the overlay. Returns the handle
    (to unregister on exit) or None if unavailable."""
    try:
        import keyboard
    except Exception:
        return None

    def _on_f5():
        # keyboard fires this on its own listener thread. pywebview can create
        # and destroy windows from a non-GUI thread (it marshals to the GUI
        # loop), so calling the bridge method here is safe.
        try:
            api.toggle_overlay()
        except Exception:
            pass

    try:
        # suppress=False so games still receive F5 if they use it; we only
        # observe the key, we don't swallow it.
        return keyboard.add_hotkey("f5", _on_f5, suppress=False)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
