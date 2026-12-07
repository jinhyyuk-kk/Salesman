"""매출 전표기 — entry point.

    SalesSlip.exe                         normal start (password screen)
    SalesSlip.exe --data-dir DIR          use DIR instead of data/ next to the exe
    SalesSlip.exe --selftest --data-dir DIR    no window: sell, export, check; exit 0/1
    SalesSlip.exe --screenshot --data-dir DIR --out OUT   demo data, one PNG per screen
    SalesSlip.exe --customer                  start as the customer screen (2nd laptop)
    SalesSlip.exe --device                    start as a connected laptop (waits for the admin laptop)
    SalesSlip.exe --tutorial                  체험판: 전표콩 teaches each role on pretend data
    SalesSlip.exe --autostart                 run by Windows at log-in (festival-day start):
                                              quits at once unless today is a chosen day
    SalesSlip.exe --shell-guard PID           (POS mode helper) start explorer.exe when PID ends
    SalesSlip.exe --check-update [--branch B] [--update-log FILE]
                                              look for a new version on GitHub; exit 0 if the check worked
    SalesSlip.exe --updated                   started by the updater: wait for the old program to close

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
    p.add_argument("--customer", action="store_true", help="start as the customer screen")
    p.add_argument("--device", action="store_true", help="start as a connected laptop (waits for the admin)")
    p.add_argument("--autostart", action="store_true", help="festival-day start (Windows log-in)")
    p.add_argument("--shell-guard", type=int, default=None, help=argparse.SUPPRESS)
    p.add_argument("--check-update", action="store_true", help="look for a new version on GitHub")
    p.add_argument("--branch", default=None, help="branch for --check-update")
    p.add_argument("--update-log", default=None, help="write the --check-update result to this file")
    p.add_argument("--updated", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--tutorial", action="store_true", help="체험판 (practice on pretend data)")
    p.add_argument("--tutorial-role", default="", help=argparse.SUPPRESS)
    p.add_argument("--tutorial-menu", default="", help=argparse.SUPPRESS)
    p.add_argument("--tutorial-do", default="", help=argparse.SUPPRESS)
    p.add_argument("--tutorial-unlocked", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--out", default="screenshots")
    p.add_argument("--shots", default="all", help="comma separated shot names (screenshot mode)")
    return p.parse_args(argv)


def run_app(customer_mode: bool = False, festival: bool = False, device_mode: bool = False) -> int:
    import tkinter as tk
    from app import db, guard
    from app.ui import dialogs, retro
    from app.ui.login import LoginFrame
    from app.ui.main_window import App, fit_to_screen, set_icon

    from app.ui.splash import Splash

    watchdog = guard.setup()
    from app import updater
    if updater.JUST_UPDATED:
        updater.wait_previous(60)        # the old program is still closing
    updater.hold_mutex()                 # an update installer waits until this program has closed
    try:
        updater.cleanup()
    except Exception:
        guard.log.exception("update cleanup failed")
    root = tk.Tk()
    root.withdraw()                      # the start-up picture shows first
    root.title("매출 전표기")
    root.minsize(800, 600)
    fit_to_screen(root)
    retro.init(root)
    set_icon(root)
    root.report_callback_exception = guard.make_tk_callback_handler(lambda m: dialogs.error(m, root))
    guard.install_tk_heartbeat(root, watchdog)
    splash = Splash(root)
    splash.to(0.25)
    try:
        conn = db.connect()
    except Exception:
        guard.log.exception("database open failed")
        splash.close()
        root.deiconify()
        dialogs.error("저장 파일을 열 수 없어요. 프로그램 폴더에 쓸 수 있는지 확인해 주세요.", root)
        return 1
    splash.to(0.6)
    from app import power
    power.start()                        # no sleep, high performance (every role, every laptop)

    def start():
        from app import presets
        if not presets.has_products(conn):      # first run: the festival menu is ready to sell
            try:
                presets.apply_festival_menu(conn)
            except Exception:
                guard.log.exception("festival menu not added")
        app = App(root, conn, watchdog)
        app.worker.extra_pollers.append(lambda: guard.drain_messages(lambda m: dialogs.error(m, root)))
        root.after(200, app.tabs["sell"].offer_recovery)

    def login():
        LoginFrame(root, conn, start, customer, table_manager, device)

    def allowed(pid):
        """A plugin feature: unlocked? (else "관리자에게 문의" + [코드 넣기])"""
        from app.ui.plugin_ui import require
        return require(root, pid)

    def device():
        if not allowed("devices"):
            return login()
        from app.ui.device_ui import DeviceRunner
        DeviceRunner(root, conn, on_back=login)

    def customer(auto=False):
        if not allowed("customer"):
            return login()
        from app.ui import customer as customer_mod
        customer_mod.start(root, on_back=login, auto=auto)

    def table_manager():
        if not allowed("tables"):
            return login()
        from app.ui import table_ui
        table_ui.start(root, on_back=login)

    def begin():
        from app import devices
        if customer_mode:
            customer(auto=festival)
        elif device_mode or devices.is_device():     # a connected laptop: wait for the admin laptop
            device()
        else:
            login()

    from app import kiosk

    def ready():
        root.deiconify()
        if kiosk.is_on() and kiosk.current.start():     # 포스기 모드: only this program stays
            try:
                root.attributes("-fullscreen", True)
            except tk.TclError:
                pass
        if festival:
            from app import autostart
            from app.ui.autostart_ui import FestivalNotice

            def go():
                autostart.close_other_windows()
                root.after(20000, autostart.close_other_windows)   # programs that start a bit later
                try:
                    root.attributes("-fullscreen", True)
                except tk.TclError:
                    pass
                begin()
            root.after(100, lambda: FestivalNotice(root, go, root.destroy))
        else:
            begin()

    splash.to(0.8)
    splash.finish(ready)
    try:
        root.mainloop()
    finally:
        kiosk.current.stop()             # the taskbar comes back
        power.stop()
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.shell_guard:                 # POS mode helper: bring the taskbar back if we crash
        from app import kiosk
        return kiosk.run_guard(args.shell_guard)
    from app import paths
    paths.set_data_dir(args.data_dir)
    if args.tutorial:                    # 체험판: its own throwaway data folder
        from app.ui import tutorial
        return tutorial.run(args.tutorial_role, args.tutorial_menu, args.tutorial_do,
                            args.tutorial_unlocked)
    if args.check_update:
        from app import updater
        return updater.run_cli(args.branch, args.update_log)
    if args.updated:
        from app import updater
        updater.JUST_UPDATED = True
    if args.selftest:
        from app import selftest
        return selftest.run()
    if args.screenshot:
        from app.ui import shots
        return shots.run(args.out, None if args.shots == "all" else args.shots.split(","))
    if args.autostart:
        from app import autostart
        from app import plugins
        sched = autostart.load()
        if not autostart.is_festival_day(sched) or not plugins.enabled("autostart"):
            return 0                     # not a festival day (or no plugin): Windows starts as usual
        return run_app(customer_mode=sched["mode"] == "customer", festival=True)
    return run_app(customer_mode=args.customer, device_mode=args.device)


if __name__ == "__main__":
    sys.exit(main())
