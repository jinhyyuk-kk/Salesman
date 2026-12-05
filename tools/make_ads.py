"""Make the basic ad pictures for the customer screen (assets/ads/).

Source: tools/ads_source.webp — one picture with 10 banners stacked on top of
each other (given by the user). Each banner is cut out at the double dark line
between banners, the 1st (empty) banner is skipped, and the other 9 are
resized to 1340 px wide. They are copied once into the ads folder (data/ads) —
by the installer, or by the app — and the user can delete any of them there.

Run once during development; the outputs are committed. The app never downloads anything.
    python tools/make_ads.py
"""
import os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tools", "ads_source.webp")
OUT = os.path.join(ROOT, "assets", "ads")
WIDTH = 1340
HEIGHT = 210             # every banner the same size (the cut ones differ by a pixel)
SKIP = 1                 # the 1st banner has no text: not used
BANDS = 10


def separators(im):
    """Rows where banners meet: the dark blue lines (left of the text, right of the character)."""
    w, h = im.size
    xs = range(int(w * 0.17), int(w * 0.30), 5)
    dark = [y for y in range(h) if sum(im.getpixel((x, y))[0] for x in xs) / len(xs) < 45]
    groups = []
    for y in dark:
        if groups and y - groups[-1][-1] <= 4:
            groups[-1].append(y)
        else:
            groups.append([y])
    return [(g[0] + g[-1]) // 2 + 1 for g in groups]


def banners(im):
    w, h = im.size
    cuts = separators(im)
    cuts[0], cuts[-1] = 0, h                      # top and bottom lines: the picture's own edges
    assert len(cuts) == BANDS + 1, f"expected {BANDS} banners, found {len(cuts) - 1}"
    return [im.crop((0, cuts[i], w, cuts[i + 1])) for i in range(BANDS)]


def main():
    im = Image.open(SRC).convert("RGB")
    os.makedirs(OUT, exist_ok=True)
    for n in os.listdir(OUT):                     # rebuild the whole folder
        os.remove(os.path.join(OUT, n))
    for i, b in enumerate(banners(im)[SKIP:], start=1):
        b.resize((WIDTH, HEIGHT), Image.LANCZOS).save(os.path.join(OUT, f"광고_{i:02d}.jpg"),
                                                  quality=92, optimize=True)
    # assets/ads_basic_v2.txt (committed) is the mark the installer puts in data/ with the
    # ads, so the app never puts deleted ones back (app/ui/customer.py BASIC_MARK)
    for n in sorted(x for x in os.listdir(OUT) if x.endswith(".jpg")):
        p = os.path.join(OUT, n)
        with Image.open(p) as x:
            print(n, x.size, os.path.getsize(p))


if __name__ == "__main__":
    main()
