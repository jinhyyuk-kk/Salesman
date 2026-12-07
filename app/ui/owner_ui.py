"""[데이터 불러오기]: pick an owner data zip (e.g. 지혜's 22) and put everything
in at once — menu, prices, sets, settings, ad pictures, and the plugins and
skin the file asks for (app/owner.py). No internet.

Reading the file runs in a background thread (update_ui.run_bg);
the database and the widgets are touched only here, on the main thread."""
from __future__ import annotations

import logging
import os

from .. import owner, plugins
from . import dialogs
from .update_ui import run_bg

log = logging.getLogger("salesslip")


def wanted_plugins(menu: dict) -> list[str]:
    got = menu.get("plugins") or []
    return [p for p in plugins.PLUGINS if isinstance(got, list) and p in got]


def wanted_skin(menu: dict) -> str:
    from . import retro
    skin = menu.get("skin")
    return skin if isinstance(skin, str) and skin in retro.SKIN_NAMES else ""


def confirm_text(menu: dict, ads: dict) -> str:
    shop = " ".join(str(menu.get("shop_name") or "").split())[:40]
    parts = [f"메뉴 {len(menu.get('products') or [])}개", f"세트 {len(menu.get('sets') or [])}개"]
    if ads:
        parts.append(f"광고 사진 {len(ads)}장")
    chars, tables = owner.pictures_of(menu)
    if chars:
        parts.append(f"캐릭터 그림 {len(chars)}장")
    if tables:
        parts.append(f"테이블 캐릭터 {len(tables)}개")
    text = (f"{('[' + shop + '] ') if shop else ''}데이터를 넣을까요?\n({', '.join(parts)})\n\n"
            "지금 메뉴는 이 데이터로 바뀌어요.\n(지난 판매 기록은 그대로 남고, 넣기 전에 자동으로 백업해요)")
    want = wanted_plugins(menu)
    if want:
        text += (f"\n\n플러그인도 다운로드해요: {plugins.names(want)}\n"
                 f"[주의] {plugins.WARNING}")
    return text


def apply_found(conn, menu: dict, ads: dict) -> dict:
    """Put the owner data in: the menu and settings, the owner's ads in place
    of the example ads (the user's own photos stay), its plugins and skin."""
    from . import customer, retro
    from .. import db
    folder = customer.ads_dir()
    try:
        db.make_backup(conn, "before_owner", keep=10)
    except Exception:
        log.exception("backup before owner data failed")
    basic = [os.path.basename(p) for p in customer.basic_ads()]
    res = owner.apply(conn, menu, ads, folder, remove_ads=basic)
    try:
        res.update(owner.install_pictures(conn, menu))
        if res["characters"] or res["tables"] or menu.get("characters_default") is True:
            retro.reset_images()
    except OSError:
        log.exception("owner character pictures not put in")
        res.update(characters=0, tables=0)
    res["plugins"] = []
    for pid in wanted_plugins(menu):
        if not plugins.enabled(pid):
            plugins.install(pid)
            res["plugins"].append(pid)
    res["skin"] = ""
    skin = wanted_skin(menu)
    if skin and skin != retro.SKIN:
        retro.save_skin(skin)
        res["skin"] = skin
    return res


def ask_file(parent, conn, status, done) -> None:
    """Pick the zip, check it, ask once, put it all in.
    status(text, is_error): progress on the calling screen.
    done(result): called after it was put in (owner.apply result + plugins, skin)."""
    from . import filepick
    path = filepick.ask_open(parent, "데이터 파일 고르기 (zip)", (".zip",), "데이터 파일")
    if not path:
        return
    status("데이터 파일을 읽는 중…", False)

    def ok(found):
        menu, ads = found
        status("", False)
        if dialogs.message("ask", confirm_text(menu, ads), parent,
                           buttons=(("넣기", "ok"), ("취소", None)), default="ok") != "ok":
            return
        try:
            res = apply_found(conn, menu, ads)
        except owner.OwnerError as e:
            status(str(e), True)
            return
        except Exception:
            log.exception("owner data not applied")
            status("데이터를 넣지 못했어요. 다시 해 주세요.", True)
            return
        done(res)

    def failed(e):
        if isinstance(e, owner.OwnerError):
            status(str(e), True)
        else:
            log.error("owner data file failed: %r", e)
            status(owner.CANT_READ, True)
    run_bg(parent, lambda: owner.load_file(path), ok, failed)


def done_text(res: dict) -> str:
    from . import retro
    parts = [f"메뉴 {res['products']}개", f"세트 {res['sets']}개"]
    if res["ads"]:
        parts.append(f"광고 사진 {res['ads']}장")
    if res.get("characters"):
        parts.append(f"캐릭터 그림 {res['characters']}장")
    if res.get("tables"):
        parts.append(f"테이블 캐릭터 {res['tables']}개")
    head = f"'{res['shop']}' " if res.get("shop") else ""
    text = f"{head}데이터를 넣었어요! ({', '.join(parts)})"
    if res.get("plugins"):
        text += f"\n플러그인: {plugins.names(res['plugins'])}"
    if res.get("skin"):
        text += f"\n'{retro.SKIN_NAMES[res['skin']]}' 스킨은 프로그램을 다시 켜면 보여요."
    return text
