"""A character picture for each table (the user's own pictures).

Pictures live in data/characters/tables (a separate folder, so they never
replace the 인사/축하 pictures). Which picture belongs to which table is kept
in settings ('table_chars', JSON {"3": "file.png"}).

Small PNG thumbnails (made with Pillow) go over the network so the
table-manager laptops show the same pictures without copying any files.
No tkinter here.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil

from . import models, paths

log = logging.getLogger("salesslip")

EXTS = (".png", ".gif", ".jpg", ".jpeg", ".bmp", ".webp")
THUMB = 88                 # px, square, transparent background
_cache: dict = {}          # (path, mtime, size) -> png bytes


def folder() -> str:
    d = os.path.join(paths.data_dir(), "characters", "tables")
    os.makedirs(d, exist_ok=True)
    return d


def library() -> list[str]:
    """File names of every table character, in name order."""
    d = folder()
    return sorted(n for n in os.listdir(d)
                  if n.lower().endswith(EXTS) and os.path.isfile(os.path.join(d, n)))


def add(src: str) -> str:
    """Copy a picture into the library. Returns its file name (made unique)."""
    base, ext = os.path.splitext(os.path.basename(src))
    if ext.lower() not in EXTS:
        raise models.UserError("그림 파일(png, jpg, gif, bmp, webp)만 넣을 수 있어요.")
    name, n = base + ext.lower(), 2
    while os.path.exists(os.path.join(folder(), name)):
        name = f"{base} ({n}){ext.lower()}"
        n += 1
    shutil.copyfile(src, os.path.join(folder(), name))
    return name


def remove(conn, name: str) -> None:
    """Take a picture out of the library (tables that used it get none)."""
    p = os.path.join(folder(), os.path.basename(name))
    if os.path.isfile(p):
        os.remove(p)
    chosen = _load(conn)
    chosen = {k: v for k, v in chosen.items() if v != name}
    models.set_setting(conn, "table_chars", json.dumps(chosen, ensure_ascii=False))


def _load(conn) -> dict:
    try:
        d = json.loads(models.get_setting(conn, "table_chars", "{}") or "{}")
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except ValueError:
        return {}


def assigned(conn) -> dict[int, str]:
    """{table no: file name} for pictures that still exist."""
    have = set(library())
    out = {}
    for k, v in _load(conn).items():
        if k.isdigit() and v in have:
            out[int(k)] = v
    return out


def assign(conn, no: int, name: str | None) -> None:
    d = _load(conn)
    if name:
        d[str(int(no))] = os.path.basename(name)
    else:
        d.pop(str(int(no)), None)
    models.set_setting(conn, "table_chars", json.dumps(d, ensure_ascii=False))


def thumb_png(name: str, size: int = THUMB) -> bytes | None:
    """A small square PNG of a library picture, or None if it cannot be read."""
    p = os.path.join(folder(), os.path.basename(name))
    try:
        key = (p, os.path.getmtime(p), size)
    except OSError:
        return None
    if key in _cache:
        return _cache[key]
    try:
        from PIL import Image
        with Image.open(p) as im:
            im = im.convert("RGBA")
            im.thumbnail((size, size), Image.LANCZOS)
            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
        buf = io.BytesIO()
        canvas.save(buf, "PNG", optimize=True)
        data = buf.getvalue()
    except Exception:
        log.warning("table character not readable: %s", os.path.basename(p))
        data = None
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = data
    return data


def pic_id(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:12]


def wire_pics(conn) -> tuple[dict[int, str], dict[str, bytes]]:
    """({table no: picture id}, {picture id: png bytes}) for the network."""
    ids, pics = {}, {}
    for no, name in assigned(conn).items():
        data = thumb_png(name)
        if data:
            pid = pic_id(data)
            ids[no] = pid
            pics[pid] = data
    return ids, pics
