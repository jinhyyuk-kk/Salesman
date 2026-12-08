"""Table numbers 1~8 on a floor plan: the cashier's [F7 테이블] window and the
table laptops (up to two: one for the staff who clear tables, one for the
kitchen).

Floor plan (from the booth drawing): kitchen and break area on the left,
the counter at the top, entrance top right, exit bottom right, tables in
four columns — 1/2, 3/4, 5/6, 7/8 — with columns 3/4 and 7/8 a little higher.

A tile shows its number, "사용 중" (pink) or "비어 있음" (green), the table's
character picture (the user's own picture) and what was ordered. Tapping a
busy tile asks "손님이 가셨나요?" and makes it free again; the cashier gives
it to a later guest (rotation).

The kitchen laptop also pops up every new order big on the screen with a
chime; it closes after 10 seconds or when tapped.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import tkinter as tk

from .. import link as link_mod, paths
from . import dialogs, retro

log = logging.getLogger("salesslip")

# table colours come from the skin: retro.BUSY_BG / retro.FREE_BG / retro.WAIT_BG / retro.PLACE_BG / retro.ALERT_BG
ALERT_SECS = 10

# relative positions (x, y, w, h) on the floor plan
TILE_W, TILE_H = 0.15, 0.34
_COL_X = [0.22 + 0.165 * c for c in range(4)]
_TOP, _STAGGER, _GAP = 0.19, 0.08, 0.04


def tile_place(no: int) -> tuple[float, float, float, float]:
    """Where table ``no`` (1..8) sits: columns 1/2, 3/4, 5/6, 7/8; even columns higher."""
    col, row = divmod(no - 1, 2)
    y = _TOP + (0 if col % 2 else _STAGGER) + row * (TILE_H + _GAP)
    return _COL_X[col], y, TILE_W, TILE_H


PLACES = (("주방", 0.01, 0.02, 0.18, 0.55), ("휴식 공간", 0.01, 0.60, 0.18, 0.37),
          ("계산대", 0.55, 0.02, 0.17, 0.13), ("입구", 0.90, 0.02, 0.09, 0.13),
          ("출구", 0.90, 0.80, 0.09, 0.17))


def _items(rows):
    out = []
    for r in rows or ():
        if isinstance(r, list) and len(r) >= 3:
            try:
                out.append([str(r[0]), int(r[1] or 0), str(r[2] or "")])
            except (TypeError, ValueError):
                continue
    return out


def from_wire(rows) -> list[dict]:
    """[[no, busy, order, 'HH:MM', slip, pic, items, name], ...] -> list of dicts
    (older, shorter rows still work)."""
    out = []
    for r in rows or ():
        try:
            out.append({"no": int(r[0]), "busy": bool(r[1]), "order": int(r[2] or 0),
                        "since": str(r[3] or ""), "slip": str(r[4] or "") if len(r) > 4 else "",
                        "pic": str(r[5] or "") if len(r) > 5 else "",
                        "items": _items(r[6]) if len(r) > 6 else [],
                        "name": str(r[7] or "")[:12] if len(r) > 7 else ""})
        except (TypeError, ValueError, IndexError):
            continue
    return out


def items_text(items, lines: int = 4, parts: bool = True) -> str:
    """'떡볶이 세트 ×1\\n · 떡볶이, 콜라\\n사이다 ×2' (at most ``lines`` lines)."""
    out = []
    for name, qty, sub in items:
        out.append(f"{name} ×{qty}" if qty else name)
        if parts and sub:
            out.append(f" · {sub}")
    if len(out) > lines:
        out = out[:lines - 1] + ["…"]
    return "\n".join(out)


def ask_tap(parent, t: dict) -> str | None:
    """Confirm a tap on a tile. Returns 'free', 'busy' or None."""
    if t["busy"]:
        if dialogs.yesno(f"{t['no']}번 테이블 손님이 가셨나요?\n'비어 있음'으로 바꿀까요?", parent):
            return "free"
    elif dialogs.yesno(f"{t['no']}번 테이블을 '사용 중'으로 바꿀까요?\n(새로 판매하지 않고 손님이 앉았을 때)", parent):
        return "busy"
    return None


CHANGED_MEANTIME = ("{no}번 테이블은 그 사이에 바뀌었어요. (다른 곳에서 비웠거나 새 손님이 앉았어요)\n"
                    "화면을 다시 보고 한 번 더 해 주세요.")


def apply_tap(parent, conn, t: dict, want: str) -> bool:
    """Do what ask_tap chose, but only on the guest the screen showed: a screen
    that is a moment old never frees a table a new guest just got."""
    from .. import tables
    if want == "free":
        done = tables.free(conn, t["no"], t.get("slip", ""))
    elif want == "busy":
        done = tables.mark_busy(conn, t["no"])
    else:
        return False
    if not done:
        dialogs.info(CHANGED_MEANTIME.format(no=t["no"]), parent)
    return done


class PicCache:
    """Picture id -> tk.PhotoImage (PNG data read by Tk itself, no Pillow needed)."""

    def __init__(self, get_bytes):
        self.get_bytes = get_bytes
        self._img: dict[str, tk.PhotoImage] = {}

    def get(self, pid: str, small: bool = False):
        """The picture, or half size (``small``) for a busy table that also lists its order."""
        if not pid:
            return None
        if small:
            full = self.get(pid)
            if full is None:
                return None
            key = pid + "/2"
            if key not in self._img:
                self._img[key] = full.subsample(2, 2)
            return self._img[key]
        if pid not in self._img:
            data = self.get_bytes(pid)
            if not data:
                return None
            try:
                self._img[pid] = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"))
            except tk.TclError:
                return None
            if len(self._img) > 60:
                self._img = {pid: self._img[pid]}
        return self._img[pid]


class FloorBoard(tk.Frame):
    """The floor plan with 8 table tiles. ``on_tap(table_dict)`` is called on a tap."""

    def __init__(self, parent, on_tap, pics: PicCache | None = None, big: bool = False, bg=None, **kw):
        bg = bg or retro.PANEL
        super().__init__(parent, bg=bg, **kw)
        self.on_tap = on_tap
        self.pics = pics
        self.big = big
        self.tiles: dict[int, dict] = {}
        self.data: dict[int, dict] = {}
        self._shown = None
        for text, x, y, w, h in PLACES:
            box = tk.Label(self, text=text, bg=retro.PLACE_BG, fg=retro.GREY_TEXT,
                           font=retro.F["c_label" if big else "bold"], highlightthickness=1,
                           highlightbackground=retro.BORDER)
            box.place(relx=x, rely=y, relwidth=w, relheight=h)
        for no in range(1, 9):
            self._tile(no)

    def _tile(self, no: int):
        f_no, f_state, f_items = ("c_mid", "c_label", "normal") if self.big else ("big", "bold", "small")
        tile = tk.Frame(self, bg=retro.FREE_BG, highlightthickness=2, highlightbackground=retro.OUTLINE,
                        cursor="hand2")
        x, y, w, h = tile_place(no)
        tile.place(relx=x, rely=y, relwidth=w, relheight=h)
        head = tk.Frame(tile, bg=retro.FREE_BG)
        head.pack(fill="x", padx=4, pady=(2, 0))
        n = tk.Label(head, text=f"{no}번", bg=retro.FREE_BG, fg=retro.BLACK, font=retro.F[f_no])
        n.pack(side="left")
        s = tk.Label(head, text="", bg=retro.FREE_BG, fg=retro.BLACK, font=retro.F[f_state])
        s.pack(side="right")
        pic = tk.Label(tile, bg=retro.FREE_BG, bd=0)
        cname = tk.Label(tile, text="", bg=retro.FREE_BG, fg=retro.GREY_TEXT, font=retro.F[f_state])
        items = tk.Label(tile, text="", bg=retro.FREE_BG, fg=retro.BLACK, font=retro.F[f_items],
                         justify="left", anchor="nw")
        items.pack(side="bottom", fill="x", padx=5, pady=(0, 3))
        tile.bind("<Configure>", lambda e, lb=items: lb.configure(wraplength=max(40, e.width - 12)))
        parts = {"tile": tile, "head": head, "no": n, "state": s, "pic": pic, "name": cname,
                 "items": items}
        for wdg in parts.values():
            wdg.bind("<Button-1>", lambda e, k=no: self._tap(k))
        self.tiles[no] = parts
        return parts

    def _tap(self, no):
        t = self.data.get(no)
        if t is not None:
            self.on_tap(dict(t))

    def show(self, tables: list[dict], pending: dict | None = None) -> None:
        pending = pending or {}
        imgs = {t["no"]: (self.pics.get(t.get("pic", ""), small=bool(t["busy"] and t.get("items")))
                          if self.pics else None) for t in tables}
        key = json.dumps([tables, sorted(pending.items()), sorted(k for k, v in imgs.items() if v)],
                         ensure_ascii=False)
        if key == self._shown:
            return
        self._shown = key
        for t in tables:
            no = t["no"]
            if no not in self.tiles:
                continue
            self.data[no] = t
            p = self.tiles[no]
            want = pending.get(no)
            if want:
                bg, state, fg = retro.WAIT_BG, ("비우는 중…" if want == "free" else "바꾸는 중…"), retro.BLACK
            elif t["busy"]:
                bg, state, fg = retro.BUSY_BG, "사용 중", retro.ERROR_FG
            else:
                bg, state, fg = retro.FREE_BG, "비어 있음", retro.PRIMARY
            if t["busy"]:
                head = []
                if t.get("since"):
                    head.append(f"{t['since']}부터")
                if t.get("order"):
                    head.append(f"주문 {t['order']:02d}")
                lines = 5 if self.big else 3
                body = items_text(t.get("items") or [], lines - (1 if head else 0), parts=self.big)
                text = "\n".join(x for x in (" · ".join(head), body) if x) or "손님 있음"
            else:
                text = ""
            for k in ("tile", "head", "no", "state", "pic", "name", "items"):
                p[k].configure(bg=bg)
            p["tile"].configure(highlightbackground=retro.darker(bg, 0.8))
            p["state"].configure(text=state, fg=fg)
            p["items"].configure(text=text, fg=retro.BLACK if t["busy"] else retro.GREY_TEXT)
            img = imgs.get(no)
            if img is not None:
                p["pic"].configure(image=img)
                p["pic"].image = img
                if not p["pic"].winfo_manager():
                    p["pic"].pack(side="top", before=p["items"], pady=(0, 2))
            elif p["pic"].winfo_manager():
                p["pic"].pack_forget()
            # the character's name under its picture (busy tiles need the room for the order)
            cname = t.get("name", "") if img is not None and not t["busy"] else ""
            p["name"].configure(text=cname)
            if cname and not p["name"].winfo_manager():
                p["name"].pack(side="top", after=p["pic"])
            elif not cname and p["name"].winfo_manager():
                p["name"].pack_forget()


# ------------------------------------------------- cashier: F7 테이블 window

class TablesDialog(dialogs._Modal):
    """The cashier's floor plan. [캐릭터 정하기] switches taps to choosing pictures."""

    def __init__(self, app, char_mode: bool = False):
        super().__init__(app.root, "테이블")
        self.app = app
        self.char_mode = char_mode
        self._pics: dict[str, bytes] = {}
        head = tk.Frame(self, bg=retro.PANEL)
        head.pack(fill="x", padx=14, pady=(10, 0))
        self.count_lbl = retro.label(head, "", font="big")
        self.count_lbl.pack(side="left")
        self.char_btn = retro.button(head, "캐릭터 정하기", self.toggle_char, bg=retro.SELECT)
        self.char_btn.pack(side="right")
        self.hint = retro.label(self, "", font="small", fg=retro.GREY_TEXT)
        self.hint.pack(anchor="w", padx=14)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(960, max(700, sw - 60))
        h = max(380, min(int(w * 0.56), sh - 270))      # 닫기 stays on a 768-pixel-high screen
        self.board = FloorBoard(self, self.tap, PicCache(self._pics.get), width=w, height=h)
        self.board.pack(padx=8, pady=6)
        row = tk.Frame(self, bg=retro.PANEL)
        row.pack(pady=(0, 12))
        retro.button(row, "닫기", self.cancel, width=8, font="button", pady=10).pack()
        self.refresh()

    def toggle_char(self):
        self.char_mode = not self.char_mode
        self.refresh()

    def refresh(self):
        from .. import table_chars, tables
        ids, pics = table_chars.wire_pics(self.app.conn)
        self._pics.clear()
        self._pics.update(pics)
        st = from_wire(tables.wire(self.app.conn, ids, table_chars.wire_names(self.app.conn)))
        self.board.show(st)
        free = sum(1 for t in st if not t["busy"])
        self.count_lbl.configure(text=f"빈 테이블 {free} / {len(st)}",
                                 fg=retro.ERROR_FG if free == 0 else retro.PRIMARY)
        retro.mark(self.char_btn, self.char_mode, retro.SELECT)
        self.hint.configure(text="캐릭터를 바꿀 테이블을 눌러 주세요. (다 하면 [캐릭터 정하기]를 한 번 더)"
                            if self.char_mode else
                            "손님이 가면 그 테이블을 눌러 '비어 있음'으로 바꿔 주세요. 다음 손님에게 다시 배정돼요.")

    def tap(self, t):
        from .. import table_chars
        if self.char_mode:
            name = CharacterPicker(self, self.app.conn, t["no"]).run()
            if name is not None:
                table_chars.assign(self.app.conn, t["no"], name or None)
                self.app.tables_changed()
            return
        want = ask_tap(self, t)
        if want:
            apply_tap(self, self.app.conn, t, want)
            self.app.tables_changed()

    def cancel(self):
        self.app.tables_dialog = None
        super().cancel()


class CharacterPicker(dialogs._Modal):
    """Choose the picture for one table from the character library (at most
    15 pictures, all on one page), add new pictures, name them, or take one
    out. Returns the file name, '' (no picture) or None."""
    COLS, ROWS = 5, 3

    def __init__(self, parent, conn, no: int):
        super().__init__(parent, f"{no}번 테이블 캐릭터")
        self.conn = conn
        self.no = no
        self.page = 0
        self._imgs = PicCache(self._thumb)
        top = tk.Frame(self, bg=retro.PANEL)
        top.pack(fill="x", padx=14, pady=(10, 4))
        retro.label(top, f"{no}번 테이블에 쓸 그림을 골라 주세요.", font="big").pack(side="left")
        self.add_btn = retro.button(top, "새 그림 넣기", self.add, bg=retro.OK_BG)
        self.add_btn.pack(side="right", padx=2)
        retro.button(top, "그림 없이", lambda: self.choose(""), bg=retro.BTN).pack(side="right", padx=2)
        self.grid_box = tk.Frame(self, bg=retro.PANEL)
        self.grid_box.pack(padx=12, pady=4)
        nav = tk.Frame(self, bg=retro.PANEL)
        nav.pack(fill="x", padx=14, pady=(0, 12))
        self.prev_btn = retro.button(nav, "◀ 앞 쪽", lambda: self.turn(-1))
        self.prev_btn.pack(side="left")
        self.page_lbl = retro.label(nav, "", font="small", fg=retro.GREY_TEXT)
        self.page_lbl.pack(side="left", padx=10)
        self.next_btn = retro.button(nav, "다음 쪽 ▶", lambda: self.turn(1))
        self.next_btn.pack(side="left")
        retro.label(nav, "그림은 data\\characters\\tables 폴더에 저장돼요.", font="small",
                    fg=retro.GREY_TEXT).pack(side="right")
        self.render()

    def _thumb(self, name):
        from .. import table_chars
        return table_chars.thumb_png(name)

    def render(self):
        from .. import table_chars
        for w in self.grid_box.winfo_children():
            w.destroy()
        names = table_chars.library()
        current = table_chars.assigned(self.conn).get(self.no)
        per = self.COLS * self.ROWS
        pages = max(1, (len(names) + per - 1) // per)
        self.page = min(self.page, pages - 1)
        shown = names[self.page * per:(self.page + 1) * per]
        if not shown:
            retro.label(self.grid_box, "아직 넣은 그림이 없어요.\n[새 그림 넣기]로 내 그림을 넣어 주세요.",
                        font="button", fg=retro.GREY_TEXT, justify="center").pack(padx=40, pady=40)
        for i, name in enumerate(shown):
            r, c = divmod(i, self.COLS)
            cell = tk.Frame(self.grid_box, bg=retro.SELECT if name == current else retro.PANEL,
                            highlightthickness=1, highlightbackground=retro.BORDER)
            cell.grid(row=r, column=c, padx=4, pady=4)
            img = self._imgs.get(name)
            b = tk.Button(cell, image=img, text="" if img else "그림 오류", compound="center",
                          width=88, height=88, relief="flat", bd=0, cursor="hand2", bg=cell.cget("bg"),
                          activebackground=retro.SELECT, command=lambda n=name: self.choose(n))
            b.image = img
            b.pack(padx=4, pady=(4, 0))
            short = table_chars.name_of(self.conn, name)
            tk.Label(cell, text=short[:8] + ("…" if len(short) > 8 else ""), bg=cell.cget("bg"),
                     fg=retro.BLACK, font=retro.F["bold"]).pack()
            btns = tk.Frame(cell, bg=cell.cget("bg"))
            btns.pack(fill="x", padx=4, pady=(0, 4))
            retro.button(btns, "이름", lambda n=name: self.rename(n), font="small", pady=2,
                         bg=retro.WHITE).pack(side="left", fill="x", expand=True)
            retro.button(btns, "빼기", lambda n=name: self.remove(n), font="small", pady=2).pack(
                side="left", fill="x", expand=True, padx=(2, 0))
        self.page_lbl.configure(text=f"그림 {len(names)} / {table_chars.MAX}개"
                                     + (f"  ({self.page + 1} / {pages} 쪽)" if pages > 1 else ""))
        self.add_btn.configure(state="normal" if len(names) < table_chars.MAX else "disabled")
        self.prev_btn.configure(state="normal" if self.page > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.page < pages - 1 else "disabled")
        for b in (self.prev_btn, self.next_btn):      # 15 pictures fit on one page
            if pages > 1 and not b.winfo_manager():
                if b is self.prev_btn:
                    b.pack(side="left", before=self.page_lbl)
                else:
                    b.pack(side="left", after=self.page_lbl)
            elif pages <= 1 and b.winfo_manager():
                b.pack_forget()

    def turn(self, step):
        self.page += step
        self.render()

    def add(self):
        from . import filepick
        from .. import models, table_chars
        files = filepick.ask_open(self, "캐릭터 그림 고르기 (여러 장 골라도 돼요)", table_chars.EXTS, "그림",
                                  initialdir=filepick._home("Pictures"), multiple=True)
        files = list(files or ())
        added, left_out = 0, max(0, len(files) - table_chars.room())
        for f in files[:table_chars.room()]:
            try:
                table_chars.add(f)
                added += 1
            except (OSError, models.UserError):
                log.warning("table character not added: %s", os.path.basename(f))
        if added:
            self.page = 10 ** 6         # last page shows the new pictures
            self.render()
        if left_out:
            dialogs.warn(f"캐릭터는 {table_chars.MAX}개까지 넣을 수 있어요.\n"
                         f"{left_out}장은 넣지 못했어요. 안 쓰는 그림을 빼고 다시 넣어 주세요.", self)

    def rename(self, name):
        from .. import models, table_chars
        new = dialogs.ask_text(self, f"이 캐릭터의 이름을 써 주세요. ({table_chars.NAME_MAX}글자까지)\n"
                                     "비워 두면 파일 이름으로 보여요.",
                               initial=table_chars.name_of(self.conn, name), title="캐릭터 이름")
        if new is None:
            return
        try:
            table_chars.rename(self.conn, name, new)
        except models.UserError as e:
            dialogs.warn(str(e), self)
            return
        self.render()

    def remove(self, name):
        from .. import table_chars
        if dialogs.yesno(f"'{table_chars.name_of(self.conn, name)}' 그림을 뺄까요?\n이 그림을 쓰던 테이블은 그림이 없어져요.",
                         self):
            table_chars.remove(self.conn, name)
            self.render()

    def choose(self, name):
        self.result = name
        self.destroy()


# -------------------------------------------------- table laptops

def _settings_path() -> str:
    return os.path.join(paths.data_dir(), "table_manager.json")


def load_settings() -> dict:
    try:
        with open(_settings_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**kw) -> None:
    d = load_settings()
    d.update(kw)
    try:
        with open(_settings_path(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except OSError:
        log.warning("table manager settings not saved")


KITCHEN_HINT_ON = "새 주문이 오면 소리와 함께 크게 보여요. 재료가 모자라면 [재고 알림]을 눌러 주세요."
KITCHEN_HINT_OFF = ("재료가 모자라면 [재고 알림]을 눌러 주세요. "
                    "(새 주문 알림은 계산대에서 '주방 주문 알림' 플러그인을 받으면 켜져요)")


class ManagerScreen:
    """Full window on a table laptop: the floor plan, updated from the cashier.
    role 'kitchen' also pops up each new order with a chime."""

    def __init__(self, win, link, on_quit=None, role: str = "table", sound=None):
        self.win = win
        self.link = link
        self.on_quit = on_quit
        self.role = "kitchen" if role == "kitchen" else "table"
        self.sound = sound
        self.closed = False
        self._seen: set | None = None      # order slips already shown (kitchen)
        self.alerts: list = []             # orders waiting to pop up
        self.alert_box = None
        self._alert_left = 0
        self._alert_job = None
        self.frame = tk.Frame(win, bg=retro.BG)
        self.frame.pack(fill="both", expand=True)
        bar = tk.Frame(self.frame, bg=retro.HEAD_BG)
        bar.pack(side="top", fill="x")
        title = "주방" if self.role == "kitchen" else "테이블 관리"
        tk.Label(bar, text=title, bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["c_mid"],
                 padx=14, pady=8).pack(side="left")
        keys = [("끝내기", self.quit), ("전체 화면 F11", self.toggle_full)]
        if self.role == "kitchen" and hasattr(link, "send_stock"):
            keys.append(("재고 알림", self.open_stock))
        for text, fn in keys:
            tk.Button(bar, text=text, command=fn, bg=retro.HEAD_BTN, fg=retro.HEAD_BTN_FG,
                      activebackground=retro.darker(retro.HEAD_BTN, 0.8), activeforeground=retro.HEAD_BTN_FG,
                      relief="flat", bd=0, font=retro.F["bold"], padx=14, pady=8,
                      cursor="hand2").pack(side="right", padx=3, pady=6)
        self.status_lbl = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["bold"])
        self.status_lbl.pack(side="right", padx=10)
        retro.head_line(self.frame, side="top")
        head = tk.Frame(self.frame, bg=retro.BG)
        head.pack(fill="x", padx=14, pady=(8, 0))
        self.count_lbl = tk.Label(head, text="", bg=retro.BG, fg=retro.PRIMARY, font=retro.F["c_big"])
        self.count_lbl.pack(side="left")
        hint = (KITCHEN_HINT_ON if self.role == "kitchen"
                else "손님이 가면 그 테이블을 눌러 '비어 있음'으로 바꿔 주세요.")
        self.hint_lbl = tk.Label(head, text=hint, bg=retro.BG, fg=retro.GREY_TEXT, font=retro.F["normal"])
        self.hint_lbl.pack(side="left", padx=14)
        self.stock_lbl = tk.Label(self.frame, text="", bg=retro.BG, fg=retro.ERROR_FG, font=retro.F["bold"],
                                  anchor="w")
        if self.role == "kitchen":
            self.stock_lbl.pack(fill="x", padx=16)
        self.board = FloorBoard(self.frame, self.tap, PicCache(self.link.picture), big=True, bg=retro.BG)
        self.board.pack(fill="both", expand=True, padx=8, pady=8)
        w = win.winfo_toplevel()
        w.bind("<F11>", lambda e: self.toggle_full())
        w.bind("<Escape>", lambda e: self.set_full(False))
        for seq in ("<Control-q>", "<Control-Q>"):
            w.bind(seq, lambda e: self.quit())
        self.board.show([{"no": n, "busy": False, "order": 0, "since": "", "slip": "", "pic": "", "items": []}
                         for n in range(1, 9)])
        self._poll()

    # ------------------------------------------------------------ tables
    def tap(self, t):
        if not self.link.connected():
            dialogs.warn("계산대와 연결이 안 됐어요.\n와이파이와 연결 번호를 확인해 주세요.", self.win)
            return
        want = ask_tap(self.win, t)
        if want:
            self.link.request(t["no"], want, t.get("slip", ""))
            self._render()

    def _render(self):
        got = self.link.latest()
        connected = self.link.connected()
        if got is None:
            self.status_lbl.configure(text=f"○ 계산대를 찾는 중… ({self.link.code or '번호 없음'})",
                                      fg=retro.AMBER)
            self.count_lbl.configure(text="연결 기다리는 중", fg=retro.GREY_TEXT)
            return
        if connected:
            self.status_lbl.configure(text=f"● 계산대와 연결됨 ({self.link.code or '아무 번호'})",
                                      fg=retro.GREEN_ON_DARK)
        else:
            self.status_lbl.configure(text="✖ 계산대와 연결이 끊겼어요", fg=retro.RED)
        if self.role == "kitchen":
            alerts = self.link.order_alerts() if hasattr(self.link, "order_alerts") else True
            hint = KITCHEN_HINT_ON if alerts else KITCHEN_HINT_OFF
            if self.hint_lbl.cget("text") != hint:
                self.hint_lbl.configure(text=hint)
            self._check_orders()
            self._show_stock()
        tables = from_wire(got[1])
        if not tables:
            self.count_lbl.configure(text="계산대에서 [테이블 번호 쓰기]가 꺼져 있어요", fg=retro.ERROR_FG)
            return
        self.board.show(tables, self.link.pending())
        free = sum(1 for t in tables if not t["busy"])
        self.count_lbl.configure(text=f"빈 테이블 {free} / {len(tables)}",
                                 fg=retro.ERROR_FG if free == 0 else retro.PRIMARY)

    # ------------------------------------------------- kitchen stock alerts
    def open_stock(self):
        if self.link.stock_menu() is None:
            dialogs.warn("계산대와 연결이 안 됐어요.\n와이파이와 연결 번호를 확인해 주세요.", self.win)
            return
        from .stock_ui import StockPicker
        StockPicker(self.win, self.link).run()
        if not self.closed:                    # (the screen may have closed meanwhile, e.g. 체험판 지시)
            self._show_stock()

    def _show_stock(self):
        try:
            if not self.stock_lbl.winfo_exists():
                return
        except tk.TclError:
            return
        menu = self.link.stock_menu() if hasattr(self.link, "stock_menu") else None
        marked = [f"{r[1]}({'품절' if r[3] == 'out' else '부족'})" for r in menu or [] if r[3]]
        text = ("재고 알림 보낸 메뉴: " + ", ".join(marked[:8])) if marked else ""
        if self.stock_lbl.cget("text") != text:
            self.stock_lbl.configure(text=text)

    # ----------------------------------------------------- kitchen alerts
    def _check_orders(self):
        orders = [o for o in self.link.orders() if isinstance(o, list) and len(o) >= 5]
        ids = [str(o[0]) for o in orders]
        if self._seen is None:          # orders from before this screen opened are not new
            self._seen = set(ids)
            return
        new = [o for o in orders if str(o[0]) not in self._seen]
        if not new:
            return
        self._seen.update(str(o[0]) for o in new)
        self.alerts.extend(new)
        if self.alert_box is None:
            self._next_alert()
        else:
            self._update_more()

    def _next_alert(self):
        if not self.alerts:
            return
        order = self.alerts.pop(0)
        _, num, table, at, items = order[:5]
        plain = not retro.is_dark(retro.HEAD_BG)        # 깔끔: a white card with a thin edge
        box = tk.Frame(self.frame, bg=retro.ALERT_BG, highlightthickness=1 if plain else 6,
                       highlightbackground=retro.OUTLINE if plain else retro.ACCENT, cursor="hand2")
        box.place(relx=0.5, rely=0.5, relwidth=0.86, relheight=0.84, anchor="center")
        self.alert_box = box
        top = tk.Label(box, text="새 주문이 들어왔어요!", bg=retro.ACCENT, fg=retro.WHITE,
                       font=retro.F["c_big"], pady=8)
        top.pack(fill="x")
        try:
            table, num = int(table or 0), int(num or 0)
        except (TypeError, ValueError):
            table, num = 0, 0
        big = f"{table}번 테이블" if table else f"주문 {num:02d}번"
        tk.Label(box, text=big, bg=retro.ALERT_BG, fg=retro.BLACK if plain else retro.ERROR_FG,
                 font=retro.F["c_huge"]).pack(pady=(14, 0))
        sub = f"주문 {num:02d}번 · {at}" if table else f"포장 · {at}"
        tk.Label(box, text=sub, bg=retro.ALERT_BG, fg=retro.GREY_TEXT, font=retro.F["c_label"]).pack()
        tk.Label(box, text=items_text(_items(items), 7), bg=retro.ALERT_BG, fg=retro.BLACK,
                 font=retro.F["c_mid"], justify="left").pack(pady=(10, 0))
        self.more_lbl = tk.Label(box, text="", bg=retro.ALERT_BG, fg=retro.ERROR_FG, font=retro.F["c_label"])
        self.more_lbl.pack(side="bottom", pady=(0, 4))
        self.left_lbl = tk.Label(box, text="", bg=retro.ALERT_BG, fg=retro.GREY_TEXT, font=retro.F["c_label"])
        self.left_lbl.pack(side="bottom", pady=(0, 2))
        for w in [box] + list(box.winfo_children()):
            w.bind("<Button-1>", lambda e: self.close_alert())
        box.lift()
        self._alert_left = ALERT_SECS
        self._update_more()
        self._tick_alert()
        try:
            (self.sound or _default_sound)(self.win)
        except Exception:
            log.warning("order sound failed")

    def _update_more(self):
        if self.alert_box is not None:
            n = len(self.alerts)
            self.more_lbl.configure(text=f"다음 주문 {n}개가 더 있어요" if n else "")

    def _tick_alert(self):
        if self.alert_box is None:
            return
        self.left_lbl.configure(text=f"누르면 닫혀요 · {self._alert_left}초 뒤에 저절로 닫혀요")
        if self._alert_left <= 0:
            self.close_alert()
            return
        self._alert_left -= 1
        self._alert_job = self.win.after(1000, self._tick_alert)

    def close_alert(self):
        if self._alert_job is not None:
            try:
                self.win.after_cancel(self._alert_job)
            except tk.TclError:
                pass
            self._alert_job = None
        if self.alert_box is not None:
            self.alert_box.destroy()
            self.alert_box = None
        if self.alerts and not self.closed:
            self._next_alert()

    # ------------------------------------------------------------ window
    def _poll(self):
        if self.closed:
            return
        try:
            self._render()
        finally:
            self.win.after(300, self._poll)

    def toggle_full(self):
        try:
            top = self.win.winfo_toplevel()
            self.set_full(not top.attributes("-fullscreen"))
        except tk.TclError:
            pass

    def set_full(self, on: bool):
        try:
            self.win.winfo_toplevel().attributes("-fullscreen", bool(on))
        except tk.TclError:
            pass

    def quit(self):
        self.close()
        if self.on_quit:
            self.on_quit()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.link.stop()


def _default_sound(widget):
    from .. import sound
    sound.play_order(widget)


class ManagerSetup(tk.Frame):
    """Link number, which job this laptop does (staff / kitchen), cashier address."""

    def __init__(self, root, on_start, on_back=None):
        super().__init__(root, bg=retro.BG)
        self.on_start = on_start
        self.pack(fill="both", expand=True)
        cfg = load_settings()
        box = retro.panel(self, bd=3)
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="테이블 노트북 준비", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["title"],
                 anchor="w", padx=12, pady=8).pack(fill="x")
        retro.head_line(box, fill="x")
        inner = tk.Frame(box, bg=retro.PANEL)
        inner.pack(padx=30, pady=16)
        retro.label(inner, "테이블 관리 (최대 2대)", font="big").pack()
        retro.label(inner, "계산대 노트북과 같은 와이파이(또는 핫스팟)에 연결해 주세요.\n"
                           "계산대 [F5 설정]에 나온 연결 번호를 넣어 주세요.\n"
                           "계산대에서 [테이블 번호 쓰기]를 켜야 해요.",
                    justify="center").pack(pady=(6, 8))
        self.role = tk.StringVar(value=cfg.get("role", "table"))
        roles = tk.Frame(inner, bg=retro.PANEL)
        roles.pack(pady=(0, 8))
        retro.radio(roles, "관리자용 (테이블 비우기)", "table", self.role).pack(side="left", padx=4)
        retro.radio(roles, "주방용 (재고 알림 · 주문 알림)", "kitchen", self.role).pack(side="left", padx=4)
        form = tk.Frame(inner, bg=retro.PANEL)
        form.pack()
        self.code = tk.StringVar(value=cfg.get("code", ""))
        self.peer = tk.StringVar(value=cfg.get("peer", ""))
        retro.label(form, "연결 번호 (4자리)", font="bold").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        e = retro.entry(form, width=8, var=self.code, font="num_bold", justify="center")
        e.grid(row=0, column=1, sticky="w", pady=3)
        retro.label(form, "계산대 주소 (모르면 비워 두기)", font="small").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        retro.entry(form, width=16, var=self.peer, keys="123").grid(row=1, column=1, sticky="w", pady=3)
        self.msg = retro.label(inner, "", font="bold", fg=retro.ERROR_FG)
        self.msg.pack(pady=2)
        row = tk.Frame(inner, bg=retro.PANEL)
        row.pack(pady=(4, 0))
        retro.button(row, "시작", self.submit, bg=retro.PRIMARY, font="button", padx=30, pady=12).pack(
            side="left", padx=4)
        if on_back:
            retro.button(row, "뒤로", lambda: (self.destroy(), on_back()), font="button", pady=12).pack(
                side="left", padx=4)
        retro.label(inner, "'방화벽' 창이 뜨면 [허용]을 눌러 주세요.", font="small",
                    fg=retro.GREY_TEXT).pack(pady=(10, 0))
        e.bind("<Return>", lambda ev: self.submit())
        e.focus_set()

    def submit(self):
        code = link_mod.clean_code(self.code.get())
        if self.code.get().strip() and len(code) != 4:
            self.msg.configure(text="연결 번호는 숫자 4자리예요. (모르면 비워 두기)", fg=retro.ERROR_FG)
            return
        peer = self.peer.get().replace(" ", "")
        if peer:
            bits = peer.split(".")
            if len(bits) != 4 or not all(b.isdigit() and 0 <= int(b) <= 255 for b in bits):
                self.msg.configure(text="주소는 예: 192.168.137.1 처럼 넣어 주세요.", fg=retro.ERROR_FG)
                return
        role = "kitchen" if self.role.get() == "kitchen" else "table"
        # 주방 laptop + 재고 전송 is basic; the order pop-ups follow the cashier's
        # 주방 주문 알림 plugin (sent with the table list), so nothing to download here.
        save_settings(code=code, peer=peer, role=role)
        self.destroy()
        self.on_start(code, [peer] if peer else [], role)


def start(root, on_back=None):
    """Setup page, then the table screen in the same window."""
    def go(code, peers, role):
        lk = link_mod.TableLink(code, peers, listen_port=link_mod.TABLE_PORT, send_port=link_mod.CASHIER_PORT,
                                role=role)
        if not lk.start():
            dialogs.error("테이블 관리를 준비하지 못했어요. 프로그램이 두 번 켜져 있는지 확인해 주세요.", root)
            root.destroy()
            return
        root.title(("주방" if role == "kitchen" else "테이블 관리") + " - 매출 전표기")
        screen = ManagerScreen(root, lk, on_quit=root.destroy, role=role)
        root.protocol("WM_DELETE_WINDOW", screen.quit)
        root._table_screen = screen
    ManagerSetup(root, go, on_back)
