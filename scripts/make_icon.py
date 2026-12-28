#!/usr/bin/env python3
"""
make_icon.py - generate FrameDoom's app icon (assets/framedoom.ico).

The mark: a dark rounded tile with a glowing frame-rate waveform (a performance
pulse that dips and spikes) in the app's indigo->violet accent. It reads as
"frames + performance" at a glance and matches the GUI palette.

Run:  python scripts/make_icon.py
Needs: pillow  (pip install pillow)
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

# palette (matches the app)
BG0 = (13, 15, 20)       # deep background
BG1 = (22, 25, 34)       # tile
ACCENT = (108, 140, 255)   # indigo
ACCENT2 = (183, 108, 255)  # violet
GOOD = (61, 220, 132)      # green pulse highlight

SIZE = 256  # master render size; .ico downscales from this


def _rounded_tile(img: Image.Image, draw: ImageDraw.ImageDraw) -> None:
    r = int(SIZE * 0.22)
    # subtle vertical gradient tile
    for y in range(SIZE):
        t = y / SIZE
        col = tuple(int(BG1[i] + (BG0[i] - BG1[i]) * t) for i in range(3))
        draw.line([(0, y), (SIZE, y)], fill=col)
    # mask to rounded rect
    mask = Image.new("L", (SIZE, SIZE), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([6, 6, SIZE - 6, SIZE - 6], radius=r, fill=255)
    img.putalpha(mask)


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _waveform(draw: ImageDraw.ImageDraw) -> None:
    """A frame-time/FPS pulse: flat, dip (a stutter), big spike, settle."""
    pts = [
        (0.14, 0.60), (0.26, 0.60), (0.34, 0.74),   # a dip (stutter)
        (0.42, 0.30), (0.50, 0.66), (0.58, 0.22),    # the big spikes
        (0.68, 0.58), (0.80, 0.46), (0.88, 0.46),
    ]
    px = [(int(x * SIZE), int(y * SIZE)) for x, y in pts]
    # glow pass (thick, faint) then crisp gradient line on top
    n = len(px) - 1
    for width, alpha in ((16, 60), (9, 160), (5, 255)):
        for i in range(n):
            t = i / n
            col = _lerp(ACCENT, ACCENT2, t)
            if i in (3, 5):  # highlight the spikes green
                col = _lerp(col, GOOD, 0.5)
            draw.line([px[i], px[i + 1]], fill=col + (alpha,), width=width,
                      joint="curve")
    # little nodes on the peaks
    for i in (3, 5):
        x, y = px[i]
        draw.ellipse([x - 7, y - 7, x + 7, y + 7], fill=GOOD + (255,))


def build() -> Path:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "assets"
    out_dir.mkdir(exist_ok=True)
    ico_path = out_dir / "framedoom.ico"
    png_path = out_dir / "framedoom.png"

    base = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)
    _rounded_tile(base, draw)
    # draw waveform on a transparent layer, then composite (keeps rounded alpha)
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    _waveform(ImageDraw.Draw(layer))
    base = Image.alpha_composite(base, layer)

    base.save(png_path)
    # multi-resolution .ico for crisp taskbar + file-explorer icons
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
             (128, 128), (256, 256)]
    base.save(ico_path, format="ICO", sizes=sizes)
    print(f"Wrote {ico_path}")
    print(f"Wrote {png_path}")
    return ico_path


if __name__ == "__main__":
    build()
