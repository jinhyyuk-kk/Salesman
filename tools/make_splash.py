"""Draw the start-up picture (assets/splash.png) with Pillow, in code.

Look (from the user's own design): a light-blue diagonal sky, a big faint
dial of white rays in the top-left corner, thin guide lines, a few sparkles,
the title "ez SalesMan v.1" with the copyright line under it, and an empty
strip near the bottom where the program draws the loading bar (its place is
BAR_Y / BAR_H below; app/ui/splash.py uses the same numbers).

Drawn at 2x and scaled down for smooth edges. Uses the bundled NanumGothic
font so the picture can be made again on any PC.

    python tools/make_splash.py
"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "splash.png")
FONT = os.path.join(ROOT, "assets", "fonts", "NanumGothic.ttf")

W, H = 780, 540            # final size (fits a 1024x768 screen)
BAR_Y, BAR_H = 456, 9      # loading bar strip (final pixels)
S = 2                      # drawn at 2x

TITLE = ("ez", "SalesMan", "v.", "1")
COPY = "ⓒ Copyright schooltec.xyz. All Rights Reserved."


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def sky(w, h):
    """Diagonal gradient: deeper blue top-left -> pale blue bottom-right."""
    top, bottom = (58, 160, 218), (200, 234, 249)
    small = Image.new("RGB", (64, 64))
    px = small.load()
    for y in range(64):
        for x in range(64):
            t = min(1.0, max(0.0, (x * 0.55 + y * 0.45) / 63))
            px[x, y] = lerp(top, bottom, t ** 0.9)
    return small.resize((w, h), Image.BICUBIC)


def dial(w, h):
    """The faint ray dial in the top-left corner (white, see-through)."""
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = 165 * S, 150 * S
    r_in, r_out = 205 * S, 290 * S
    for i in range(64):
        a0 = math.radians(i * 360 / 64)
        a1 = math.radians(i * 360 / 64 + 3.2)
        pts = [(cx + r_in * math.cos(a0), cy + r_in * math.sin(a0)),
               (cx + r_out * math.cos(a0), cy + r_out * math.sin(a0)),
               (cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)),
               (cx + r_in * math.cos(a1), cy + r_in * math.sin(a1))]
        d.polygon(pts, fill=(255, 255, 255, 46))
    for r, a in ((195, 34), (150, 22)):          # soft rings inside
        rr = r * S
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(255, 255, 255, a), width=10 * S)
    # a darker square panel behind the dial (like a window pane)
    d.rectangle((0, 0, 108 * S, 300 * S), fill=(20, 110, 180, 30))
    d.rectangle((0, 0, 230 * S, 70 * S), fill=(255, 255, 255, 18))
    # small faint "text lines" on the panel
    for i, (x, y, ln) in enumerate(((115, 95, 90), (115, 103, 70), (115, 118, 95), (115, 126, 60),
                                    (115, 148, 85), (115, 172, 98), (8, 125, 50), (8, 133, 40))):
        d.rectangle((x * S, y * S, (x + ln) * S, y * S + 2 * S), fill=(255, 255, 255, 40 - i))
    return layer


def guides(w, h):
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for x in (105, 232, 760):
        d.line((x * S, 0, x * S, h), fill=(255, 255, 255, 38), width=S)
    for y in (78, 498):
        d.line((0, y * S, w, y * S), fill=(255, 255, 255, 34), width=S)
    return layer


def sparkle(layer, x, y, size):
    """A four-point glint with a soft glow."""
    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    r = size * 0.9
    g.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 120))
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.6))
    layer.alpha_composite(glow)
    d = ImageDraw.Draw(layer)
    for ang, length in ((0, size * 2.2), (90, size * 2.2), (45, size * 1.0), (135, size * 1.0)):
        a = math.radians(ang)
        dx, dy = math.cos(a) * length, math.sin(a) * length
        nx, ny = -math.sin(a) * size * 0.16, math.cos(a) * size * 0.16
        d.polygon([(x - dx, y - dy), (x + nx, y + ny), (x + dx, y + dy), (x - nx, y - ny)],
                  fill=(255, 255, 255, 235))
    d.ellipse((x - size * 0.3, y - size * 0.3, x + size * 0.3, y + size * 0.3), fill=(255, 255, 255, 255))


def italic(text, font, fill):
    """Text slanted like italic (the bundled font has no italic)."""
    box = font.getbbox(text)
    tw, th = box[2] + 10 * S, box[3] + 6 * S
    im = Image.new("RGBA", (tw + th // 3, th), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((th // 5, 0), text, font=font, fill=fill)
    k = 0.22
    return im.transform(im.size, Image.AFFINE, (1, k, -k * th * 0.6, 0, 1, 0), Image.BICUBIC)


def title(layer):
    ink = (14, 18, 26, 255)
    f_ez = ImageFont.truetype(FONT, 30 * S)
    f_main = ImageFont.truetype(FONT, 66 * S)
    f_v = ImageFont.truetype(FONT, 30 * S)
    f_one = ImageFont.truetype(FONT, 104 * S)
    f_copy = ImageFont.truetype(FONT, 15 * S)
    base = 262 * S                       # the line the letters sit on
    ez = italic(TITLE[0], f_ez, ink)
    parts = [("ez", ez, 0), ("SalesMan", f_main, 10 * S), ("v.", f_v, 12 * S), ("1", f_one, 2 * S)]
    widths = []
    for name, f, gap in parts:
        if isinstance(f, Image.Image):
            widths.append(f.width + gap)
        else:
            b = f.getbbox(name)
            widths.append(b[2] + gap)
    x = (layer.width - sum(widths)) // 2 + 6 * S
    d = ImageDraw.Draw(layer)
    for (name, f, gap), wdt in zip(parts, widths):
        x += gap
        if isinstance(f, Image.Image):
            layer.alpha_composite(f, (int(x), int(base - f.height + 4 * S)))
        else:
            d.text((x, base), name, font=f, fill=ink, anchor="ls")
        x += wdt - gap
    cb = f_copy.getbbox(COPY)
    d.text(((layer.width - cb[2]) // 2 + 4 * S, base + 30 * S), COPY, font=f_copy, fill=ink, anchor="ls")


def make() -> Image.Image:
    w, h = W * S, H * S
    img = sky(w, h).convert("RGBA")
    img.alpha_composite(dial(w, h))
    img.alpha_composite(guides(w, h))
    sp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for x, y, s in ((70, 34, 13), (32, 382, 9), (742, 470, 10), (612, 18, 5)):
        sparkle(sp, x * S, y * S, s * S)
    img.alpha_composite(sp)
    title(img)
    # the empty bar strip (the program fills it while loading)
    d = ImageDraw.Draw(img)
    y0, y1 = BAR_Y * S, (BAR_Y + BAR_H) * S
    d.rectangle((0, y0 - S, w, y1 + S), fill=(16, 52, 72, 255))
    d.rectangle((S, y0 + S, w - S, y1 - S), fill=(92, 178, 222, 255))
    return img.resize((W, H), Image.LANCZOS).convert("RGB")


def main():
    img = make()
    img.save(OUT, optimize=True)
    print(OUT, img.size, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
