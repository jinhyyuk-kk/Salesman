"""Make the built-in ad pictures for the customer screen (assets/ads/).

1-2: 지혜's 22 festival ads (drawn here).
3-4: 눈꽃 편지 트리 ads; the pictures come from that project (same owner):
    python tools/make_ads.py --src ../christmas/public/img

Run once during development; the outputs are committed. The app never downloads anything.
"""
import argparse
import os
import random

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "ads")
FONT = os.path.join(ROOT, "assets", "fonts", "NanumGothicBold.ttf")
FONT_R = os.path.join(ROOT, "assets", "fonts", "NanumGothic.ttf")
URL = "tree.onlyou.wiki"
TOP, BOTTOM = (15, 29, 51), (27, 51, 84)       # navy like the service's own picture
GOLD, WHITE, SOFT = (255, 205, 80), (255, 255, 255), (200, 214, 235)


def gradient(w, h):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)))
    return im


def snow(d, w, h, n, seed, keep_clear=None):
    """Snow dots; none inside keep_clear (x0, y0, x1, y1) so text stays clean."""
    rnd = random.Random(seed)
    for _ in range(n):
        x, y, r = rnd.randrange(w), rnd.randrange(h), rnd.choice((2, 2, 3, 4))
        if keep_clear and keep_clear[0] <= x <= keep_clear[2] and keep_clear[1] <= y <= keep_clear[3]:
            continue
        d.ellipse([x - r, y - r, x + r, y + r], fill=(235, 240, 255))


def flake(d, cx, cy, r, color=(170, 210, 255), width=6):
    """A simple snowflake made of lines (no emoji font needed)."""
    import math
    for k in range(3):
        a = math.pi / 3 * k
        dx, dy = r * math.cos(a), r * math.sin(a)
        d.line([(cx - dx, cy - dy), (cx + dx, cy + dy)], fill=color, width=width)
        for s in (-1, 1):
            bx, by = cx + s * dx * 0.55, cy + s * dy * 0.55
            for t in (-1, 1):
                b = a + t * math.pi / 4
                d.line([(bx, by), (bx + s * r * 0.3 * math.cos(b), by + s * r * 0.3 * math.sin(b))],
                       fill=color, width=width - 2)


def cta(d, x, y, size, center_w=None):
    """'tree.onlyou.wiki 에서 바로 만나보세요!' with the address in gold."""
    f = ImageFont.truetype(FONT, size)
    rest = " 에서 바로 만나보세요!"
    w = d.textlength(URL, font=f) + d.textlength(rest, font=f)
    if center_w is not None:
        x = (center_w - w) / 2
    d.text((x, y), URL, font=f, fill=GOLD)
    d.text((x + d.textlength(URL, font=f), y), rest, font=f, fill=WHITE)
    return w


def banner(src):
    """Wide picture for the bottom ad strip (about 5:1)."""
    W, H = 1600, 340
    im = gradient(W, H)
    d = ImageDraw.Draw(im)
    snow(d, W, H, 90, 7, keep_clear=(290, 20, 1440, 310))
    tree = Image.open(os.path.join(src, "tree.webp")).convert("RGB")
    tree = tree.crop((60, 300, 720, 1240))             # star → presents
    th = H - 20
    tree = tree.resize((int(tree.width * th / tree.height), th), Image.LANCZOS)
    mask = Image.new("L", tree.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, tree.width - 1, tree.height - 1], radius=26, fill=255)
    im.paste(tree, (40, 10), mask)
    x = 40 + tree.width + 60
    flake(d, x + 22, 52, 22)
    d.text((x + 60, 30), "눈꽃 편지 트리", font=ImageFont.truetype(FONT, 40), fill=WHITE)
    d.text((W - 470, 38), "광고 Zero · 과금 Zero", font=ImageFont.truetype(FONT_R, 30), fill=SOFT)
    d.text((x, 92), "친구들이 내 트리에 편지를 걸어줘요!", font=ImageFont.truetype(FONT, 58), fill=WHITE)
    d.text((x, 170), "크리스마스에 열어 보는 편지", font=ImageFont.truetype(FONT, 40), fill=SOFT)
    cta(d, x, 240, 48)
    return im


def poster(src):
    """The service's own share picture with the address added at the bottom."""
    og = Image.open(os.path.join(src, "og.jpg")).convert("RGB")
    W, H = og.width, og.height + 90
    im = Image.new("RGB", (W, H), TOP)
    im.paste(og, (0, 0))
    d = ImageDraw.Draw(im)
    cta(d, 0, og.height + 18, 48, center_w=W)
    return im


def festival_ads():
    """지혜's 22 banners (the ads first made for the festival screenshots)."""
    big, small = ImageFont.truetype(FONT, 64), ImageFont.truetype(FONT, 36)
    out = []
    for bg, fg, l1, l2 in (("#B0306A", "#FFFFFF", "에그마요 세트 3,500원", "음료는 망고주스·쿨피스 중 골라요!"),
                           ("#1F6FB2", "#FFF27A", "시원한 망고주스 1,500원", "지혜's 22 에서 만나요")):
        im = Image.new("RGB", (1200, 260), bg)
        dr = ImageDraw.Draw(im)
        dr.rounded_rectangle((14, 14, 1186, 246), radius=30, outline=fg, width=6)
        dr.text((600, 100), l1, font=big, fill=fg, anchor="mm")
        dr.text((600, 188), l2, font=small, fill="#FFFFFF", anchor="mm")
        out.append(im)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", required=True, help="folder with tree.webp and og.jpg")
    a = p.parse_args()
    os.makedirs(OUT, exist_ok=True)
    for n in os.listdir(OUT):                 # rebuild the whole folder
        os.remove(os.path.join(OUT, n))
    f1, f2 = festival_ads()
    f1.save(os.path.join(OUT, "1_지혜22_에그마요세트.jpg"), quality=90, optimize=True)
    f2.save(os.path.join(OUT, "2_지혜22_망고주스.jpg"), quality=90, optimize=True)
    banner(a.src).save(os.path.join(OUT, "3_눈꽃편지트리.jpg"), quality=88, optimize=True)
    poster(a.src).save(os.path.join(OUT, "4_눈꽃편지트리.jpg"), quality=88, optimize=True)
    for n in sorted(os.listdir(OUT)):
        print(n, os.path.getsize(os.path.join(OUT, n)))


if __name__ == "__main__":
    main()
