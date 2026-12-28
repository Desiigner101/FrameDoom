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


def main() -> int:
    from framedoom.ui.app import main as app_main
    return app_main()


if __name__ == "__main__":
    sys.exit(main())
