"""Play the kitchen's order sound without blocking the screen.

Windows: winsound (standard library) plays the WAV asynchronously.
Linux (development): paplay / aplay if installed, else the Tk bell.
Never raises: a PC without speakers just stays quiet.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys

from . import paths

log = logging.getLogger("salesslip")


def order_wav() -> str:
    return paths.resource_path("assets", "sounds", "order.wav")


def play_order(widget=None) -> str:
    """Start the chime. Returns how it was played ('winsound', 'aplay', 'bell', or '')."""
    path = order_wav()
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return "winsound"
        for tool in ("paplay", "aplay"):
            exe = shutil.which(tool)
            if exe:
                args = [exe, path] if tool == "paplay" else [exe, "-q", path]
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return tool
    except Exception:      # no sound device, missing file, ...
        log.warning("order sound not played")
    if widget is not None:
        try:
            widget.bell()
            return "bell"
        except Exception:
            pass
    return ""
