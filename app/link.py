"""Customer screen link between two laptops on the same Wi-Fi or hotspot,
with no server and no internet (pure Python, no tkinter).

How it works (UDP on the local network only):
- The **customer laptop** (``DisplayLink``) says "hello" every 2 s by
  broadcast (and to a typed address, if any) on ``CASHIER_PORT``.
- The **cashier laptop** (``CashierLink``) listens for hellos, remembers who
  said hello, and sends the screen state to them (and by broadcast) on
  ``DISPLAY_PORT`` whenever the cart changes, plus once a second.
- Both sides carry a 4-digit link number so two booths side by side do not
  mix up their screens.

Background threads only touch sockets and plain Python data. The UI reads
``latest()`` / ``displays()`` from its own ``after()`` loop (never the other
way round).
"""
from __future__ import annotations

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

    def _send(self, payload: bytes, ips) -> None:
        for ip in ips:
            try:
                self._sock.sendto(payload, (ip, self.send_port))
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
                 send_port: int = DISPLAY_PORT, use_broadcast: bool = True):
        super().__init__(code, peer_ips, listen_port, send_port, use_broadcast)
        self._state: dict = {}
        self._seq = 0
        self._seen: dict[str, tuple[str, float]] = {}   # ip -> (pc name, last hello)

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
        if msg.get("t") == "hello" and self._code_ok(msg.get("code")):
            with self._lock:
                self._seen[ip] = (str(msg.get("name") or "")[:40], time.monotonic())
            self._wake.set()

    def _send_loop(self):
        while not self._stop.is_set():
            self._wake.wait(RESEND_EVERY)
            self._wake.clear()
            if self._stop.is_set():
                return
            with self._lock:
                payload = encode("state", self.code, seq=self._seq, s=self._state)
                known = [ip for ip, _ in self._alive()]
            self._send(payload, list(dict.fromkeys(self._broadcasts() + self.peer_ips + known)))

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
