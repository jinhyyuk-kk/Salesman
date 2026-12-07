"""Customer screen link between two laptops on the same Wi-Fi or hotspot,
with no server and no internet (pure Python, no tkinter).

How it works (UDP on the local network only):
- The **customer laptop** (``DisplayLink``) says "hello" every 2 s by
  broadcast (and to a typed address, if any) on ``CASHIER_PORT``.
- The **cashier laptop** (``CashierLink``) listens for hellos, remembers who
  said hello, and sends the screen state to them (and by broadcast) on
  ``DISPLAY_PORT`` whenever the cart changes, plus once a second.
- A **table-manager laptop** (``TableLink``) works the same way: it says
  "hello" with role "table", gets the table list on ``TABLE_PORT`` and sends
  taps ("free table 3") to the cashier, repeating them until the list shows
  the change. The cashier's main thread applies them (``pop_requests``).
- Both sides carry a 4-digit link number so two booths side by side do not
  mix up their screens.

Background threads only touch sockets and plain Python data. The UI reads
``latest()`` / ``displays()`` from its own ``after()`` loop (never the other
way round).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import socket
import threading
import time

log = logging.getLogger("salesslip")

MAGIC = "SALESSLIP-LINK-1"
CASHIER_PORT = 47651      # cashier listens here (hello from customer screens)
DISPLAY_PORT = 47652      # customer screen listens here (screen state)
TABLE_PORT = 47653        # table-manager laptop listens here (table list)
DEVICE_PORT = 47654       # connected laptops listen here (roles, menu, answers, leaderboard)
MENU_CHUNK = 5000         # base64 characters of the menu copy per packet
MENU_EVERY = 3.0          # seconds between two rounds of the menu copy
BOARD_EVERY = 2.0
SALE_RESEND = 1.5         # a sale is sent again until the admin answers
REQUEST_FOR = 8.0         # a table tap is repeated for this long until the list shows it
STOCK_FOR = 20.0          # a kitchen stock alert is repeated for this long until the cashier shows it
PIC_CHUNK = 5000          # base64 characters of a table picture per packet
PIC_EVERY = 0.6           # seconds between two pictures (each picture goes round and round)


def fit_tables(tables, orders) -> tuple[list, list]:
    """Drop the oldest orders (then item lines) until one packet fits."""
    orders = list(orders or [])
    while len(encode("tables", "0000", seq=0, tables=tables, orders=orders, ko=1)) > MAX_PACKET and orders:
        orders = orders[1:]
    if len(encode("tables", "0000", seq=0, tables=tables, orders=orders)) > MAX_PACKET:
        tables = [t[:6] + [t[6][:2]] if len(t) > 6 else t for t in tables]
    return tables, orders
HELLO_EVERY = 2.0
RESEND_EVERY = 1.0
ALIVE_SECS = 5.0
MAX_PACKET = 8000         # stay well under the UDP limit on any Wi-Fi
MAX_LINES = 12


def new_code() -> str:
    return f"{random.randint(0, 9999):04d}"


def clean_code(text) -> str:
    """Only digits, at most 4. '' means 'any cashier'."""
    return "".join(ch for ch in str(text or "") if ch.isdigit())[:4]


def local_ipv4() -> list[str]:
    """This PC's IPv4 addresses (no packet is sent)."""
    ips: list[str] = []
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    try:   # UDP connect only picks a route; nothing goes on the wire
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.254.254.254", 1))
            ips.append(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(ips) if ip and not ip.startswith("127.")]


def broadcast_targets() -> list[str]:
    """255.255.255.255 plus x.y.z.255 of each local address (helps when a PC
    has several network adapters, e.g. Wi-Fi + mobile hotspot)."""
    out = ["255.255.255.255"]
    for ip in local_ipv4():
        parts = ip.split(".")
        if len(parts) == 4:
            out.append(".".join(parts[:3] + ["255"]))
    return list(dict.fromkeys(out))


def encode(kind: str, code: str, **data) -> bytes:
    return json.dumps({"m": MAGIC, "t": kind, "code": code, **data},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def decode(raw: bytes):
    try:
        msg = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(msg, dict) or msg.get("m") != MAGIC:
        return None
    return msg


def fit_state(state: dict) -> dict:
    """Trim the newest-first cart so one packet always fits."""
    state = dict(state)
    lines = list(state.get("lines") or [])
    if len(lines) > MAX_LINES:
        state["more"] = len(lines) - MAX_LINES
        lines = lines[-MAX_LINES:]
    state["lines"] = lines
    while len(encode("state", "0000", s=state)) > MAX_PACKET and state["lines"]:
        state["lines"] = state["lines"][1:]
        state["more"] = state.get("more", 0) + 1
    return state


def _udp_socket(bind_port: int | None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if bind_port is not None:
        s.bind(("", bind_port))   # no SO_REUSEADDR: a second copy must fail, not steal packets
    s.settimeout(0.5)
    return s


class _Base:
    def __init__(self, code: str, peer_ips=(), listen_port: int = 0, send_port: int = 0,
                 use_broadcast: bool = True):
        self.code = clean_code(code)
        self.peer_ips = [ip.strip() for ip in peer_ips if ip and ip.strip()]
        self.listen_port = listen_port
        self.send_port = send_port
        self.use_broadcast = use_broadcast
        self.error = ""                 # short Korean reason when the link cannot start
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._sock = None
        self._threads: list[threading.Thread] = []
        self._targets_at = 0.0
        self._targets: list[str] = []

    def start(self) -> bool:
        try:
            self._sock = _udp_socket(self.listen_port)
        except OSError as e:
            log.warning("link: cannot open port %s: %s", self.listen_port, e)
            self.error = "연결 준비를 못 했어요. 이 프로그램이 두 번 켜져 있는지 확인해 주세요."
            return False
        for fn in (self._recv_loop, self._send_loop):
            t = threading.Thread(target=fn, name=f"link-{fn.__name__}", daemon=True)
            t.start()
            self._threads.append(t)
        return True

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout=2)
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def _send(self, payload: bytes, ips, port: int | None = None) -> None:
        for ip in ips:
            try:
                self._sock.sendto(payload, (ip, self.send_port if port is None else port))
            except OSError:
                pass   # no network right now: try again next round

    def _broadcasts(self) -> list[str]:
        if not self.use_broadcast:
            return []
        now = time.monotonic()
        if now - self._targets_at > 10:        # adapters change when Wi-Fi joins
            self._targets = broadcast_targets()
            self._targets_at = now
        return self._targets

    def _recv_loop(self):
        while not self._stop.is_set():
            try:
                raw, addr = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                time.sleep(0.2)
                continue
            msg = decode(raw)
            if msg is not None:
                self._handle(msg, addr[0])

    def _handle(self, msg, ip):
        raise NotImplementedError

    def _send_loop(self):
        raise NotImplementedError

    def _code_ok(self, other) -> bool:
        other = clean_code(other)
        return not self.code or not other or other == self.code


class CashierLink(_Base):
    """Runs on the cashier laptop: sends the cart to customer screens."""

    def __init__(self, code: str, peer_ips=(), listen_port: int = CASHIER_PORT,
                 send_port: int = DISPLAY_PORT, use_broadcast: bool = True, table_port: int = TABLE_PORT):
        super().__init__(code, peer_ips, listen_port, send_port, use_broadcast)
        self.table_port = table_port
        self._state: dict = {}
        self._seq = 0
        self._seen: dict[str, tuple[str, float]] = {}   # ip -> (pc name, last hello)
        self._mgr_seen: dict[str, tuple[str, float]] = {}   # table-manager laptops
        self._tables = None                 # [[no, busy, order, 'HH:MM', slip, pic, items], ...] or None
        self._orders: list = []             # newest sales for the kitchen laptop
        self._kord = True                   # 주방 주문 알림 plugin on (pop-ups on the kitchen laptop)
        self._tseq = 0
        self._requests: list[dict] = []
        self._pics: dict[str, bytes] = {}   # picture id -> png
        self._pic_order: list[str] = []
        self._pic_i = 0
        self._pic_at = 0.0
        # connected laptops (devices.py)
        self.device_port = DEVICE_PORT
        self._devs: dict[str, dict] = {}    # id -> {name, ip, role, state, t}
        self._assign: dict | None = None    # {"devs": {id: role}, "kiosk": bool, "admin": name}
        self._menu_parts: list[bytes] = []
        self._menu_at = 0.0
        self._board: bytes | None = None
        self._board_at = 0.0
        self._sales: list[tuple[str, dict]] = []
        self._answers: list[tuple[str, bytes]] = []
        # kitchen stock alerts (stock.py)
        self._stock: bytes | None = None        # menu + marks for the kitchen laptop
        self._stock_reqs: list[dict] = []
        self._stock_seen: dict[str, float] = {}  # request id -> when (each is applied once)

    # ---------------------------------------------------- connected laptops
    def set_devices(self, assign: dict | None, kiosk: bool = False, admin: str = "") -> None:
        """Saved roles {device id: role} (None = no device feature) and POS mode, for every laptop."""
        with self._lock:
            self._assign = None if assign is None else {"devs": dict(assign), "kiosk": bool(kiosk),
                                                        "admin": str(admin)[:40]}
        self._wake.set()

    def set_menu(self, snap: dict | None) -> None:
        """The menu copy for 계산 laptops (sent round and round in parts)."""
        parts = []
        if snap is not None:
            data = base64.b64encode(json.dumps(snap, ensure_ascii=False).encode("utf-8")).decode("ascii")
            pid = hashlib.sha1(data.encode("ascii")).hexdigest()[:12]
            chunks = [data[i:i + MENU_CHUNK] for i in range(0, len(data), MENU_CHUNK)] or [""]
            parts = [encode("menu", self.code, id=pid, i=i, n=len(chunks), d=c) for i, c in enumerate(chunks)]
        with self._lock:
            self._menu_parts = parts
            self._menu_at = 0.0
        self._wake.set()

    def set_board(self, data: dict | None) -> None:
        with self._lock:
            self._board = None if data is None else encode("board", self.code, b=data)

    def devices_heard(self) -> list[dict]:
        """Laptops heard lately: [{id, name, ip, role, state}]."""
        with self._lock:
            now = time.monotonic()
            return [dict(d, id=i) for i, d in self._devs.items() if now - d["t"] < ALIVE_SECS]

    def pop_sales(self) -> list[tuple[str, dict]]:
        """Sales from 계산 laptops since the last call: [(ip, sale)] (main thread)."""
        with self._lock:
            out, self._sales = self._sales, []
        return out

    def answer(self, ip: str, result: dict) -> None:
        """Tell the 계산 laptop at ``ip`` what happened to its sale."""
        with self._lock:
            self._answers.append((ip, encode("ack", self.code, r=result)))
        self._wake.set()

    def update_tables(self, tables, orders=None, pics: dict | None = None, order_alerts: bool = True) -> None:
        """New table list (None = not sent), the newest orders, table pictures.
        ``order_alerts`` False (no 주방 주문 알림 plugin): no orders are sent."""
        with self._lock:
            self._kord = bool(order_alerts)
            if not order_alerts:
                orders = []
            if tables is None:
                self._tables = None
            else:
                self._tables, self._orders = fit_tables(tables, orders or [])
            if pics is not None:
                self._pics = dict(pics)
                self._pic_order = sorted(self._pics)
            self._tseq += 1
        self._wake.set()

    def set_stock(self, menu: list | None) -> None:
        """[[id, name, category, level], ...] for the kitchen laptop (None = nothing to send)."""
        if menu is not None:
            menu = list(menu)
            while menu and len(encode("stock", self.code, menu=menu)) > MAX_PACKET:
                menu = menu[:-1]                    # a huge menu: the first ones fit
        with self._lock:
            self._stock = None if menu is None else encode("stock", self.code, menu=menu)
        self._wake.set()

    def pop_stock_requests(self) -> list[dict]:
        """Stock alerts from the kitchen since the last call (main thread)."""
        with self._lock:
            out, self._stock_reqs = self._stock_reqs, []
        return out

    def managers(self) -> list[tuple[str, str]]:
        """Table laptops heard from lately: [(ip, name)] (name ends with '(주방)' for the kitchen)."""
        with self._lock:
            now = time.monotonic()
            return [(ip, n) for ip, (n, t) in self._mgr_seen.items() if now - t < ALIVE_SECS]

    def pop_requests(self) -> list[dict]:
        """Taps from table-manager laptops since the last call (main thread)."""
        with self._lock:
            out, self._requests = self._requests, []
        return out

    def update(self, state: dict) -> None:
        with self._lock:
            self._state = fit_state(state)
            self._seq += 1
        self._wake.set()

    def displays(self) -> list[tuple[str, str]]:
        """Customer screens heard from in the last few seconds: [(ip, name)]."""
        with self._lock:
            return self._alive()

    def _handle(self, msg, ip):
        if not self._code_ok(msg.get("code")):
            return
        if msg.get("t") == "hello":
            role = msg.get("role")
            seen = self._mgr_seen if role in ("table", "kitchen") else self._seen
            name = str(msg.get("name") or "")[:40] + (" (주방)" if role == "kitchen" else "")
            with self._lock:
                seen[ip] = (name, time.monotonic())
            self._wake.set()
        elif msg.get("t") == "table":
            req = {"no": msg.get("no"), "want": msg.get("want"), "slip": msg.get("slip")}
            with self._lock:
                if len(self._requests) < 100 and req not in self._requests:
                    self._requests.append(req)
        elif msg.get("t") == "stockreq":
            rid = msg.get("id")
            if isinstance(rid, str) and 0 < len(rid) <= 40:
                with self._lock:
                    now = time.monotonic()
                    for k, t in list(self._stock_seen.items()):
                        if now - t > STOCK_FOR * 3:
                            del self._stock_seen[k]
                    if rid not in self._stock_seen and len(self._stock_reqs) < 100:
                        self._stock_seen[rid] = now
                        self._stock_reqs.append({"id": rid, "pid": msg.get("pid"), "level": msg.get("level"),
                                                 "from": str(msg.get("from") or "")[:40]})
        elif msg.get("t") == "dev":
            did = msg.get("id")
            if isinstance(did, str) and len(did) == 12:
                with self._lock:
                    if did in self._devs or len(self._devs) < 64:
                        self._devs[did] = {"name": str(msg.get("name") or "")[:20], "ip": ip,
                                           "role": str(msg.get("role") or "")[:10],
                                           "state": str(msg.get("state") or "")[:10], "t": time.monotonic()}
                self._wake.set()
        elif msg.get("t") == "sale":
            sale = msg.get("s")
            if isinstance(sale, dict) and isinstance(sale.get("uid"), str):
                with self._lock:
                    if len(self._sales) < 200 and all(x.get("uid") != sale["uid"] for _, x in self._sales):
                        self._sales.append((ip, sale))

    def _send_loop(self):
        while not self._stop.is_set():
            self._wake.wait(RESEND_EVERY)
            self._wake.clear()
            if self._stop.is_set():
                return
            with self._lock:
                payload = encode("state", self.code, seq=self._seq, s=self._state)
                known = [ip for ip, _ in self._alive()]
                tpay = (encode("tables", self.code, seq=self._tseq, tables=self._tables, orders=self._orders,
                               ko=1 if self._kord else 0)
                        if self._tables is not None else None)
                spay = self._stock
                now = time.monotonic()
                managers = [ip for ip, (_, t) in self._mgr_seen.items() if now - t < ALIVE_SECS]
                pic_packets = []
                if self._pic_order and managers and now - self._pic_at >= PIC_EVERY:
                    self._pic_at = now
                    pid = self._pic_order[self._pic_i % len(self._pic_order)]
                    self._pic_i += 1
                    data = base64.b64encode(self._pics[pid]).decode("ascii")
                    parts = [data[i:i + PIC_CHUNK] for i in range(0, len(data), PIC_CHUNK)] or [""]
                    pic_packets = [encode("pic", self.code, id=pid, i=i, n=len(parts), d=part)
                                   for i, part in enumerate(parts)]
            self._send(payload, list(dict.fromkeys(self._broadcasts() + self.peer_ips + known)))
            self._send_devices()
            if tpay is not None:
                targets = list(dict.fromkeys(self._broadcasts() + self.peer_ips + managers))
                self._send(tpay, targets, self.table_port)
                for pk in pic_packets:
                    self._send(pk, targets, self.table_port)
            if spay is not None and managers:
                self._send(spay, list(dict.fromkeys(self.peer_ips + managers)), self.table_port)

    def _send_devices(self):
        """Roles + POS mode to every laptop, the menu to 계산 laptops, the board, sale answers."""
        with self._lock:
            now = time.monotonic()
            answers, self._answers = self._answers, []
            if self._assign is None:
                assign_pay, menu, board, devs = None, [], None, {}
            else:
                assign_pay = encode("assign", self.code, **self._assign)
                devs = {i: d for i, d in self._devs.items() if now - d["t"] < ALIVE_SECS}
                roles = self._assign["devs"]
                pos_ips = [d["ip"] for i, d in devs.items() if roles.get(i) == "pos"]
                board_ips = [d["ip"] for i, d in devs.items() if roles.get(i) in ("board", "second")]
                menu = []
                if pos_ips and self._menu_parts and now - self._menu_at >= MENU_EVERY:
                    self._menu_at = now
                    menu = [(pk, pos_ips) for pk in self._menu_parts]
                board = None
                if board_ips and self._board is not None and now - self._board_at >= BOARD_EVERY:
                    self._board_at = now
                    board = (self._board, board_ips)
        for ip, pk in answers:
            self._send(pk, [ip], self.device_port)
        if assign_pay is not None:
            ips = [d["ip"] for d in devs.values()]
            self._send(assign_pay, list(dict.fromkeys(self._broadcasts() + self.peer_ips + ips)),
                       self.device_port)
        for pk, ips in menu:
            self._send(pk, ips, self.device_port)
        if board is not None:
            self._send(board[0], board[1], self.device_port)

    def _alive(self):
        """Call with the lock held."""
        now = time.monotonic()
        return [(ip, name) for ip, (name, t) in self._seen.items() if now - t < ALIVE_SECS]


class DisplayLink(_Base):
    """Runs on the customer laptop: receives the cart from the cashier."""

    def __init__(self, code: str, peer_ips=(), listen_port: int = DISPLAY_PORT,
                 send_port: int = CASHIER_PORT, use_broadcast: bool = True, name: str | None = None):
        super().__init__(code, peer_ips, listen_port, send_port, use_broadcast)
        self.name = name if name is not None else socket.gethostname()
        self._latest = None
        self._latest_seq = -1
        self._got_at = 0.0
        self._cashier = ""

    def latest(self):
        """(seq, state) of the newest screen state, or None."""
        with self._lock:
            return None if self._latest is None else (self._latest_seq, self._latest)

    def connected(self) -> bool:
        with self._lock:
            return self._latest is not None and time.monotonic() - self._got_at < ALIVE_SECS

    def cashier_ip(self) -> str:
        with self._lock:
            return self._cashier

    def _handle(self, msg, ip):
        if msg.get("t") != "state" or not self._code_ok(msg.get("code")):
            return
        state = msg.get("s")
        if not isinstance(state, dict):
            return
        with self._lock:
            self._latest = state
            self._latest_seq = int(msg.get("seq") or 0)
            self._got_at = time.monotonic()
            self._cashier = ip

    def _send_loop(self):
        while not self._stop.is_set():
            payload = encode("hello", self.code, name=self.name)
            with self._lock:
                known = [self._cashier] if self._cashier else []
            self._send(payload, list(dict.fromkeys(self._broadcasts() + self.peer_ips + known)))
            self._stop.wait(HELLO_EVERY)


class TableLink(_Base):
    """Runs on the table-manager laptop: gets the table list, sends taps."""

    def __init__(self, code: str, peer_ips=(), listen_port: int = TABLE_PORT,
                 send_port: int = CASHIER_PORT, use_broadcast: bool = True, name: str | None = None,
                 role: str = "table"):
        super().__init__(code, peer_ips, listen_port, send_port, use_broadcast)
        self.name = name if name is not None else socket.gethostname()
        self.role = "kitchen" if role == "kitchen" else "table"
        self._orders: list = []
        self._kord = True                   # the cashier has 주방 주문 알림
        self._pic_parts: dict[str, dict] = {}   # id -> {"n": n, "parts": {i: text}}
        self._pics: dict[str, bytes] = {}
        self._tables = None
        self._tseq = -1
        self._got_at = 0.0
        self._cashier = ""
        self._pending: dict[int, tuple[str, str, float]] = {}   # no -> (want, slip, first sent)
        self._menu: list | None = None          # [[id, name, category, level], ...] from the cashier
        self._stock_pending: dict[int, tuple[str, str, float]] = {}   # pid -> (level, request id, first sent)

    def latest(self):
        """(seq, tables) of the newest table list, or None."""
        with self._lock:
            return None if self._tables is None else (self._tseq, self._tables)

    def connected(self) -> bool:
        with self._lock:
            return self._tables is not None and time.monotonic() - self._got_at < ALIVE_SECS

    def orders(self) -> list:
        """Newest sales (for the kitchen): [[slip_no, order, table, 'HH:MM', items], ...]."""
        with self._lock:
            return list(self._orders) if self._kord else []

    def order_alerts(self) -> bool:
        """True if the cashier has the 주방 주문 알림 plugin (new orders pop up here)."""
        with self._lock:
            return self._kord

    def picture(self, pid: str) -> bytes | None:
        """PNG of a table picture once all its parts arrived."""
        with self._lock:
            return self._pics.get(pid)

    def pending(self) -> dict[int, str]:
        """Taps not confirmed yet: {table no: 'free' | 'busy'}."""
        with self._lock:
            return {no: w for no, (w, _, _) in self._pending.items()}

    def stock_menu(self) -> list | None:
        """The cashier's menus with their stock marks: [[id, name, category, level], ...]."""
        with self._lock:
            return None if self._menu is None else [list(r) for r in self._menu]

    def stock_pending(self) -> dict[int, str]:
        """Stock alerts not shown by the cashier yet: {menu id: level}."""
        with self._lock:
            return {pid: lv for pid, (lv, _, _) in self._stock_pending.items()}

    def send_stock(self, pid: int, level: str) -> None:
        """Tell the cashier: menu ``pid`` is "low" / "out" / "" (back again). Repeated until it shows."""
        import uuid
        with self._lock:
            self._stock_pending[int(pid)] = (level or "", uuid.uuid4().hex[:16], time.monotonic())
        self._wake.set()

    def request(self, no: int, want: str, slip: str = "") -> None:
        """Ask the cashier to make table ``no`` free / busy (repeated until it shows)."""
        with self._lock:
            self._pending[int(no)] = (want, str(slip or ""), time.monotonic())
        self._wake.set()

    def _handle(self, msg, ip):
        if not self._code_ok(msg.get("code")):
            return
        if msg.get("t") == "pic":
            self._got_pic(msg)
            return
        if msg.get("t") == "stock":
            menu = msg.get("menu")
            if isinstance(menu, list):
                rows = [r for r in menu if isinstance(r, list) and len(r) >= 4 and isinstance(r[0], int)]
                with self._lock:
                    self._menu = rows
                    self._cashier = self._cashier or ip
                    now_lv = {r[0]: r[3] or "" for r in rows}
                    for pid, (lv, _, _) in list(self._stock_pending.items()):
                        if pid not in now_lv or now_lv[pid] == lv:
                            del self._stock_pending[pid]     # the cashier has it
            return
        if msg.get("t") != "tables":
            return
        tables = msg.get("tables")
        if not isinstance(tables, list):
            return
        with self._lock:
            self._tables = tables
            orders = msg.get("orders")
            self._orders = orders if isinstance(orders, list) else []
            self._kord = msg.get("ko", 1) != 0      # older cashiers do not send it: on
            self._tseq = int(msg.get("seq") or 0)
            self._got_at = time.monotonic()
            self._cashier = ip
            rows = {int(t[0]): t for t in tables
                    if isinstance(t, list) and len(t) >= 2 and str(t[0]).isdigit()}
            for no, (want, slip, _) in list(self._pending.items()):
                row = rows.get(no)
                if row is None:
                    continue
                if bool(row[1]) == (want == "busy"):
                    del self._pending[no]          # the cashier did it
                elif want == "free" and len(row) > 4 and str(row[4] or "") != slip:
                    del self._pending[no]          # that guest is gone, a new one sits there now

    def _got_pic(self, msg):
        pid, i, n, d = msg.get("id"), msg.get("i"), msg.get("n"), msg.get("d")
        if not (isinstance(pid, str) and isinstance(i, int) and isinstance(n, int) and isinstance(d, str)):
            return
        if not 0 <= i < n <= 64:
            return
        with self._lock:
            if pid in self._pics:
                return
            slot = self._pic_parts.setdefault(pid, {"n": n, "parts": {}})
            if slot["n"] != n:
                slot = self._pic_parts[pid] = {"n": n, "parts": {}}
            slot["parts"][i] = d
            if len(slot["parts"]) == n:
                del self._pic_parts[pid]
                try:
                    data = base64.b64decode("".join(slot["parts"][k] for k in range(n)))
                except ValueError:
                    return
                if hashlib.sha1(data).hexdigest()[:12] == pid:    # only a complete, correct picture
                    self._pics[pid] = data
            if len(self._pic_parts) > 32:
                self._pic_parts.clear()

    def _send_loop(self):
        last_hello = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                known = [self._cashier] if self._cashier else []
                for no, (_, _, t0) in list(self._pending.items()):
                    if now - t0 > REQUEST_FOR:
                        del self._pending[no]      # gave up; the screen shows the real state again
                taps = [encode("table", self.code, no=no, want=w, slip=s)
                        for no, (w, s, _) in self._pending.items()]
                for pid, (_, _, t0) in list(self._stock_pending.items()):
                    if now - t0 > STOCK_FOR:
                        del self._stock_pending[pid]
                taps += [encode("stockreq", self.code, id=rid, pid=pid, level=lv, **{"from": self.name})
                         for pid, (lv, rid, _) in self._stock_pending.items()]
            targets = list(dict.fromkeys(self._broadcasts() + self.peer_ips + known))
            if now - last_hello >= HELLO_EVERY:
                self._send(encode("hello", self.code, name=self.name, role=self.role), targets)
                last_hello = now
            for payload in taps:
                self._send(payload, targets)
            self._wake.wait(0.5)
            self._wake.clear()


class DeviceLink(_Base):
    """Runs on a connected laptop: says who it is, gets its role from the admin
    laptop; as a 계산 laptop also gets the menu, sends sales and gets answers;
    as a 종합 리더보드 gets the board."""

    def __init__(self, me: dict, peer_ips=(), listen_port: int = DEVICE_PORT,
                 send_port: int = CASHIER_PORT, use_broadcast: bool = True):
        super().__init__(me.get("code", ""), peer_ips, listen_port, send_port, use_broadcast)
        self.id = me["id"]
        self.name = me.get("name", "")
        self.role = me.get("role", "")
        self.state = "wait"
        self._assign = None
        self._assign_at = 0.0
        self._admin_ip = ""
        self._menu_parts: dict[str, dict] = {}
        self._menu = None
        self._menu_id = ""
        self._board = None
        self._acks: list[dict] = []
        self._sales: list[dict] = []
        self._sales_at = 0.0

    def set_me(self, me: dict, state: str | None = None) -> None:
        with self._lock:
            self.code = clean_code(me.get("code", ""))
            self.name = me.get("name", self.name)
            self.role = me.get("role", "")
            if state:
                self.state = state

    def assignment(self):
        """Newest "assign" packet from the admin laptop, or None if none lately."""
        with self._lock:
            if self._assign is None or time.monotonic() - self._assign_at > ALIVE_SECS:
                return None
            return dict(self._assign)

    def connected(self) -> bool:
        return self.assignment() is not None

    def admin_ip(self) -> str:
        with self._lock:
            return self._admin_ip

    def take_menu(self):
        """A new complete menu copy (once), or None."""
        with self._lock:
            m, self._menu = self._menu, None
        return m

    def board(self):
        with self._lock:
            return self._board

    def pop_acks(self) -> list[dict]:
        with self._lock:
            out, self._acks = self._acks, []
        return out

    def send_sales(self, sales: list[dict]) -> None:
        """Sales waiting for an answer (sent again and again until answered)."""
        with self._lock:
            self._sales = list(sales)
            self._sales_at = 0.0
        self._wake.set()

    def _handle(self, msg, ip):
        t = msg.get("t")
        if t == "assign":
            other = clean_code(msg.get("code"))
            with self._lock:
                if self.code and other and other != self.code:
                    return
                self._assign = {k: msg.get(k) for k in ("code", "devs", "kiosk", "admin")}
                self._assign_at = time.monotonic()
                self._admin_ip = ip
            return
        if not self._code_ok(msg.get("code")):
            return
        if t == "menu":
            self._got_menu(msg)
        elif t == "board" and isinstance(msg.get("b"), dict):
            with self._lock:
                self._board = msg["b"]
        elif t == "ack" and isinstance(msg.get("r"), dict):
            with self._lock:
                uid = msg["r"].get("uid")
                if len(self._acks) < 200 and all(a.get("uid") != uid for a in self._acks):
                    self._acks.append(msg["r"])
                self._sales = [x for x in self._sales if x.get("uid") != uid]

    def _got_menu(self, msg):
        pid, i, n, d = msg.get("id"), msg.get("i"), msg.get("n"), msg.get("d")
        if not (isinstance(pid, str) and isinstance(i, int) and isinstance(n, int) and isinstance(d, str)):
            return
        if not 0 <= i < n <= 400:
            return
        with self._lock:
            if pid == self._menu_id:
                return
            slot = self._menu_parts.setdefault(pid, {"n": n, "parts": {}})
            slot["parts"][i] = d
            if len(slot["parts"]) == slot["n"]:
                del self._menu_parts[pid]
                data = "".join(slot["parts"][k] for k in range(slot["n"]))
                if hashlib.sha1(data.encode("ascii")).hexdigest()[:12] != pid:
                    return
                try:
                    self._menu = json.loads(base64.b64decode(data).decode("utf-8"))
                    self._menu_id = pid
                except (ValueError, UnicodeDecodeError):
                    return
            if len(self._menu_parts) > 4:
                self._menu_parts.clear()

    def _send_loop(self):
        last_hello = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                hello = encode("dev", self.code, id=self.id, name=self.name, role=self.role, state=self.state)
                known = [self._admin_ip] if self._admin_ip else []
                sales = []
                if self._sales and now - self._sales_at >= SALE_RESEND:
                    self._sales_at = now
                    sales = [encode("sale", self.code, s=x) for x in self._sales[:20]]
            targets = list(dict.fromkeys(self._broadcasts() + self.peer_ips + known))
            if now - last_hello >= HELLO_EVERY:
                self._send(hello, targets)
                last_hello = now
            for pk in sales:      # sales go only to the admin we know (never broadcast)
                self._send(pk, known or self.peer_ips)
            self._wake.wait(0.5)
            self._wake.clear()

