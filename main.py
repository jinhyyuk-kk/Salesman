"""매출 전표기 — entry point.

    SalesSlip.exe                         normal start (password screen)
    SalesSlip.exe --data-dir DIR          use DIR instead of data/ next to the exe
    SalesSlip.exe --selftest --data-dir DIR    no window: sell, export, check; exit 0/1
    SalesSlip.exe --screenshot --data-dir DIR --out OUT   demo data, one PNG per screen

Heavy libraries (openpyxl, reportlab, hwpx) are imported lazily inside the
export/import functions so the password window appears quickly.
"""
from __future__ import annotations

import argparse
import sys


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="SalesSlip", add_help=True)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--screenshot", action="store_true")
    p.add_argument("--out", default="screenshots")
    p.add_argument("--shots", default="all", help="comma separated shot names (screenshot mode)")
    return p.parse_args(argv)


def run_app() -> int:
    import tkinter as tk
    from app import db, guard
    from app.ui import dialogs, retro
    from app.ui.login import LoginFrame
    from app.ui.main_window import App, fit_to_screen, set_icon

    watchdog = guard.setup()
    root = tk.Tk()
    root.title("매출 전표기")
    root.minsize(800, 600)
    fit_to_screen(root)
    retro.init(root)
    set_icon(root)
    root.report_callback_exception = guard.make_tk_callback_handler(lambda m: dialogs.error(m, root))
    guard.install_tk_heartbeat(root, watchdog)
    try:
        conn = db.connect()
    except Exception:
        guard.log.exception("database open failed")
        dialogs.error("저장 파일을 열 수 없어요. 프로그램 폴더에 쓸 수 있는지 확인해 주세요.", root)
        return 1

    def start():
        app = App(root, conn, watchdog)
        app.worker.extra_pollers.append(lambda: guard.drain_messages(lambda m: dialogs.error(m, root)))
        root.after(200, app.tabs["sell"].offer_recovery)

    LoginFrame(root, conn, start)
    root.mainloop()
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    from app import paths
    paths.set_data_dir(args.data_dir)
    if args.selftest:
        from app import selftest
        return selftest.run()
    if args.screenshot:
        from app.ui import shots
        return shots.run(args.out, None if args.shots == "all" else args.shots.split(","))
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
