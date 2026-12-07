"""Live screen: send this program's window picture to the site about once a second.

The site (실시간 화면 page) makes a 6-digit code. [설정] → [실시간 화면 보내기] takes it,
and this module POSTs JPEG pictures to  <site>/api/live/<code>/frame . Only the program
window is sent (not the whole desktop). It stops when the viewer presses 그만 보기, when
nobody watches for a while, or when the user presses stop.

No tkinter here: the screen side reads the window box on the main thread and hands it
over with set_box(); the thread only grabs pixels and talks to the network.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request

DEFAULT_SITE = ""          # the user puts in the site address ([설정] → 사이트 주소)
CODE_RE = re.compile(r"^[0-9]{6}$")
MAX_WIDTH = 1024
QUALITY = 55
INTERVAL = 1.0
GIVE_UP = 30.0          # no answer from the site this long → stop
NOBODY = 180.0          # nobody watching this long → stop


def clean_code(text: str) -> str:
    return re.sub(r"[^0-9]", "", text or "")


def clean_site(text: str) -> str:
    s = (text or "").strip().rstrip("/")
    if not s:
        return ""
    if not re.match(r"^https?://", s):
        s = "https://" + s
    return s


def jpeg(img, max_width: int = MAX_WIDTH, quality: int = QUALITY) -> bytes:
    from PIL import Image
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.width > max_width:
        h = max(1, round(img.height * max_width / img.width))
        img = img.resize((max_width, h), Image.BILINEAR)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def grab_box(box):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=box, all_screens=True) if _win() else ImageGrab.grab(bbox=box)


def _win() -> bool:
    import sys
    return sys.platform == "win32"


class LiveSender:
    """Background sender. state: 'start' → 'on' → 'done'. message: short Korean text."""

    def __init__(self, site: str, code: str, grab=grab_box, opener=None, interval: float = INTERVAL):
        self.site = clean_site(site)
        self.code = clean_code(code)
        if not self.site or not CODE_RE.match(self.code):
            raise ValueError("code")
        self.url = f"{self.site}/api/live/{self.code}/frame"
        self.sender = secrets.token_urlsafe(16)
        self.grab = grab
        self.opener = opener or urllib.request.urlopen
        self.interval = interval
        self.state = "start"
        self.message = "연결하는 중…"
        self.watching = False
        self.sent = 0
        self._box = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._last = b""
        self._digest = b""
        self._thread = threading.Thread(target=self._run, name="live-sender", daemon=True)

    def start(self) -> "LiveSender":
        self._thread.start()
        return self

    def set_box(self, box) -> None:
        """(left, top, right, bottom) of the window, read on the main thread."""
        with self._lock:
            self._box = tuple(int(v) for v in box) if box else None

    def stop(self) -> None:
        self._stop.set()

    @property
    def running(self) -> bool:
        return self.state != "done"

    def join(self, timeout=None) -> None:
        self._thread.join(timeout)

    # -------------------------------------------------------------- thread
    def _picture(self) -> bytes:
        with self._lock:
            box = self._box
        if not box or box[2] - box[0] < 10 or box[3] - box[1] < 10:
            return b""
        data = jpeg(self.grab(box))
        self._digest = hashlib.sha1(data).digest()
        if self._digest == self._last:    # same screen: send nothing new (still here)
            return b""
        return data

    def _post(self, body: bytes) -> dict:
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "Content-Type": "image/jpeg", "X-Live-Sender": self.sender,
            "User-Agent": "SalesSlip-live"})
        with self.opener(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8") or "{}")

    def _finish(self, msg: str) -> None:
        self.message = msg
        self.state = "done"

    def _run(self) -> None:
        last_ok = seen = time.monotonic()
        while not self._stop.is_set():
            began = time.monotonic()
            try:
                body = self._picture()
            except Exception:              # the screen could not be read this time
                body = b""
            try:
                d = self._post(body)
            except urllib.error.HTTPError as e:
                try:
                    err = json.loads(e.read().decode("utf-8")).get("error", "")
                except Exception:
                    err = ""
                if e.code in (404, 409, 400, 403):
                    self._finish(err or "연결이 끊겼어요. 사이트에서 새 코드를 만들어 주세요.")
                    return
                if e.code == 413:          # too big: smaller next time
                    self._last = b""
            except Exception:
                if time.monotonic() - last_ok > GIVE_UP:
                    self._finish("사이트에 연결이 안 돼요. 인터넷을 확인해 주세요.")
                    return
                self.message = "다시 연결하는 중…"
            else:
                last_ok = time.monotonic()
                if body:
                    self.sent += 1
                    self._last = self._digest     # only a picture that arrived counts
                self.watching = bool(d.get("watching"))
                if self.watching:
                    seen = last_ok
                if d.get("stop"):
                    self._finish("사이트에서 그만 봤어요.")
                    return
                if last_ok - seen > NOBODY:
                    self._finish("아무도 보지 않아서 멈췄어요.")
                    return
                self.state = "on"
                self.message = "화면 보내는 중"
            self._stop.wait(max(0.1, self.interval - (time.monotonic() - began)))
        self._finish("화면 보내기를 멈췄어요.")
