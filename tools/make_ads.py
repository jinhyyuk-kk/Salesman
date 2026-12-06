"""Make the basic ad pictures for the customer screen (assets/ads/).

Ordinary example banners drawn in code (no real shop's pictures here — a
shop's own ads come with the owner data, app/owner.py). Each one is 1340×210
(the same shape as the ad strip on the customer screen), with the app's own
mascot 전표콩 (assets/mascot.png) and the bundled Jua font (SIL OFL).
They are copied once into the ads folder (data/ads) — by the installer, or by
the app — and the user can delete any of them there.

Run once during development; the outputs are committed. The app never downloads anything.
    python tools/make_ads.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "ads")
FONT = os.path.join(ROOT, "assets", "fonts", "Jua-Regular.ttf")
MASCOT = os.path.join(ROOT, "assets", "mascot.png")
WIDTH, HEIGHT = 1340, 210
PREFIX = "기본광고_"

# (big line, small line, background, accent)
BANNERS = [
    ("어서 오세요!", "맛있는 간식이 기다리고 있어요", "#FFE9A8", "#E8590C"),
    ("차례대로 줄을 서 주세요", "앞사람이 주문을 마치면 다음 분이 주문해요", "#D3F0FF", "#1C7ED6"),
    ("주문 번호를 꼭 확인해 주세요", "번호를 부르면 받아 가세요", "#E3F9D8", "#2B8A3E"),
    ("세트로 사면 더 싸요!", "메뉴 하나 + 음료 하나", "#FFDDE6", "#C2255C"),
    ("감사합니다! 또 오세요", "맛있게 드세요", "#EDE4FF", "#6741D9"),
]


def banner(big, small, bg, accent):
    im = Image.new("RGB", (WIDTH, HEIGHT), bg)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, WIDTH - 1, HEIGHT - 1), outline=accent, width=8)
    d.rectangle((0, HEIGHT - 26, WIDTH, HEIGHT), fill=accent)
    with Image.open(MASCOT) as m:
        m = m.convert("RGBA")
        size = HEIGHT - 50
        m.thumbnail((size, size), Image.LANCZOS)
        im.paste(m, (40, (HEIGHT - 26 - m.height) // 2 + 2), m)
    x = 40 + size + 40
    f_big = ImageFont.truetype(FONT, 72)
    f_small = ImageFont.truetype(FONT, 38)
    d.text((x, 30), big, font=f_big, fill=accent)
    d.text((x + 4, 116), small, font=f_small, fill="#343A40")
    return im


def main():
    os.makedirs(OUT, exist_ok=True)
    for n in os.listdir(OUT):                     # rebuild the whole folder
        os.remove(os.path.join(OUT, n))
    for i, b in enumerate(BANNERS, start=1):
        banner(*b).save(os.path.join(OUT, f"{PREFIX}{i:02d}.jpg"), quality=90, optimize=True)
    # assets/ads_basic_v3.txt (committed) is the mark the installer puts in data/ with the
    # ads, so the app never puts deleted ones back (app/ui/customer.py BASIC_MARK)
    for n in sorted(x for x in os.listdir(OUT) if x.endswith(".jpg")):
        p = os.path.join(OUT, n)
        with Image.open(p) as x:
            print(n, x.size, os.path.getsize(p))


if __name__ == "__main__":
    main()
