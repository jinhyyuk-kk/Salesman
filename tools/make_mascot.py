"""Draw the app's own mascot: '전표콩', a little receipt with a face.

Original design (not based on any existing character): a cream receipt slip
with a pink print stripe on top and a zigzag tear-off edge at the bottom,
round eyes, pink cheeks, short arms holding a gold coin.

Two poses, drawn big with Pillow and scaled down (smooth edges):
    assets/mascot.png        256x256  (hello: holding a coin)
    assets/mascot_cheer.png  256x256  (sale done: arms up, sparkles)
    assets/mascot_small.png   96x96   (hello, for small places)

    python tools/make_mascot.py
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw

S = 1024                      # drawing size
INK = (92, 70, 76, 255)       # soft cocoa outline
PAPER = (255, 250, 238, 255)
STRIPE = (255, 158, 181, 255)
CHEEK = (255, 170, 190, 255)
COIN = (255, 205, 86, 255)
COIN_DARK = (226, 160, 40, 255)
WHITE = (255, 255, 255, 255)
LINE = (232, 214, 200, 255)   # printed lines on the paper
W = 26                        # outline width at 1024 px

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _body(d: ImageDraw.ImageDraw):
    """Receipt body: rounded top, zigzag bottom edge."""
    x0, x1, y0, y1 = 262, 762, 150, 800
    teeth = 7
    step = (x1 - x0) / teeth
    pts = [(x0, y0 + 70)]
    # rounded top corners as short arcs (polygon points)
    import math
    r = 70
    for a in range(180, 271, 10):
        t = math.radians(a)
        pts.append((x0 + r + r * math.cos(t), y0 + r + r * math.sin(t)))
    for a in range(270, 361, 10):
        t = math.radians(a)
        pts.append((x1 - r + r * math.cos(t), y0 + r + r * math.sin(t)))
    pts.append((x1, y1))
    for i in range(teeth, 0, -1):          # zigzag back to the left
        pts.append((x0 + (i - 0.5) * step, y1 + 48))
        pts.append((x0 + (i - 1) * step, y1))
    d.polygon(pts, fill=PAPER, outline=INK, width=W)
    # pink print stripe at the top (inside the outline)
    d.rounded_rectangle((x0 + W, y0 + W, x1 - W, y0 + 120), radius=50, fill=STRIPE)
    d.rectangle((x0 + W, y0 + 80, x1 - W, y0 + 120), fill=STRIPE)
    # printed lines (like items on a receipt) under the face
    for y in (640, 700):
        d.rounded_rectangle((x0 + 90, y, x1 - 90, y + 18), radius=9, fill=LINE)
    return x0, x1


def _face(d: ImageDraw.ImageDraw, happy: bool):
    # eyes
    for cx in (412, 612):
        if happy:     # closed happy eyes: little arches
            d.arc((cx - 46, 400, cx + 46, 480), start=200, end=340, fill=INK, width=W)
        else:
            d.ellipse((cx - 38, 380, cx + 38, 470), fill=INK)
            d.ellipse((cx - 18, 392, cx + 6, 418), fill=WHITE)
    # cheeks
    for cx in (350, 674):
        d.ellipse((cx - 46, 478, cx + 46, 522), fill=CHEEK)
    # mouth
    if happy:
        d.chord((462, 470, 562, 570), start=0, end=180, fill=INK)
        d.ellipse((490, 520, 534, 556), fill=CHEEK)
    else:
        d.arc((470, 462, 554, 540), start=20, end=160, fill=INK, width=W - 6)


def _coin(d: ImageDraw.ImageDraw, cx, cy, r=92):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=COIN, outline=INK, width=W)
    d.ellipse((cx - r + 34, cy - r + 34, cx + r - 34, cy + r - 34), outline=COIN_DARK, width=14)
    # a simple won mark drawn with lines (no font needed)
    d.line((cx - 34, cy - 30, cx - 16, cy + 34, cx, cy - 8, cx + 16, cy + 34, cx + 34, cy - 30),
           fill=INK, width=14, joint="curve")
    d.line((cx - 44, cy, cx + 44, cy), fill=INK, width=10)


def _sparkle(d: ImageDraw.ImageDraw, cx, cy, r, color):
    d.polygon([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy), (cx + r * 0.28, cy + r * 0.28),
               (cx, cy + r), (cx - r * 0.28, cy + r * 0.28), (cx - r, cy), (cx - r * 0.28, cy - r * 0.28)],
              fill=color)


def draw(pose: str = "hello") -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    happy = pose == "cheer"
    if happy:         # arms up behind the body
        d.line((300, 420, 170, 260), fill=INK, width=W + 34, joint="curve")
        d.line((724, 420, 854, 260), fill=INK, width=W + 34, joint="curve")
        d.line((300, 420, 170, 260), fill=PAPER, width=W - 6)
        d.line((724, 420, 854, 260), fill=PAPER, width=W - 6)
    x0, x1 = _body(d)
    _face(d, happy)
    if happy:
        _sparkle(d, 150, 170, 70, COIN)
        _sparkle(d, 880, 160, 56, STRIPE)
        _sparkle(d, 900, 420, 40, COIN)
    else:             # short arms holding a coin in front, bottom right
        d.line((x1 - 40, 560, x1 + 40, 640), fill=INK, width=W + 34)
        d.line((x1 - 40, 560, x1 + 40, 640), fill=PAPER, width=W - 6)
        _coin(d, x1 + 60, 690)
    return im


def save(im: Image.Image, path: str, size: int) -> None:
    out = im.resize((size, size), Image.LANCZOS)
    out.save(path, optimize=True)


def main():
    assets = os.path.join(ROOT, "assets")
    os.makedirs(assets, exist_ok=True)
    hello = draw("hello")
    save(hello, os.path.join(assets, "mascot.png"), 256)
    save(hello, os.path.join(assets, "mascot_small.png"), 96)
    save(draw("cheer"), os.path.join(assets, "mascot_cheer.png"), 256)
    print("mascot written to", assets)


if __name__ == "__main__":
    main()
