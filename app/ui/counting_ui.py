"""카운팅 스타 밤하늘에 펄 — 입장권 POS screens.

- ask_names(): before a sale with 입장권 is saved, one name per ticket
  (on-screen Korean keys). 판매 취소 = the sale is not saved.
- show_tickets(): after the sale, the ticket numbers + names (stays until 확인,
  so they can be written on the tickets / wristbands).
- EntryWindow (F10 입장관리): type a ticket number or a name → [재입장] / [나감] /
  [이름 고치기]. The list shows every ticket of the day: 번호, 이름, 산 시각,
  마지막 입장, 재입장 몇 번, 지금 안/밖.
Every tap is saved at once (app/counting.py)."""
from __future__ import annotations

import datetime as _dt
import tkinter as tk

from .. import counting, models
from . import dialogs, retro

TITLE = "카운팅 스타 밤하늘에 펄"
ENTRY_TITLE = "입장 관리"


# ================================================================ names
class NamesDialog(dialogs._Modal):
    """One name per ticket. result = list of names, or None (판매 취소)."""

    def __init__(self, parent, units: list[dict]):
        super().__init__(parent, "입장권 이름 쓰기")
        self.units = units
        self.names = [""] * len(units)
        self.i = 0
        head = tk.Frame(self, bg=retro.PANEL)
        head.pack(fill="x", padx=14, pady=(10, 2))
        self.step = retro.label(head, "", font="title", fg=retro.PRIMARY, bg=retro.PANEL)
        self.step.pack(anchor="w")
        retro.label(head, "입장권에 들어갈 이름을 써 주세요. (안 써도 돼요)", font="bold",
                    bg=retro.PANEL, fg=retro.GREY_TEXT).pack(anchor="w")
        row = tk.Frame(self, bg=retro.PANEL)
        row.pack(fill="x", padx=14, pady=4)
        self.var = tk.StringVar()
        self.entry = retro.entry(row, width=18, var=self.var, font="c_mid")
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.next())
        self.msg = retro.label(self, "", font="bold", bg=retro.PANEL, fg=retro.ERROR_FG)
        self.msg.pack(anchor="w", padx=14)
        from .touchkb import KeyPanel
        self.keys = KeyPanel(self, self.entry, on_enter=self.next, enter_text="다음")
        self.keys.pack(padx=14, pady=4)
        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(fill="x", padx=14, pady=(4, 12))
        retro.button(bottom, "판매 취소", self.cancel, width=9).pack(side="left")
        self.back_btn = retro.button(bottom, "◀ 이전", self.back, width=7)
        self.back_btn.pack(side="left", padx=(6, 0))
        self.ok_btn = retro.button(bottom, "다음 ▶", self.next, bg=retro.PRIMARY, fg=retro.WHITE,
                                   font="button", width=10)
        self.ok_btn.pack(side="right")
        retro.button(bottom, "이름 없이", self.skip, width=9).pack(side="right", padx=(0, 6))
        self.first_focus = self.entry
        self.show()

    def show(self):
        n = len(self.units)
        u = self.units[self.i]
        self.step.configure(text=f"입장권 {self.i + 1} / {n}  ({u['product_name']})")
        self.var.set(self.names[self.i])
        self.entry.icursor("end")
        last = self.i == n - 1
        self.ok_btn.configure(text="발급하기" if last else "다음 ▶")
        self.keys.enter_text = "발급" if last else "다음"     # the big key on the keyboard too
        self.keys.enter_key.configure(text=self.keys.enter_text)
        self.back_btn.configure(state="normal" if self.i else "disabled")
        self.msg.configure(text="")

    def _take(self) -> bool:
        self.keys.finish()
        try:
            self.names[self.i] = counting.clean_name(self.var.get())
        except counting.CountError as e:
            self.msg.configure(text=str(e))
            return False
        return True

    def next(self):
        if not self._take():
            return
        if self.i == len(self.units) - 1:
            self.result = list(self.names)
            self.destroy()
            return
        self.i += 1
        self.show()

    def skip(self):
        self.keys.finish()
        self.var.set("")
        self.next()

    def back(self):
        if self.i and self._take():
            self.i -= 1
            self.show()


def ask_names(parent, units: list[dict]):
    """Names for the tickets (list, same length as ``units``) or None = 판매 취소."""
    if not units:
        return []
    return NamesDialog(parent, units).run()


def tickets_text(issued: list[dict]) -> str:
    lines = [f"{t['no']}  {t['name'] or '(이름 없음)'}" for t in issued[:12]]
    if len(issued) > 12:
        lines.append(f"… 모두 {len(issued)}장")
    return "\n".join(lines)


def show_tickets(parent, issued: list[dict], total_text: str):
    """The new ticket numbers (stays until 확인)."""
    dialogs.info(f"입장권 {len(issued)}장 발급!\n\n{tickets_text(issued)}\n\n{total_text}", parent)


# ================================================================ 입장 관리
PRICE_PROMPT = ("입장권 한 장 가격을 정해 주세요. (예: 3000)\n"
                "나중에 [F2 상품]에서 바꿀 수 있어요.")


def ask_ticket_price(parent):
    """The 입장권 price (int, won) or None when canceled. Asks again on a bad value."""
    initial = ""
    while True:
        text = dialogs.ask_text(parent, PRICE_PROMPT, title="입장권 가격", initial=initial,
                                width=12, touch=True)
        if text is None:
            return None
        try:
            price = models.parse_price(text)
        except ValueError:
            dialogs.warn("가격에는 숫자만 넣어 주세요. (예: 3000)", parent)
            initial = ""
            continue
        if price == 0 and not dialogs.yesno("입장권을 0원(무료)으로 할까요?", parent):
            initial = ""
            continue
        return price


_asking = False


def setup_tickets(app) -> bool:
    """First time the 입장권 POS is used: ask the price and make the 입장권 product.
    True when it is ready (now or before)."""
    global _asking
    if counting.ticket_ready(app.conn):
        return True
    if _asking:                          # the price window is already open
        return False
    _asking = True
    try:
        price = ask_ticket_price(app.root)
    finally:
        _asking = False
    if price is None:
        app.flash_status("입장권 가격을 아직 안 정했어요. 팔기 전에 정해 주세요.", 8000)
        return False
    counting.ensure_ticket_product(app.conn, price)
    app.mark_changed("products")
    app.flash_status(f"입장권을 {models.won(price)}으로 만들었어요. [F1 판매]에서 팔 수 있어요.", 8000)
    return True


class EntryWindow(dialogs._Modal):
    def __init__(self, app):
        super().__init__(app.root, ENTRY_TITLE)
        self.app = app
        self.conn = app.conn
        self.day = _dt.date.today()
        self.rows: dict[str, dict] = {}
        self._build()
        self.refresh()

    # ------------------------------------------------------------- layout
    def _build(self):
        head = tk.Frame(self, bg=retro.PANEL)
        head.pack(fill="x", padx=12, pady=(10, 4))
        retro.label(head, "★ " + ENTRY_TITLE, font="title", fg=retro.PRIMARY, bg=retro.PANEL).pack(side="left")
        retro.label(head, f"  ({TITLE})", font="small", fg=retro.GREY_TEXT, bg=retro.PANEL).pack(side="left")
        nav = tk.Frame(head, bg=retro.PANEL)
        nav.pack(side="right")
        retro.button(nav, "◀", lambda: self.move(-1), font="bold", width=3).pack(side="left")
        self.day_lbl = retro.label(nav, "", font="num_bold", bg=retro.PANEL, width=15)
        self.day_lbl.pack(side="left", padx=4)
        retro.button(nav, "▶", lambda: self.move(1), font="bold", width=3).pack(side="left")
        retro.button(nav, "오늘", self.go_today, font="bold", width=5).pack(side="left", padx=(6, 0))

        cards = tk.Frame(self, bg=retro.PANEL)
        cards.pack(fill="x", padx=12, pady=2)
        self.cards = {}
        for key, text in (("tickets", "입장권 판매"), ("entries", "총 입장"), ("reentries", "재입장"),
                          ("inside", "지금 안에")):
            box = tk.Frame(cards, bg=retro.DIGITAL_BG, bd=2, relief="sunken")
            box.pack(side="left", fill="x", expand=True, padx=3)
            tk.Label(box, text=text, bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(
                anchor="w", padx=8)
            lbl = tk.Label(box, text="0", bg=retro.DIGITAL_BG, fg=retro.GREEN, font=retro.F["change"],
                           anchor="e")
            lbl.pack(fill="x", padx=8)
            self.cards[key] = lbl

        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        left = tk.Frame(body, bg=retro.PANEL)
        left.pack(side="left", fill="y")
        right = tk.Frame(body, bg=retro.PANEL)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        retro.label(left, "입장권 번호 또는 이름", font="bold", bg=retro.PANEL).pack(anchor="w")
        row = tk.Frame(left, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        self.q = tk.StringVar()
        self.entry = retro.entry(row, width=12, var=self.q, font="c_mid")
        self.entry.pack(side="left", fill="x", expand=True)
        self.in_btn = retro.button(row, "재입장", self.do_reenter, bg=retro.PRIMARY, fg=retro.WHITE,
                                   font="button", width=6)
        self.in_btn.pack(side="left", padx=(6, 0))
        self.out_btn = retro.button(row, "나감", self.do_leave, bg=retro.WARN_BG, font="button", width=5)
        self.out_btn.pack(side="left", padx=(4, 0))
        self.entry.bind("<Return>", lambda e: self.do_reenter())
        self.q.trace_add("write", lambda *a: self.on_type())
        self.msg = retro.label(left, "입장권 번호를 누르고 [재입장]을 누르세요.", font="bold",
                               bg=retro.PANEL, justify="left", wraplength=470, fg=retro.GREY_TEXT)
        self.msg.pack(anchor="w", pady=(4, 4))
        from .touchkb import KeyPanel
        self.keys = KeyPanel(left, self.entry, on_enter=self.do_reenter, enter_text="재입장", page="123")
        self.keys.pack(anchor="w")

        fr, self.tv = retro.tree(right, ("no", "name", "bought", "last", "re", "state"),
                                 ("번호", "이름", "산 시각", "마지막 입장", "재입장", "지금"),
                                 (58, 110, 80, 86, 56, 46), ("center", "w", "center", "center", "e", "center"),
                                 height=11)
        fr.pack(fill="both", expand=True)
        self.tv.tag_configure("canceled", foreground=retro.GREY_TEXT)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.hist = retro.label(right, "", font="small", bg=retro.PANEL, justify="left", wraplength=450)
        self.hist.pack(anchor="w", pady=(4, 0))
        self.rename_btn = retro.button(right, "이름 고치기", self.do_rename, font="bold", width=10)
        self.rename_btn.pack(anchor="e", pady=(4, 0))

        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(fill="x", padx=12, pady=(4, 10))
        retro.label(bottom, "입장권은 [판매하기]에서 팔면 자동으로 번호가 생겨요. 누를 때마다 바로 저장돼요.",
                    font="small", fg=retro.GREY_TEXT, bg=retro.PANEL).pack(side="left")
        retro.button(bottom, "닫기", self.cancel, width=8).pack(side="right")
        self.first_focus = self.entry

    # ------------------------------------------------------------- helpers
    def say(self, text, kind="ok"):
        fg = {"ok": retro.GREEN, "error": retro.ERROR_FG, "info": retro.PRIMARY}[kind]
        self.msg.configure(text=text, fg=fg)

    def selected(self):
        sel = self.tv.selection()
        return self.rows.get(sel[0]) if sel else None

    def target(self):
        """The ticket for the typed number/name, else the selected row."""
        typed = self.q.get().strip()
        if not typed:
            r = self.selected()
            if r is None:
                self.say("입장권 번호나 이름을 넣어 주세요.", "error")
            return r
        found = counting.find(self.conn, self.day.isoformat(), typed)
        if not found:
            self.say(f"'{typed}' 입장권을 찾을 수 없어요.", "error")
            return None
        if len(found) > 1:
            self.say(f"'{typed}' 이름이 {len(found)}명이에요. 번호로 넣어 주세요.", "error")
            return None
        return found[0]

    @staticmethod
    def who(r) -> str:
        return f"{r['no']} {r['name']} 님" if r["name"] else f"{r['no']} 손님"

    # ------------------------------------------------------------- actions
    def do_reenter(self):
        self.keys.finish()
        if self.day != _dt.date.today():
            self.go_today()
        r = self.target()
        if r is None:
            return
        try:
            res = counting.reenter(self.conn, r["id"])
        except counting.CountError as e:
            self.say(str(e), "error")
            return
        self.say(f"{self.who(res)} {counting.hm(res['at'])} 재입장 ({res['reentries']}번째)")
        self.q.set("")
        self.refresh(select=res["id"])

    def do_leave(self):
        self.keys.finish()
        if self.day != _dt.date.today():
            self.go_today()
        r = self.target()
        if r is None:
            return
        try:
            res = counting.leave(self.conn, r["id"])
        except counting.CountError as e:
            self.say(str(e), "error")
            return
        self.say(f"{self.who(res)} {counting.hm(res['at'])} 나감", "info")
        self.q.set("")
        self.refresh(select=res["id"])

    def do_rename(self):
        r = self.selected()
        if r is None:
            self.say("이름을 고칠 입장권을 목록에서 눌러 주세요.", "error")
            return
        text = dialogs.ask_text(self, f"{r['no']} 입장권 이름", initial=r["name"])
        if text is None:
            return
        try:
            name = counting.rename(self.conn, r["id"], text)
        except counting.CountError as e:
            self.say(str(e), "error")
            return
        self.say(f"{r['no']} 이름을 '{name or '이름 없음'}'(으)로 고쳤어요.", "info")
        self.refresh(select=r["id"])

    def move(self, days):
        self.day = min(self.day + _dt.timedelta(days=days), _dt.date.today())
        self.refresh()

    def go_today(self):
        self.day = _dt.date.today()
        self.refresh()

    # ------------------------------------------------------------- display
    def refresh(self, select: int | None = None):
        today = self.day == _dt.date.today()
        wd = "월화수목금토일"[self.day.weekday()]
        self.day_lbl.configure(text=f"{self.day:%Y-%m-%d}({wd})")
        for b in (self.in_btn, self.out_btn):
            b.configure(state="normal" if today else "disabled")
        if not today:
            self.say("지난 날 기록을 보는 중이에요. 재입장은 [오늘]에서 해요.", "info")
        day = self.day.isoformat()
        s = counting.summary(self.conn, day)
        self.cards["tickets"].configure(text=f"{s['tickets']:,}장")
        self.cards["entries"].configure(text=f"{s['entries']:,}번")
        self.cards["reentries"].configure(text=f"{s['reentries']:,}번")
        self.cards["inside"].configure(text=f"{s['inside']:,}명")
        self.tv.delete(*self.tv.get_children())
        self.rows = {}
        for i, r in enumerate(counting.tickets(self.conn, day)[:500]):
            iid = str(r["id"])
            self.rows[iid] = r
            state = "취소" if r["canceled"] else ("안" if r["inside"] else "밖")
            self.tv.insert("", "end", iid=iid, tags=("canceled",) if r["canceled"] else (retro.stripe(i),),
                           values=(r["no"], r["name"] or "-", counting.hm(r["bought"]),
                                   counting.hm(r["last_in"]), f"{r['reentries']}번", state))
        iid = str(select) if select is not None else None
        if iid in self.rows:
            self.tv.selection_set(iid)
            self.tv.see(iid)
            self.on_select()          # now, not later (the select event may not come for the same row)
        else:
            self.hist.configure(text="")

    def on_type(self):
        """A typed number selects that ticket in the list (to see its times)."""
        typed = self.q.get().strip()
        if not typed:
            return
        found = counting.find(self.conn, self.day.isoformat(), typed)
        if len(found) == 1 and str(found[0]["id"]) in self.rows:
            iid = str(found[0]["id"])
            self.tv.selection_set(iid)
            self.tv.see(iid)
            self.on_select()

    def on_select(self):
        r = self.selected()
        if r is None:
            return
        times = [f"{counting.hm(at)} {'입장' if k == 'in' else '나감'}"
                 for k, at in counting.history(self.conn, r["id"])]
        extra = " (취소된 전표)" if r["canceled"] else ""
        self.hist.configure(text=f"{self.who(r)}{extra}: " + " → ".join(times))


def open_window(app):
    from .. import plugins
    from .plugin_ui import require
    was_on = plugins.enabled("counting")
    if not require(app.root, "counting"):
        return None
    if not was_on:                       # just unlocked: the POS becomes a 입장권 POS now
        app.mark_changed("products")
    if counting.mode_on(app.conn):
        setup_tickets(app)
    w = EntryWindow(app)
    w.run()
    return w
