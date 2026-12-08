"""Customer screen: runs on a second laptop that faces the customer.

It shows what the cashier is ringing up (items, amount to pay, money received,
change), the order number to check after each sale, the menu board while nobody is
being served, and ad photos along the bottom.

Data comes from ``app.link.DisplayLink`` (background thread, sockets only).
This module polls it with ``after()`` on the main thread, so tkinter is only
ever touched from the main thread. Ad photos are decoded and resized in a
background thread too; only ``ImageTk.PhotoImage`` is made on the main thread.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import threading
import sys
import time
import tkinter as tk

from .. import link as link_mod, paths
from . import retro

log = logging.getLogger("salesslip")

POLL_MS = 100
AD_EVERY_MS = 6000
DONE_SECS = 2
AD_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
AD_BG = "#202327"


# ------------------------------------------------------------ settings ---

def _settings_path() -> str:
    return os.path.join(paths.data_dir(), "customer_screen.json")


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
        log.warning("customer screen settings not saved")


# The basic ads of an earlier version: replaced once by the current ones (see ads_dir).
OLD_BASIC_ADS = ("1_어서오세요.jpg", "2_차례대로.jpg", "3_주문번호.jpg", "4_감사합니다.jpg")
BASIC_MARK = "ads_basic_v3.txt"      # in data/ (not in ads/): the current basic ads were put in once
# A folder that already got the previous version's ads (the shop's own banners)
# keeps them as they are: only the mark is written.
KEEP_MARKS = ("ads_basic_v2.txt",)
# The basic ads' previous look (orange box + mascot). A copy nobody changed is swapped
# once for the new plain look (same file name); deleted or edited ones are left alone.
OLD_LOOK_SHA1 = {
    "기본광고_01.jpg": "1a6c9aec29b75144a7af119fe007c6d5932b6e5b",
    "기본광고_02.jpg": "4c64b0c655138f24610b5c2c80ae202470b62997",
    "기본광고_03.jpg": "f874e1efcf4b710957ea169d5c25e4fcd45bf220",
    "기본광고_04.jpg": "137206a2920356f11bf8a1094555477c6f2fc95b",
    "기본광고_05.jpg": "2870a8a53227f84bc1e66be87ff95e73ba3b151e",
}
LOOK_MARK = "ads_look_v4.txt"         # in data/: the old-look copies were swapped once


def ads_dir() -> str:
    """The ad photo folder (data/ads, next to the program). The basic ads that
    come with the app are copied in once (a folder from an earlier version gets
    its old basic ads swapped for the new ones, the user's own photos stay); the
    user can delete any of them there, and deleted ones never come back."""
    d = os.path.join(paths.data_dir(), "ads")
    os.makedirs(d, exist_ok=True)
    mark = os.path.join(paths.data_dir(), BASIC_MARK)    # outside ads/: "select all, delete" keeps it
    if not os.path.exists(mark):
        if not any(os.path.exists(os.path.join(paths.data_dir(), k)) for k in KEEP_MARKS):
            for n in OLD_BASIC_ADS:
                try:
                    os.remove(os.path.join(d, n))
                except OSError:
                    pass
            seed_basic_ads(d)
        try:
            with open(mark, "w", encoding="utf-8") as f:
                f.write("basic ads copied\n")
        except OSError:
            log.warning("basic ads mark not written")
    refresh_look(d)
    return d


def refresh_look(folder: str) -> int:
    """Swap untouched copies of the old-look basic ads for the new ones (once). Returns how many."""
    import hashlib
    mark = os.path.join(paths.data_dir(), LOOK_MARK)
    if os.path.exists(mark):
        return 0
    n = 0
    for name, old in OLD_LOOK_SHA1.items():
        dst = os.path.join(folder, name)
        src = paths.resource_path("assets", "ads", name)
        try:
            with open(dst, "rb") as f:
                if hashlib.sha1(f.read()).hexdigest() != old:
                    continue                 # deleted, or the shop's own picture with that name
            tmp = dst + ".tmp"
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            n += 1
        except OSError:
            continue
    try:
        with open(mark, "w", encoding="utf-8") as f:
            f.write("basic ads look v4\n")
    except OSError:
        log.warning("ads look mark not written")
    return n


def basic_ads() -> list[str]:
    """The basic ads that come with the app (assets/ads)."""
    return list_ads(paths.resource_path("assets", "ads"))


def seed_basic_ads(folder: str) -> int:
    """Copy the basic ads into ``folder`` (files already there are kept). Returns how many."""
    n = 0
    for src in basic_ads():
        dst = os.path.join(folder, os.path.basename(src))
        if os.path.exists(dst):
            continue
        try:
            shutil.copyfile(src, dst)
            n += 1
        except OSError:
            log.warning("basic ad not copied: %s", os.path.basename(src))
    return n


def open_ads_folder() -> bool:
    """Show the ad folder in Explorer (Windows) so photos can be deleted by hand."""
    folder = ads_dir()
    try:
        if sys.platform == "win32":
            os.startfile(folder)          # noqa: S606 - opens the user's own folder
        else:
            import subprocess
            subprocess.Popen(["xdg-open", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, AttributeError):
        log.warning("ads folder not opened")
        return False


TEXT_AD = "<세트 메뉴 글씨>"     # place in the ad rotation for the set-menu text


NO_TOUCH = "CustomerNoTouch"   # bind tag that swallows taps and clicks on the customer screen


def touch_lock_on() -> bool:
    """Ignore taps on the customer's touch screen (setup page checkbox)."""
    return bool(load_settings().get("touch_lock", True))


AD_RATIO = 210 / 1340         # height / width of the basic ad banners
AD_MAX_SHARE = 0.32           # the ad strip never takes more than this much of the screen height


def ad_ratio(photos) -> float:
    """Height / width the ad strip should have: the most common shape of the photos
    (only the file header is read), so a photo fills the strip with no dark bars."""
    shapes = []
    try:
        from PIL import Image
        for p in photos[:30]:
            try:
                with Image.open(p) as im:
                    w, h = im.size
                if w > 0 and h > 0:
                    shapes.append(round(h / w, 3))
            except Exception:
                continue
    except ImportError:
        pass
    if not shapes:
        return AD_RATIO
    r = max(set(shapes), key=shapes.count)
    return min(0.6, max(0.08, r))


def list_ads(folder: str | None = None) -> list[str]:
    folder = folder or ads_dir()
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(AD_EXT))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names]


# ------------------------------------------------------------ ad loader ---

class AdLoader:
    """Decode + resize photos in a background thread (Pillow only, no tkinter)."""

    def __init__(self):
        self.requests: queue.Queue = queue.Queue()
        self.results: queue.Queue = queue.Queue()
        self._t = threading.Thread(target=self._run, name="ad-loader", daemon=True)
        self._t.start()

    def request(self, path: str, w: int, h: int) -> None:
        self.requests.put((path, w, h))

    def stop(self) -> None:
        self.requests.put(None)

    def _run(self):
        from PIL import Image
        while True:
            job = self.requests.get()
            if job is None:
                return
            path, w, h = job
            try:
                with Image.open(path) as im:
                    im.draft("RGB", (w, h))          # fast JPEG downscale while decoding
                    im = im.convert("RGB")
                    if abs(im.width * h / (im.height * w) - 1) <= 0.03:
                        im = im.resize((w, h), Image.LANCZOS)    # nearly the strip's shape: fill it exactly
                    else:
                        im.thumbnail((w, h), Image.LANCZOS)
                    self.results.put((path, w, h, im.copy()))
            except Exception:   # a broken photo is skipped, never stops the screen
                log.warning("ad photo skipped: %s", os.path.basename(path))
                self.results.put((path, w, h, None))


# ------------------------------------------------------------- the screen ---

def add_ad_photos(parent, folder: str | None = None) -> int:
    """Copy photos the user picks into the ads folder. Returns how many."""
    from . import filepick
    folder = folder or ads_dir()
    files = filepick.ask_open(parent, "광고 사진 고르기 (Ctrl을 누르고 여러 장 골라도 돼요)", AD_EXT, "사진",
                              initialdir=filepick._home("Pictures"), multiple=True)
    n = 0
    for f in files or ():
        try:
            shutil.copy2(f, os.path.join(folder, os.path.basename(f)))
            n += 1
        except OSError:
            log.warning("ad copy failed: %s", os.path.basename(f))
    return n


class CustomerScreen:
    def __init__(self, win, link, on_quit=None, ads_folder: str | None = None,
                 touch_lock: bool | None = None):
        self.win = win
        self.touch_lock = touch_lock_on() if touch_lock is None else touch_lock
        self.link = link
        self.on_quit = on_quit
        self.ads_folder = ads_folder or ads_dir()
        self.state: dict = {}
        self._last_json = ""
        self._last_seq = None
        self._done_no = None
        self._done_at = 0.0
        self._mode = None
        self._ads: list[str] = []
        self._ad_i = -1
        self._ad_img = None
        self._ad_cache: dict = {}
        self._ad_size = (0, 0)
        self._ad_ratio = AD_RATIO
        self.loader = AdLoader()
        self.closed = False
        self._build()
        self.reload_ads()
        self._poll()
        self.win.after(500, self._next_ad)

    # -------------------------------------------------------------- layout
    def _build(self):
        """Convenience-store customer display: dark bar with an orange stripe, a white
        receipt list on the left, the amount to pay in big bold digits on the right."""
        w = self.win
        self.frame = tk.Frame(w, bg=retro.BG)
        self.frame.pack(fill="both", expand=True)
        bar = tk.Frame(self.frame, bg=retro.HEAD_BG)
        bar.pack(side="top", fill="x")
        self.shop_lbl = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["c_shop"])
        self.shop_lbl.pack(side="left", padx=16, pady=8)
        if self.touch_lock:     # nothing to tap: the screen is run from the keyboard only
            tk.Label(bar, text="F11 전체 화면 · Ctrl+Q 끝내기", bg=retro.HEAD_BG, fg=retro.HEAD_SUB,
                     font=retro.F["small"]).pack(side="right", padx=8)
        else:
            for text, fn in (("끝내기", self.quit), ("전체 화면 F11", self.toggle_full)):
                tk.Button(bar, text=text, command=fn, bg=retro.HEAD_BTN, fg=retro.HEAD_BTN_FG,
                          activebackground=retro.darker(retro.HEAD_BTN, 0.8), activeforeground=retro.HEAD_BTN_FG,
                          relief="flat", bd=0, font=retro.F["bold"], padx=12, pady=6,
                          cursor="hand2").pack(side="right", padx=3, pady=6)
        self.status_lbl = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["bold"])
        self.status_lbl.pack(side="right", padx=10)
        retro.head_line(self.frame, side="top")   # orange stripe

        # ads along the bottom
        self.ad_box = tk.Frame(self.frame, bg=AD_BG, height=220, relief="flat", bd=0)
        self.ad_box.pack(side="bottom", fill="x", padx=8, pady=(4, 8))
        self.ad_box.pack_propagate(False)
        self.ad_lbl = tk.Label(self.ad_box, bg=AD_BG, fg=retro.WHITE, font=retro.F["c_big"],
                               justify="center", wraplength=900, bd=0, padx=0, pady=0, highlightthickness=0)
        self.ad_lbl.pack(fill="both", expand=True)
        self.ad_box.bind("<Configure>", self._on_ad_resize)

        # middle: one of three pages
        mid = tk.Frame(self.frame, bg=retro.BG)
        mid.pack(side="top", fill="both", expand=True, padx=8, pady=(8, 4))
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.pages = {}

        # ---- cart page
        cart = tk.Frame(mid, bg=retro.BG)
        cart.grid(row=0, column=0, sticky="nsew")
        right = retro.panel(cart, width=420)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)
        tb = tk.Frame(right, bg=retro.DIGITAL_BG)
        tb.pack(fill="x")
        self.total_title = tk.Label(tb, text="합계", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["c_mid"])
        self.total_title.pack(anchor="w", padx=14, pady=(10, 0))
        self.total_lbl = tk.Label(tb, text="0원", bg=retro.DIGITAL_BG, fg=retro.GREEN, font=retro.F["c_huge"],
                                  anchor="e", padx=14)
        self.total_lbl.pack(fill="x")
        self.count_lbl = tk.Label(tb, text="", bg=retro.DIGITAL_BG, fg=retro.GREY_TEXT, font=retro.F["c_part"],
                                  anchor="e", padx=14)
        self.count_lbl.pack(fill="x", pady=(0, 8))
        self.money = {}
        for key, text in (("pay", "결제 방법"), ("received", "받은 금액"), ("change", "거스름돈")):
            tk.Frame(right, bg=retro.BORDER, height=1).pack(fill="x")
            row = tk.Frame(right, bg=retro.PANEL)
            row.pack(fill="x", padx=14, pady=8)
            tk.Label(row, text=text, bg=retro.PANEL, fg=retro.GREY_TEXT, font=retro.F["c_label"]).pack(side="left")
            big = key == "change"
            lbl = tk.Label(row, text="-", bg=retro.PANEL, fg=retro.GREEN if big else retro.BLACK,
                           font=retro.F["c_row" if big else "c_label"], anchor="e")
            lbl.pack(side="right", fill="x", expand=True)
            self.money[key] = lbl
        tk.Frame(right, bg=retro.BORDER, height=1).pack(fill="x")
        self.more_lbl = retro.label(right, "", font="c_part", fg=retro.GREY_TEXT)
        self.more_lbl.pack(side="bottom", pady=6)

        left = retro.panel(cart, relief="flat", bg=retro.WHITE)
        left.pack(side="left", fill="both", expand=True)
        head = tk.Frame(left, bg=retro.TABLE_HEAD)
        head.pack(fill="x")
        for text, kw, pk in (("금액", dict(anchor="e", width=10), dict(side="right", padx=12)),
                             ("수량", dict(anchor="e", width=4), dict(side="right")),
                             ("상품", dict(anchor="w"), dict(side="left", padx=12))):
            tk.Label(head, text=text, bg=retro.TABLE_HEAD, fg=retro.TABLE_HEAD_FG, font=retro.F["c_label"], **kw).pack(
                pady=6, **pk)
        self.rows = tk.Frame(left, bg=retro.WHITE)
        self.rows.pack(fill="both", expand=True)
        self.pages["cart"] = cart

        # ---- idle page: welcome + menu board (cards)
        idle = retro.panel(mid, relief="flat", bg=retro.WHITE)
        idle.grid(row=0, column=0, sticky="nsew")
        hello = tk.Frame(idle, bg=retro.WHITE)
        hello.pack(pady=(6, 0))
        retro.mascot(hello, "mascot_small.png").pack(side="left", padx=(0, 12))     # 전표콩
        words = tk.Frame(hello, bg=retro.WHITE)
        words.pack(side="left")
        self.welcome = tk.Label(words, text="어서 오세요!", bg=retro.WHITE, fg=retro.BLACK, font=retro.F["c_big"])
        self.welcome.pack(anchor="w")
        tk.Label(words, text="오늘의 메뉴", bg=retro.WHITE, fg=retro.AMBER, font=retro.F["c_label"]).pack(anchor="w")
        self.menu_box = tk.Frame(idle, bg=retro.WHITE)
        self.menu_box.pack(fill="both", expand=True, padx=20, pady=(2, 6))
        self.pages["idle"] = idle

        # ---- sold: order number to check against the paper slip, then money
        done = retro.panel(mid, relief="flat", bg=retro.WHITE)
        done.grid(row=0, column=0, sticky="nsew")
        tk.Label(done, text="결제가 끝났어요. 감사합니다!", bg=retro.PRIMARY, fg=retro.WHITE,
                 font=retro.F["c_mid"], pady=10).pack(fill="x")
        self.done_title = tk.Label(done, text="주문 번호", bg=retro.WHITE, fg=retro.GREY_TEXT,
                                   font=retro.F["c_label"])
        self.done_title.pack(pady=(14, 0))
        orow = tk.Frame(done, bg=retro.WHITE)
        orow.pack()
        retro.mascot(orow, "mascot_cheer.png", sub=2).pack(side="left", padx=(0, 16))   # 전표콩 cheering
        obox = tk.Frame(orow, bg=retro.DIGITAL_BG, highlightthickness=3, highlightbackground=retro.ACCENT,
                        highlightcolor=retro.ACCENT)
        obox.pack(side="left")
        self.done_order = tk.Label(obox, text="", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["c_huge"],
                                   padx=30)
        self.done_order.pack()
        self.done_msg = tk.Label(done, text="주문서 번호가 맞는지 확인해주세요!", bg=retro.WHITE, fg=retro.BLACK,
                                 font=retro.F["c_big"])
        self.done_msg.pack(pady=(8, 6))
        self.done_money = tk.Label(done, text="", bg=retro.WHITE, fg=retro.GREY_TEXT, font=retro.F["c_mid"])
        self.done_money.pack()
        self.done_change = tk.Label(done, text="", bg=retro.WHITE, fg=retro.GREEN, font=retro.F["c_big"])
        self.done_change.pack(pady=4)
        self.pages["done"] = done

        w.bind("<F11>", lambda e: self.toggle_full())
        w.bind("<Escape>", lambda e: self._leave_full())
        for seq in ("<Control-q>", "<Control-Q>"):
            w.bind(seq, lambda e: self.quit())
        self.show_page("idle")
        if self.touch_lock:
            for seq in ("<Button>", "<ButtonRelease>", "<Double-Button>", "<Triple-Button>",
                        "<B1-Motion>", "<B2-Motion>", "<B3-Motion>", "<MouseWheel>", "<Enter>", "<Leave>"):
                w.bind_class(NO_TOUCH, seq, lambda e: "break")
            self.lock_touch()

    def lock_touch(self, widget=None):
        """Put the NO_TOUCH tag first on every widget, so a tap does nothing at all
        (keys still work). Called again after parts of the screen are redrawn."""
        if not self.touch_lock:
            return
        widget = widget or self.win
        tags = widget.bindtags()
        if NO_TOUCH not in tags:
            widget.bindtags((NO_TOUCH,) + tuple(tags))
        for ch in widget.winfo_children():
            self.lock_touch(ch)

    def show_page(self, name):
        if self._mode != name:
            self._mode = name
            self.pages[name].tkraise()

    # ------------------------------------------------------------- updates
    def _poll(self):
        if self.closed:
            return
        try:
            got = self.link.latest()
            if got is not None and got[0] != self._last_seq:
                self._last_seq = got[0]
                self.apply(got[1])
            self._update_status()
            self._update_mode()
        finally:
            self.win.after(POLL_MS, self._poll)

    def _update_status(self):
        if self.link.connected():
            text, fg = "● 계산대와 연결됨", retro.GREEN_ON_DARK
        else:
            code = self.link.code or "아무 번호"
            text, fg = f"○ 계산대를 찾는 중… (연결 번호 {code})", retro.AMBER
        if self.status_lbl.cget("text") != text:
            self.status_lbl.configure(text=text, fg=fg)

    def apply(self, state: dict) -> None:
        """Show a new screen state (only redraws what changed)."""
        js = json.dumps(state, sort_keys=True, ensure_ascii=False)
        if js == self._last_json:
            return
        self._last_json = js
        old_menu = self.state.get("menu")
        old_shop = self.state.get("shop")
        self.state = state
        shop = str(state.get("shop") or "")
        if shop != old_shop:
            self.shop_lbl.configure(text=shop)
            self.welcome.configure(text=f"어서 오세요! {shop}" if shop else "어서 오세요!")
        if state.get("menu") != old_menu:
            self._render_menu(state.get("menu") or [])
            if self._showing_text_ad():
                self._show_text_ad()
        done = state.get("done")
        if isinstance(done, dict) and done.get("no") != self._done_no:
            self._done_no = done.get("no")
            self._done_at = time.monotonic()
            self._show_done(done)
        self._render_cart(state)
        self._update_mode()
        self.lock_touch()

    def _show_done(self, done: dict):
        def num(key):
            try:
                v = done.get(key)
                return None if v is None else int(v)
            except (TypeError, ValueError):
                return None
        order, table = num("order"), num("table")
        if table:             # table-number mode
            self.done_title.configure(text="테이블 번호")
            self.done_order.configure(text=f"{table}번")
            self.done_msg.configure(text=f"{table}번 테이블에 앉아 주세요!")
        elif table == 0:      # all tables busy: take-away
            self.done_title.configure(text="포장 주문")
            self.done_order.configure(text=f"{order:02d}번" if order else "포장")
            self.done_msg.configure(text="포장으로 준비해 드릴게요!")
        else:
            self.done_title.configure(text="주문 번호")
            self.done_order.configure(text=f"{order:02d}번" if order else "")
            self.done_msg.configure(text="주문서 번호가 맞는지 확인해주세요!")
        total, rec, ch = num("total") or 0, num("received"), num("change")
        money = f"합계 {total:,}원"
        if rec is not None:
            money += f"   ·   받은 금액 {rec:,}원"
        self.done_money.configure(text=money)
        self.done_change.configure(text=f"거스름돈 {ch:,}원" if ch is not None else "")

    def _update_mode(self):
        lines = self.state.get("lines") or []
        if lines:
            self.show_page("cart")
        elif self._done_no is not None and time.monotonic() - self._done_at < DONE_SECS:
            self.show_page("done")
        else:
            self.show_page("idle")

    def _render_cart(self, state):
        for w in self.rows.winfo_children():
            w.destroy()
        lines = state.get("lines") or []
        count = 0
        for ln in lines:
            try:
                name, qty, amount, parts = ln[0], int(ln[1]), int(ln[2]), ln[3] if len(ln) > 3 else []
            except (TypeError, ValueError, IndexError):
                continue
            count += qty
            bg = retro.WHITE
            row = tk.Frame(self.rows, bg=bg)
            row.pack(fill="x")
            tk.Label(row, text=f"{amount:,}원", bg=bg, font=retro.F["c_num"], anchor="e", width=10).pack(side="right", padx=12)
            tk.Label(row, text=f"×{qty}", bg=bg, fg=retro.GREY_TEXT, font=retro.F["c_num"], anchor="e",
                     width=4).pack(side="right")
            tk.Label(row, text=str(name), bg=bg, font=retro.F["c_row"], anchor="w").pack(side="left", padx=12, pady=6)
            if parts:
                tk.Label(self.rows, text="    └ " + " + ".join(map(str, parts)), bg=bg, fg=retro.GREY_TEXT,
                         font=retro.F["c_part"], anchor="w").pack(fill="x", pady=(0, 4))
            tk.Frame(self.rows, bg=retro.BORDER, height=1).pack(fill="x", padx=8)
        self.count_lbl.configure(text=f"상품 {count}개" if count else "")
        try:
            cut = int(state.get("discount") or 0)
        except (TypeError, ValueError):
            cut = 0
        if cut:
            row = tk.Frame(self.rows, bg=retro.WARN_BG)
            row.pack(fill="x", padx=8, pady=(6, 0))
            tk.Label(row, text=f"−{cut:,}원", bg=retro.WARN_BG, fg=retro.ERROR_FG, font=retro.F["c_num"],
                     anchor="e", width=10).pack(side="right", padx=4)
            tk.Label(row, text=str(state.get("discount_text") or "할인"), bg=retro.WARN_BG, fg=retro.ERROR_FG,
                     font=retro.F["c_row"], anchor="w").pack(side="left", padx=4, pady=6)
        total = int(state.get("total") or 0)
        self.total_lbl.configure(text=f"{total:,}원")
        self.total_title.configure(text="받을 금액" if state.get("stage") == "pay" else "합계")
        self.money["pay"].configure(text=str(state.get("pay") or "-"))
        rec, ch = state.get("received"), state.get("change")
        self.money["received"].configure(text=f"{int(rec):,}원" if rec is not None else "-")
        self.money["change"].configure(text=f"{int(ch):,}원" if ch is not None else "-")
        more = int(state.get("more") or 0)
        self.more_lbl.configure(text=f"(위에 {more}줄 더 있어요)" if more else "")

    def _render_menu(self, menu):
        """Menu board as cards: a coloured top line, the name, the price."""
        for w in self.menu_box.winfo_children():
            w.destroy()
        singles = [m for m in menu if not (len(m) > 2 and m[2])]
        sets = [m for m in menu if len(m) > 2 and m[2]]
        many = len(menu) > 8              # many items: more columns, smaller text (stays on screen)
        cols = 6 if len(menu) > 12 else 5 if many else 4
        font = retro.F["c_part" if many else "c_label"]
        r = 0
        for title, items, color in (("단품", singles, retro.CATEGORY_COLORS["음료"]),
                                    ("세트 (음료 하나 고르기)", sets, retro.CATEGORY_COLORS["세트"])):
            if not items:
                continue
            tk.Label(self.menu_box, text=title, bg=retro.WHITE, fg=retro.darker(color, 0.55),
                     font=retro.F["c_label"]).grid(
                row=r, column=0, columnspan=cols, sticky="w", pady=(2, 0))
            r += 1
            for i, m in enumerate(items[:10]):
                card = tk.Frame(self.menu_box, bg=retro.WHITE, highlightthickness=1,
                                highlightbackground=retro.BORDER, highlightcolor=retro.BORDER)
                card.grid(row=r + i // cols, column=i % cols, sticky="nsew", padx=4, pady=3)
                tk.Frame(card, bg=color, height=5).pack(fill="x")
                tk.Label(card, text=str(m[0]), bg=retro.WHITE, fg=retro.BLACK, font=font).pack(pady=(3, 0))
                tk.Label(card, text=f"{int(m[1]):,}원", bg=retro.WHITE, fg=retro.AMBER, font=font).pack(pady=(0, 3))
            r += (min(len(items), 10) + cols - 1) // cols
        for c in range(cols):
            self.menu_box.columnconfigure(c, weight=1, uniform="card")

    # ----------------------------------------------------------------- ads
    def reload_ads(self):
        """Rotation: set-menu text, then the photos in the ads folder (basic ads + the user's)."""
        self._ads = [TEXT_AD] + list_ads(self.ads_folder)
        self._ad_ratio = ad_ratio(self._ads[1:])
        self._ad_i = 0
        self._ad_cache.clear()
        self._show_text_ad()
        self._fit_ad_height()

    AD_PAD = 0                      # the photo fills the strip edge to edge (no dark frame)

    def _fit_ad_height(self, width: int | None = None):
        """The ad strip takes the photos' shape: as tall as the width needs, no dark bars."""
        try:
            width = width or self.ad_box.winfo_width()
            if width <= 1:
                return
            screen_h = max(self.win.winfo_toplevel().winfo_height(), 300)
            h = round((width - self.AD_PAD) * self._ad_ratio) + self.AD_PAD
            h = max(80, min(h, int(screen_h * AD_MAX_SHARE)))
            if abs(int(self.ad_box.cget("height")) - h) > 1:
                self.ad_box.configure(height=h)
        except tk.TclError:
            pass

    def _showing_text_ad(self) -> bool:
        return 0 <= self._ad_i < len(self._ads) and self._ads[self._ad_i] == TEXT_AD

    def _show_text_ad(self):
        sets = [m for m in (self.state.get("menu") or []) if len(m) > 2 and m[2]]
        if sets:
            text = "세트 메뉴\n" + "   ·   ".join(f"{m[0]} {int(m[1]):,}원" for m in sets[:3])
        else:
            text = str(self.state.get("shop") or "맛있게 드세요!")
        self._ad_img = None
        self.ad_lbl.configure(image="", text=text, bg=retro.ACCENT, fg=retro.WHITE)
        self.ad_box.configure(bg=retro.ACCENT)

    def _on_ad_resize(self, event):
        self._fit_ad_height(event.width)
        size = (max(50, event.width - self.AD_PAD), max(50, event.height - self.AD_PAD))
        if abs(size[0] - self._ad_size[0]) > 3 or abs(size[1] - self._ad_size[1]) > 3:   # edge to edge
            self._ad_size = size
            self._ad_cache.clear()
            self.ad_lbl.configure(wraplength=size[0] - 20)

    def _next_ad(self):
        if self.closed:
            return
        try:
            if len(self._ads) > 1 and self._ad_size[0] > 0:
                self._ad_i = (self._ad_i + 1) % len(self._ads)
                path = self._ads[self._ad_i]
                if path == TEXT_AD:
                    self._show_text_ad()
                    self.win.after(AD_EVERY_MS, self._next_ad)
                    return
                key = (path, *self._ad_size)
                if key in self._ad_cache:
                    self._show_photo(self._ad_cache[key])
                else:
                    self.loader.request(path, *self._ad_size)
                    self._wait_ad(key, time.monotonic())
                    return
        except tk.TclError:
            return
        # window not drawn yet (size unknown): try again soon, not in 6 s
        soon = len(self._ads) > 1 and self._ad_size[0] == 0
        self.win.after(500 if soon else AD_EVERY_MS, self._next_ad)

    def _wait_ad(self, key, started):
        """Pick up a photo the loader finished (main thread)."""
        if self.closed:
            return
        failed = False
        try:
            while True:
                path, w, h, im = self.loader.results.get_nowait()
                if im is None:                 # broken photo: leave it out of the rotation
                    if path in self._ads:
                        i = self._ads.index(path)
                        self._ads.remove(path)
                        if i <= self._ad_i:
                            self._ad_i -= 1
                    failed = failed or (path, w, h) == key
                    continue
                from PIL import ImageTk
                photo = ImageTk.PhotoImage(im)
                self._ad_cache[(path, w, h)] = photo
                if len(self._ad_cache) > 8:
                    self._ad_cache.pop(next(iter(self._ad_cache)))
        except queue.Empty:
            pass
        if key in self._ad_cache:
            self._show_photo(self._ad_cache[key])
        elif failed:
            self.win.after(POLL_MS, self._next_ad)     # go straight on to the next ad
            return
        elif time.monotonic() - started < 10:
            self.win.after(POLL_MS, lambda: self._wait_ad(key, started))
            return
        self.win.after(AD_EVERY_MS, self._next_ad)

    def _show_photo(self, photo):
        self._ad_img = photo
        self.ad_lbl.configure(image=photo, text="", bg=AD_BG)
        self.ad_box.configure(bg=AD_BG)

    # -------------------------------------------------------------- window
    def toggle_full(self):
        top = self.win.winfo_toplevel()
        try:
            top.attributes("-fullscreen", not bool(top.attributes("-fullscreen")))
        except tk.TclError:
            pass

    def set_full(self, on: bool):
        try:
            self.win.winfo_toplevel().attributes("-fullscreen", bool(on))
        except tk.TclError:
            pass

    def _leave_full(self):
        try:
            self.win.winfo_toplevel().attributes("-fullscreen", False)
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
        self.loader.stop()
        self.link.stop()


class CustomerSetup(tk.Frame):
    """Ask for the link number (and, rarely, the cashier laptop's address)."""

    def __init__(self, root, on_start, on_back=None):
        super().__init__(root, bg=retro.BG)
        self.on_start = on_start
        self.pack(fill="both", expand=True)
        cfg = load_settings()
        box = retro.panel(self, bd=3)
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="손님 화면 준비", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["title"],
                 anchor="w", padx=12, pady=8).pack(fill="x")
        retro.head_line(box, fill="x")
        inner = tk.Frame(box, bg=retro.PANEL)
        inner.pack(padx=30, pady=16)
        retro.label(inner, "손님 화면", font="big").pack()
        retro.label(inner, "계산대 노트북과 같은 와이파이(또는 핫스팟)에 연결해 주세요.\n"
                           "계산대 [F5 설정 → 손님 화면]에 나온 연결 번호를 넣어 주세요.",
                    justify="center").pack(pady=(6, 8))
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
        retro.button(row, "손님 화면 시작", self.submit, bg=retro.PRIMARY, font="button", padx=24, pady=12).pack(
            side="left", padx=4)
        if on_back:
            retro.button(row, "뒤로", lambda: (self.destroy(), on_back()), font="button", pady=12).pack(
                side="left", padx=4)
        ads = tk.Frame(inner, bg=retro.PANEL)
        ads.pack(pady=(10, 0))
        retro.button(ads, "광고 사진 넣기", self.pick_ads, font="bold").pack(side="left", padx=4)
        retro.button(ads, "행사 날 자동 켜기", self.edit_schedule, font="bold", bg=retro.SOFT_PRIMARY).pack(
            side="left", padx=4)
        retro.button(ads, "캐릭터 그림 넣기", self.pick_character, font="bold", bg=retro.SELECT).pack(
            side="left", padx=4)
        self.ads_lbl = retro.label(ads, "", font="small")
        self.ads_lbl.pack(side="left", padx=4)
        folder = tk.Frame(inner, bg=retro.PANEL)
        folder.pack(pady=(6, 0))
        retro.button(folder, "광고 사진 폴더 열기 (지우기)", self.open_folder, font="bold").pack(side="left", padx=4)
        retro.label(folder, "필요 없는 사진은 폴더에서 지우면 돼요.", font="small", fg=retro.GREY_TEXT).pack(
            side="left", padx=4)
        self.touch = tk.IntVar(value=1 if cfg.get("touch_lock", True) else 0)
        tk.Checkbutton(inner, text="손님 화면 터치 막기 (키보드만: F11 전체 화면, Ctrl+Q 끝내기)",
                       variable=self.touch, command=self._save_touch, bg=retro.PANEL,
                       activebackground=retro.PANEL, font=retro.F["bold"], padx=6, pady=6).pack(pady=(0, 0))
        self._count_ads()
        retro.label(inner, "'방화벽' 창이 뜨면 [허용]을 눌러 주세요.", font="small",
                    fg=retro.GREY_TEXT).pack(pady=(8, 0))
        e.bind("<Return>", lambda ev: self.submit())
        e.focus_set()

    def pick_character(self):
        from .character_ui import pick_character
        pick_character(self)

    def _count_ads(self):
        n = len(list_ads(ads_dir()))
        self.ads_lbl.configure(text=f"광고 사진 {n}장" if n else "광고 사진 없음 (세트 메뉴 글씨는 늘 나와요)")

    def open_folder(self):
        if not open_ads_folder():
            self.msg.configure(text="폴더를 열지 못했어요.", fg=retro.ERROR_FG)

    def edit_schedule(self):
        from .plugin_ui import require
        if not require(self, "autostart"):
            return
        from .autostart_ui import edit_schedule
        edit_schedule(self, "customer")

    def _save_touch(self):
        save_settings(touch_lock=bool(self.touch.get()))

    def pick_ads(self):
        n = add_ad_photos(self)
        self._count_ads()
        if n:
            self.msg.configure(text=f"사진 {n}장을 넣었어요!", fg=retro.PRIMARY)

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
        save_settings(code=code, peer=peer)
        self.destroy()
        self.on_start(code, [peer] if peer else [])


def start(root, on_back=None, auto=False):
    """Setup page, then the customer screen in the same window.
    auto (festival day): skip the setup page and use the saved link number."""
    def go(code, peers):
        lk = link_mod.DisplayLink(code, peers, listen_port=link_mod.DISPLAY_PORT, send_port=link_mod.CASHIER_PORT)
        if not lk.start():
            from . import dialogs
            dialogs.error("손님 화면을 준비하지 못했어요. 프로그램이 두 번 켜져 있는지 확인해 주세요.", root)
            root.destroy()
            return
        root.title("손님 화면 - 매출 전표기")
        screen = CustomerScreen(root, lk, on_quit=root.destroy)
        root.protocol("WM_DELETE_WINDOW", screen.quit)
        root._customer_screen = screen
        if screen.touch_lock:      # full screen: no title bar or X button to tap by mistake
            root.after(300, lambda: screen.set_full(True))
    if auto:
        cfg = load_settings()
        peer = cfg.get("peer", "")
        go(cfg.get("code", ""), [peer] if peer else [])
        return
    CustomerSetup(root, go, on_back)
