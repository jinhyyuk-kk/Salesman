"""Kitchen stock alerts — the windows.

Kitchen laptop:  StockPicker — [재고 알림] on the kitchen screen: tap a menu, then
                 재고 부족 / 다 떨어짐 / 다시 있음. It is sent to the cashier.
Cashier laptop:  StockAlerts — the alert that pops up over the sell screen:
                 "떡볶이 재고 부족! … 손님께 다른 메뉴를 추천해 주세요: 김밥, 어묵…"
                 It does not take the keyboard (selling goes on) and stays until
                 [확인] is pressed; several alerts wait in a line.
"""
from __future__ import annotations

import logging
import tkinter as tk

from .. import stock
from . import dialogs, retro

log = logging.getLogger("salesslip")

MARK = {"low": "[부족] ", "out": "[품절] "}


# ================================================================ cashier
class StockAlerts:
    """The pop-up line of stock alerts over the main window."""

    def __init__(self, root, on_back=None, sound=None, conn=None):
        self.root = root
        self.conn = conn                # to work out the menus to recommend when the alert shows
        self.on_back = on_back          # [다시 있음으로] (admin laptop only): on_back(pid)
        self.sound = sound
        self.queue: list[dict] = []
        self.box = None
        self.current = None

    def show(self, alert: dict) -> None:
        """Add an alert (a newer one for the same menu replaces the waiting one)."""
        self.queue = [a for a in self.queue if a.get("pid") != alert.get("pid")]
        if self.current is not None and self.current.get("pid") == alert.get("pid"):
            self.close(next_one=False)
        self.queue.append(alert)
        if self.box is None:
            self._next()
        else:
            self._update_more()

    def _next(self):
        if not self.queue:
            return
        a = self.queue.pop(0)
        if self.conn is not None:        # marks may have changed while it waited: recommend again
            try:
                a = stock.describe(self.conn, a["pid"], a.get("level", ""), a.get("from", "")) or a
            except Exception:
                log.exception("stock alert refresh failed")
        self.current = a
        title, body = stock.alert_text(a)
        color = retro.ERROR_FG if a.get("level") == "out" else retro.AMBER
        if not a.get("level"):
            color = retro.PRIMARY
        plain = not retro.is_dark(retro.HEAD_BG)      # 깔끔: a white card, coloured title words only
        edge = retro.OUTLINE if plain else color
        box = self.box = tk.Frame(self.root, bg=retro.ALERT_BG, highlightthickness=1 if plain else 5,
                                  highlightbackground=edge, highlightcolor=edge)
        if plain:
            head = tk.Label(box, text="주방 알림", bg=retro.ALERT_BG, fg=retro.GREY_TEXT, font=retro.F["bold"],
                            anchor="w", padx=18, pady=0)
            head.pack(fill="x", pady=(14, 0))
        else:
            head = tk.Label(box, text="주방 알림", bg=color, fg=retro.WHITE, font=retro.F["title"], anchor="w",
                            padx=12, pady=4)
            head.pack(fill="x")
        self.title = tk.Label(box, text=title, bg=retro.ALERT_BG, fg=color, font=retro.F["c_big"])
        self.title.pack(padx=18, pady=(4 if plain else 10, 2), anchor="w" if plain else "center")
        self.body = tk.Label(box, text=body, bg=retro.ALERT_BG, fg=retro.BLACK, font=retro.F["button"],
                             justify="left", wraplength=520)
        self.body.pack(padx=18, pady=(0, 8), anchor="w" if plain else "center")
        self.more = tk.Label(box, text="", bg=retro.ALERT_BG, fg=retro.GREY_TEXT, font=retro.F["small"])
        self.more.pack()
        btns = tk.Frame(box, bg=retro.ALERT_BG)
        btns.pack(pady=(4, 16), padx=18, anchor="e" if plain else "center")
        retro.button(btns, "확인", self.close, bg=retro.PRIMARY, font="button", width=8, takefocus=0).pack(
            side="left", padx=4)
        if self.on_back is not None and a.get("level"):
            retro.button(btns, "다시 들어왔어요", lambda: self._back(a["pid"]), font="bold", takefocus=0).pack(
                side="left", padx=4)
        self._update_more()
        box.place(relx=0.5, y=70, anchor="n")
        box.lift()
        try:
            if self.sound:
                self.sound(self.root)
        except Exception:
            log.warning("stock alert sound failed")

    def refresh(self) -> None:
        """Marks changed (another alert, [다시 있음]…): recommend again in the open alert."""
        a = self.current
        if a is None or self.box is None or self.conn is None:
            return
        try:
            new = stock.describe(self.conn, a["pid"], a.get("level", ""), a.get("from", "")) or a
        except Exception:
            log.exception("stock alert refresh failed")
            return
        self.current = new
        title, body = stock.alert_text(new)
        self.title.configure(text=title)
        self.body.configure(text=body)

    def _update_more(self):
        if self.box is not None:
            n = len(self.queue)
            self.more.configure(text=f"알림 {n}개가 더 있어요" if n else "")

    def _back(self, pid):
        self.close()
        if self.on_back:
            self.on_back(pid)

    def close(self, next_one: bool = True):
        if self.box is not None:
            try:
                self.box.destroy()
            except tk.TclError:
                pass
        self.box = self.current = None
        if next_one:
            self._next()

    def texts(self) -> list[str]:
        """Titles of the shown + waiting alerts (for tests)."""
        out = [stock.alert_text(self.current)[0]] if self.current else []
        return out + [stock.alert_text(a)[0] for a in self.queue]


def confirm_add(conn, pid: int, parent) -> bool:
    """Selling a menu the kitchen marked: out -> ask (with menus to recommend);
    low -> just go on (the button already says [부족])."""
    lv = stock.marked(conn).get(int(pid))
    if lv != "out":
        return True
    from .. import models
    p = models.get_product(conn, int(pid))
    tips = stock.suggest(conn, pid)
    msg = f"'{p['name']}'은(는) 주방에서 다 떨어졌다고 했어요."
    if tips:
        msg += "\n\n손님께 추천해 주세요:\n" + "\n".join(f"· {s['name']} ({s['price']:,}원)" for s in tips)
    msg += "\n\n그래도 담을까요?"
    return dialogs.yesno(msg, parent)


def confirm_set(conn, set_id: int, choices, parent) -> bool:
    """Selling a set whose menus (fixed ones or the picks) the kitchen marked
    "다 떨어짐": ask the same way as for a single menu."""
    gone = stock.out_parts(conn, set_id, choices)
    if not gone:
        return True
    from .. import models
    p = models.get_product(conn, int(set_id))
    tips = stock.suggest(conn, set_id)
    names = ", ".join(f"'{n}'" for n in gone)
    msg = f"'{p['name']}'에 들어가는 {names}은(는) 주방에서 다 떨어졌다고 했어요."
    if tips:
        msg += "\n\n손님께 추천해 주세요:\n" + "\n".join(f"· {s['name']} ({s['price']:,}원)" for s in tips)
    msg += "\n\n그래도 담을까요?"
    return dialogs.yesno(msg, parent)


# ================================================================ kitchen
class StockPicker(dialogs._Modal):
    """[재고 알림] on the kitchen laptop."""

    COLS = 4

    def __init__(self, parent, link):
        super().__init__(parent, "재고 알림 보내기")
        self.link = link
        retro.label(self, "떨어져 가는 메뉴를 누르세요. 계산대에 알림이 가고, 계산원이 다른 메뉴를 추천해요.",
                    font="bold", bg=retro.PANEL).pack(padx=14, pady=(12, 6), anchor="w")
        self.grid_f = tk.Frame(self, bg=retro.PANEL)
        self.grid_f.pack(padx=12, pady=4)
        self.msg = retro.label(self, "", font="bold", fg=retro.PRIMARY, bg=retro.PANEL)
        self.msg.pack(pady=(2, 0))
        retro.button(self, "닫기", self.cancel, font="button", width=8).pack(pady=(6, 12))
        self.buttons: dict[int, tk.Button] = {}
        self.render()

    def render(self):
        for w in self.grid_f.winfo_children():
            w.destroy()
        self.buttons = {}
        menu = self.link.stock_menu() or []
        pending = self.link.stock_pending()
        if not menu:
            retro.label(self.grid_f, "계산대에서 메뉴를 받는 중이에요…\n계산대와 연결됐는지 확인해 주세요.",
                        font="button", bg=retro.PANEL, justify="center").pack(pady=20)
            self.after(1000, self._retry)
            return
        for i, (pid, name, cat, lv) in enumerate(menu[:40]):
            lv = pending.get(pid, lv) or ""
            bg = {"low": retro.WARN_BG, "out": retro.DANGER_BG}.get(lv, retro.category_color(cat))
            text = f"{name}\n{stock.level_name(lv) if lv else '충분해요'}"
            if pid in pending:
                text += " (보내는 중)"
            b = retro.button(self.grid_f, text, lambda pid=pid, name=name: self.pick(pid, name), bg=bg,
                             font="bold", width=12)
            b.grid(row=i // self.COLS, column=i % self.COLS, padx=3, pady=3, sticky="nsew")
            self.buttons[pid] = b

    def _retry(self):
        try:
            if self.winfo_exists() and not self.buttons:
                self.render()
        except tk.TclError:
            pass

    def pick(self, pid, name):
        lv = dialogs.choose(self, f"'{name}' 재고가 어때요?",
                            [("low", "재고 부족"), ("out", "다 떨어짐"), ("", "다시 있음")], title="재고 알림")
        if lv is None:
            return
        self.link.send_stock(pid, lv)
        self.msg.configure(text=f"'{name}' {stock.level_name(lv)} → 계산대에 알렸어요!")
        self.render()
