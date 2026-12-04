"""The start-up picture with a loading bar (assets/splash.png, drawn by
tools/make_splash.py). Shown while the program gets ready, then closed.

The bar moves with the real start-up steps (``to(fraction)``); ``finish`` lets
it run to the end smoothly over a short moment and then calls ``on_done``.
No Pillow: Tk reads the PNG itself. If the picture is missing, nothing is shown
and ``on_done`` is still called (start-up never depends on it).
"""
from __future__ import annotations

import tkinter as tk

from .. import paths

BAR_Y, BAR_H = 456, 9          # same numbers as tools/make_splash.py
BAR_FILL = "#E9F7FF"
BAR_EDGE = "#FFFFFF"
MIN_MS = 1200                  # shown at least this long (a flash would look broken)


class Splash:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.win = None
        self.frac = 0.0
        self._shown = 0.0
        self._done = None
        self._img = None
        self._start = None
        try:
            self._img = tk.PhotoImage(master=root, file=paths.resource_path("assets", "splash.png"))
        except tk.TclError:
            return
        w, h = self._img.width(), self._img.height()
        win = tk.Toplevel(root)
        win.withdraw()
        try:
            win.overrideredirect(True)
        except tk.TclError:
            pass
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")
        c = tk.Canvas(win, width=w, height=h, highlightthickness=0, bd=0)
        c.pack()
        c.create_image(0, 0, image=self._img, anchor="nw")
        self.bar = c.create_rectangle(1, BAR_Y + 1, 1, BAR_Y + BAR_H - 1, fill=BAR_FILL, outline=BAR_EDGE)
        self.canvas, self.w = c, w
        win.deiconify()
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.win = win
        self._start = root.tk.call("clock", "milliseconds")
        self._draw()
        win.update()

    def _draw(self):
        if self.win is None:
            return
        x = 1 + int((self.w - 2) * max(0.0, min(1.0, self._shown)))
        self.canvas.coords(self.bar, 1, BAR_Y + 1, x, BAR_Y + BAR_H - 1)

    def to(self, frac: float) -> None:
        """A start-up step is done: move the bar to ``frac`` (0..1) right away."""
        self.frac = max(self.frac, min(1.0, frac))
        self._shown = self.frac
        if self.win is not None:
            self._draw()
            try:
                self.win.update()
            except tk.TclError:
                self.win = None

    def finish(self, on_done) -> None:
        """Run the bar to the end (at least MIN_MS after it appeared), close, then on_done()."""
        if self.win is None:
            on_done()
            return
        self._done = on_done
        now = int(self.root.tk.call("clock", "milliseconds"))
        left = max(200, MIN_MS - (now - int(self._start)))
        steps = max(1, left // 40)
        start = self._shown

        def tick(i=1):
            if self.win is None:
                return
            self._shown = start + (1.0 - start) * i / steps
            self._draw()
            if i < steps:
                self.win.after(40, tick, i + 1)
            else:
                self.win.after(120, self.close)
        tick()

    def close(self) -> None:
        win, self.win = self.win, None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
        done, self._done = self._done, None
        if done is not None:
            done()
