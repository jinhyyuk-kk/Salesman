"""Character pictures the user puts in (instead of the built-in mascot 전표콩).

Folder: data/characters next to the exe. Two places use a character:
    인사 (hello)  — login, customer welcome, message boxes, empty product screen
    축하 (cheer)  — sale-done notice and the customer '결제 끝' page
A file whose name starts with 인사/hello or 축하/cheer is used for that place.
If the folder has only other pictures, the first one is used for both.
No pictures -> the built-in 전표콩. Pure Python (no tkinter).
"""
from __future__ import annotations

import os
import shutil

from . import paths

EXTS = (".png", ".gif", ".jpg", ".jpeg", ".bmp", ".webp")
SLOTS = {"hello": ("인사", "hello"), "cheer": ("축하", "cheer")}
SLOT_TEXT = {"hello": "인사 그림", "cheer": "축하 그림"}
# built-in picture -> place
BUILTIN_SLOT = {"mascot.png": "hello", "mascot_small.png": "hello", "mascot_cheer.png": "cheer"}


def folder() -> str:
    d = os.path.join(paths.data_dir(), "characters")
    os.makedirs(d, exist_ok=True)
    return d


def pictures() -> list[str]:
    d = folder()
    return sorted(os.path.join(d, n) for n in os.listdir(d)
                  if n.lower().endswith(EXTS) and os.path.isfile(os.path.join(d, n)))


def _slot_of(path: str) -> str | None:
    stem = os.path.splitext(os.path.basename(path))[0].strip().lower()
    for slot, names in SLOTS.items():
        if any(stem.startswith(n) for n in names):
            return slot
    return None


def find(slot: str) -> str | None:
    """The user's picture for 'hello' or 'cheer', or None (use the built-in one)."""
    pics = pictures()
    for p in pics:
        if _slot_of(p) == slot:
            return p
    others = [p for p in pics if _slot_of(p) is None]
    if others:
        return others[0]
    # only the other place has a picture: use it here too
    return pics[0] if pics else None


def set_picture(slot: str, src: str) -> str:
    """Copy ``src`` in as the picture for ``slot`` (replaces the old one). Returns the new path."""
    ext = os.path.splitext(src)[1].lower()
    if ext not in EXTS:
        raise ValueError(ext)
    for p in pictures():
        if _slot_of(p) == slot:
            os.remove(p)
    dst = os.path.join(folder(), SLOTS[slot][0] + ext)
    shutil.copyfile(src, dst)
    return dst


def reset() -> int:
    """Remove every user picture (back to 전표콩). Returns how many were removed."""
    n = 0
    for p in pictures():
        os.remove(p)
        n += 1
    return n


def summary() -> str:
    parts = []
    for slot in SLOTS:
        p = find(slot)
        parts.append(f"{SLOT_TEXT[slot]}: {os.path.basename(p) if p else '전표콩 (기본)'}")
    return " · ".join(parts)
