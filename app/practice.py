"""체험판 (practice mode): pretend guests and tables for learning, and the link
that lets a coach on another laptop tell a trainee's practice screen what to
do ("3번에 손님 앉히기", "3번 손님이 주문서를 주고 나감"). Pure Python, no
tkinter. Nothing here touches the real sales file.

The doorkeeper (문지기) stands at the exit: a leaving guest hands over the paper
order slip (주문서) with the table number on it, and the doorkeeper marks that
table '비어 있음'. ``DoorPractice`` keeps the pretend tables and the slips in
the doorkeeper's hand, and checks each tap:
- a table whose guest left (its slip is in the hand) → 맞았어요, the table is free
- a table whose guest is still sitting → 틀렸어요, nothing changes (a real
  guest must never lose their table)

Network (UDP on the local Wi-Fi only, same as app/link.py):
- the **trainee** (``PracticeTrainee``, in the 체험판 window) says hello every
  second on ``COACH_PORT`` with its practice state;
- the **coach** (``PracticeCoach``, [체험판 지시하기] in 설정) remembers who said
  hello and sends commands to ``TRAINEE_PORT``, repeating each until the
  trainee's hello says it was done. Each command has an id, so a repeat is
  never done twice.
"""
from __future__ import annotations

import logging
import random
import socket
import time
import uuid

from . import link

log = logging.getLogger("salesslip")

TRAINEE_PORT = 47655      # the trainee's practice screen listens here (commands)
COACH_PORT = 47656        # the coach listens here (hellos with the practice state)
TABLES = 8
HELLO_EVERY = 1.0
CMD_RESEND = 0.4
CMD_FOR = 15.0            # a command is repeated for this long until the trainee shows it
ALIVE_SECS = 4.0
DONE_KEEP = 40            # ids of the latest commands sent back in each hello

OPS = ("door", "kitchen", "cashier", "menu", "seat", "leave", "seat_random", "leave_random", "reset")

# 연습용 메뉴 (주방 연습): id, name, category
KITCHEN_MENU = [(1, "떡볶이", "음식"), (2, "김밥", "음식"), (3, "콜라", "음료"), (4, "사이다", "음료")]


class DoorPractice:
    """Pretend tables for the doorkeeper practice."""

    def __init__(self, n: int = TABLES, rng: random.Random | None = None):
        self.n = n
        self.rng = rng or random.Random()
        self.tables = {no: {"busy": False, "left": False, "since": "", "slip": "", "order": 0}
                       for no in range(1, n + 1)}
        self.hand: list[int] = []      # table numbers on the slips the doorkeeper holds (oldest first)
        self.ok = 0
        self.bad = 0
        self._order = 0
        self.seq = 0                   # goes up on every change (screens redraw then)

    def _changed(self):
        self.seq += 1

    # ------------------------------------------------------ coach / guests
    def seat(self, no: int, now: str | None = None) -> str:
        """A new guest sits at table ``no``. Returns '' or a short Korean reason."""
        t = self.tables.get(int(no))
        if t is None:
            return f"{no}번 테이블은 없어요."
        if t["busy"]:
            return f"{no}번 테이블에는 벌써 손님이 있어요."
        self._order += 1
        t.update(busy=True, left=False, since=now or time.strftime("%H:%M"),
                 slip=f"P{self._order:04d}", order=self._order)
        self._changed()
        return ""

    def leave(self, no: int) -> str:
        """The guest at ``no`` hands over the 주문서 and goes out."""
        t = self.tables.get(int(no))
        if t is None:
            return f"{no}번 테이블은 없어요."
        if not t["busy"]:
            return f"{no}번 테이블에는 손님이 없어요."
        if t["left"]:
            return f"{no}번 손님은 벌써 나갔어요."
        t["left"] = True
        self.hand.append(int(no))
        self._changed()
        return ""

    def seat_random(self) -> str:
        free = [no for no, t in self.tables.items() if not t["busy"]]
        if not free:
            return "빈 테이블이 없어요."
        return self.seat(self.rng.choice(free))

    def leave_random(self) -> str:
        sitting = [no for no, t in self.tables.items() if t["busy"] and not t["left"]]
        if not sitting:
            return "앉아 있는 손님이 없어요."
        return self.leave(self.rng.choice(sitting))

    def reset(self) -> None:
        self.__init__(self.n, self.rng)
        self._changed()

    # ---------------------------------------------------------- doorkeeper
    def tap(self, no: int, want: str, slip: str = "") -> tuple[bool, str]:
        """The doorkeeper's tap (after the yes/no question). Returns (right?, message)."""
        t = self.tables.get(int(no))
        if t is None:
            return False, f"{no}번 테이블은 없어요."
        if want == "busy":
            if t["busy"]:
                return False, f"{no}번 테이블은 벌써 '사용 중'이에요."
            self._order += 1
            t.update(busy=True, left=False, since=time.strftime("%H:%M"), slip=f"P{self._order:04d}",
                     order=self._order)
            self._changed()
            return True, f"{no}번 테이블을 '사용 중'으로 바꿨어요. (주문 없이 앉은 손님)"
        if not t["busy"]:
            return False, f"{no}번 테이블은 벌써 비어 있어요."
        if slip and slip != t["slip"]:
            return False, f"{no}번 테이블은 그 사이에 바뀌었어요. 화면을 다시 보고 해 주세요."
        if not t["left"]:
            self.bad += 1
            self._changed()
            return False, (f"앗! {no}번 손님은 아직 앉아 있어요.\n"
                           "주문서를 받은 테이블만 비워야 해요. (진짜라면 손님 자리가 없어져요)")
        t.update(busy=False, left=False, since="", slip="", order=0)
        if int(no) in self.hand:
            self.hand.remove(int(no))
        self.ok += 1
        self._changed()
        return True, f"맞았어요! {no}번 테이블이 '비어 있음'이 됐어요."

    # ------------------------------------------------------------- views
    def wire(self) -> list[list]:
        """The table list in app/link.py's wire format (for the real table screen)."""
        return [[no, 1 if t["busy"] else 0, t["order"], t["since"], t["slip"], "", [], ""]
                for no, t in sorted(self.tables.items())]

    def summary(self) -> dict:
        return {"busy": [no for no, t in sorted(self.tables.items()) if t["busy"]],
                "left": [no for no, t in sorted(self.tables.items()) if t["left"]],
                "hand": list(self.hand), "ok": self.ok, "bad": self.bad}

    def apply(self, op: str, no=None) -> str:
        """Do one coach command on the tables. Returns '' or a reason."""
        if op == "seat":
            return self.seat(int(no))
        if op == "leave":
            return self.leave(int(no))
        if op == "seat_random":
            return self.seat_random()
        if op == "leave_random":
            return self.leave_random()
        if op == "reset":
            self.reset()
            return ""
        return ""


class KitchenPractice:
    """Pretend stock marks for the kitchen practice: {menu id: '' | 'low' | 'out'}."""

    def __init__(self, menu=KITCHEN_MENU):
        self.menu = [tuple(r) for r in menu]
        self.levels = {pid: "" for pid, _, _ in self.menu}
        self.sent: list[tuple[str, str]] = []      # (name, level) in order

    def name(self, pid: int) -> str:
        return next((n for p, n, _ in self.menu if p == int(pid)), "")

    def mark(self, pid: int, level: str) -> None:
        pid = int(pid)
        if pid in self.levels:
            self.levels[pid] = level or ""
            self.sent.append((self.name(pid), level or ""))

    def rows(self) -> list[list]:
        return [[pid, name, cat, self.levels[pid]] for pid, name, cat in self.menu]


class PracticeScreenLink:
    """Stands in for app/link.py's TableLink so the **real** table / kitchen
    screen (app/ui/table_ui.ManagerScreen) runs on pretend data."""

    code = ""

    def __init__(self, door: DoorPractice | None = None, kitchen: KitchenPractice | None = None,
                 on_tap=None, on_stock=None):
        self.door = door or DoorPractice()
        self.kitchen = kitchen
        self.on_tap = on_tap            # on_tap(no, want, right, message) — main thread
        self.on_stock = on_stock        # on_stock(name, level) — main thread

    def latest(self):
        return (self.door.seq, self.door.wire())

    def connected(self) -> bool:
        return True

    def pending(self) -> dict:
        return {}

    def picture(self, pid):
        return None

    def orders(self) -> list:
        return []

    def order_alerts(self) -> bool:
        return False

    def request(self, no: int, want: str, slip: str = "") -> None:
        right, msg = self.door.tap(no, want, slip)
        if self.on_tap:
            self.on_tap(int(no), want, right, msg)

    # kitchen (only when a KitchenPractice is given: ManagerScreen shows [재고 알림] then)
    def __getattr__(self, name):
        if name in ("send_stock", "stock_menu", "stock_pending") and self.__dict__.get("kitchen") is not None:
            return getattr(self, "_" + name)
        raise AttributeError(name)

    def _stock_menu(self):
        return self.kitchen.rows()

    def _stock_pending(self):
        return {}

    def _send_stock(self, pid: int, level: str) -> None:
        self.kitchen.mark(pid, level)
        if self.on_stock:
            self.on_stock(self.kitchen.name(pid), level or "")

    def stop(self) -> None:
        pass


# ===================================================================== network
class PracticeTrainee(link._Base):
    """In the 체험판 window: says hello to coaches, takes their commands.
    The window reads ``pop_commands()`` from its own after() loop."""

    def __init__(self, name: str | None = None, peer_ips=(), listen_port: int = TRAINEE_PORT,
                 send_port: int = COACH_PORT, use_broadcast: bool = True):
        super().__init__("", peer_ips, listen_port, send_port, use_broadcast)
        self.name = (name if name is not None else socket.gethostname())[:24]
        self.iid = uuid.uuid4().hex[:8]      # one 체험판 window (heard on several addresses)
        self._state: dict = {"screen": "menu"}
        self._done: list[str] = []
        self._queue: list[dict] = []
        self._coach = ""
        self._heard = 0.0

    def set_state(self, state: dict) -> None:
        with self._lock:
            self._state = dict(state)
        self._wake.set()

    def pop_commands(self) -> list[dict]:
        with self._lock:
            out, self._queue = self._queue, []
        return out

    def coach_connected(self) -> bool:
        with self._lock:
            return bool(self._coach) and time.monotonic() - self._heard < ALIVE_SECS + 2

    def _handle(self, msg, ip):
        if msg.get("t") != "pr-cmd":
            return
        cid, op = str(msg.get("id") or ""), msg.get("op")
        if not cid or op not in OPS:
            return
        if msg.get("to") and msg.get("to") not in (self.name, self.iid):
            return
        with self._lock:
            self._coach, self._heard = ip, time.monotonic()
            if cid in self._done:
                return
            self._done = (self._done + [cid])[-DONE_KEEP:]
            self._queue.append({"id": cid, "op": op, "no": msg.get("no")})
        self._wake.set()

    def _send_loop(self):
        while not self._stop.is_set():
            with self._lock:
                payload = link.encode("pr-hi", "", name=self.name, iid=self.iid, state=self._state,
                                      done=list(self._done))
                coach = self._coach
            targets = list(dict.fromkeys(([coach] if coach else []) + self.peer_ips + self._broadcasts()
                                         + ["127.0.0.1"]))     # a coach window on this same PC
            self._send(payload, targets)
            self._wake.wait(HELLO_EVERY)
            self._wake.clear()


class PracticeCoach(link._Base):
    """[체험판 지시하기]: sees the trainees' practice screens and sends commands."""

    def __init__(self, peer_ips=(), listen_port: int = COACH_PORT, send_port: int = TRAINEE_PORT,
                 use_broadcast: bool = True):
        super().__init__("", peer_ips, listen_port, send_port, use_broadcast)
        self._session = uuid.uuid4().hex[:6]
        self._n = 0
        self._trainees: dict[str, dict] = {}       # window id -> {"ip", "name", "state", "done", "at"}
        self._cmds: list[dict] = []                # waiting for the trainee: {"key","msg","id","at"}

    def trainees(self) -> list[dict]:
        """Trainees heard lately: [{"key", "ip", "name", "state"}], by name."""
        now = time.monotonic()
        with self._lock:
            out = [{"key": k, "ip": t["ip"], "name": t["name"], "state": dict(t["state"])}
                   for k, t in self._trainees.items() if now - t["at"] < ALIVE_SECS]
        return sorted(out, key=lambda t: (t["name"], t["ip"], t["key"]))

    def send(self, key: str, op: str, no=None) -> str:
        """Queue one command for the trainee ``key`` (from trainees()). Returns its id."""
        if op not in OPS:
            raise ValueError(op)
        with self._lock:
            self._n += 1
            cid = f"{self._session}-{self._n}"
            msg = link.encode("pr-cmd", "", id=cid, op=op, no=no, to=key)
            self._cmds.append({"key": key, "msg": msg, "id": cid, "at": time.monotonic()})
        self._wake.set()
        return cid

    def waiting(self, key: str | None = None) -> int:
        """Commands not done yet (for ``key``, or for everyone)."""
        with self._lock:
            return sum(1 for c in self._cmds if key is None or c["key"] == key)

    def _handle(self, msg, ip):
        if msg.get("t") != "pr-hi":
            return
        state = msg.get("state") if isinstance(msg.get("state"), dict) else {}
        done = {str(d) for d in msg.get("done") or [] if isinstance(d, str)}
        key = str(msg.get("iid") or ip)[:16]
        with self._lock:
            old = self._trainees.get(key)
            # the same window heard as 127.0.0.1 and on Wi-Fi: keep the Wi-Fi address
            if old and ip.startswith("127.") and not old["ip"].startswith("127."):
                ip = old["ip"]
            self._trainees[key] = {"ip": ip, "name": str(msg.get("name") or ip)[:24], "state": state,
                                   "done": done, "at": time.monotonic()}
            self._cmds = [c for c in self._cmds if not (c["key"] == key and c["id"] in done)]

    def _send_loop(self):
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                self._cmds = [c for c in self._cmds if now - c["at"] < CMD_FOR]
                first: dict[str, bytes] = {}       # one at a time per trainee: "앉히기" before "나감"
                for c in self._cmds:
                    first.setdefault(c["key"], c["msg"])
                todo = [(self._trainees[k]["ip"], msg) for k, msg in first.items() if k in self._trainees]
            for ip, msg in todo:
                self._send(msg, [ip])
            self._wake.wait(CMD_RESEND if todo else 1.0)
            self._wake.clear()


class AdminWatch(link._Base):
    """In the 체험판 window: notices the 관리자 PC — another laptop whose program
    sends roles to connected laptops ("assign" packets on ``link.DEVICE_PORT``).
    Then the 체험판 locks itself (app/ui/exam_lock.py). Only listens; sends nothing.
    Packets from this PC itself are ignored (the admin PC's own 체험판 is not locked)."""

    def __init__(self, listen_port: int = link.DEVICE_PORT, ignore_own: bool = True):
        super().__init__("", (), listen_port, 0, use_broadcast=False)
        self.ignore_own = ignore_own
        self._admin: str | None = None       # name of the 관리자 PC once heard
        self._own: set[str] = set()
        self._own_at = -1e9

    def seen(self) -> str | None:
        """None until a 관리자 PC was heard; then its name ('' if it sent none)."""
        with self._lock:
            return self._admin

    def _own_ips(self) -> set[str]:
        now = time.monotonic()
        if now - self._own_at > 10:          # adapters change when Wi-Fi joins
            self._own = set(link.local_ipv4())
            self._own_at = now
        return self._own

    def _handle(self, msg, ip):
        if msg.get("t") != "assign" or not isinstance(msg.get("devs"), dict):
            return
        if self.ignore_own and (ip.startswith("127.") or ip in self._own_ips()):
            return
        with self._lock:
            if self._admin is None:
                self._admin = str(msg.get("admin") or "")[:40]

    def _send_loop(self):
        while not self._stop.is_set():
            self._stop.wait(1.0)
