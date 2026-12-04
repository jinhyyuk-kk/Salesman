"""Make the kitchen's order sound (a soft two-tone "ding-dong" chime) with the
standard library only, so it can be shipped without any sound file license.

    python tools/make_sound.py      ->  assets/sounds/order.wav (22,050 Hz, mono, 16-bit)
"""
from __future__ import annotations

import math
import os
import struct
import wave

RATE = 22050
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tone(freq: float, secs: float, vol: float = 0.55) -> list[float]:
    n = int(RATE * secs)
    out = []
    for i in range(n):
        t = i / RATE
        env = math.exp(-3.2 * t) * min(1.0, t / 0.01)       # quick attack, bell-like fade
        s = math.sin(2 * math.pi * freq * t) + 0.35 * math.sin(2 * math.pi * freq * 2 * t)
        out.append(vol * env * s / 1.35)
    return out


def chime() -> list[float]:
    ding = tone(1046.5, 0.55)      # C6
    dong = tone(784.0, 0.9)        # G5
    gap = [0.0] * int(RATE * 0.04)
    return ding + gap + dong + ding + gap + dong


def write(path: str, samples) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32000)) for s in samples))


def main():
    d = os.path.join(ROOT, "assets", "sounds")
    os.makedirs(d, exist_ok=True)
    write(os.path.join(d, "order.wav"), chime())
    print("sound written to", d)


if __name__ == "__main__":
    main()
