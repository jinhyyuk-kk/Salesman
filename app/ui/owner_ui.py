""""혹시 오너이신가요?" on the first-run screen: the owner ID and password →
the owner's server checks them and sends the owner data, which is put in
(app/owner.py).

Downloading runs in a background thread (update_ui.run_bg);
the database and the widgets are touched only here, on the main thread."""
from __future__ import annotations

import logging
import os

from .. import owner
from . import dialogs
from .update_ui import run_bg

log = logging.getLogger("salesslip")


def apply_found(conn, menu: dict, ads: dict) -> dict:
    """Put the owner data in: the menu and settings, and the owner's ads in place
    of the example ads (the user's own photos stay)."""
    from . import customer
    from .. import db
    folder = customer.ads_dir()
    try:
        db.make_backup(conn, "before_owner", keep=10)
    except Exception:
        log.exception("backup before owner data failed")
    basic = [os.path.basename(p) for p in customer.basic_ads()]
    return owner.apply(conn, menu, ads, folder, remove_ads=basic)


def ask(parent, conn, status, done) -> None:
    """Ask for the owner ID and password, then download and put the data in.
    status(text, is_error): show progress on the calling screen.
    done(result): called after it was put in (result from owner.apply)."""
    got = dialogs.ask_login(parent, "오너 아이디와 비밀번호를 넣어 주세요.\n(오너 데이터를 인터넷에서 받아 와요)")
    if not got:
        return
    user_id, pw = got
    status("오너 데이터를 받는 중… (조금 걸려요)", False)

    def ok(found):
        menu, ads = found
        try:
            res = apply_found(conn, menu, ads)
        except owner.OwnerError as e:
            status(str(e), True)
            return
        except Exception:
            log.exception("owner data not applied")
            status("오너 데이터를 넣지 못했어요. 다시 해 주세요.", True)
            return
        status("", False)
        done(res)

    def failed(e):
        if isinstance(e, owner.OwnerError):
            status(str(e), True)
        else:
            log.error("owner data failed: %r", e)
            status(owner.FAILED, True)
    run_bg(parent, lambda: owner.fetch(user_id, pw), ok, failed)


def done_text(res: dict) -> str:
    parts = [f"메뉴 {res['products']}개", f"세트 {res['sets']}개"]
    if res["ads"]:
        parts.append(f"광고 사진 {res['ads']}장")
    head = f"'{res['shop']}' " if res.get("shop") else ""
    return f"{head}오너 데이터를 넣었어요! ({', '.join(parts)})"
