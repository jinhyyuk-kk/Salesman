"""Main window: navy status bar, tab area, F-key bar (§6-0)."""
from __future__ import annotations

import datetime as _dt
import logging
import sys
import time
import tkinter as tk

from .. import cart as cart_mod, db, models, paths, plugins, worker as worker_mod
from . import dialogs, retro

log = logging.getLogger("salesslip")

TABS = ("sell", "products", "slips", "report", "settings")
AUTO_BACKUP_MS = 30 * 60 * 1000
WEEKDAYS = "월화수목금토일"


def _alert_sound(widget):
    """The same chime as a new order (kitchen stock alert on the cashier)."""
    from .. import sound
    sound.play_order(widget)


def set_icon(win) -> None:
    """Title-bar icon: .ico via iconbitmap on Windows, PNG via iconphoto elsewhere."""
    if sys.platform == "win32":
        try:
            win.iconbitmap(default=paths.resource_path("assets", "icon.ico"))
            return
        except tk.TclError:
            pass
    try:
        img = tk.PhotoImage(file=paths.resource_path("assets", "logo_small.png"))
        win.iconphoto(True, img)
        win._icon_img = img  # keep a reference
    except tk.TclError:
        pass


def fit_to_screen(win, width: int = 1024, height: int = 768) -> str:
    """Start at 1024x768, but on small screens (e.g. a 1024x768 school PC, where
    the title bar and taskbar take ~80 px) start maximized so the F-key bar
    stays visible. Returns 'zoomed' or 'normal'."""
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    if sw <= width + 80 or sh <= height + 80:
        # a size that already fits even if maximizing is not supported
        win.geometry(f"{min(width, sw)}x{max(600, min(height, sh - 80))}+0+0")
        try:
            win.state("zoomed")          # Windows: maximized inside the work area
            return "zoomed"
        except tk.TclError:
            try:
                win.attributes("-zoomed", True)   # X11 window managers
                return "zoomed"
            except tk.TclError:
                pass
        return "normal"
    win.geometry(f"{width}x{height}+{(sw - width) // 2}+{max(0, (sh - height) // 3)}")
    return "normal"


class App:
    def __init__(self, root: tk.Tk, conn, watchdog=None, remote=None):
        self.remote = remote        # 계산 기기 (2nd checkout laptop): device_ui.RemoteSales
        self.root = root
        self.conn = conn
        self.watchdog = watchdog
        self.worker = worker_mod.Worker(root.after, root.after_cancel)
        self.cart = cart_mod.Cart(conn)
        self.current = None
        self._status_token = 0
        self._last_backup_slip = self._max_slip_id()
        self.closing = False
        self._jobs: dict[str, str] = {}     # repeating timers, cancelled when the window closes
        self.link = None            # customer screen on another laptop (app/link.py)
        self.link_error = ""
        self.tables_dialog = None   # [F7 테이블] window while it is open
        self.second_screen = None   # 계산원 투모니터: tables on the 2nd monitor
        self.devices_listening = False   # [연결된 기기 관리] is open: listen even with no saved device
        self._board_at = 0.0

        root.title("매출 전표기")
        root.configure(bg=retro.BG)
        root.minsize(800, 600)
        self._build()
        self.worker.start_polling()
        self._tick_clock()
        self.restart_link()
        self._tick_link()
        self._tick_tables()
        self._tick_devices()
        root.after(AUTO_BACKUP_MS, self._periodic_backup)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<F11>", lambda e: self.toggle_full())
        root.after(1500, self._auto_second_screen)
        self._start_update_check()

    # -------------------------------------------------------------- update
    def _start_update_check(self):
        from .. import updater
        if updater.JUST_UPDATED:
            self.root.after(1200, lambda: self.flash_status(
                f"새 버전으로 업데이트했어요! ({updater.version_text()})", 10000))
        if self.remote is None:          # admin laptop only (계산 기기 gets its menu from it)
            from .update_ui import AutoCheck
            try:
                AutoCheck(self.root, self.conn, self.update_available)
            except Exception:
                log.exception("update auto check not started")

    def update_available(self, res):
        if self.closing:
            return
        self.update_found = res
        self.update_label.configure(text="새 버전 있어요 ▶")

    def open_update(self, found=None):
        from .update_ui import open_dialog
        unsaved = [t for t in self.tabs.values() if t.has_unsaved()]
        if unsaved and not dialogs.yesno("저장하지 않은 내용이 있어요.\n업데이트하면 그 내용은 없어져요. 계속할까요?",
                                         self.root):
            return
        open_dialog(self.root, self.conn, lambda: self.on_close(force=True), found)

    def _auto_second_screen(self):
        """A second monitor is connected and table mode is on: show the tables there."""
        from .. import tables
        try:
            if (self.remote is None and not self.closing and self.second_screen is None
                    and tables.is_on(self.conn) and len(retro.monitors(self.root)) > 1):
                self.toggle_second_screen()
        except Exception:
            log.exception("second screen not opened")

    # -------------------------------------------------------------- layout
    def _build(self):
        root = self.root
        bar = tk.Frame(root, bg=retro.HEAD_BG, height=34)
        bar.pack(side="top", fill="x")
        try:
            img = tk.PhotoImage(file=paths.resource_path("assets", "logo_small.png")).subsample(2, 2)
            self._logo = img
            tk.Label(bar, image=img, bg=retro.HEAD_BG).pack(side="left", padx=(6, 2), pady=1)
        except tk.TclError:
            pass

        def sep():
            line = tk.Frame(bar, bg=retro.BAR_LINE if retro.is_dark(retro.HEAD_BG) else retro.BORDER, width=1)
            line.pack(side="left", fill="y", padx=8, pady=5)
            return line
        self.app_name = tk.Label(bar, text="매출 전표기", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["status"])
        self.app_name.pack(side="left")
        self.app_sep = sep()
        self._name_shown = True
        bar.bind("<Configure>", lambda e: self._fit_bar(e.width))
        self.shop_label = tk.Label(bar, text=models.shop_name(self.conn), bg=retro.HEAD_BG, fg=retro.HEAD_FG,
                                   font=retro.F["status"])
        self.shop_label.pack(side="left")
        sep()
        self.clock = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["num_bold"])
        self.clock.pack(side="left")
        tk.Label(bar, text="관리자" if self.remote is None else "계산 기기", bg=retro.HEAD_BG, fg=retro.HEAD_FG,
                 font=retro.F["status"]).pack(side="right", padx=10)
        self.link_label = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["bold"],
                                   cursor="hand2")
        self.link_label.pack(side="right", padx=4)
        self.link_label.bind("<Button-1>", lambda e: self.show_tab("settings"))
        # "새 버전 있어요" (shown only when the start-up check found one; click = update window)
        self.update_label = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["bold"],
                                     cursor="hand2")
        self.update_label.pack(side="right", padx=4)
        self.update_label.bind("<Button-1>", lambda e: self.open_update(self.update_found))
        self.update_found = None
        # takes the free space between the clock and the link label; long text is cut with "…"
        # (a centred label would clip both ends when the bar is crowded)
        self.status_label = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["status"],
                                     anchor="e")
        self.status_label.pack(side="right", fill="x", expand=True, padx=10)
        self._status_full = ""
        self.status_label.bind("<Configure>", lambda e: self._fit_status())

        retro.head_line(root, side="top", fill="x")   # orange stripe

        # F-key bar (bottom) is packed before the body so it always stays visible
        fbar = tk.Frame(root, bg=retro.BG, relief="flat", bd=2)
        fbar.pack(side="bottom", fill="x")
        self.fbar = fbar
        from . import touchkb
        touchkb.avoid(fbar)              # the screen keyboard stays above the F-keys
        self.fkeys = {}
        keys = [("F1", "판매", lambda: self.show_tab("sell")),
                ("F2", "상품", lambda: self.show_tab("products")),
                ("F3", "전표", lambda: self.show_tab("slips")),
                ("F4", "매출", lambda: self.show_tab("report")),
                ("F5", "설정", lambda: self.show_tab("settings")),
                ("F6", "할인", self.key_discount),
                ("F7", "테이블", self.key_tables),
                ("F8", "수량", self.key_qty),
                ("F9", "세트", self.key_sets),
                ("F10", "입장관리", self.key_counting),
                ("F12", "판매완료", self.key_checkout)]
        if self.remote is not None:     # 계산 기기: selling only (the menu comes from the admin laptop)
            keys = [k for k in keys if k[0] in ("F1", "F6", "F8", "F12")]
        for key, text, fn in keys:
            b = retro.button(fbar, f"{key}\n{text}", fn, bg=retro.FKEY_BG, font="fkey", padx=2, pady=4)
            b.pack(side="left", fill="x", expand=True, padx=2, pady=3)
            self.fkeys[key] = b
            root.bind_all(f"<{key}>", lambda e, fn=fn: (fn(), "break")[1])
        self.fkeys["F12"].configure(bg=retro.PRIMARY, fg=retro.WHITE, activeforeground=retro.WHITE,
                                    activebackground=retro.darker(retro.PRIMARY, 0.9))

        self.body = tk.Frame(root, bg=retro.BG)
        self.body.pack(side="top", fill="both", expand=True)

        from .tab_sell import SellTab
        from .tab_products import ProductsTab
        from .tab_slips import SlipsTab
        from .tab_report import ReportTab
        from .tab_settings import SettingsTab
        self.tabs = {"sell": SellTab(self, self.body)}
        if self.remote is None:
            self.tabs.update({
                "products": ProductsTab(self, self.body),
                "slips": SlipsTab(self, self.body),
                "report": ReportTab(self, self.body),
                "settings": SettingsTab(self, self.body),
            })
        self.show_tab("sell")

    # ---------------------------------------------------------------- tabs
    def show_tab(self, name: str):
        if self.current == name:
            return
        if self.current:
            self.tabs[self.current].frame.pack_forget()
        self.current = name
        tab = self.tabs[name]
        tab.frame.pack(fill="both", expand=True)
        for i, key in enumerate(("F1", "F2", "F3", "F4", "F5")):
            if key in self.fkeys:
                retro.mark(self.fkeys[key], TABS[i] == name, retro.FKEY_BG)
        tab.on_show()

    def mark_changed(self, *kinds):
        """Tell tabs that data changed; they reload lazily on next show."""
        for tab in self.tabs.values():
            tab.data_changed(set(kinds))
        if "settings" in kinds:
            self.shop_label.configure(text=models.shop_name(self.conn))
        if set(kinds) & {"products", "settings"}:
            self.push_devices()          # 계산 laptops get the new menu
            self.push_stock()
        cur = self.tabs.get(self.current)
        if cur and cur.dirty:
            cur.on_show()

    def key_counting(self):
        """[F10 입장관리]: 입장권 번호로 재입장/나감 (카운팅 스타 밤하늘에 펄, its own code)."""
        from .counting_ui import open_window
        open_window(self)

    def key_discount(self):
        self.show_tab("sell")
        self.tabs["sell"].ask_discount()

    def key_tables(self, char_mode: bool = False):
        """[F7 테이블]: the 8 tables on the floor plan (table-number mode)."""
        from .. import tables
        from .plugin_ui import require
        if not require(self.root, "tables"):
            return
        if not tables.is_on(self.conn):
            dialogs.info("테이블 번호를 쓰려면\n[F5 설정 → 메뉴와 계산 방법 → 테이블 번호 쓰기]를 켜 주세요.",
                         self.root)
            return
        if self.tables_dialog is not None:
            self.tables_dialog.lift()
            return
        from .table_ui import TablesDialog
        self.tables_dialog = TablesDialog(self, char_mode=char_mode)
        self.tables_dialog.run()

    def key_qty(self):
        self.show_tab("sell")
        self.tabs["sell"].ask_qty()

    def key_sets(self):
        self.show_tab("products")
        self.tabs["products"].show_page("set")

    def key_checkout(self):
        if self.current == "sell":
            self.tabs["sell"].next_step()
        else:
            self.show_tab("sell")

    # ------------------------------------------------------ customer screen
    def link_code(self) -> str:
        from .. import link
        code = link.clean_code(models.get_setting(self.conn, "link_code"))
        if len(code) != 4:
            code = link.new_code()
            models.set_setting(self.conn, "link_code", code)
        return code

    def customer_on(self) -> bool:
        """손님 화면 switched on and the 'customer' plugin unlocked."""
        return models.get_setting(self.conn, "link_on", "0") == "1" and plugins.enabled("customer")

    def restart_link(self):
        """Start/stop the link: customer screen (link_on), table laptops (table mode),
        connected laptops (saved devices)."""
        from .. import devices, link
        if self.link is not None:
            self.link.stop()
            self.link = None
        self.link_error = ""
        if self.remote is not None:
            return
        from .. import tables
        saved = (devices.saved(self.conn) or self.devices_listening) and plugins.enabled("devices")
        if self.customer_on() or tables.is_on(self.conn) or saved:
            peers = (models.get_setting(self.conn, "link_peer") or "").replace(" ", "").split(",")
            lk = link.CashierLink(self.link_code(), [p for p in peers if p],
                                  listen_port=link.CASHIER_PORT, send_port=link.DISPLAY_PORT,
                                  table_port=link.TABLE_PORT)
            if lk.start():
                self.link = lk
                self.tabs["sell"].push_display()
                self.push_tables()
                self.push_devices()
                self.push_stock()
            else:
                self.link_error = lk.error
        self.update_link_label()

    def push_display(self, state: dict):
        if self.link is not None:
            self.link.update(state)

    def link_displays(self):
        return self.link.displays() if self.link is not None else []

    def update_link_label(self):
        from .. import tables
        if self.link is None:
            text, fg = ("연결 ✖ 준비 실패", retro.RED) if self.link_error else ("", retro.AMBER)
        else:
            parts = []          # (short name, long name, connected)
            if self.customer_on():
                parts.append(("손님", "손님 화면", bool(self.link_displays())))
            if tables.is_on(self.conn):
                parts.append(("테이블", "테이블 관리", bool(self.link.managers())))
            if len(parts) == 1:
                _, name, on = parts[0]
                text = f"{name} {'● 연결됨' if on else '○ 기다리는 중'} ({self.link.code})"
            else:
                text = " · ".join(f"{s} {'●' if on else '○'}" for s, _, on in parts) + f" ({self.link.code})"
            fg = retro.GREEN_ON_DARK if any(on for _, _, on in parts) else retro.AMBER
        if self.link_label.cget("text") != text:
            self.link_label.configure(text=text, fg=fg)

    def _tick_link(self):
        if not self.closing:
            self.update_link_label()
            self._later("link", 2000, self._tick_link)

    # --------------------------------------------------------------- tables
    def push_tables(self):
        """Send the table list (with each table's picture and order), the newest
        orders (kitchen) and the table pictures to the table laptops."""
        from .. import table_chars, tables
        if self.link is None:
            return
        if tables.is_on(self.conn):
            ids, pics = table_chars.wire_pics(self.conn)
            rows = tables.wire(self.conn, ids, table_chars.wire_names(self.conn))
        else:
            rows, pics = [], {}
        alerts = plugins.enabled("kitchen")         # 주방 주문 알림 (the pop-ups) is a plugin
        self.link.update_tables(rows, tables.recent_orders(self.conn) if alerts else [], pics,
                                order_alerts=alerts)

    def toggle_second_screen(self):
        """Open / close the table status window on the second monitor."""
        from .. import tables
        if self.second_screen is not None:
            self.second_screen.close()
            return False
        if not tables.is_on(self.conn):
            dialogs.info("두 번째 화면은 테이블 현황을 보여 줘요.\n먼저 [테이블 번호 쓰기]를 켜 주세요.", self.root)
            return False
        from .second_screen import SecondScreen
        self.second_screen = SecondScreen(self)
        return True

    def tables_changed(self):
        """A table became free / busy (sale, tap here, or tap on the manager laptop)."""
        self.push_tables()
        if self.second_screen is not None:
            try:
                self.second_screen.refresh()
            except tk.TclError:
                self.second_screen = None
        if self.tables_dialog is not None:
            try:
                self.tables_dialog.refresh()
            except tk.TclError:
                self.tables_dialog = None
        self.tabs["sell"].refresh_order()

    # ------------------------------------------------- kitchen stock alerts
    def push_stock(self):
        """The menus and their stock marks, for the kitchen laptop."""
        from .. import stock
        if self.link is not None and self.remote is None:
            self.link.set_stock(stock.kitchen_menu(self.conn))

    def stock_alerts(self):
        if getattr(self, "_stock_alerts", None) is None:
            from .stock_ui import StockAlerts
            back = None if self.remote is not None else self.stock_back
            self._stock_alerts = StockAlerts(self.root, on_back=back, sound=_alert_sound, conn=self.conn)
        return self._stock_alerts

    def stock_changed(self):
        """Marks changed: kitchen list, 계산 laptops' menu copy, the sell buttons."""
        self.push_stock()
        self.push_devices()
        try:
            self.tabs["sell"].apply_stock_marks()
        except (KeyError, tk.TclError):
            pass
        if getattr(self, "_stock_alerts", None) is not None:
            self._stock_alerts.refresh()

    def show_stock_alert(self, alert: dict):
        from .. import stock
        self.stock_alerts().show(alert)
        self.flash_status("주방 알림: " + stock.alert_text(alert)[0], 8000)

    def stock_back(self, pid: int):
        """[다시 들어왔어요] on the cashier: take the mark away."""
        from .. import stock
        if stock.set_level(self.conn, pid, ""):
            self.stock_changed()

    def _tick_stock(self):
        from .. import stock
        reqs = self.link.pop_stock_requests() if hasattr(self.link, "pop_stock_requests") else []
        changed = False
        for req in reqs:
            alert = stock.apply_request(self.conn, req)
            if alert is not None:
                changed = True
                self.show_stock_alert(alert)
        if changed:
            self.stock_changed()
        elif reqs:
            self.push_stock()          # resend so the kitchen sees the real marks

    def _tick_tables(self):
        """Apply taps from the table-manager laptop (main thread only touches the DB/UI)."""
        if self.closing:
            return
        try:
            if self.link is not None and self.remote is None:
                self._tick_stock()
            if self.link is not None:
                reqs = self.link.pop_requests()
                if reqs:
                    from .. import tables
                    changed = False
                    if tables.is_on(self.conn):
                        for req in reqs:
                            changed = tables.apply_request(self.conn, req) or changed
                    if changed:
                        self.tables_changed()
                    else:
                        self.push_tables()     # resend so the manager sees the real state
        finally:
            if not self.closing:
                self._later("tables", 300, self._tick_tables)

    # ------------------------------------------------- connected laptops
    def push_devices(self):
        """Roles, POS mode, the menu copy and the leaderboard for the connected laptops."""
        from .. import devices, kiosk
        if self.link is None or self.remote is not None:
            return
        saved = devices.saved(self.conn)
        if (not saved and not self.devices_listening) or not plugins.enabled("devices"):
            self.link.set_devices(None)
            return
        on = plugins.unlocked()          # a role whose plugin is locked stays 대기
        roles = {d["id"]: d["role"] for d in saved if plugins.ROLE_PLUGIN.get(d["role"]) in on}
        self.link.set_devices(roles, kiosk.is_on(), models.shop_name(self.conn))
        self.link.set_menu(devices.menu_snapshot(self.conn) if "pos" in roles.values() else None)
        self._board_at = 0.0

    def _tick_devices(self):
        """Sales from 계산 laptops are saved here (main thread); the leaderboard is refreshed."""
        if self.closing:
            return
        try:
            if self.link is not None and self.remote is None:
                from .. import devices
                saved_any = False
                for ip, sale in self.link.pop_sales():
                    result = devices.save_remote_sale(self.conn, sale)
                    self.link.answer(ip, result)
                    saved_any = saved_any or "err" not in result
                if saved_any:
                    self.mark_changed("slips")
                    self.tables_changed()
                now = time.monotonic()
                if now - self._board_at >= 2.0:
                    self._board_at = now
                    if any(d["role"] in devices.BOARD_ROLES for d in devices.saved(self.conn)):
                        self.link.set_board(devices.board_data(self.conn))
        except Exception:
            log.exception("connected laptops tick failed")
        finally:
            if not self.closing:
                self._later("devices", 500, self._tick_devices)

    # -------------------------------------------------------------- status
    def set_status(self, msg: str) -> int:
        self._status_token += 1
        self._status_full = msg
        self._fit_status()
        return self._status_token

    def clear_status(self, token: int | None = None):
        if token is None or token == self._status_token:
            self._status_full = ""
            self._fit_status()

    NAME_HIDE_W = 900          # a narrow window: the program name gives its room to the status text

    def _fit_bar(self, width: int):
        show = width >= self.NAME_HIDE_W
        if show == self._name_shown:
            return
        self._name_shown = show
        if show:
            self.app_name.pack(side="left", before=self.shop_label)
            self.app_sep.pack(side="left", fill="y", padx=8, pady=5, before=self.shop_label)
        else:
            self.app_sep.pack_forget()
            self.app_name.pack_forget()

    def _fit_status(self):
        """Show the status text, shortened with "…" if it does not fit the free space."""
        text = self._status_full
        width = self.status_label.winfo_width() - 4
        if text and width > 20:
            font = retro.F["status"]
            if font.measure(text) > width:
                while text and font.measure(text + "…") > width:
                    text = text[:-1]
                text = text.rstrip() + "…"
        if self.status_label.cget("text") != text:
            self.status_label.configure(text=text)

    def toggle_full(self):
        try:
            self.root.attributes("-fullscreen", not bool(self.root.attributes("-fullscreen")))
        except tk.TclError:
            pass

    def flash_status(self, msg: str, ms: int = 4000):
        t = self.set_status(msg)
        self.root.after(ms, lambda: self.clear_status(t))

    def _later(self, key: str, ms: int, fn) -> None:
        """root.after for a repeating timer, remembered so on_close can cancel it."""
        self._jobs[key] = self.root.after(ms, fn)

    def stop_timers(self) -> None:
        """Stop every repeating timer (clock, links, worker polling) before the
        window is destroyed."""
        self.closing = True
        self._cancel_jobs()
        self.worker.stop_polling()
        retro.cancel_timers(self.root)        # one-off jobs too (status flashes, tab timers)

    def _cancel_jobs(self) -> None:
        for job in self._jobs.values():
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self._jobs.clear()

    def _tick_clock(self):
        if self.closing:
            return
        now = _dt.datetime.now()
        self.clock.configure(text=f"{now:%Y-%m-%d}({WEEKDAYS[now.weekday()]}) {now:%H:%M:%S}")
        self._later("clock", 1000, self._tick_clock)

    # ---------------------------------------------------------------- jobs
    def run_job(self, fn, on_done=None, button=None, status=None, write=False, name="job",
                on_error=None):
        """Run ``fn(conn)`` in the background with its own connection.
        Disables only ``button`` while it runs; shows ``status`` meanwhile."""
        token = self.set_status(status) if status else None
        if button is not None:
            button.configure(state="disabled")

        def finish():
            if button is not None:
                try:
                    button.configure(state="normal")
                except tk.TclError:
                    pass
            if token is not None:
                self.clear_status(token)

        def done(result):
            finish()
            if on_done:
                on_done(result)

        def failed(err):
            finish()
            if on_error:
                on_error(err)
            elif isinstance(err, models.UserError):
                dialogs.error(str(err), self.root)
            else:
                from ..guard import USER_ERROR_MSG
                dialogs.error(USER_ERROR_MSG, self.root)

        return self.worker.run(worker_mod.with_conn(fn, paths.db_path()), done, failed,
                               write=write, name=name)

    # -------------------------------------------------------------- backup
    def _max_slip_id(self) -> int:
        return self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM slips").fetchone()[0]

    def _periodic_backup(self):
        try:
            latest = self._max_slip_id()
            if latest != self._last_backup_slip and not self.closing:
                self._last_backup_slip = latest
                self.run_job(lambda c: db.make_backup(c, "auto", keep=10), write=True, name="auto-backup",
                             on_error=lambda e: log.error("auto backup failed: %s", e))
        finally:
            if not self.closing:
                self._later("backup", AUTO_BACKUP_MS, self._periodic_backup)

    # ------------------------------------------------------------ POS mode
    def enter_kiosk(self):
        from .. import kiosk
        if kiosk.current.start():
            try:
                self.root.attributes("-fullscreen", True)
            except tk.TclError:
                pass

    def leave_kiosk(self):
        from .. import kiosk
        kiosk.current.stop()
        try:
            self.root.attributes("-fullscreen", False)
        except tk.TclError:
            pass

    def devices_changed(self):
        """Saved devices / POS mode changed: the link tells the connected laptops."""
        self.restart_link()

    def teardown(self):
        """Stop this window's timers and keys without closing the program (a connected
        laptop leaving the 계산 role). The widgets are destroyed by the caller."""
        self.closing = True
        self.worker.stop_polling()
        for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F12"):
            self.root.unbind_all(f"<{key}>")
        for seq in [str(n) for n in range(10)] + ["<Return>", "<KP_Enter>", "<Escape>"]:
            self.root.unbind_all(seq)

    # --------------------------------------------------------------- close
    def restart(self):
        """Close cleanly (same as the X) and start the program again (e.g. a new skin)."""
        if self.on_close():
            paths.relaunch()

    def on_close(self, force: bool = False) -> bool:
        unsaved = [] if force else [t for t in self.tabs.values() if t.has_unsaved()]
        if unsaved and not dialogs.yesno("저장하지 않은 내용이 있어요. 그냥 닫을까요?", self.root):
            return False
        self.closing = True
        self.set_status("끝내는 중…")
        self.root.update_idletasks()
        if not self.worker.wait_writes(5.0):
            log.warning("a write job was still running at exit")
        try:
            db.make_backup(self.conn, "exit", keep=10)
        except Exception:
            log.exception("exit backup failed")
        try:
            self.conn.close()
        except Exception:
            pass
        if self.link is not None:
            self.link.stop()
            self.link = None
        if getattr(self, "live", None) is not None:
            self.live.stop()
            self.live = None
        if self.watchdog:
            self.watchdog.stop()
        self.stop_timers()
        self.root.destroy()
        return True


class Tab:
    """Base class: widgets are built once; data loads lazily on first show."""

    def __init__(self, app: App, parent):
        self.app = app
        self.conn = app.conn
        self.frame = tk.Frame(parent, bg=retro.BG)
        self.dirty = True
        self.build()

    def build(self):
        raise NotImplementedError

    def on_show(self):
        if self.dirty:
            self.dirty = False
            self.reload()

    def reload(self):
        pass

    def data_changed(self, kinds: set):
        self.dirty = True

    def has_unsaved(self) -> bool:
        return False
