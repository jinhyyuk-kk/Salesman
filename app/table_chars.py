"""A character picture for each table (the user's own pictures).

Pictures live in data/characters/tables (a separate folder, so they never
replace the 인사/축하 pictures). Which picture belongs to which table is kept
in settings ('table_chars', JSON {"3": "file.png"}). At most MAX pictures;
each can have a short name ('table_char_names', JSON {"file.png": "토끼"}).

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
MAX = 15                   # pictures in the library
NAME_MAX = 10              # characters in a picture's name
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


def room() -> int:
    """How many more pictures fit in the library."""
    return max(0, MAX - len(library()))


def add(src: str) -> str:
    """Copy a picture into the library. Returns its file name (made unique)."""
    base, ext = os.path.splitext(os.path.basename(src))
    if ext.lower() not in EXTS:
        raise models.UserError("그림 파일(png, jpg, gif, bmp, webp)만 넣을 수 있어요.")
    if room() <= 0:
        raise models.UserError(f"캐릭터는 {MAX}개까지 넣을 수 있어요.\n안 쓰는 그림을 빼고 넣어 주세요.")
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
    named = _load(conn, "table_char_names")
    if named.pop(os.path.basename(name), None) is not None:
        models.set_setting(conn, "table_char_names", json.dumps(named, ensure_ascii=False))


def _load(conn, key: str = "table_chars") -> dict:
    try:
        d = json.loads(models.get_setting(conn, key, "{}") or "{}")
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except ValueError:
        return {}


def name_of(conn, file: str) -> str:
    """The name the user gave a picture, else its file name without the ending."""
    return _load(conn, "table_char_names").get(file) or os.path.splitext(file)[0]


def rename(conn, file: str, name: str) -> str:
    """Give a picture a name (spaces trimmed, at most NAME_MAX characters).
    An empty name goes back to the file name. Returns the name now shown."""
    file = os.path.basename(file)
    if file not in library():
        raise models.UserError("그 그림을 찾을 수 없어요.")
    name = " ".join((name or "").split())
    if len(name) > NAME_MAX:
        raise models.UserError(f"이름은 {NAME_MAX}글자까지 쓸 수 있어요.")
    d = _load(conn, "table_char_names")
    if name:
        d[file] = name
    else:
        d.pop(file, None)
    models.set_setting(conn, "table_char_names", json.dumps(d, ensure_ascii=False))
    return name_of(conn, file)


def wire_names(conn) -> dict[int, str]:
    """{table no: character name} for tables that have a picture."""
    return {no: name_of(conn, f) for no, f in assigned(conn).items()}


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
