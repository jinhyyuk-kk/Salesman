"""Safe file writing shared by the exporters.

Write to a temp file in the same folder first, then ``os.replace`` it to the
final name, so a crash never leaves a half-written file. A file that is open
in another program (Windows PermissionError) becomes a plain Korean message.
"""
from __future__ import annotations

import os
import tempfile

from .models import UserError

FILE_OPEN_MSG = "그 파일이 다른 프로그램에서 열려 있어요. 닫고 다시 저장해 주세요."


def atomic_write(path: str, write_fn) -> str:
    """``write_fn(tmp_path)`` must create the file at ``tmp_path``."""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        raise UserError("그 폴더에는 저장할 수 없어요. 다른 곳을 골라 주세요.") from None
    ext = os.path.splitext(path)[1]
    fd, tmp = tempfile.mkstemp(prefix=".~saving_", suffix=ext, dir=folder)
    os.close(fd)
    try:
        write_fn(tmp)
        try:
            os.replace(tmp, path)
        except PermissionError:
            raise UserError(FILE_OPEN_MSG) from None
    except PermissionError:
        raise UserError(FILE_OPEN_MSG) from None
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return path
