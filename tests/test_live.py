"""Live screen sender (app/live.py) against a tiny pretend site on localhost."""
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from app import live


class FakeSite:
    """Same answers as the worker's /api/live/<code>/frame."""

    def __init__(self):
        self.frames = []
        self.beats = 0
        self.sender = ""
        self.stop = False
        self.fail = 0           # answer 500 this many times
        site = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code = self.path.split("/")[3]
                if code != "123456":
                    return self._send(404, {"ok": False, "error": "코드가 없거나 시간이 지났어요."})
                if site.fail:
                    site.fail -= 1
                    return self._send(500, {"ok": False})
                s = self.headers.get("X-Live-Sender")
                if site.sender and s != site.sender:
                    return self._send(409, {"ok": False, "error": "이 코드는 벌써 다른 기기가 쓰고 있어요."})
                site.sender = s
                if body:
                    site.frames.append(body)
                else:
                    site.beats += 1
                self._send(200, {"ok": True, "watching": True, "stop": site.stop})

            def _send(self, status, data):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def site():
    s = FakeSite()
    yield s
    s.close()


def wait(cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class Screen:
    def __init__(self):
        self.color = "red"
        self.boxes = []

    def __call__(self, box):
        self.boxes.append(box)
        return Image.new("RGB", (box[2] - box[0], box[3] - box[1]), self.color)


def test_clean_code_and_site():
    assert live.clean_code("123 456") == "123456"
    assert live.clean_site("") == ""
    with pytest.raises(ValueError):
        live.LiveSender("", "123456")
    assert live.clean_site("example.com/") == "https://example.com"
    assert live.clean_site("http://localhost:8788") == "http://localhost:8788"
    with pytest.raises(ValueError):
        live.LiveSender("x", "12345")


def test_jpeg_shrinks_wide_window():
    data = live.jpeg(Image.new("RGBA", (2048, 1000), "blue"))
    im = Image.open(io.BytesIO(data))
    assert im.format == "JPEG" and im.size == (1024, 500)


def test_sends_window_then_only_changes(site):
    scr = Screen()
    s = live.LiveSender(site.url, "123 456", grab=scr, interval=0.05)
    s.set_box((10, 20, 330, 260))
    s.start()
    try:
        assert wait(lambda: len(site.frames) == 1 and site.beats >= 3)
        assert scr.boxes[0] == (10, 20, 330, 260)
        assert Image.open(io.BytesIO(site.frames[0])).size == (320, 240)
        assert s.state == "on" and s.watching
        scr.color = "green"                    # the screen changed → one new picture
        assert wait(lambda: len(site.frames) == 2)
        time.sleep(0.2)
        assert len(site.frames) == 2
    finally:
        s.stop()
        s.join(2)
    assert s.state == "done"


def test_viewer_stop_ends_sender(site):
    s = live.LiveSender(site.url, "123456", grab=Screen(), interval=0.05)
    s.set_box((0, 0, 50, 50))
    s.start()
    assert wait(lambda: site.frames)
    site.stop = True
    s.join(3)
    assert s.state == "done" and "그만" in s.message


def test_unknown_code_and_other_device(site):
    s = live.LiveSender(site.url, "999999", grab=Screen(), interval=0.05).start()
    s.join(3)
    assert s.state == "done" and "코드" in s.message
    site.sender = "someone-else-123"
    s = live.LiveSender(site.url, "123456", grab=Screen(), interval=0.05).start()
    s.join(3)
    assert s.state == "done" and "다른 기기" in s.message


def test_picture_resent_after_server_error(site):
    site.fail = 2                              # the first picture does not arrive
    s = live.LiveSender(site.url, "123456", grab=Screen(), interval=0.05)
    s.set_box((0, 0, 40, 40))
    s.start()
    try:
        assert wait(lambda: len(site.frames) == 1)    # sent again, not skipped as "same"
    finally:
        s.stop()
        s.join(2)


def test_no_site_gives_up(monkeypatch):
    monkeypatch.setattr(live, "GIVE_UP", 0.3)
    s = live.LiveSender("http://127.0.0.1:9", "123456", grab=Screen(), interval=0.05).start()
    s.join(5)
    assert s.state == "done" and "인터넷" in s.message


def test_window_box_and_settings_button(site, tmp_path):
    import tkinter as tk
    from app.ui import live_ui
    root = tk.Tk()
    try:
        root.geometry("300x200+40+30")
        root.update()
        x0, y0, x1, y1 = live_ui.window_box(root)
        assert (x1 - x0, y1 - y0) == (root.winfo_width(), root.winfo_height())
        assert live_ui.window_box(root, 1.25)[2] == round(x1 * 1.25)
    finally:
        root.destroy()


def test_settings_button_flow(site, monkeypatch, tmp_path):
    import tkinter as tk
    from app import db, models
    from app.ui import dialogs, live_ui

    conn = db.connect(str(tmp_path / "t.db"))
    models.set_setting(conn, live_ui.SITE_KEY, site.url)
    monkeypatch.setattr(dialogs, "ask_text", lambda *a, **k: "123-456")
    monkeypatch.setattr(live, "grab_box", Screen())
    monkeypatch.setattr(live.LiveSender.__init__, "__defaults__",
                        (Screen(), None, 0.05))

    class App:
        def __init__(self):
            self.root = tk.Tk()
            self.conn = conn
            self.shown = []

        def set_status(self, m):
            self.shown.append(m)
            return len(self.shown)

        def clear_status(self, t=None):
            pass

        def flash_status(self, m, ms=4000):
            self.shown.append(m)

    app = App()
    try:
        app.root.geometry("200x150+0+0")
        assert live_ui.start(app)
        assert wait(lambda: (app.root.update(), site.frames)[1], 6)
        assert any(m.startswith("● ") for m in app.shown)
        site.stop = True
        assert wait(lambda: (app.root.update(), app.live is None)[1], 6)
        assert app.shown[-1] == "사이트에서 그만 봤어요."
        # no site saved yet: it asks for the address first (canceled → nothing starts)
        models.set_setting(conn, live_ui.SITE_KEY, "")
        asked = []
        monkeypatch.setattr(dialogs, "ask_text", lambda *a, **k: asked.append(a[1]) or None)
        assert not live_ui.start(app) and "사이트 주소" in asked[0]
    finally:
        if getattr(app, "live", None):
            app.live.stop()
        app.root.destroy()
        conn.close()
