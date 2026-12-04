"""Check screenshots are not blank, and optionally print them (JPEG, base64)
between markers so they can be read back from a CI log.

    python tools/check_shots.py screenshots [--dump]
"""
from __future__ import annotations

import base64
import io
import os
import sys

from PIL import Image


def stats(path):
    im = Image.open(path).convert("RGB")
    small = im.resize((max(1, im.width // 4), max(1, im.height // 4)))
    colors = small.getcolors(maxcolors=1_000_000) or []
    top = max(c for c, _ in colors) if colors else 0
    total = small.width * small.height
    return im, len(colors), top / total


def main():
    folder = sys.argv[1]
    dump = "--dump" in sys.argv
    bad = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".png"):
            continue
        im, n_colors, dominant = stats(os.path.join(folder, name))
        # a failed capture is one flat colour; full-screen notices are ~90% background
        ok = n_colors >= 20 and dominant < 0.97
        print(f"{name}: {im.width}x{im.height} colours={n_colors} dominant={dominant:.0%} {'OK' if ok else 'BLANK?'}")
        if not ok:
            bad.append(name)
        if dump:
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            print(f"-----BEGIN {name}-----")
            data = base64.b64encode(buf.getvalue()).decode()
            for i in range(0, len(data), 1000):
                print(data[i:i + 1000])
            print(f"-----END {name}-----")
    if bad:
        print("blank or near-uniform screenshots:", ", ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
