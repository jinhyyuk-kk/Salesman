"""Make the basic ad pictures for the customer screen (assets/ads/).

Plain, shop-neutral notices (no event, brand, product names or payment methods,
since each booth takes different ones) drawn with
Pillow in the app's own colours. They are copied once into the ads folder
(data/ads) — by the installer, or by the app the first time the folder is
made — and the user can delete any of them there.

Run once during development; the outputs are committed. The app never downloads anything.
    python tools/make_ads.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "ads")
FONT = os.path.join(ROOT, "assets", "fonts", "NanumGothicBold.ttf")
W, H = 1200, 260

# (file name, background, line colour, big line, small line)
ADS = (
    ("1_어서오세요.jpg", "#1E7F4F", "#FFFFFF", "어서 오세요!", "천천히 골라 주세요"),
    ("2_차례대로.jpg", "#1F5FA8", "#FFE680", "차례대로 주문해 주세요", "줄을 서서 잠깐만 기다려 주세요"),
    ("3_주문번호.jpg", "#D9622B", "#FFFFFF", "주문 번호를 꼭 확인해 주세요", "번호를 부르면 받아 가세요"),
    ("4_감사합니다.jpg", "#33373D", "#FFC94D", "맛있게 드세요!", "찾아 주셔서 감사합니다"),
)


def draw(bg, fg, big, small):
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((14, 14, W - 15, H - 15), radius=30, outline=fg, width=6)
    f_big = ImageFont.truetype(FONT, 66)
    while d.textlength(big, font=f_big) > W - 120:          # long line: smaller letters
        f_big = ImageFont.truetype(FONT, f_big.size - 4)
    d.text((W / 2, 104), big, font=f_big, fill=fg, anchor="mm")
    d.text((W / 2, 190), small, font=ImageFont.truetype(FONT, 38), fill="#FFFFFF", anchor="mm")
    return im


def main():
    os.makedirs(OUT, exist_ok=True)
    for n in os.listdir(OUT):                 # rebuild the whole folder
        os.remove(os.path.join(OUT, n))
    for name, bg, fg, big, small in ADS:
        draw(bg, fg, big, small).save(os.path.join(OUT, name), quality=88, optimize=True)
    for n in sorted(os.listdir(OUT)):
        print(n, os.path.getsize(os.path.join(OUT, n)))


if __name__ == "__main__":
    main()
