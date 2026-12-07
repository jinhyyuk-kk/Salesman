"""Connected laptops — the windows.

Admin laptop:  DevicesDialog — [설정 → 연결된 기기 관리]: the laptops heard on the
               network, a role for each, [기기 저장하기] (at most 10).
Other laptop:  DeviceRunner — the "대기" screen; when the admin laptop is unlocked
               it starts the screen of its role (계산 / 손님 화면 / 테이블 관리자 /
               주방 / 종합 리더보드 / 두 번째 화면) and goes back to 대기 if the role is taken away.
               RemoteSales — the 계산 role: the normal sell screen, but each sale is
               saved on the admin laptop. BoardScreen — 종합 리더보드.
"""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk

from .. import devices, link as link_mod
from . import dialogs, retro

log = logging.getLogger("salesslip")


# =================================================================== admin
class DevicesDialog(dialogs._Modal):
    """[연결된 기기 관리] on the admin laptop."""

    def __init__(self, app):
        super().__init__(app.root, "연결된 기기 관리")
        self.app = app
        self.rows: dict[str, dict] = {d["id"]: dict(d) for d in devices.saved(app.conn)}
        self.saved_ids = list(self.rows)
        self.order: list[str] = list(self.rows)
        self.dirty = False
        app.devices_listening = True
        if app.link is None:
            app.restart_link()          # listen for laptops even if none is saved yet
        else:
            app.push_devices()
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(fill="both", expand=True, padx=14, pady=10)
        retro.label(body, f"다른 노트북은 [연결 기기로 쓰기]를 누르면 여기에 나와요. (최대 {devices.MAX_DEVICES}대)\n"
                          "권한을 고르고 [기기 저장하기]를 누르면, 관리자가 비밀번호를 넣고 들어올 때 다 같이 켜져요.",
                    font="small", fg=retro.GREY_TEXT, justify="left").pack(anchor="w")
        self.list = tk.Frame(body, bg=retro.PANEL)
        self.list.pack(fill="both", expand=True, pady=(8, 4))
        self.info = retro.label(body, "", font="bold")
        self.info.pack(anchor="w")
        btns = tk.Frame(body, bg=retro.PANEL)
        btns.pack(fill="x", pady=(8, 0))
        self.save_btn = retro.button(btns, "기기 저장하기", self.save, bg=retro.PRIMARY, font="button")
        self.save_btn.pack(side="right")
        retro.button(btns, "닫기", self.cancel, font="button").pack(side="right", padx=6)
        self.widgets: dict[str, dict] = {}
        self.refresh()

    def _heard(self) -> dict:
        lk = self.app.link
        return {d["id"]: d for d in (lk.devices_heard() if lk is not None else [])}

    def refresh(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        heard = self._heard()
        for did, d in heard.items():
            if did not in self.rows and len(self.order) < devices.MAX_DEVICES + 5:
                self.rows[did] = {"id": did, "name": devices.clean_name(d["name"]) or "노트북", "role": ""}
                self.order.append(did)
        for did in self.order:
            if did not in self.widgets:
                self._make_row(did)
            w, d = self.widgets[did], heard.get(did)
            on = d is not None
            w["dot"].configure(text="●" if on else "○", fg=retro.PRIMARY if on else retro.CANCELED)
            state = ""
            if on:
                state = {"run": "켜짐", "wait": "대기 중"}.get(d.get("state"), "")
                if d.get("role") and d.get("role") != self.rows[did]["role"] and did in self.saved_ids:
                    state = "바꾸는 중…"
            elif did in self.saved_ids:
                state = "꺼져 있음"
            w["state"].configure(text=state)
        n_saved = len([i for i in self.order if self.rows[i]["role"] or i in self.saved_ids])
        self.info.configure(text=("아직 연결된 노트북이 없어요. 같은 와이파이인지 확인해 주세요."
                                  if not self.order else f"기기 {len(self.order)}대 · 저장할 기기 {n_saved}대"))
        self.after(1500, self.refresh)

    def _make_row(self, did):
        row = tk.Frame(self.list, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        dot = tk.Label(row, text="○", bg=retro.PANEL, font=retro.F["title"], width=2)
        dot.pack(side="left")
        name = retro.label(row, self.rows[did]["name"], font="bold", width=14, anchor="w", bg=retro.PANEL)
        name.pack(side="left")
        retro.label(row, did[-4:].upper(), font="small", fg=retro.GREY_TEXT, bg=retro.PANEL).pack(side="left", padx=4)
        var = tk.StringVar(value=devices.role_name(self.rows[did]["role"]))
        box = ttk.Combobox(row, textvariable=var, values=[devices.ROLE_NAMES[r] for r in devices.ROLES],
                           state="readonly", width=12, font=retro.F["bold"])
        box.pack(side="left", padx=6)
        box.bind("<<ComboboxSelected>>", lambda e, did=did: self._role(did))
        state = retro.label(row, "", font="small", fg=retro.GREY_TEXT, width=9, anchor="w", bg=retro.PANEL)
        state.pack(side="left")
        retro.button(row, "이름", lambda did=did: self.rename(did), font="small").pack(side="left", padx=2)
        retro.button(row, "빼기", lambda did=did: self.remove(did), font="small", bg=retro.DANGER_BG).pack(
            side="left", padx=2)
        self.widgets[did] = {"row": row, "dot": dot, "name": name, "var": var, "state": state}

    def _role(self, did):
        text = self.widgets[did]["var"].get()
        self.rows[did]["role"] = next((r for r, n in devices.ROLE_NAMES.items() if n == text), "")
        self.dirty = True

    def rename(self, did):
        name = dialogs.ask_text(self, "이 노트북 이름 (20글자까지)", title="기기 이름",
                                initial=self.rows[did]["name"])
        if name is None:
            return
        name = devices.clean_name(name)
        if not name:
            return
        self.rows[did]["name"] = name
        self.widgets[did]["name"].configure(text=name)
        self.dirty = True

    def remove(self, did):
        if not dialogs.yesno(f"'{self.rows[did]['name']}' 기기를 뺄까요?\n그 노트북은 '권한 없음'으로 돌아가요.", self):
            return
        self.order.remove(did)
        del self.rows[did]
        w = self.widgets.pop(did)
        w["row"].destroy()
        self.dirty = True

    def save(self):
        keep = [self.rows[i] for i in self.order if self.rows[i]["role"] or i in self.saved_ids]
        keep = [r for r in keep if r["role"]] + [r for r in keep if not r["role"]]
        from .. import plugins
        from .plugin_ui import require
        for pid in dict.fromkeys(plugins.ROLE_PLUGIN[r["role"]] for r in keep if r["role"]):
            if not require(self, pid):         # e.g. 손님 화면 without the customer plugin
                return
        try:
            saved = devices.save_devices(self.app.conn, [r for r in keep if r["role"]])
        except Exception as e:
            from .. import models
            if isinstance(e, models.UserError):
                dialogs.warn(str(e), self)
                return
            raise
        self.saved_ids = [d["id"] for d in saved]
        self.dirty = False
        self.app.devices_changed()
        names = ", ".join(f"{d['name']}({devices.role_name(d['role'])})" for d in saved) or "없음"
        dialogs.info(f"기기를 저장했어요!\n{names}", self)

    def cancel(self):
        if self.dirty and not dialogs.yesno("저장하지 않은 내용이 있어요. 그냥 닫을까요?", self):
            return
        self.app.devices_listening = False
        self.app.devices_changed()
        super().cancel()


# ============================================================ other laptop
class DeviceRunner:
    """The connected-laptop side: 대기 screen, then the screen of its role."""

    def __init__(self, root, conn=None, on_back=None, link=None):
        from .. import kiosk
        self.root = root
        self.conn = conn
        self.on_back = on_back
        self.me = devices.load_me()
        devices.save_me(self.me)
        self.link = link or link_mod.DeviceLink(self.me)
        self.closed = False
        self.role_running = ""
        self.screen = None           # the role's screen object
        self.app = None              # 계산: the sell window (App)
        self.remote = None
        self._seen_admin = False
        if link is None and not self.link.start():
            dialogs.error("연결을 준비하지 못했어요. 이 프로그램이 두 번 켜져 있는지 확인해 주세요.", root)
            root.destroy()
            return
        if self.me["kiosk"] and kiosk.current.start():
            self._full(True)
        self.frame = None
        self._standby()
        self._poll()

    # ------------------------------------------------------------ standby
    def _standby(self):
        if self.frame is not None:
            return
        root = self.root
        root.title("연결 기기 - 매출 전표기")
        f = self.frame = tk.Frame(root, bg=retro.BG)
        f.pack(fill="both", expand=True)
        bar = tk.Frame(f, bg=retro.NAVY)
        bar.pack(fill="x")
        tk.Label(bar, text="연결 기기 · 대기", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_mid"],
                 padx=14, pady=8).pack(side="left")
        tk.Frame(f, bg=retro.ACCENT, height=5).pack(fill="x")
        box = retro.panel(f)
        box.place(relx=0.5, rely=0.45, anchor="center")
        inner = tk.Frame(box, bg=retro.PANEL)
        inner.pack(padx=36, pady=24)
        self.name_lbl = retro.label(inner, "", font="c_big", bg=retro.PANEL)
        self.name_lbl.pack()
        self.code_lbl = retro.label(inner, "", font="bold", fg=retro.GREY_TEXT, bg=retro.PANEL)
        self.code_lbl.pack(pady=(0, 10))
        self.role_lbl = retro.label(inner, "", font="c_mid", fg=retro.PRIMARY, bg=retro.PANEL)
        self.role_lbl.pack()
        self.msg_lbl = retro.label(inner, "", font="button", bg=retro.PANEL, justify="center", wraplength=620)
        self.msg_lbl.pack(pady=(8, 14))
        btns = tk.Frame(inner, bg=retro.PANEL)
        btns.pack()
        retro.button(btns, "이름 바꾸기", self.rename).pack(side="left", padx=3)
        retro.button(btns, "연결 끊기", self.disconnect, bg=retro.DANGER_BG).pack(side="left", padx=3)
        retro.button(btns, "끝내기", self.quit).pack(side="left", padx=3)
        self._show_state()

    def _show_state(self):
        if self.frame is None:
            return
        a = self.link.assignment()
        self.name_lbl.configure(text=self.me["name"])
        self.code_lbl.configure(text=f"기기 번호 {self.me['id'][-4:].upper()}")
        self.role_lbl.configure(text=f"권한: {devices.role_name(self.me['role'])}")
        if a is None:
            msg = ("관리자 노트북을 찾는 중이에요…\n관리자 노트북에서 프로그램을 켜고 비밀번호를 넣으면 시작해요.\n"
                   "(같은 와이파이인지 확인해 주세요)")
        elif not self.me["role"]:
            msg = (f"관리자 노트북({a.get('admin') or '관리자'})과 연결됐어요.\n"
                   "관리자 노트북의 [설정 → 연결된 기기 관리]에서 권한을 주고 [기기 저장하기]를 눌러 주세요.")
        else:
            msg = "곧 시작해요…"
        self.msg_lbl.configure(text=msg)

    def rename(self):
        name = dialogs.ask_text(self.root, "이 노트북 이름 (20글자까지)", title="기기 이름", initial=self.me["name"])
        name = devices.clean_name(name) if name else ""
        if name:
            self.me["name"] = name
            devices.save_me(self.me)
            self.link.set_me(self.me)
            self._show_state()

    def disconnect(self):
        if not dialogs.yesno("이 노트북을 연결 기기로 그만 쓸까요?\n(다시 쓰려면 관리자가 권한을 또 줘야 해요)", self.root):
            return
        from .. import autostart, kiosk
        autostart.register_device(False)
        devices.forget_me()
        kiosk.current.stop()
        self._full(False)
        self.close()
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        if self.on_back:
            self.on_back()

    def quit(self):
        if not dialogs.yesno("프로그램을 끌까요?", self.root):
            return
        self.close()
        self.root.destroy()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._stop_role()
        self.link.stop()

    def _full(self, on):
        try:
            self.root.attributes("-fullscreen", bool(on))
        except tk.TclError:
            pass

    # ----------------------------------------------------------- the loop
    def _poll(self):
        if self.closed:
            return
        try:
            self._step()
        except Exception:
            log.exception("device step failed")
        try:
            self.root.after(500, self._poll)
        except tk.TclError:
            pass

    def _step(self):
        from .. import autostart, kiosk
        a = self.link.assignment()
        if a is not None:
            new, changed = devices.apply_assign(self.me, a)
            if changed:
                had_role = bool(self.me["role"])
                self.me = new
                devices.save_me(new)
                self.link.set_me(new)
                if bool(new["role"]) != had_role:
                    autostart.register_device(bool(new["role"]))   # opens by itself when Windows starts
                if new["kiosk"] and not kiosk.current.active:
                    if kiosk.current.start():
                        self._full(True)
                elif not new["kiosk"] and kiosk.current.active:
                    kiosk.current.stop()
            # the admin laptop is unlocked (running with the password typed): start the role
            if self.me["role"] != self.role_running:
                self._stop_role()
                if self.me["role"]:
                    self._start_role(self.me["role"])
        self.link.set_me(self.me, "run" if self.role_running else "wait")
        if self.remote is not None:
            self.remote.poll()
        if self.screen is not None and hasattr(self.screen, "show_board"):
            self.screen.show_board(self.link.board(), self.link.connected())
        if not self.role_running:
            self._standby()
            self._show_state()

    def _start_role(self, role):
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        code = self.me.get("code", "")
        peers = [self.link.admin_ip()] if self.link.admin_ip() else []
        try:
            if role == "customer":
                from .customer import CustomerScreen
                lk = link_mod.DisplayLink(code, peers, listen_port=link_mod.DISPLAY_PORT,
                                         send_port=link_mod.CASHIER_PORT)
                if not lk.start():
                    raise OSError(lk.error)
                self.screen = CustomerScreen(self.root, lk, on_quit=self.quit_now)
            elif role in ("table", "kitchen"):
                from .table_ui import ManagerScreen
                lk = link_mod.TableLink(code, peers, role=role, name=self.me["name"],
                                       listen_port=link_mod.TABLE_PORT, send_port=link_mod.CASHIER_PORT)
                if not lk.start():
                    raise OSError(lk.error)
                self.screen = ManagerScreen(self.root, lk, on_quit=self.quit_now, role=role)
            elif role == "board":
                self.screen = BoardScreen(self.root, on_quit=self.quit_now)
            elif role == "second":
                from .second_screen import RemoteSecondScreen
                lk = link_mod.TableLink(code, peers, role="table", name=f"{self.me['name']} (두 번째 화면)",
                                       listen_port=link_mod.TABLE_PORT, send_port=link_mod.CASHIER_PORT)
                if not lk.start():
                    raise OSError(lk.error)
                self.screen = RemoteSecondScreen(self.root, lk, on_quit=self.quit_now)
            elif role == "pos":
                self._start_pos()
            self.role_running = role
            self.root.title(f"{devices.role_name(role)} - 매출 전표기")
        except OSError:
            log.exception("role screen could not start")
            self.screen = None
            self.role_running = ""
            dialogs.error("화면을 준비하지 못했어요. 프로그램이 두 번 켜져 있는지 확인해 주세요.", self.root)

    def _start_pos(self):
        from .. import db
        from .main_window import App
        conn = self.conn or db.connect()
        self.conn = conn
        self.remote = RemoteSales(self, conn)
        self.app = App(self.root, conn, None, remote=self.remote)
        self.remote.app = self.app
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

    def _stop_role(self):
        scr, self.screen = self.screen, None
        if scr is not None:
            try:
                scr.close()
                scr.frame.destroy()
            except (tk.TclError, AttributeError):
                pass
            if self.role_running == "second" and not self.me.get("kiosk"):
                self._full(False)          # the 2nd screen went full screen by itself
        app, self.app = self.app, None
        if app is not None:
            app.teardown()
            for w in list(self.root.winfo_children()):
                try:
                    w.destroy()
                except tk.TclError:
                    pass
        self.remote = None
        self.role_running = ""

    def quit_now(self):
        self.close()
        self.root.destroy()


class RemoteSales:
    """계산 role: sales are put in the outbox (never lost) and sent to the admin
    laptop until it answers with the order number."""

    def __init__(self, runner: DeviceRunner, conn):
        self.runner = runner
        self.conn = conn
        self.app = None
        self.menu_ready = False
        self._flush()

    def waiting_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM outbox WHERE result = ''").fetchone()[0]

    def _flush(self):
        self.runner.link.send_sales(devices.pending_sales(self.conn))

    def sell(self, cart, pay, received, change):
        if not self.menu_ready:
            dialogs.warn("아직 관리자 노트북에서 메뉴를 받는 중이에요. 잠깐만 기다려 주세요.", self.runner.root)
            return
        lines = [(ln.product_id, ln.qty, ln.choices or None) for ln in cart.lines]
        total = cart.total
        devices.queue_sale(self.conn, lines, pay, cart.discount, total, received, self.runner.me["name"])
        cart.lines = []
        cart.discount_spec = None
        self._flush()
        msg = f"주문을 관리자 노트북으로 보냈어요.\n번호가 오면 알려 줄게요.\n\n합계 {retro.won(total)}"
        if change is not None:
            msg += f"\n받은 돈 {retro.won(received)}\n거스름돈 {retro.won(change)}"
        dialogs.toast(msg, self.runner.root)
        self._refresh()

    def _refresh(self):
        if self.app is not None:
            try:
                self.app.tabs["sell"].refresh_order()
            except (tk.TclError, KeyError):
                pass

    def poll(self):
        link = self.runner.link
        menu = link.take_menu()
        if menu is not None:
            from .. import stock
            before = stock.alerts(self.conn)
            if devices.apply_menu(self.conn, menu) and self.app is not None:
                self.app.mark_changed("products", "settings")
                if self.menu_ready:              # not on the very first copy
                    for pid, a in stock.alerts(self.conn).items():
                        if before.get(pid, {}).get("level") != a["level"]:
                            alert = stock.describe(self.conn, pid, a["level"], a["from"])
                            if alert:
                                self.app.show_stock_alert(alert)
                    if getattr(self.app, "_stock_alerts", None) is not None:
                        self.app._stock_alerts.refresh()
            self.menu_ready = True
        elif not self.menu_ready and self.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]:
            from .. import models
            self.menu_ready = bool(models.get_setting(self.conn, "menu_ver"))
        for r in link.pop_acks():
            uid = r.get("uid")
            if not uid or not devices.mark_answered(self.conn, uid, r):
                continue
            if r.get("err"):
                dialogs.warn(f"관리자 노트북이 주문을 받지 못했어요.\n{r['err']}\n관리자 노트북에서 다시 팔아 주세요.",
                             self.runner.root)
            elif r.get("table"):
                dialogs.toast(f"{r['table']}번 테이블로 안내해 주세요!\n\n합계 {retro.won(r.get('total', 0))}\n"
                              f"(전표번호 {r.get('slip', '')})", self.runner.root)
            else:
                dialogs.toast(f"{int(r.get('order') or 0):02d}번 주문서 번호가 맞는지 확인해주세요!\n\n"
                              f"합계 {retro.won(r.get('total', 0))}\n(전표번호 {r.get('slip', '')})",
                              self.runner.root)
            self._refresh()
        if self.waiting_count():
            self._flush()


class BoardScreen:
    """종합 리더보드: today's total, orders, busy tables and the best-selling menus."""

    def __init__(self, win, on_quit=None):
        self.win = win
        self.on_quit = on_quit
        self.closed = False
        self._last = None
        f = self.frame = tk.Frame(win, bg=retro.BG)
        f.pack(fill="both", expand=True)
        bar = tk.Frame(f, bg=retro.NAVY)
        bar.pack(fill="x")
        self.title = tk.Label(bar, text="종합 리더보드", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_mid"],
                              padx=14, pady=8)
        self.title.pack(side="left")
        tk.Button(bar, text="끝내기", command=self.quit, bg=retro.BAR_LINE, fg=retro.WHITE, relief="flat", bd=0,
                  font=retro.F["bold"], padx=14, pady=8).pack(side="right", padx=4, pady=6)
        self.status = tk.Label(bar, text="", bg=retro.NAVY, fg=retro.AMBER, font=retro.F["bold"])
        self.status.pack(side="right", padx=10)
        tk.Frame(f, bg=retro.ACCENT, height=5).pack(fill="x")
        cards = tk.Frame(f, bg=retro.BG)
        cards.pack(fill="x", padx=12, pady=10)
        self.cards = {}
        for key, title in (("total", "오늘 총매출"), ("count", "주문 수"), ("busy", "사용 중 테이블")):
            c = retro.panel(cards)
            c.pack(side="left", fill="both", expand=True, padx=6)
            retro.label(c, title, font="c_label", fg=retro.GREY_TEXT, bg=retro.PANEL).pack(pady=(10, 0))
            v = retro.label(c, "-", font="c_big", fg=retro.PRIMARY, bg=retro.PANEL)
            v.pack(pady=(0, 12))
            self.cards[key] = v
        rank = retro.panel(f)
        rank.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        retro.label(rank, "메뉴 판매 순위", font="c_mid", bg=retro.PANEL).pack(anchor="w", padx=14, pady=(10, 4))
        self.rows = []
        for i in range(devices.BOARD_TOP):
            r = tk.Frame(rank, bg=retro.PANEL)
            r.pack(fill="x", padx=14)
            no = tk.Label(r, text=f"{i + 1}", bg=retro.PANEL, fg=retro.AMBER if i < 3 else retro.GREY_TEXT,
                          font=retro.F["c_mid"], width=3)
            no.pack(side="left")
            name = tk.Label(r, text="", bg=retro.PANEL, fg=retro.BLACK, font=retro.F["c_row"], anchor="w")
            name.pack(side="left", fill="x", expand=True)
            qty = tk.Label(r, text="", bg=retro.PANEL, fg=retro.PRIMARY, font=retro.F["c_num"], anchor="e")
            qty.pack(side="right")
            self.rows.append((r, name, qty))
        win.winfo_toplevel().bind("<F11>", lambda e: self._toggle())

    def _toggle(self):
        try:
            top = self.win.winfo_toplevel()
            top.attributes("-fullscreen", not top.attributes("-fullscreen"))
        except tk.TclError:
            pass

    def show_board(self, b, connected=True):
        if self.closed:
            return
        self.status.configure(text="● 연결됨" if connected else "○ 관리자 노트북을 찾는 중…",
                              fg=retro.GREEN_ON_DARK if connected else retro.AMBER)
        if not b or b == self._last:
            return
        self._last = b
        self.title.configure(text=f"종합 리더보드 · {b.get('shop', '')}")
        self.cards["total"].configure(text=retro.won(int(b.get("total") or 0)))
        self.cards["count"].configure(text=f"{int(b.get('count') or 0)}건")
        busy = b.get("busy")
        self.cards["busy"].configure(text="-" if busy is None else f"{int(busy)}개")
        top = b.get("top") or []
        for i, (_, name, qty) in enumerate(self.rows):
            if i < len(top):
                name.configure(text=str(top[i][0]))
                qty.configure(text=f"{int(top[i][1])}개")
            else:
                name.configure(text="")
                qty.configure(text="")

    def quit(self):
        if dialogs.yesno("프로그램을 끌까요?", self.win):
            self.close()
            if self.on_quit:
                self.on_quit()

    def close(self):
        self.closed = True
