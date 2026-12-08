"""체험판 (practice program): 전표콩 asks "당신의 역할은 무엇인가요?" and teaches
each role on pretend data. Nothing is saved to the real sales file: the
체험판 runs as its own window (``SalesSlip.exe --tutorial``) with a throwaway
data folder that is deleted when it closes.

- 계산  → the real 판매하기 screen with 전표콩's step-by-step guide
- 주방  → "주방은 테이블 확인을 하지 않아요, 재고만 알려주면 돼요" + the real
          kitchen screen with [재고 알림] on pretend menus
- 문지기 → the real 테이블 관리 screen on pretend tables. Guests sit down and
          leave (handing over the 주문서) — by the buttons here, or by a coach
          on another laptop ([설정] → [체험판 지시하기], app/practice.py)
- 서빙  → nothing to learn on the program

The coach can also switch this window to a practice screen (문지기 / 주방 /
계산 / 처음 화면).
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk

from .. import practice
from . import dialogs, retro

log = logging.getLogger("salesslip")

HELLO = "안녕하세요! 전표콩이에요.\n당신의 역할은 무엇인가요?"
SERVING = "아 죄송하지만 본 프로그램을 배우실 필요가 없어요.\n죄송해요, 그냥 주문서를 제대로 전달해주세요."
KITCHEN_INTRO = "주방은 테이블 확인을 하지 않아요, 재고만 알려주면 돼요."
DOOR_INTRO = ("문지기는 출구에 서 있어요.\n"
              "① 손님이 나가면서 주문서를 줘요.\n"
              "② 주문서에 적힌 테이블 번호를 화면에서 눌러요.\n"
              "③ '비어 있음으로 바꿀까요?' → [예]\n"
              "아직 손님이 앉아 있는 테이블은 누르면 안 돼요!")
ROLES = (("계산", "cashier", "SOFT_PRIMARY"), ("주방", "kitchen", "WARM_BG"),
         ("문지기", "door", "OK_BG"), ("서빙", "serving", "INFO_BG"))
POLL_MS = 200

# The 체험판 is for the class that sells with 지혜's 22's menu: it opens only on
# a PC where that owner data is put in, and practises on a copy of that menu.
SHOP = "지혜's 22"
NOT_HERE = ("체험판은 지혜's 22 데이터가 들어 있는 반에서만 할 수 있어요.\n"
            "[설정] → [데이터 불러오기]로 지혜's 22 파일을 먼저 넣어 주세요.")
QUICK_CASH = (1000, 5000, 10000, 50000)
UNLOCKED = False      # set once the admin opened the 수험용 lock (passed on to a restarted window)


def josa(word: str, pair: str) -> str:
    """word + the right particle: josa("에그마요", "이/가") -> "에그마요가"."""
    a, b = pair.split("/")
    ch = word[-1:] if word else ""
    code = ord(ch) - 0xAC00 if ch else -1
    has_final = 0 <= code < 11172 and code % 28 != 0
    if pair == "으로/로" and has_final and code % 28 == 8:      # ㄹ받침: 로
        return word + b
    return word + (a if has_final else b)


def _norm(text) -> str:
    return "".join(str(text or "").replace("\u2019", "'").replace("\u2018", "'").split()).lower()


def allowed(conn) -> bool:
    """Is 지혜's 22's data put in on this PC (shop name + its menu)?"""
    from .. import models
    if _norm(models.get_setting(conn, "shop_name")) != _norm(SHOP):
        return False
    return any(not p["is_set"] for p in models.list_products(conn))


class Lesson:
    """What 전표콩 says, made from the shop's own menu (names, prices, sets)."""

    def __init__(self, conn):
        from .. import models
        prods = [p for p in models.list_products(conn) if p["is_quick"]] or models.list_products(conn)
        normal = [p for p in prods if not p["is_set"]]
        sets = [p for p in prods if p["is_set"]]
        food = [p for p in normal if p["category"] == "음식"] or normal
        drink = [p for p in normal if p["category"] == "음료" and p["id"] != food[0]["id"]] or \
            [p for p in normal if p["id"] != food[0]["id"]] or normal
        self.item1, self.item2 = food[0]["name"], drink[0]["name"]
        total = food[0]["price"] + drink[0]["price"]
        self.set_name, self.pick = "", ""
        if sets:
            st = sets[0]
            self.set_name = st["name"]
            total += st["price"]
            for slot in models.get_set_slots(conn, st["id"]):
                opts = [o["name"] for o in slot["options"]]
                if len(opts) > 1:
                    self.pick = opts[1] if len(opts) > 1 else opts[0]
                    break
        self.grouped = models.get_setting(conn, "group_sets", "0") == "1"
        self.total = total
        self.paid = next((c for c in QUICK_CASH if c >= total), QUICK_CASH[-1])
        self.kitchen_item = food[0]["name"]
        self.kitchen_menu = [(p["id"], p["name"], p["category"]) for p in normal]

    def cashier_steps(self) -> list[str]:
        i1, i2 = self.item1, self.item2
        if self.set_name:
            pick = f" 음료는 {josa(self.pick, '으로/로')}!" if self.pick else ""
            how = (f"[세트 메뉴] 버튼 → {self.set_name}" if self.grouped else f"[{self.set_name}] 버튼") + \
                (f" → {josa(self.pick, '을/를')} 골라요." if self.pick else " 버튼을 눌러요.")
            third = f"③ '{self.set_name}도 하나요.{pick}'\n{how}"
        else:
            third = f"③ '{i1} 하나 더요!'\n[{i1}] 버튼을 한 번 더 눌러요."
        change = self.paid - self.total
        return [
            f"① 손님이 '{i1} 하나 주세요' 했어요.\n왼쪽 [{i1}] 버튼을 눌러 장바구니에 담아요.",
            f"② '{i2}도 주세요!'\n[{i2}] 버튼을 눌러요.",
            third,
            "④ 다 담았으면 [받을 금액 보기] 버튼을 눌러요. (Enter 키도 돼요)",
            f"⑤ 손님이 {self.paid:,}원을 냈어요.\n[{self.paid:,}] 버튼을 눌러요.",
            f"⑥ 거스름돈 {change:,}원이 맞는지 보고 [판매 완료]를 눌러요.",
            "⑦ 잘했어요! 화면에 나온 주문 번호를 주문서에 적고,\n거스름돈과 주문서를 손님께 드려요.",
        ]

    def kitchen_steps(self) -> list[tuple[str, tuple[str, str]]]:
        k = self.kitchen_item
        return [
            (f"{josa(k, '이/가')} 조금밖에 안 남았어요!\n위쪽 [재고 알림] → [{k}] → [재고 부족]을 눌러요.", (k, "low")),
            (f"이제 {josa(k, '이/가')} 다 떨어졌어요.\n[재고 알림] → [{k}] → [다 떨어짐]을 눌러요.", (k, "out")),
            (f"{josa(k, '을/를')} 새로 만들었어요!\n[재고 알림] → [{k}] → [다시 있음]을 눌러요.", (k, "")),
        ]


KITCHEN_DONE = ("잘했어요! 계산대에 알림이 가면 계산하는 사람이 다른 메뉴를 추천해요.\n"
                "주방은 이것만 하면 돼요. 테이블 그림은 안 봐도 돼요.")


def command(role: str = "", menu_path: str = "", then: str = "") -> list[str]:
    """How to start the 체험판 as its own program (exe or python main.py)."""
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        main = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "main.py")
        cmd = [sys.executable, main]
    from .. import paths
    cmd += ["--data-dir", paths.data_dir(create=False), "--tutorial"]
    if UNLOCKED:                      # the admin already opened the 수험용 lock in this 체험판
        cmd.append("--tutorial-unlocked")
    if role:
        cmd += ["--tutorial-role", role]
    if menu_path:
        cmd += ["--tutorial-menu", menu_path]
    if then:                          # a coach's table command that came on the 계산 screen
        cmd += ["--tutorial-do", then]
    return cmd


def save_menu(conn) -> str:
    """This PC's menu (지혜's 22) as a file for the 체험판 copy. Returns its path."""
    import json
    from .. import owner
    fd, path = tempfile.mkstemp(prefix="salesslip_practice_menu_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(owner.export_menu(conn), f, ensure_ascii=False)
    return path


def open_from(conn, parent) -> bool:
    """[체험판 들어가기] in 설정: only where 지혜's 22's data is put in."""
    if not allowed(conn):
        dialogs.info(NOT_HERE, parent)
        return False
    try:
        path = save_menu(conn)
    except OSError:
        log.exception("tutorial menu not saved")
        dialogs.error("체험판을 열지 못했어요. 다시 해 보세요.", parent)
        return False
    return launch("", parent, path)


def launch(role: str = "", parent=None, menu_path: str = "", then: str = "") -> bool:
    """Open the 체험판 window (a separate program: the real sales stay untouched)."""
    try:
        subprocess.Popen(command(role, menu_path, then), close_fds=True)
        return True
    except OSError:
        log.exception("tutorial start failed")
        if parent is not None:
            dialogs.error("체험판을 열지 못했어요. 다시 해 보세요.", parent)
        return False


def load_menu(conn, menu_path: str) -> bool:
    """Put the copied menu in the throwaway practice file. False if it is missing."""
    import json
    from .. import owner
    try:
        with open(menu_path, encoding="utf-8") as f:
            menu = json.load(f)
        owner.apply(conn, menu)
        return allowed(conn)
    except (OSError, ValueError, KeyError, TypeError, owner.OwnerError):
        log.exception("tutorial menu not loaded")
        return False


def _to_front(root):
    """Open in front of the main program (it may be full screen in 포스기 모드)."""
    try:
        root.lift()
        root.attributes("-topmost", True)
        root.after(1000, lambda: root.attributes("-topmost", False))
        root.focus_force()
    except tk.TclError:
        pass


def parse_then(text: str):
    """'seat:3' -> ('seat', 3); anything else -> None."""
    op, _, no = str(text or "").partition(":")
    if op not in ("seat", "leave", "seat_random", "leave_random", "reset"):
        return None
    try:
        return op, (int(no) if no else None)
    except ValueError:
        return None


def admin_hash(data_dir: str) -> str:
    """The admin password (hash only) of the real sales file in ``data_dir``,
    read without changing anything. '' if there is none."""
    import sqlite3
    from urllib.request import pathname2url
    path = os.path.join(data_dir, "sales.db")
    if not os.path.exists(path):
        return ""
    try:
        c = sqlite3.connect(f"file:{pathname2url(os.path.abspath(path))}?mode=ro", uri=True, timeout=3)
        try:
            row = c.execute("SELECT value FROM settings WHERE key = 'admin_password'").fetchone()
        finally:
            c.close()
    except sqlite3.Error:
        log.exception("practice: admin password not read")
        return ""
    return str(row[0]) if row and row[0] else ""


def run(role: str = "", menu_path: str = "", then: str = "", unlocked: bool = False) -> int:
    """``--tutorial``: the whole 체험판 program."""
    global UNLOCKED
    from .. import db, guard, paths
    UNLOCKED = bool(unlocked)
    pw_hash = admin_hash(paths.data_dir(create=False))     # before the throwaway folder takes over
    tmp = tempfile.mkdtemp(prefix="salesslip_practice_")
    paths.set_data_dir(tmp)
    guard.setup_logging()
    root = tk.Tk()
    root.title("매출 전표기 체험판")
    root.minsize(800, 600)
    from .main_window import fit_to_screen, set_icon
    fit_to_screen(root)
    retro.init(root)
    set_icon(root)
    root.report_callback_exception = guard.make_tk_callback_handler(lambda m: dialogs.error(m, root))
    conn = db.connect(paths.db_path())
    tut = None
    try:
        if not menu_path or not load_menu(conn, menu_path):
            root.withdraw()
            dialogs.info(NOT_HERE, root)
            return 1
        tut = Tutorial(root, conn, menu_path, pw_hash=pw_hash)
        tut.start(role)
        cmd = parse_then(then)
        if cmd:
            tut.do(*cmd)
        root.after(300, lambda: _to_front(root))
        root.mainloop()
    finally:
        if tut is not None:
            tut.stop()
        try:
            root.destroy()
        except tk.TclError:
            pass                             # already closed by the window
        try:
            conn.close()
        except Exception:
            pass
        guard.setup_logging(os.path.join(tempfile.gettempdir(), "salesslip_practice.log"))
        shutil.rmtree(tmp, ignore_errors=True)
        if menu_path and not (tut is not None and tut.handed_on):
            try:
                os.remove(menu_path)         # the next 체험판 window did not take it over
            except OSError:
                pass
    return 0


def face(widget, name: str, sub: int = 1):
    """전표콩's picture. Always shown in the 체험판, whatever the skin."""
    cache = widget._root().__dict__.setdefault("_tutorial_faces", {})    # pictures belong to one Tk
    key = (name, sub)
    if key not in cache:
        from .. import paths
        try:
            img = tk.PhotoImage(master=widget, file=paths.resource_path("assets", name))
            cache[key] = img.subsample(sub, sub) if sub > 1 else img
        except tk.TclError:
            cache[key] = None
    return cache[key]


class Bubble(tk.Frame):
    """전표콩 + a speech bubble."""

    def __init__(self, parent, text="", big=False, bg=None):
        bg = bg or retro.PANEL
        super().__init__(parent, bg=bg)
        self.big = big
        self.pic = tk.Label(self, bg=bg, bd=0)
        self.pic.pack(side="left", padx=(6, 8))
        self.cheer(False)
        box = tk.Frame(self, bg=retro.WHITE, highlightthickness=2, highlightbackground=retro.ACCENT)
        box.pack(side="left", fill="both", expand=True)
        self.lbl = tk.Label(box, text=text, bg=retro.WHITE, fg=retro.BLACK, justify="left", anchor="w",
                            font=retro.F["c_mid" if big else "button"], padx=12, pady=8, wraplength=640)
        self.lbl.pack(fill="both", expand=True)

    def cheer(self, on: bool):
        """신난 전표콩 (a right answer) or the usual one."""
        name = "mascot_cheer.png" if on else "mascot.png"
        img = face(self, name, 2 if self.big else 3)
        if img is not None:
            self.pic.configure(image=img)
            self.pic.image = img

    def say(self, text, fg=None, cheer=False):
        self.lbl.configure(text=text, fg=fg or retro.BLACK)
        self.cheer(cheer)


class Tutorial:
    def __init__(self, root, conn, menu_path: str = "", pw_hash: str = ""):
        self.root = root
        self.pw_hash = pw_hash           # this PC's admin password: opens the 수험용 lock
        self.watch = practice.AdminWatch()
        self.lock = None                 # the 수험용 lock screen while it is shown
        self._watch_tries = 0
        self.conn = conn
        self.menu_path = menu_path
        self.handed_on = False           # True: a restarted 체험판 window took the menu file over
        self.lesson = Lesson(conn)
        self.screen = "menu"
        self.frame = None
        self.manager = None              # the real table / kitchen screen
        self.door = practice.DoorPractice()
        self.kitchen = practice.KitchenPractice(self.lesson.kitchen_menu)
        self.k_steps = self.lesson.kitchen_steps()
        self.k_step = 0
        self.trainee = practice.PracticeTrainee()
        self.note = ""
        self._tries = 0
        self._job = None
        self._closed = False
        self.coach_lbl = None
        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ----------------------------------------------------------- program
    def start(self, role: str = ""):
        self._listen()
        self._watch()
        self._poll()
        {"door": self.show_door, "kitchen": self.show_kitchen,
         "cashier": self.show_cashier}.get(role, self.show_menu)()

    def _listen(self):
        """Wait for a coach. (Just after a restart the old window may still hold the port.)"""
        if self._closed:
            return
        if self.trainee.start():
            return
        self._tries += 1
        if self._tries < 12:
            self.root.after(500, self._listen)
        else:
            log.warning("practice: no coach link (%s)", self.trainee.error)

    def _watch(self):
        """Listen for the 관리자 PC. (The port may be busy for a moment after a restart,
        or for good when this PC also runs as a connected laptop: then try now and then.)"""
        if self._closed or UNLOCKED:
            return
        if self.watch.start():
            return
        self._watch_tries += 1
        if self._watch_tries == 12:
            log.warning("practice: cannot listen for the admin PC (%s)", self.watch.error)
        self.root.after(500 if self._watch_tries < 12 else 10000, self._watch)

    def lock_screen(self):
        """The 관리자 PC is here: 수험용 lock until the admin types the password."""
        from . import exam_lock
        if self.lock is not None or UNLOCKED:
            return
        log.info("practice: admin PC found (%s), exam lock on", self.watch.seen())
        self.lock = exam_lock.ExamLock(self.root, self.pw_hash, on_open=self._opened)

    def _opened(self):
        global UNLOCKED
        UNLOCKED = True
        self.lock = None
        try:
            self.watch.stop()
        except Exception:
            pass
        try:
            self.root.deiconify()
        except tk.TclError:
            pass
        _to_front(self.root)

    def stop(self):
        self._closed = True
        for part in (self.trainee, self.watch):
            try:
                part.stop()
            except Exception:
                pass

    def quit(self):
        self.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def restart(self, role: str, then: str = ""):
        """For 계산 (the real sell screen fills the window): start a fresh 체험판.
        ``then``: a coach's table command to do there ('seat:3'), so it is not lost."""
        self.stop()
        if launch(role, self.root, self.menu_path, then):
            self.handed_on = True
            self.quit()

    def _clear(self):
        if self.manager is not None:
            self.manager.close()
            self.manager = None
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        self.frame = tk.Frame(self.root, bg=retro.BG)
        self.frame.pack(fill="both", expand=True)
        return self.frame

    def _topbar(self, parent, title):
        bar = tk.Frame(parent, bg=retro.HEAD_BG)
        bar.pack(side="top", fill="x")
        tk.Label(bar, text=f"체험판 · {title}", bg=retro.HEAD_BG, fg=retro.HEAD_FG, font=retro.F["c_mid"],
                 padx=14, pady=6).pack(side="left")
        if title != "처음":
            tk.Button(bar, text="처음으로", command=self.show_menu, bg=retro.HEAD_BTN, fg=retro.HEAD_BTN_FG,
                      activebackground=retro.darker(retro.HEAD_BTN, 0.8), activeforeground=retro.HEAD_BTN_FG,
                      relief="flat", bd=0, font=retro.F["bold"], padx=14, pady=6,
                      cursor="hand2").pack(side="right", padx=4, pady=4)
        self.coach_lbl = tk.Label(bar, text="", bg=retro.HEAD_BG, fg=retro.HEAD_STATUS, font=retro.F["bold"])
        self.coach_lbl.pack(side="right", padx=10)
        tk.Label(bar, text="연습이라 진짜 판매에는 남지 않아요", bg=retro.HEAD_BG, fg=retro.HEAD_SUB,
                 font=retro.F["small"]).pack(side="right", padx=6)
        return bar

    # -------------------------------------------------------------- menu
    def show_menu(self):
        self.screen = "menu"
        f = self._clear()
        self._topbar(f, "처음")
        mid = tk.Frame(f, bg=retro.BG)
        mid.place(relx=0.5, rely=0.45, anchor="center")
        Bubble(mid, HELLO, big=True, bg=retro.BG).pack(pady=(0, 24))
        row = tk.Frame(mid, bg=retro.BG)
        row.pack()
        self.role_buttons = {}
        for text, key, color in ROLES:
            b = retro.button(row, text, lambda k=key: self.pick(k), bg=getattr(retro, color),
                             font="c_mid", width=7, pady=18)
            b.pack(side="left", padx=8)
            self.role_buttons[key] = b
        retro.button(mid, "체험판 끝내기", self.quit, font="bold").pack(pady=(26, 0))
        self._report()

    def pick(self, key):
        {"cashier": self.show_cashier, "kitchen": self.show_kitchen, "door": self.show_door,
         "serving": self.show_serving}[key]()

    def show_serving(self):
        self.screen = "serving"
        f = self._clear()
        self._topbar(f, "서빙")
        mid = tk.Frame(f, bg=retro.BG)
        mid.place(relx=0.5, rely=0.45, anchor="center")
        Bubble(mid, SERVING, big=True, bg=retro.BG).pack(pady=(0, 24))
        retro.button(mid, "처음으로", self.show_menu, font="button", width=10).pack()
        self._report()

    # ------------------------------------------------------------ 계산
    def show_cashier(self):
        """The real 판매하기 screen fills this window, so it needs a fresh start
        when it is not the first screen of this 체험판."""
        if self.frame is not None:
            self.restart("cashier")
            return
        self.screen = "cashier"
        from .main_window import App
        self.app = App(self.root, self.conn)
        self.root.title("매출 전표기 체험판 · 계산")
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.guide = CashierGuide(self)
        self._report()

    # ------------------------------------------------------------- 주방
    def show_kitchen(self):
        if self.screen == "cashier":
            self.restart("kitchen")
            return
        self.screen = "kitchen"
        self.kitchen = practice.KitchenPractice(self.lesson.kitchen_menu)
        self.k_step = 0
        f = self._clear()
        self._topbar(f, "주방")
        head = tk.Frame(f, bg=retro.PANEL)
        head.pack(side="top", fill="x")
        tk.Label(head, text=KITCHEN_INTRO, bg=retro.PANEL, fg=retro.ERROR_FG, font=retro.F["button"],
                 anchor="w", padx=12, pady=4).pack(fill="x")
        self.k_bubble = Bubble(head, self.k_steps[0][0])
        self.k_bubble.pack(fill="x", padx=8, pady=(0, 6))
        body = tk.Frame(f, bg=retro.BG)
        body.pack(fill="both", expand=True)
        lk = practice.PracticeScreenLink(self.door, self.kitchen, on_tap=self._kitchen_tap,
                                         on_stock=self._kitchen_stock)
        from .table_ui import ManagerScreen
        self.manager = ManagerScreen(body, lk, on_quit=self.show_menu, role="kitchen", sound=lambda w: None)
        self.manager.status_lbl.pack_forget()   # no real cashier in the 체험판
        self.manager.board.pack_forget()        # the kitchen does not look at the tables
        self.manager.count_lbl.pack_forget()
        self.manager.hint_lbl.pack_forget()
        tk.Label(self.manager.frame, text="주방은 테이블 그림을 안 봐요.\n위쪽 [재고 알림] 버튼만 쓰면 돼요.",
                 bg=retro.BG, fg=retro.GREY_TEXT, font=retro.F["c_mid"]).pack(expand=True)
        self._report()

    def _kitchen_tap(self, no, want, right, msg):
        self.k_bubble.say("주방은 테이블을 누르지 않아도 돼요.\n" + self.k_steps[min(self.k_step, len(self.k_steps) - 1)][0],
                          fg=retro.ERROR_FG)

    def _kitchen_stock(self, name, level):
        if self.k_step >= len(self.k_steps):
            self.k_bubble.say(f"'{name}' 알림을 보냈어요. " + KITCHEN_DONE)
            self._report()
            return
        text, want = self.k_steps[self.k_step]
        if (name, level) == want:
            self.k_step += 1
            nxt = self.k_steps[self.k_step][0] if self.k_step < len(self.k_steps) else KITCHEN_DONE
            self.k_bubble.say("좋아요! " + nxt, fg=retro.PRIMARY if self.k_step >= len(self.k_steps) else None,
                              cheer=True)
        else:
            from .. import stock
            got = stock.level_name(level) if level else "다시 있음"
            self.k_bubble.say(f"앗, '{name}'을(를) '{got}'(으)로 보냈어요. 다시 해 봐요!\n" + text,
                              fg=retro.ERROR_FG)
        self._report()

    # ----------------------------------------------------------- 문지기
    def show_door(self, coach: bool = False):
        if self.screen == "cashier":
            self.restart("door")
            return
        self.screen = "door"
        if not coach and not any(t["busy"] for t in self.door.tables.values()):
            for _ in range(4):                 # a few guests are already eating
                self.door.seat_random()
        f = self._clear()
        self._topbar(f, "문지기")
        head = tk.Frame(f, bg=retro.PANEL)
        head.pack(side="top", fill="x")
        top = tk.Frame(head, bg=retro.PANEL)
        top.pack(fill="x", padx=8, pady=(6, 2))
        self.d_bubble = Bubble(top, DOOR_INTRO)
        self.d_bubble.pack(side="left", fill="both", expand=True)
        hand = tk.Frame(top, bg=retro.PANEL)
        hand.pack(side="left", padx=(10, 0), fill="y")
        retro.label(hand, "내 손에 있는 주문서", font="bold", bg=retro.PANEL).pack(anchor="w")
        self.hand_f = tk.Frame(hand, bg=retro.PANEL)
        self.hand_f.pack(anchor="w", pady=2)
        self.score_lbl = retro.label(hand, "", font="button", bg=retro.PANEL, fg=retro.PRIMARY)
        self.score_lbl.pack(anchor="w", pady=(4, 0))
        row = tk.Frame(head, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=(2, 6))
        retro.label(row, "혼자 연습:", font="bold", bg=retro.PANEL).pack(side="left")
        retro.button(row, "손님 앉히기", lambda: self.door_cmd("seat_random"), bg=retro.SOFT_PRIMARY).pack(
            side="left", padx=4)
        retro.button(row, "손님이 \"주문서를 주고 나감\"", lambda: self.door_cmd("leave_random"),
                     bg=retro.WARM_BG).pack(side="left", padx=4)
        retro.button(row, "처음부터", lambda: self.door_cmd("reset")).pack(side="left", padx=4)
        retro.label(row, "(지시하는 사람이 있으면 그 사람이 정해 줘요)", font="small", bg=retro.PANEL,
                    fg=retro.GREY_TEXT).pack(side="left", padx=6)
        body = tk.Frame(f, bg=retro.BG)
        body.pack(fill="both", expand=True)
        lk = practice.PracticeScreenLink(self.door, on_tap=self._door_tap)
        from .table_ui import ManagerScreen
        self.manager = ManagerScreen(body, lk, on_quit=self.show_menu, role="table")
        self.manager.status_lbl.pack_forget()   # no real cashier in the 체험판
        self._show_hand()

    def door_cmd(self, op, no=None, coach=False):
        before = list(self.door.hand)
        why = self.door.apply(op, no)
        if coach:
            self.note = why                    # shown on the coach's screen

        if self.screen != "door":
            return why
        if why:
            self.d_bubble.say(why, fg=retro.ERROR_FG)
        elif op in ("leave", "leave_random"):
            new = [n for n in self.door.hand if n not in before] or self.door.hand[-1:]
            if new:
                self.d_bubble.say(f"손님이 \"주문서를 주고 나감\"!\n{new[-1]}번 주문서를 받았어요. "
                                  f"화면에서 {new[-1]}번 테이블을 눌러 비워 주세요.", fg=retro.ERROR_FG)
        elif op in ("seat", "seat_random"):
            self.d_bubble.say("새 손님이 앉았어요. 손님이 나갈 때까지 기다려요.")
        elif op == "reset":
            self.d_bubble.say(DOOR_INTRO)
        self._show_hand()
        self._report()
        return why

    def _door_tap(self, no, want, right, msg):
        self.d_bubble.say(msg, fg=retro.PRIMARY if right else retro.ERROR_FG, cheer=right)
        if not right and want == "free" and "아직 앉아" in msg:
            dialogs.warn(msg, self.root)
        self._show_hand()
        self._report()

    def _show_hand(self):
        if self.screen != "door":
            return
        for w in self.hand_f.winfo_children():
            w.destroy()
        if not self.door.hand:
            retro.label(self.hand_f, "(없어요)", font="normal", bg=retro.PANEL, fg=retro.GREY_TEXT).pack(
                side="left")
        for no in self.door.hand[-6:]:
            tk.Label(self.hand_f, text=f"주문서\n{no}번", bg="#FFFDF0", fg=retro.BLACK, font=retro.F["bold"],
                     relief="solid", bd=1, padx=6, pady=2).pack(side="left", padx=2)
        s = self.door.summary()
        self.score_lbl.configure(text=f"맞음 {s['ok']} · 틀림 {s['bad']}")

    # ------------------------------------------------------------- coach
    def _poll(self):
        if self._closed:
            return
        try:
            if self.lock is None and not UNLOCKED and self.watch.seen() is not None:
                self.lock_screen()
            for cmd in self.trainee.pop_commands():
                self.do(cmd["op"], cmd.get("no"))
            if self.coach_lbl is not None and self.coach_lbl.winfo_exists():
                on = self.trainee.coach_connected()
                self.coach_lbl.configure(text="● 지시하는 사람과 연결됨" if on else "")
            self._report()
        finally:
            self._job = self.root.after(POLL_MS, self._poll)

    def do(self, op, no=None):
        """One command from the coach."""
        if op == "menu":
            if self.screen == "cashier":
                self.restart("")
            else:
                self.show_menu()
        elif op == "door":
            if self.screen != "door":
                self.show_door(coach=True)
        elif op == "kitchen":
            if self.screen != "kitchen":
                self.show_kitchen()
        elif op == "cashier":
            if self.screen != "cashier":
                self.show_cashier()
        else:                                  # a table command: on the 문지기 screen
            if self.screen == "cashier":
                self.restart("door", f"{op}:{'' if no is None else int(no)}")
                return
            if self.screen != "door":
                self.show_door(coach=True)
            self.door_cmd(op, no, coach=True)

    def _report(self):
        state = {"screen": self.screen, **self.door.summary(), "note": getattr(self, "note", "")}
        if self.screen == "kitchen":
            state["kstep"] = self.k_step
        if self.screen == "cashier" and getattr(self, "guide", None) is not None:
            state["cstep"] = self.guide.step
        self.trainee.set_state(state)


class CashierGuide(tk.Toplevel):
    """전표콩's small window over the real sell screen, one step at a time."""

    def __init__(self, tut: Tutorial):
        super().__init__(tut.root)
        self.tut = tut
        self.sell = tut.app.tabs["sell"]
        self.step = 0
        self.start_slips = self._slips()
        self.overrideredirect(True)
        self.configure(bg=retro.ACCENT)
        inner = tk.Frame(self, bg=retro.PANEL)
        inner.pack(padx=3, pady=3)
        self.steps = tut.lesson.cashier_steps()
        self.paid = tut.lesson.paid
        self.bubble = Bubble(inner, self.steps[0])
        self.bubble.lbl.configure(wraplength=380)
        self.bubble.pack(padx=6, pady=6)
        row = tk.Frame(inner, bg=retro.PANEL)
        row.pack(fill="x", padx=6, pady=(0, 6))
        self.again_btn = retro.button(row, "한 번 더", self.again, bg=retro.OK_BG)
        retro.button(row, "처음으로", lambda: tut.restart(""), font="bold").pack(side="right")
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self._place()
        self.after(300, self._tick)

    def _place(self):
        self.update_idletasks()
        r = self.tut.root
        h = self.winfo_reqheight()
        x = r.winfo_rootx() + 16                                # over the empty part of the menu buttons,
        y = r.winfo_rooty() + r.winfo_height() - h - 130       # never over the cart or the pay buttons
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _slips(self) -> int:
        return self.tut.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0]

    def _names(self):
        return [ln.name for ln in self.sell.cart.lines]

    def _check(self) -> int:
        """The step the cashier is on now."""
        s, names = self.step, self._names()
        lesson = self.tut.lesson
        third = lesson.set_name or lesson.item1
        if s >= 6:
            return 6
        if self._slips() > self.start_slips:
            return 6
        if s == 0 and lesson.item1 in names:
            s = 1
        if s == 1 and lesson.item2 in names:
            s = 2
        if s == 2 and (third in names if lesson.set_name else
                       sum(ln.qty for ln in self.sell.cart.lines if ln.name == third) >= 2):
            s = 3
        if s >= 3 and self.sell.stage != "pay":
            s = 3
        if s == 3 and self.sell.stage == "pay":
            s = 4
        if s == 4 and (self.sell.received_amount() or 0) >= self.paid:
            s = 5
        return s

    def _tick(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        s = self._check()
        if s != self.step:
            self.step = s
            self.bubble.say(self.steps[s], fg=retro.PRIMARY if s == 6 else None, cheer=s == 6)
            if s == 6:
                self.again_btn.pack(side="left")
            self._place()
            self.tut._report()
        self.after(300, self._tick)

    def again(self):
        self.step = 0
        self.start_slips = self._slips()
        self.again_btn.pack_forget()
        self.bubble.say(self.steps[0])
        self._place()
