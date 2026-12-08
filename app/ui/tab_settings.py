"""⑤ 설정 — shop name, password, backup / restore."""
from __future__ import annotations

import os
import tkinter as tk

from .. import cart as cart_mod, db, models, paths
from . import character_ui, dialogs, filepick, plugin_ui, retro
from .main_window import Tab


class SettingsTab(Tab):
    def build(self):
        # Two columns of equal width (never wider than half: nothing gets cut off).
        # A narrow window puts them under each other; too tall -> a scroll bar.
        self.canvas = tk.Canvas(self.frame, bg=retro.BG, highlightthickness=0, bd=0)
        self.vbar = tk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview, width=18)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        outer = self.body = tk.Frame(self.canvas, bg=retro.BG)
        self._body_id = self.canvas.create_window(0, 0, window=outer, anchor="nw")
        outer.columnconfigure(0, weight=1, uniform="col")
        outer.columnconfigure(1, weight=1, uniform="col")
        self.col_left = tk.Frame(outer, bg=retro.BG)
        self.col_right = tk.Frame(outer, bg=retro.BG)
        self._boxes: list[tk.Frame] = []     # in reading order; _arrange splits them into the columns
        self._hints: list[tuple] = []        # help lines hidden when the screen is too short
        self.two_cols = None
        self.compact = False
        self._arranged = None
        self._arranging = False
        self._arrange_job = None
        self._layout(True)
        outer.bind("<Configure>", lambda e: self._fit_scroll())
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Enter>", lambda e: self._wheel(True))
        self.canvas.bind("<Leave>", lambda e: self._wheel(False))
        # shop name
        box = self._box()
        head = tk.Frame(box, bg=retro.PANEL)
        head.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 0))
        retro.label(head, "가게 / 행사 이름", font="title").pack(side="left")
        if not retro.BIG:
            retro.label(head, "보고서 맨 위에 들어가요", font="small", fg=retro.GREY_TEXT).pack(side="left", padx=8)
        self.shop = tk.StringVar()
        retro.entry(box, width=30, var=self.shop).grid(row=2, column=0, sticky="w", padx=8, pady=6)
        retro.button(box, "이름 저장", self.save_shop).grid(row=2, column=1, padx=4)
        pay = tk.Frame(box, bg=retro.PANEL)
        pay.grid(row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 2))
        retro.label(pay, "받는 계산 방법", font="bold").pack(side="left", padx=(0, 6))
        self.pay_on = {m: tk.IntVar(value=1) for m in models.PAY_METHODS}
        for m, var in self.pay_on.items():
            tk.Checkbutton(pay, text=m, variable=var, command=self.save_pay, bg=retro.PANEL,
                           activebackground=retro.PANEL, font=retro.F["bold"], padx=4).pack(side="left")
        self.ticket_on = tk.IntVar()      # 카운팅 스타 밤하늘에 펄: the POS sells 입장권
        tk.Checkbutton(box, text="입장권 포스기 (플러그인: 카운팅 스타 밤하늘에 펄)", variable=self.ticket_on,
                       command=self.toggle_ticket, bg=retro.PANEL, activebackground=retro.PANEL,
                       font=retro.F["bold"]).grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=(0, 6))

        # password
        box = self._box()
        row = tk.Frame(box, bg=retro.PANEL)            # the boxes are in a window: saves room here
        row.pack(fill="x", padx=8, pady=6)
        retro.label(row, "관리자 비밀번호", font="title").pack(side="left")
        retro.button(row, "비밀번호 바꾸기", self.open_password).pack(side="left", padx=8)
        self.pw_old, self.pw_new, self.pw_new2 = tk.StringVar(), tk.StringVar(), tk.StringVar()

        # backup
        box = self._box()
        retro.label(box, "백업 (안전하게 복사해 두기)", font="title").pack(anchor="w", padx=8, pady=(6, 2))
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=4)
        self.backup_btn = retro.button(row, "데이터 백업", self.backup, bg=retro.OK_BG)
        self.backup_btn.pack(side="left", padx=2)
        self.restore_btn = retro.button(row, "백업 불러오기", self.restore, bg=retro.DANGER_BG)
        self.restore_btn.pack(side="left", padx=2)
        self.backup_info = retro.label(box, "", font="small", justify="left", wraplength=440)
        self._hint(self.backup_info, anchor="w", padx=8, pady=(0, 2))
        self._hint(retro.label(box, "자동 저장: 켜짐 (누를 때마다, 끌 때, 30분마다)",
                               font="small", fg=retro.PRIMARY, justify="left"), anchor="w", padx=8, pady=(0, 6))
        # festival-day start
        box = self._box()
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=6)
        retro.label(row, "행사 날 자동 켜기", font="title").pack(side="left")
        retro.button(row, "날짜 정하기", self.edit_schedule, bg=retro.SOFT_PRIMARY).pack(side="left", padx=8)
        self.sched_lbl = retro.label(row, "", font="small", justify="left", wraplength=180)
        self.sched_lbl.pack(side="left")
        # plugins + program update (own row: one row was too wide for half the screen)
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(0, 6))
        from .. import updater
        sha = updater.build_info().get("sha", "")
        self.version_lbl = retro.label(row, f"버전 {sha[:7]}" if sha else "직접 만든 버전", font="small",
                                       fg=retro.GREY_TEXT)
        self.plugin_btn = retro.button(row, "플러그인", self.open_plugins, bg=retro.WARM_BG)
        self.plugin_btn.pack(side="left")
        self.update_btn = retro.button(row, "프로그램 업데이트", lambda: self.app.open_update(self.app.update_found),
                                       bg=retro.INFO_BG)
        self.update_btn.pack(side="left", padx=6)
        self.version_lbl.pack(side="left")
        self.show_schedule()

        # 체험판: practice on pretend data (its own window), and the coach's window
        box = self._box()
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(6, 2))
        retro.label(row, "체험판" if retro.BIG else "체험판 (연습하기)", font="title").pack(side="left")
        retro.button(row, "체험판 들어가기", self.open_tutorial, bg=retro.OK_BG).pack(side="left", padx=(8, 4))
        retro.button(row, "체험판 지시하기", self.open_coach, bg=retro.WARM_BG).pack(side="left")
        self._hint(retro.label(box, "지혜's 22 메뉴로 전표콩이 역할마다 알려 줘요. 진짜 판매에는 남지 않아요.",
                               font="small", fg=retro.GREY_TEXT, justify="left", wraplength=440),
                   anchor="w", padx=8, pady=(0, 6))
        # 실시간 화면: the site shows this window (the site makes the 6-digit code)
        box = self._box()
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(6, 2))
        retro.label(row, "실시간 화면", font="title").pack(side="left")
        retro.button(row, "화면 보내기", self.open_live, bg=retro.INFO_BG).pack(side="left", padx=(8, 4))
        retro.button(row, "사이트 주소", self.edit_live_site).pack(side="left")
        self._hint(retro.label(box, "사이트 [실시간 화면]에서 코드를 만들고 여기에 넣으면, 이 창이 사이트에 보여요.",
                               font="small", fg=retro.GREY_TEXT, justify="left", wraplength=440),
                   anchor="w", padx=8, pady=(0, 6))
        # the user's own character pictures (instead of 전표콩)
        box = self._box()
        head = tk.Frame(box, bg=retro.PANEL)
        head.pack(fill="x", padx=8, pady=(6, 2))
        retro.label(head, "캐릭터 그림", font="title").pack(side="left")
        self.char_lbl = retro.label(head, "", font="small", fg=retro.GREY_TEXT)
        self.char_lbl.pack(side="left", padx=8)
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(2, 8))
        retro.button(row, "그림 넣기", self.pick_character, bg=retro.SELECT).pack(side="left")
        retro.button(row, "테이블 캐릭터", lambda: self.app.key_tables(char_mode=True),
                     bg=retro.OK_BG).pack(side="left", padx=(4, 0))
        retro.button(row, "폴더 열기", lambda: character_ui.open_folder(self.app.root)).pack(side="left", padx=4)
        retro.button(row, "전표콩으로", self.reset_character).pack(side="left")
        self._build_look()
        self._build_link()
        self._build_menu()
        self.show_character()
        self._snapshot = ""
        self._arrange_soon()

    # ------------------------------------------------------------ layout
    TWO_COLS_MIN = 960          # narrower than this: one column (800x600 screens)

    def _layout(self, two: bool):
        if two == self.two_cols:
            return
        self.two_cols = two
        if two:
            self.col_left.grid(row=0, column=0, columnspan=1, sticky="new", padx=(8, 4), pady=6)
            self.col_right.grid(row=0, column=1, columnspan=1, sticky="new", padx=(4, 8), pady=6)
        else:
            self.col_left.grid(row=0, column=0, columnspan=2, sticky="new", padx=8, pady=(6, 0))
            self.col_right.grid(row=1, column=0, columnspan=2, sticky="new", padx=8, pady=(0, 6))

    def _on_resize(self, e):
        self._layout(e.width >= self.TWO_COLS_MIN)
        self.canvas.itemconfigure(self._body_id, width=e.width)
        self._arrange_soon()
        self._fit_scroll()

    def _arrange_soon(self):
        """A timer, not after_idle: by then Tk has measured the boxes, and a resize
        that answers a resize can never spin inside one idle loop."""
        if not self._arrange_job:
            self._arrange_job = self.frame.after(30, self._arrange)

    def _box(self) -> tk.Frame:
        """A settings card. It is packed into a column by _arrange."""
        box = retro.panel(self.body)
        self._boxes.append(box)
        return box

    def _hint(self, widget, **pack):
        """A help line: shown when there is room, hidden on a short screen.
        The 깔끔 skin keeps the screen quiet: no help lines at all."""
        if retro.BIG:
            return
        widget.pack(**pack)
        self._hints.append([widget, None, None])

    BOX_GAP, BOX_GAP_COMPACT = 4, 1

    def _set_compact(self, on: bool):
        if on == self.compact:
            return
        self.compact = on
        for h in (self._hints if on else reversed(self._hints)):   # back in reverse: 'before' is packed
            w = h[0]
            if on:
                box = w.master
                slaves = box.pack_slaves()
                i = slaves.index(w)
                h[1] = slaves[i + 1] if i + 1 < len(slaves) else None
                h[2] = {k: v for k, v in w.pack_info().items() if k != "in"}
                w.pack_forget()
            else:
                w.pack(**h[2], before=h[1]) if h[1] is not None else w.pack(**h[2])

    @staticmethod
    def _split(hs: list[int]) -> tuple[int, int]:
        """Where the left column ends (boxes keep their order) so both columns are
        about as tall; and that height."""
        best = (len(hs), sum(hs))
        for k in range(1, len(hs)):
            tall = max(sum(hs[:k]), sum(hs[k:]))
            if tall < best[1]:
                best = (k, tall)
        return best

    def _hint_room(self) -> dict:
        """Height each box gets back when its help lines are hidden."""
        room = {}
        for h in self._hints:
            w = h[0]
            pad = (h[2] or w.pack_info()).get("pady", 0)      # 6 or (top, bottom)
            pad = [int(x) for x in pad] if isinstance(pad, (tuple, list)) else [int(pad)]
            pad = sum(pad) if len(pad) == 2 else 2 * pad[0]
            room[w.master] = room.get(w.master, 0) + w.winfo_reqheight() + pad
        return room

    def _arrange(self):
        """Measure the real boxes (fonts differ between computers) and put them in
        the columns so nothing needs scrolling at 1024x768. Too tall even then:
        hide the help lines and use smaller gaps. Still too tall: scroll bar.
        Both heights are worked out from one measurement, so nothing is shown and
        hidden again just to measure (that would start a resize loop)."""
        self._arrange_job = None
        if not self._boxes or self._arranging:          # measuring can fire <Configure> again
            return
        self._arranging = True
        try:
            self._do_arrange()
        except tk.TclError:                             # the window is being closed
            return
        finally:
            self._arranging = False
        self._fit_scroll()

    def _do_arrange(self):
        room = self.canvas.winfo_height() - 12          # the columns' own pady
        two = bool(self.two_cols)
        compact = False
        k = len(self._boxes)
        if two:
            now = [b.winfo_reqheight() for b in self._boxes]
            if min(now) <= 1:                           # not measured yet: try again soon
                self._arrange_soon()
                return
            back = self._hint_room()
            extra = [back.get(b, 0) for b in self._boxes]
            full = [h + e for h, e in zip(now, extra)] if self.compact else now
            small = now if self.compact else [h - e for h, e in zip(now, extra)]
            k, tall = self._split([h + 2 * self.BOX_GAP for h in full])
            if room > 1 and tall > room:
                compact = True
                k, tall = self._split([h + 2 * self.BOX_GAP_COMPACT for h in small])
        state = (two, k, compact)
        if state == self._arranged:
            return
        self._arranged = state
        self._set_compact(compact)
        gap = self.BOX_GAP_COMPACT if compact else self.BOX_GAP
        for b in self._boxes:
            b.pack_forget()
        for i, b in enumerate(self._boxes):
            b.pack(in_=self.col_left if i < k else self.col_right, fill="x", pady=gap)

    def _fit_scroll(self):
        """Scroll bar only when the boxes are taller than the screen."""
        try:
            self.canvas.configure(scrollregion=(0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight()))
            need = self.body.winfo_reqheight() > self.canvas.winfo_height() > 1
            if need and not self.vbar.winfo_ismapped():
                self.vbar.pack(side="right", fill="y", before=self.canvas)
            elif not need and self.vbar.winfo_ismapped():
                self.vbar.pack_forget()
                self.canvas.yview_moveto(0)
        except tk.TclError:
            pass

    def _wheel(self, on: bool):
        if on:
            self.canvas.bind_all("<MouseWheel>", self._on_wheel)
            self.canvas.bind_all("<Button-4>", lambda e: self._scroll(-1))
            self.canvas.bind_all("<Button-5>", lambda e: self._scroll(1))
        else:
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.canvas.unbind_all(seq)

    def _on_wheel(self, e):
        self._scroll(-1 if e.delta > 0 else 1)

    def _scroll(self, step):
        if self.vbar.winfo_ismapped():
            self.canvas.yview_scroll(step * 3, "units")

    # ---------------------------------------------------------------- skin
    def _build_look(self):
        box = self._box()
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=6)
        retro.label(row, "화면", font="title").pack(side="left", padx=(0, 8))
        self.skin = tk.StringVar(value=retro.SKIN)
        self.skin_btn = retro.button(row, f"{retro.SKIN_NAMES[retro.SKIN]} 스킨  ▾", self.pick_skin,
                                     bg=retro.SOFT_PRIMARY)
        self.skin_btn.pack(side="left")
        from . import touchkb
        self.touch_on = tk.IntVar(value=1 if touchkb.enabled() else 0)
        self.touch_chk = tk.Checkbutton(row, text="터치 자판", variable=self.touch_on, command=self.toggle_touch,
                                        bg=retro.PANEL, activebackground=retro.PANEL, font=retro.F["bold"])
        self.touch_chk.pack(side="left", padx=(10, 0))
        self.touch_auto_btn = retro.button(row, "자동", lambda: self.toggle_touch(auto=True), font="small")
        self.show_touch()
        # 포스기 모드: only this program runs (other programs and the taskbar are closed)
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(0, 2))
        from .. import kiosk
        self.kiosk_on = tk.IntVar(value=1 if kiosk.is_on() else 0)
        tk.Checkbutton(row, text="포스기 모드 (다른 프로그램 모두 끄기)", variable=self.kiosk_on,
                       command=self.toggle_kiosk, bg=retro.PANEL, activebackground=retro.PANEL,
                       font=retro.F["bold"]).pack(side="left")
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(0, 2 if not retro.BIG else 8))
        retro.button(row, "연결된 기기 관리", self.open_devices, bg=retro.INFO_BG, font="small").pack(side="left")
        retro.button(row, "두 번째 화면", self.choose_second, bg=retro.OK_BG, font="small").pack(
            side="left", padx=4)
        self.shell_btn = retro.button(row, "바탕화면 다시 켜기", self.leave_kiosk, font="small")
        self.shell_btn.pack(side="left")
        self.power_lbl = retro.label(box, "", font="small", fg=retro.GREY_TEXT, justify="left",
                                     wraplength=440)
        if not retro.BIG:          # 깔끔: a quiet screen (power saving still works, the line is just not shown)
            self.power_lbl.pack(anchor="w", padx=8, pady=(0, 6))
        self.update_kiosk_info()

    def update_kiosk_info(self):
        from .. import kiosk, power
        self.power_lbl.configure(text=power.status())
        self.shell_btn.configure(state="normal" if kiosk.current.active else "disabled")

    def toggle_kiosk(self):
        from .. import kiosk
        on = bool(self.kiosk_on.get())
        if on and not dialogs.yesno(
                "포스기 모드를 켜면 이 프로그램을 켤 때마다\n"
                "작업 표시줄과 다른 프로그램(뒤에서 도는 것 포함)이 모두 꺼져요.\n"
                "다른 프로그램에서 저장하지 않은 내용은 사라져요.\n"
                "(연결된 기기도 똑같이 돼요. 프로그램을 끄면 바탕화면이 돌아와요.)\n\n켤까요?",
                self.app.root):
            self.kiosk_on.set(0)
            return
        try:
            kiosk.set_on(on)
        except OSError:
            dialogs.error("설정을 저장하지 못했어요.", self.app.root)
            self.kiosk_on.set(0 if on else 1)
            return
        self.app.devices_changed()
        if on and not kiosk.current.active and dialogs.yesno("지금 바로 다른 프로그램을 끌까요?", self.app.root):
            self.app.enter_kiosk()
        elif not on and kiosk.current.active:
            self.app.leave_kiosk()
        self.update_kiosk_info()

    def leave_kiosk(self):
        """Taskbar back for now (e.g. to copy a file); POS mode stays on for the next start."""
        self.app.leave_kiosk()
        self.update_kiosk_info()
        self.app.flash_status("바탕화면을 다시 켰어요. 다음에 켤 때는 다시 포스기 모드예요.")

    def choose_second(self):
        """두 번째 화면: a monitor plugged into this laptop, or another laptop over Wi-Fi."""
        if self.app.second_screen is not None:
            self.app.toggle_second_screen()          # already open here: close it
            return
        if not plugin_ui.require(self.app.root, "tables"):
            return
        from .. import tables
        if not tables.is_on(self.conn):
            dialogs.info("두 번째 화면은 테이블 현황을 보여 줘요.\n먼저 [테이블 번호 쓰기]를 켜 주세요.", self.app.root)
            return
        how = dialogs.choose(self.app.root, "테이블 현황을 어디에 띄울까요?",
                             [("wire", "꽂은 모니터"), ("wifi", "무선 노트북")], title="두 번째 화면")
        if how == "wire":
            self.app.toggle_second_screen()
        elif how == "wifi":
            dialogs.info("다른 노트북에서 [연결 기기로 쓰기]를 누른 뒤,\n"
                         "그 노트북의 권한을 '두 번째 화면'으로 고르고 [기기 저장하기]를 눌러 주세요.", self.app.root)
            self.open_devices()

    def open_devices(self):
        if not plugin_ui.require(self.app.root, "devices"):
            return
        from .device_ui import DevicesDialog
        DevicesDialog(self.app).run()

    def show_touch(self):
        """'터치 자판 (자동)' while it follows the screen; [자동] after a pick by hand."""
        from . import touchkb
        auto = touchkb.choice() is None
        self.touch_on.set(1 if touchkb.enabled() else 0)
        self.touch_chk.configure(text="터치 자판 (자동)" if auto else "터치 자판")
        if auto:
            self.touch_auto_btn.pack_forget()
        elif not self.touch_auto_btn.winfo_manager():
            self.touch_auto_btn.pack(side="left", padx=(2, 0))

    def toggle_touch(self, auto=False):
        from . import touchkb
        touchkb.set_enabled(None if auto else bool(self.touch_on.get()))
        self.show_touch()
        if auto:
            t = touchkb.has_touch_screen()
            self.app.flash_status("터치 화면이 있어서 화면 자판을 켰어요." if t else
                                  "터치 화면이 없어서 화면 자판을 껐어요." if t is False else
                                  "화면 자판을 자동으로 했어요.")

    def pick_skin(self):
        """[OO 스킨 ▾]: a window with a small picture of every skin; tap one."""
        name = pick_skin(self.app.root, retro.SKIN)
        if name:
            self.skin.set(name)
            self.change_skin()

    def change_skin(self):
        name = self.skin.get()
        if name == retro.SKIN:
            return
        try:
            retro.save_skin(name)
        except OSError:
            dialogs.error("스킨을 저장하지 못했어요. 프로그램 폴더에 쓸 수 있는지 확인해 주세요.", self.app.root)
            self.skin.set(retro.SKIN)
            return
        self.skin_btn.configure(text=f"{retro.SKIN_NAMES[name]} 스킨  ▾")
        if dialogs.yesno(f"'{retro.SKIN_NAMES[name]}' 스킨으로 바꿨어요.\n"
                         "프로그램을 다시 켜야 바뀌어요. 지금 다시 켤까요?", self.app.root):
            self.app.restart()
        else:
            self.app.flash_status("다음에 켤 때 새 스킨으로 보여요.")

    # ------------------------------------------------- customer screen (link)
    def _build_link(self):
        box = self._box()
        head = tk.Frame(box, bg=retro.PANEL)
        head.pack(fill="x", padx=8, pady=(6, 2))
        retro.label(head, "다른 노트북 연결", font="title").pack(side="left")
        if not retro.BIG:
            retro.label(head, "같은 와이파이, 인터넷 필요 없음", font="small", fg=retro.GREY_TEXT).pack(
                side="left", padx=8)
        checks = tk.Frame(box, bg=retro.PANEL)
        checks.pack(fill="x", padx=6)
        self.link_on = tk.IntVar()
        tk.Checkbutton(checks, text="손님 화면 켜기", variable=self.link_on, command=self.toggle_link,
                       bg=retro.PANEL, activebackground=retro.PANEL, font=retro.F["bold"]).pack(side="left")
        self.table_on = tk.IntVar()
        tk.Checkbutton(checks, text="테이블 번호 쓰기 (1~8번)", variable=self.table_on, command=self.toggle_tables,
                       bg=retro.PANEL, activebackground=retro.PANEL, font=retro.F["bold"]).pack(side="left", padx=8)
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=4)
        retro.label(row, "연결 번호", font="bold").pack(side="left")
        self.code_lbl = tk.Label(row, text="----", bg=retro.DIGITAL_BG, fg=retro.GREEN, font=retro.F["change"],
                                 relief="flat", bd=3, padx=10)
        self.code_lbl.pack(side="left", padx=6)
        retro.button(row, "번호 바꾸기", self.new_code, font="small").pack(side="left", padx=2)
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=2)
        retro.label(row, "다른 노트북 주소" if retro.BIG else "다른 노트북 주소\n(보통 비워 두기)", font="small",
                    justify="left").pack(side="left")
        self.peer = tk.StringVar()
        retro.entry(row, width=14, var=self.peer, keys="123").pack(side="left", padx=4)
        retro.button(row, "저장", self.save_peer, font="small").pack(side="left")
        self.link_info = retro.label(box, "", font="bold", justify="left", wraplength=440)
        self.link_info.pack(anchor="w", padx=8, pady=(2, 2))
        self._hint(retro.label(box, "다른 노트북에서 위 연결 번호를 넣어요. '방화벽' 창이 뜨면 [허용].",
                               font="small", justify="left", fg=retro.GREY_TEXT, wraplength=440),
                   anchor="w", padx=8, pady=(0, 4))

    def toggle_link(self):
        if self.link_on.get() and not plugin_ui.require(self.app.root, "customer"):
            self.link_on.set(0)
            return
        models.set_setting(self.conn, "link_on", "1" if self.link_on.get() else "0")
        self.app.restart_link()
        self.update_link_info()

    def toggle_tables(self):
        from .. import tables
        on = bool(self.table_on.get())
        if on and not plugin_ui.require(self.app.root, "tables"):
            self.table_on.set(0)
            return
        tables.set_on(self.conn, on)
        self.app.restart_link()          # the link also carries the table list
        self.app.tables_changed()
        self.update_link_info()
        if on:
            self.app.flash_status("이제 주문 번호 대신 테이블 번호(1~8번)를 줘요. [F7 테이블]")

    def toggle_ticket(self):
        from .. import counting
        on = bool(self.ticket_on.get())
        if on and not plugin_ui.require(self.app.root, "counting"):
            self.ticket_on.set(0)
            return
        counting.set_mode(self.conn, on)
        self.app.mark_changed("products")
        if on:
            from . import counting_ui
            if counting_ui.setup_tickets(self.app):
                self.app.flash_status("이제 입장권을 팔면 번호와 이름이 생겨요. [F10 입장관리]")

    def new_code(self):
        from .. import link
        if not dialogs.yesno("연결 번호를 바꾸면 손님 노트북에도 새 번호를 넣어야 해요.\n바꿀까요?", self.app.root):
            return
        models.set_setting(self.conn, "link_code", link.new_code())
        self.app.restart_link()
        self.update_link_info()

    def save_peer(self):
        text = self.peer.get().replace(" ", "")
        for part in filter(None, text.split(",")):
            bits = part.split(".")
            if len(bits) != 4 or not all(b.isdigit() and 0 <= int(b) <= 255 for b in bits):
                dialogs.warn("주소는 숫자 4개를 점으로 이어서 넣어 주세요. (예: 192.168.137.25)\n"
                             "모르면 비워 두면 돼요.", self.app.root)
                return
        models.set_setting(self.conn, "link_peer", text)
        self.app.restart_link()
        self.update_link_info()
        self.app.flash_status("주소를 저장했어요.")

    def update_link_info(self):
        from .. import link
        self.code_lbl.configure(text=self.app.link_code())
        if self.app.link is None:
            text = self.app.link_error or "꺼져 있어요."
        else:
            seen = self.app.link_displays() + self.app.link.managers()
            if seen:
                text = "● 연결됨: " + ", ".join(name or ip for ip, name in seen)
            else:
                ips = ", ".join(link.local_ipv4()) or "없음 (와이파이를 켜 주세요)"
                text = f"○ 다른 노트북을 기다리는 중…  이 노트북 주소: {ips}"
        self.link_info.configure(text=text)

    def on_show(self):
        super().on_show()
        self.update_link_info()
        if not getattr(self, "_ticking", False):
            self._ticking = True
            self.app.root.after(2000, self._link_info_tick)

    def _link_info_tick(self):
        if self.app.current == "settings" and not self.app.closing:
            try:
                self.update_link_info()
                self.update_kiosk_info()
            finally:
                self.app.root.after(2000, self._link_info_tick)
        else:
            self._ticking = False

    # ---------------------------------------------------------- ready menu
    def _build_menu(self):
        box = self._box()
        head = tk.Frame(box, bg=retro.PANEL)           # title and button on one row: fits a 1366x768
        head.pack(fill="x", padx=8, pady=(6, 2))       # laptop screen even with the taskbar showing
        retro.label(head, "메뉴" if retro.BIG else "메뉴와 계산 방법", font="title").pack(side="left")
        retro.button(head, "예시 메뉴 넣기", self.add_festival, bg=retro.OK_BG).pack(side="left", padx=8)
        self.code_btn = retro.button(head, "데이터 불러오기", self.owner_file, bg=retro.INFO_BG)
        self.code_btn.pack(side="left")
        self._hint(retro.label(box, "예시 메뉴: 떡볶이 3,000 · 김밥 2,500 · 콜라 1,000 · 사이다 1,000 / "
                                    "세트: 떡볶이+음료 3,700 · 김밥+음료 3,200 (음료는 콜라/사이다 중 고르기)",
                               font="small", justify="left", wraplength=440), anchor="w", padx=8)
        self.group_sets = tk.IntVar()
        tk.Checkbutton(box, text="세트를 버튼 하나로 묶기 (세트 → 메뉴 → 음료)",
                       variable=self.group_sets, command=self.toggle_group, bg=retro.PANEL,
                       activebackground=retro.PANEL, font=retro.F["normal"]).pack(anchor="w", padx=6)
        self.hundreds = tk.IntVar()
        tk.Checkbutton(box, text="받은 돈은 00 빼고 쓰기 (15 → 1,500원)",
                       variable=self.hundreds, command=self.toggle_hundreds, bg=retro.PANEL,
                       activebackground=retro.PANEL, font=retro.F["normal"]).pack(anchor="w", padx=6, pady=(0, 4))

    def add_festival(self):
        from .. import presets
        if not dialogs.yesno("예시 메뉴(상품 4개, 세트 2개)를 넣을까요?\n이미 같은 이름이 있는 상품은 그대로 둬요.",
                             self.app.root):
            return
        res = presets.apply_festival_menu(self.conn)
        self.group_sets.set(1)
        self.app.mark_changed("products")
        msg = f"예시 메뉴 {res['added']}개를 넣었어요!"
        if res["skipped"]:
            msg += "\n이미 있어서 그대로 둔 것: " + ", ".join(res["skipped"])
        dialogs.info(msg, self.app.root)

    def owner_file(self):
        """[데이터 불러오기]: a shop's data zip (e.g. 지혜's 22) → menu, prices, ads… all at once."""
        from . import owner_ui

        def status(text, error):
            if text:
                self.app.flash_status(text)
            self.code_btn.configure(state="normal" if error or not text else "disabled")
            if error:
                dialogs.warn(text, self.app.root)

        def done(res):
            self.code_btn.configure(state="normal")
            if res.get("shop"):
                self.shop.set(res["shop"])
                self._snapshot = res["shop"]
            self.group_sets.set(1 if models.get_setting(self.conn, "group_sets", "0") == "1" else 0)
            self.app.mark_changed("products", "settings")
            self.refresh_plugins()
            if res.get("skin"):
                if dialogs.yesno(owner_ui.done_text(res) + "\n\n지금 다시 켤까요?", self.app.root):
                    self.app.restart()
                return
            dialogs.info(owner_ui.done_text(res), self.app.root)
        owner_ui.ask_file(self.app.root, self.conn, status, done)

    def toggle_group(self):
        models.set_setting(self.conn, "group_sets", "1" if self.group_sets.get() else "0")
        self.app.mark_changed("products")

    def toggle_hundreds(self):
        on = bool(self.hundreds.get())
        models.set_setting(self.conn, "cash_hundreds", "1" if on else "0")
        sell = self.app.tabs.get("sell")
        if sell is not None:
            sell.set_hundreds(on)

    def reload(self):
        from .. import counting, tables
        self.link_on.set(1 if self.app.customer_on() else 0)
        self.table_on.set(1 if tables.is_on(self.conn) else 0)
        self.ticket_on.set(1 if counting.mode_on(self.conn) else 0)
        self.peer.set(models.get_setting(self.conn, "link_peer") or "")
        self.group_sets.set(1 if models.get_setting(self.conn, "group_sets", "1") == "1" else 0)
        self.hundreds.set(1 if models.get_setting(self.conn, "cash_hundreds", "1") == "1" else 0)
        self.update_link_info()
        self.shop.set(models.shop_name(self.conn))
        self._snapshot = self.shop.get()
        on = models.pay_methods(self.conn)
        for m, var in self.pay_on.items():
            var.set(1 if m in on else 0)
        files = db.list_backups()
        latest = os.path.basename(files[0]) if files else "없음"
        self.backup_info.configure(text=f"저장 위치: {paths.backup_dir()}\n백업 파일 {len(files)}개 · 가장 최근: {latest}")

    def has_unsaved(self) -> bool:
        return (self.shop.get().strip() != self._snapshot.strip()) or bool(self.pw_new.get())

    def save_shop(self):
        name = " ".join(self.shop.get().split())
        if not name:
            dialogs.warn("이름을 넣어 주세요.", self.app.root)
            return
        if len(name) > 40:
            dialogs.warn("이름이 너무 길어요. 40글자까지 쓸 수 있어요.", self.app.root)
            return
        models.set_setting(self.conn, "shop_name", name)
        self._snapshot = name
        self.app.mark_changed("settings")
        self.app.flash_status("이름을 저장했어요.")

    def save_pay(self):
        """현금 / 카드 / 계좌이체 on or off (saved right away; at least one stays on)."""
        want = [m for m, var in self.pay_on.items() if var.get()]
        try:
            on = models.set_pay_methods(self.conn, want)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            for m, var in self.pay_on.items():
                var.set(1 if m in models.pay_methods(self.conn) else 0)
            return
        self.app.mark_changed("settings")
        self.app.flash_status("계산 방법: " + " · ".join(on))

    def open_password(self):
        """[비밀번호 바꾸기]: a window with the three boxes."""
        d = dialogs._Modal(self.app.root, "비밀번호 바꾸기")
        grid = tk.Frame(d, bg=retro.PANEL)
        grid.pack(padx=16, pady=(14, 6))
        first = None
        for r, (text, var) in enumerate((("지금 비밀번호", self.pw_old), ("새 비밀번호", self.pw_new),
                                        ("새 비밀번호 한 번 더", self.pw_new2))):
            retro.label(grid, text, font="bold", bg=retro.PANEL).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
            e = retro.entry(grid, width=20, var=var, show="*")
            e.grid(row=r, column=1, sticky="w", pady=3)
            first = first or e
        row = tk.Frame(d, bg=retro.PANEL)
        row.pack(pady=(8, 12))

        def ok():
            if self.change_password(parent=d):
                d.destroy()

        def cancel():
            for v in (self.pw_old, self.pw_new, self.pw_new2):
                v.set("")
            d.destroy()
        retro.button(row, "바꾸기", ok, width=8, bg=retro.PRIMARY).pack(side="left", padx=6)
        retro.button(row, "취소", cancel, width=8).pack(side="left", padx=6)
        d.protocol("WM_DELETE_WINDOW", cancel)
        d.first_focus = first
        d.run()

    def change_password(self, parent=None) -> bool:
        parent = parent or self.app.root
        if not models.check_password(self.conn, self.pw_old.get()):
            dialogs.warn("지금 비밀번호가 맞지 않아요.", parent)
            return False
        if self.pw_new.get() != self.pw_new2.get():
            dialogs.warn("새 비밀번호 두 개가 서로 달라요.", parent)
            return False
        try:
            models.set_password(self.conn, self.pw_new.get())
        except models.UserError as e:
            dialogs.warn(str(e), parent)
            return False
        for v in (self.pw_old, self.pw_new, self.pw_new2):
            v.set("")
        dialogs.info("비밀번호를 바꿨어요.", parent)
        return True

    def backup(self):
        def done(path):
            self.reload()
            dialogs.info(f"백업을 만들었어요!\n{os.path.basename(path)}", self.app.root)
        self.app.run_job(lambda c: db.make_backup(c, "sales"), button=self.backup_btn,
                         status="백업하는 중…", write=True, name="backup", on_done=done)

    def show_schedule(self):
        from .. import autostart
        from .autostart_ui import summary
        self.sched_lbl.configure(text=summary(autostart.load()))

    def show_character(self):
        from .. import characters
        self.char_lbl.configure(text=characters.summary())

    def pick_character(self):
        character_ui.pick_character(self.app.root)
        self.show_character()

    def reset_character(self):
        character_ui.reset(self.app.root)
        self.show_character()

    def open_live(self):
        from . import live_ui
        live_ui.start(self.app)

    def edit_live_site(self):
        from . import live_ui
        if live_ui.ask_site(self.app.root, self.conn):
            self.app.flash_status("사이트 주소를 저장했어요.")

    def open_tutorial(self):
        from . import tutorial
        if tutorial.open_from(self.conn, self.app.root):
            self.app.flash_status("체험판 창을 여는 중이에요…")

    def open_coach(self):
        from . import tutorial
        from .coach_ui import CoachWindow
        if not tutorial.allowed(self.conn):
            dialogs.info(tutorial.NOT_HERE, self.app.root)
            return
        CoachWindow.open(self.app.root)

    def open_plugins(self):
        from .. import counting
        d = plugin_ui.PluginDialog(self.app.root)
        d.run()
        self.refresh_plugins()
        if "counting" in d.changed and counting.needs_price(self.conn):
            from . import counting_ui          # just downloaded: the 입장권 price first
            counting_ui.setup_tickets(self.app)

    def refresh_plugins(self):
        """After a code: the switches show what may be used now."""
        from .. import tables
        self.link_on.set(1 if self.app.customer_on() else 0)
        self.table_on.set(1 if tables.is_on(self.conn) else 0)
        from .. import counting
        self.ticket_on.set(1 if counting.mode_on(self.conn) else 0)
        self.app.mark_changed("products")   # a new 입장권 POS: the 입장권 buttons
        self.app.restart_link()
        self.app.tables_changed()
        self.update_link_info()

    def edit_schedule(self):
        if not plugin_ui.require(self.app.root, "autostart"):
            return
        from .autostart_ui import edit_schedule
        edit_schedule(self.app.root, "cashier")
        self.show_schedule()

    def restore(self):
        path = filepick.ask_open(self.app.root, "불러올 백업 고르기", (".db",), "백업 파일",
                                 initialdir=paths.backup_dir())
        if not path:
            return
        if not dialogs.yesno("백업을 불러오면 지금 데이터가 백업 때 내용으로 바뀌어요.\n계속할까요?", self.app.root):
            return
        if not dialogs.yesno("정말 불러올까요? 지금 데이터는 먼저 따로 백업해 둘게요.", self.app.root):
            return

        def job(c):
            db.make_backup(c, "before_restore", keep=10)
            try:
                db.restore_from(path, c)
            except ValueError:
                raise models.UserError("이 파일은 매출 전표기 백업이 아니에요.") from None

        def done(_):
            self.app.cart.lines = []
            rec = cart_mod.load_draft(self.conn)
            if rec.lines:
                cart_mod.restore(self.app.cart, rec)
            self.app.mark_changed("products", "slips", "settings")
            self.app.tabs["sell"].render_cart()
            dialogs.info("백업을 불러왔어요!", self.app.root)
        self.app.run_job(job, button=self.restore_btn, status="백업 불러오는 중…", write=True,
                         name="restore", on_done=done)


def _skin_card(parent, key, current, on_pick):
    """A small picture of skin ``key`` in its own colours (top bar, total box, buttons)."""
    c = retro.SKINS[key]
    card = tk.Frame(parent, bg=c["BG"], bd=0, highlightthickness=3, cursor="hand2",
                    highlightbackground=retro.PRIMARY if key == current else retro.BORDER)
    tk.Label(card, text="매출 전표기", bg=c.get("HEAD_BG", c["NAVY"]), fg=c.get("HEAD_FG", c["WHITE"]), anchor="w", padx=6,
             font=retro.F["small"]).pack(fill="x")
    body = tk.Frame(card, bg=c["BG"])
    body.pack(fill="both", padx=6, pady=6)
    tk.Label(body, text="12,500원", bg=c["DIGITAL_BG"], fg=c["AMBER"], font=retro.F["bold"],
             width=9, anchor="e", padx=4, relief="sunken" if c["raised"] else "flat").pack(fill="x")
    btns = tk.Frame(body, bg=c["BG"])
    btns.pack(fill="x", pady=(5, 0))
    for cat in ("음료", "세트"):
        bg = c["CATEGORY_COLORS"][cat]
        tk.Label(btns, text=cat, bg=bg, fg=c["WHITE"] if retro.is_dark(bg) else c["BLACK"], width=4,
                 font=retro.F["small"], relief="raised" if c["raised"] else "flat", bd=2).pack(side="left", padx=1)
    tk.Label(btns, text="완료", bg=c["PRIMARY"], fg=c["WHITE"], width=4, font=retro.F["small"],
             relief="raised" if c["raised"] else "flat", bd=2).pack(side="right", padx=1)
    name = retro.SKIN_NAMES[key] + " 스킨" + ("  ✔" if key == current else "")
    tk.Label(card, text=name, bg=retro.PANEL, fg=retro.BLACK, font=retro.F["bold"], pady=4).pack(fill="x")
    for w in [card] + list(card.winfo_children()) + list(body.winfo_children()) + list(btns.winfo_children()):
        w.bind("<Button-1>", lambda e, k=key: on_pick(k))
    return card


def pick_skin(parent, current):
    """Returns the chosen skin key, or None."""
    d = dialogs._Modal(parent, "화면 스킨 고르기")
    retro.label(d, "마음에 드는 화면을 눌러 주세요.", font="bold", bg=retro.PANEL).pack(padx=16, pady=(14, 8))
    grid = tk.Frame(d, bg=retro.PANEL)
    grid.pack(padx=12)

    def pick(k):
        d.result = k
        d.destroy()
    d.cards = {}
    for i, key in enumerate(retro.SKIN_NAMES):
        card = _skin_card(grid, key, current, pick)
        card.grid(row=i // 3, column=i % 3, padx=6, pady=6, sticky="nsew")
        d.cards[key] = card
    retro.button(d, "닫기", d.cancel, width=8).pack(pady=(6, 12))
    return d.run()
