"""Buttons for the user's own character pictures (settings tab, customer setup).

The pictures go into data/characters; see app/characters.py. The screens show
the new picture after the program is started again (pictures are loaded once)."""
from __future__ import annotations

import os
import sys

from .. import characters
from . import dialogs, filepick, retro


def pick_character(parent) -> bool:
    """Choose 인사 / 축하, then a picture file. Returns True when one was put in."""
    slot = dialogs.choose(parent, "어디에 쓸 그림인가요?",
                          [("hello", "인사 그림 (처음 화면·손님 화면)"), ("cheer", "축하 그림 (판매 완료)")],
                          title="캐릭터 그림 넣기")
    if not slot:
        return False
    path = filepick.ask_open(parent, "캐릭터 그림 고르기", characters.EXTS, "그림",
                             initialdir=filepick._home("Pictures"))
    if not path:
        return False
    try:
        characters.set_picture(slot, path)
    except (OSError, ValueError):
        dialogs.error("그림을 넣지 못했어요. 다른 그림으로 해 보세요.", parent)
        return False
    retro.reset_images()
    dialogs.info(f"{characters.SLOT_TEXT[slot]}을 넣었어요!\n프로그램을 다시 켜면 새 그림이 나와요.", parent)
    return True


def open_folder(parent) -> None:
    """Open data/characters in Explorer (Windows) so pictures can be dropped in."""
    d = characters.folder()
    if sys.platform == "win32":
        try:
            os.startfile(d)          # noqa: S606 - opens the folder in Explorer
            return
        except OSError:
            pass
    dialogs.info(f"캐릭터 그림 폴더:\n{d}\n\n이름이 '인사'로 시작하는 그림은 인사 그림,\n"
                 f"'축하'로 시작하는 그림은 축하 그림이 돼요.", parent)


def reset(parent) -> bool:
    if not characters.pictures():
        dialogs.info("넣은 그림이 없어요. 지금은 전표콩이 나와요.", parent)
        return False
    if not dialogs.yesno("넣은 캐릭터 그림을 모두 지우고 전표콩으로 돌아갈까요?", parent):
        return False
    characters.reset()
    retro.reset_images()
    dialogs.info("전표콩으로 돌아갔어요. 프로그램을 다시 켜면 바뀌어요.", parent)
    return True
