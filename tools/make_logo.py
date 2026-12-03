"""Draw the app logo with Pillow and write assets/logo.png, logo_small.png, icon.ico.

Design (original): a teal rounded tile holding a white receipt with a zigzag
torn bottom edge and two thick lines, and an amber coin with a teal check
mark overlapping its lower-right corner. Three colours: teal, white, amber.
Drawn at 1024 px and downscaled with LANCZOS for smooth edges.
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

TEAL = (11, 110, 105, 255)
WHITE = (255, 255, 255, 255)
AMBER = (255, 176, 0, 255)
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]


def draw_master(size: int = 1024) -> Image.Image:
    s = size / 1024.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def S(*v):
        return [round(x * s) for x in v]

    # tile
    d.rounded_rectangle(S(32, 32, 992, 992), radius=round(180 * s), fill=TEAL)

    # receipt body with zigzag bottom
    left, right, top, bottom = 230, 720, 150, 800
    teeth = 5
    w = (right - left) / teeth
    pts = [(left, top), (right, top), (right, bottom)]
    for i in range(teeth):
        x_r = right - i * w
        pts.append((x_r - w / 2, bottom - 70))
        pts.append((x_r - w, bottom))
    d.polygon([(round(x * s), round(y * s)) for x, y in pts], fill=WHITE)

    # two thick "text" lines on the receipt
    d.rounded_rectangle(S(310, 280, 640, 350), radius=round(35 * s), fill=TEAL)
    d.rounded_rectangle(S(310, 430, 540, 500), radius=round(35 * s), fill=TEAL)

    # coin: amber disc with a teal ring gap so it separates from the receipt
    cx, cy, r = 700, 700, 230
    d.ellipse(S(cx - r - 30, cy - r - 30, cx + r + 30, cy + r + 30), fill=TEAL)
    d.ellipse(S(cx - r, cy - r, cx + r, cy + r), fill=AMBER)
    # thick check mark
    d.line(S(590, 705, 670, 790, 815, 610), fill=TEAL, width=round(70 * s), joint="curve")
    for x, y in ((590, 705), (815, 610)):
        rr = 35
        d.ellipse(S(x - rr, y - rr, x + rr, y + rr), fill=TEAL)
    return img


def render(size: int, master: Image.Image | None = None) -> Image.Image:
    master = master or draw_master(1024)
    return master.resize((size, size), Image.Resampling.LANCZOS)


def main(out_dir: str = ASSETS) -> None:
    os.makedirs(out_dir, exist_ok=True)
    master = draw_master(1024)
    render(512, master).save(os.path.join(out_dir, "logo.png"), optimize=True)
    render(64, master).save(os.path.join(out_dir, "logo_small.png"), optimize=True)
    frames = [render(n, master) for n in ICO_SIZES]
    frames[-1].save(os.path.join(out_dir, "icon.ico"), format="ICO",
                    sizes=[(n, n) for n in ICO_SIZES], append_images=frames[:-1])
    print("logo written to", out_dir)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ASSETS)
