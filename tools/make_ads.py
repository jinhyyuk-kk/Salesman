"""Make the basic ad pictures for the customer screen (assets/ads/).

Ordinary example banners drawn in code (no real shop's pictures here — a
shop's own ads come with the owner data, app/owner.py). Each one is 1340×210
(the same shape as the ad strip on the customer screen): a pale colour, one
big dark line and one grey line in the bundled NanumGothic (SIL OFL), and a
short coloured bar on the left. Plain on purpose, like a real shop's sign.
They are copied once into the ads folder (data/ads) — by the installer, or by
the app — and the user can delete any of them there. Copies of the previous
look that nobody changed are swapped for these once (app/ui/customer.py
OLD_LOOK_SHA1).

Run once during development; the outputs are committed. The app never downloads anything.
    python tools/make_ads.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "ads")
FONT_BOLD = os.path.join(ROOT, "assets", "fonts", "NanumGothicBold.ttf")
FONT = os.path.join(ROOT, "assets", "fonts", "NanumGothic.ttf")
WIDTH, HEIGHT = 1340, 210
PREFIX = "기본광고_"
INK, SUB = "#191F28", "#4E5968"

# (big line, small line, background, bar colour)
BANNERS = [
    ("어서 오세요", "천천히 메뉴를 골라 주세요", "#E8F3FF", "#3182F6"),
    ("차례대로 줄을 서 주세요", "앞사람이 주문을 마치면 다음 분이 주문해요", "#F2F4F6", "#4E5968"),
    ("주문 번호를 꼭 확인해 주세요", "번호를 부르면 받아 가세요", "#E3F6EC", "#03A94D"),
    ("세트로 사면 더 싸요", "메뉴 하나 + 음료 하나", "#FFF2D9", "#E8930C"),
    ("감사합니다. 또 오세요", "맛있게 드세요", "#FFEBEE", "#E42939"),
]


def banner(big, small, bg, bar):
    im = Image.new("RGB", (WIDTH, HEIGHT), bg)
    d = ImageDraw.Draw(im)
    x = 72
    d.rounded_rectangle((x, 52, x + 10, HEIGHT - 52), radius=5, fill=bar)
    f_big = ImageFont.truetype(FONT_BOLD, 64)
    f_small = ImageFont.truetype(FONT, 34)
    d.text((x + 40, 44), big, font=f_big, fill=INK)
    d.text((x + 42, 124), small, font=f_small, fill=SUB)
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
