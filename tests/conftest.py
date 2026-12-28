"""
pytest configuration for FrameDoom.

Puts the src-layout `src/` directory on sys.path so `import framedoom` works
even without installing the package (e.g. a bare `pytest` run, or CI with
PYTHONPATH=src). pyproject.toml also sets `pythonpath = ["src"]`; this file is
a belt-and-suspenders fallback so the tests run regardless of how they are
invoked.
"""

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
if SRC.is_dir() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
