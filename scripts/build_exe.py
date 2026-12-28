#!/usr/bin/env python3
"""
build_exe.py - build a standalone FrameDoom.exe locally with PyInstaller.

This mirrors what the GitHub Actions release workflow does, so you can produce
the same single-file executable on your own PC:

    python scripts/build_exe.py

Requirements (install once):

    pip install pyinstaller
    pip install -e ".[ml]"    # core deps + the ML training stack (bundled so
                              # "Train on my data" works in the frozen .exe)

Output:

    dist/FrameDoom.exe        # the thing you double-click / ship

Notes
-----
- --onefile   : everything packed into a single .exe (easier to share).
- --name      : fixes the output name to FrameDoom(.exe).
- --windowed  : launches the GUI without an extra console window. The entry
                point opens the web UI (framedoom.ui.webapp, a native WebView2
                window), falling back to the classic Tkinter view if pywebview
                is unavailable. (The terminal CLI still exists via the
                `framedoom` command for power users.)
- --paths src : makes the src-layout `framedoom` package importable while
                PyInstaller analyses imports.
- --add-data  : bundles anything under models/ (ML artifacts) if present, so
                the frozen app can find them at runtime.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# The .exe launches the GUI (a real window), so a console window would just be
# noise -> windowed. Set to False only if you are temporarily packaging the CLI.
WINDOWED = True

# Resolve paths relative to the project root (one level up from this script),
# so the script works no matter what directory you run it from.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Entry point = the launcher that imports the GUI by its ABSOLUTE package path.
# (We must NOT point PyInstaller at ui/app.py directly: that module uses relative
# imports which break when it's frozen as the top-level __main__ script.)
ENTRY_POINT = PROJECT_ROOT / "run_framedoom.py"
SRC_DIR = PROJECT_ROOT / "src"
MODELS_DIR = PROJECT_ROOT / "models"
PRESENTMON_DIR = PROJECT_ROOT / ".tools" / "presentmon"
ASSETS_DIR = PROJECT_ROOT / "assets"
ICON_FILE = ASSETS_DIR / "framedoom.ico"
WEB_DIR = PROJECT_ROOT / "src" / "framedoom" / "ui" / "web"


def build() -> int:
    if not ENTRY_POINT.exists():
        print(f"ERROR: entry point not found: {ENTRY_POINT}", file=sys.stderr)
        return 1

    # Base PyInstaller command. We invoke it via the current interpreter so it
    # uses the same environment the deps are installed into.
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--name", "FrameDoom",
        "--paths", str(SRC_DIR),
        # pull in every framedoom submodule (core, ml, ui) even if imported
        # lazily inside functions, so the frozen app never misses one.
        "--collect-submodules", "framedoom",
        # pywebview + its Windows WebView2 backend (pythonnet/clr) power the
        # modern web UI. Collect everything so the frozen app can create the
        # native window.
        "--collect-all", "webview",
        "--hidden-import", "clr_loader",
        "--hidden-import", "pythonnet",
        # Global F5 overlay hotkey (Windows). Small pure-Python package.
        "--hidden-import", "keyboard",
        # Personal-ML training stack. scikit-learn + scipy ship data files and
        # many lazily-imported submodules PyInstaller misses unless collected in
        # full; without these the frozen app launches but "Train on my data"
        # fails the moment a user reaches 150 samples. numpy/joblib round it out.
        "--collect-all", "sklearn",
        "--collect-all", "scipy",
        "--collect-all", "joblib",
        "--hidden-import", "numpy",
        # Require administrator at launch. Live FPS reads frame timing via ETW
        # (PresentMon), which Windows only exposes to an elevated process. This
        # bakes "requires admin" into the exe manifest, so Windows shows the UAC
        # prompt BEFORE the app starts and the icon gets the admin shield.
        "--uac-admin",
        "--noconfirm",            # overwrite previous build without prompting
        "--clean",                # wipe PyInstaller's cache for a fresh build
    ]

    # app icon for the .exe (file-explorer + taskbar)
    if ICON_FILE.is_file():
        cmd += ["--icon", str(ICON_FILE)]
        sep0 = ";" if sys.platform.startswith("win") else ":"
        cmd += ["--add-data", f"{ASSETS_DIR}{sep0}assets"]
        print(f"Using icon: {ICON_FILE}")

    if WINDOWED:
        cmd.append("--windowed")

    sep = ";" if sys.platform.startswith("win") else ":"

    # Anaconda/Miniconda ship OpenSSL DLLs in Library/bin, which PyInstaller
    # does NOT pick up automatically. Without them the frozen app crashes on
    # `import ssl` (pywebview imports it) with "_ssl DLL load failed". Bundle
    # them as binaries when present. (A clean python.org build won't need this.)
    conda_bin = Path(sys.executable).resolve().parent / "Library" / "bin"
    if conda_bin.is_dir():
        for dll in ("libssl-3-x64.dll", "libcrypto-3-x64.dll",
                    "libssl-1_1-x64.dll", "libcrypto-1_1-x64.dll"):
            dll_path = conda_bin / dll
            if dll_path.is_file():
                cmd += ["--add-binary", f"{dll_path}{sep}."]
                print(f"Bundling OpenSSL DLL: {dll}")

    # Bundle the web UI assets (index.html, app.js) into a 'web' folder that
    # framedoom.ui.webapp._web_dir() locates at runtime via sys._MEIPASS.
    if WEB_DIR.is_dir():
        cmd += ["--add-data", f"{WEB_DIR}{sep}web"]
        print(f"Bundling web UI from: {WEB_DIR}")
    else:
        print("WARNING: web UI folder not found; the app will fall back to the "
              "classic Tkinter UI.")

    # Bundle model files only if models/ actually has something in it.
    # On Windows the --add-data separator is ';' (SOURCE;DEST_IN_BUNDLE).
    if MODELS_DIR.is_dir() and any(MODELS_DIR.rglob("*")):
        cmd += ["--add-data", f"{MODELS_DIR}{sep}models"]
        print(f"Bundling model files from: {MODELS_DIR}")
    else:
        print("No model files found under models/ - skipping --add-data.")

    # Bundle the PresentMon console exe (optional live-FPS feature). Without it
    # the app still runs, just without FPS. It lands in a 'presentmon' subdir
    # that framedoom.core.fps._find_presentmon() knows how to locate at runtime.
    if PRESENTMON_DIR.is_dir() and any(PRESENTMON_DIR.glob("PresentMon*.exe")):
        cmd += ["--add-data", f"{PRESENTMON_DIR}{sep}presentmon"]
        print(f"Bundling PresentMon from: {PRESENTMON_DIR}")
    else:
        print("No PresentMon binary found under .tools/presentmon/ - the app "
              "will build without live FPS (still fully functional).")

    cmd.append(str(ENTRY_POINT))

    print("Running:\n  " + " ".join(cmd) + "\n")
    # cwd=PROJECT_ROOT keeps build/ and dist/ at the project root.
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)

    if result.returncode == 0:
        exe = PROJECT_ROOT / "dist" / ("FrameDoom.exe" if sys.platform.startswith("win") else "FrameDoom")
        print(f"\nDone. Executable at: {exe}")
    else:
        print("\nPyInstaller build failed.", file=sys.stderr)

    return result.returncode


if __name__ == "__main__":
    sys.exit(build())
