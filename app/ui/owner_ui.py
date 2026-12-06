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
    _get(parent, conn, status, done, lambda: owner.fetch(user_id, pw))


def ask_code(parent, conn, status, done) -> None:
    """The 6-digit code from the 코드 받기 site (touch keys) → download and put in.
    Same status/done as ask()."""
    code = code_dialog(parent)
    if not code:
        return
    _get(parent, conn, status, done, lambda: owner.fetch_code(code))


def code_dialog(parent):
    """A window with 6 big digit boxes and number keys. Returns the code or None."""
    import tkinter as tk
    from . import retro
    from .touchpad import TouchPad
    d = dialogs._Modal(parent, "코드로 받기")
    retro.label(d, "코드 받기 사이트에 나온 6자리 코드를 넣어 주세요.", font="bold", bg=retro.PANEL,
                justify="left").pack(padx=16, pady=(14, 2), anchor="w")
    retro.label(d, "넣으면 그 가게의 메뉴·가격·광고를 이어받아요. (받을 때만 인터넷을 써요)", font="small",
                fg=retro.GREY_TEXT, bg=retro.PANEL, justify="left").pack(padx=16, anchor="w")
    var = tk.StringVar()
    e = retro.entry(d, width=8, var=var, font="total", justify="center")
    e.pack(padx=16, pady=(10, 2))
    d.entry = e

    def only_digits(*_):
        v = "".join(ch for ch in var.get() if ch.isdigit())[:6]
        if v != var.get():
            var.set(v)
            e.icursor("end")
    var.trace_add("write", only_digits)
    msg = retro.label(d, "", font="bold", fg=retro.ERROR_FG, bg=retro.PANEL)
    msg.pack()

    def ok(_=None):
        code = owner.clean_code(var.get())
        if not code:
            msg.configure(text="숫자 6자리를 넣어 주세요.")
            e.focus_set()
            return
        d.result = code
        d.destroy()
    pad = TouchPad(d, on_enter=ok, enter_text="받기", letters=False)
    pad.pack(padx=16, pady=(4, 0))
    pad.attach(e)
    d.pad = pad
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(8, 12))
    retro.button(row, "취소", d.cancel, width=8).pack(side="left", padx=6)
    e.bind("<Return>", ok)
    d.first_focus = e
    return d.run()


def _get(parent, conn, status, done, job) -> None:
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
    run_bg(parent, job, ok, failed)


def done_text(res: dict) -> str:
    parts = [f"메뉴 {res['products']}개", f"세트 {res['sets']}개"]
    if res["ads"]:
        parts.append(f"광고 사진 {res['ads']}장")
    head = f"'{res['shop']}' " if res.get("shop") else ""
    return f"{head}오너 데이터를 넣었어요! ({', '.join(parts)})"
