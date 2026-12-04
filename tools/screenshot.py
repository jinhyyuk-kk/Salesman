"""Take screenshots of the real app with demo data in a throwaway folder.

    xvfb-run -a -s "-screen 0 1024x768x24" python tools/screenshot.py --tab sell --out docs/screenshots/01_sell.png
    xvfb-run -a -s "-screen 0 1280x1024x24" python tools/screenshot.py --all --out-dir docs/screenshots
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TAB_TO_SHOT = {"sell": "01_sell", "sell_set": "02_sell_set", "sets": "03_sets", "import": "04_import",
               "report": "05_report", "login": "07_login", "small": "08_small", "products": "09_products",
               "slips": "10_slips", "settings": "11_settings", "set_menu": "12_set_menu",
               "categories": "13_categories", "festival": "14_festival_sell", "set_group": "15_set_group",
               "customer": "16_customer", "customer_idle": "17_customer_idle",
               "customer_done": "18_customer_done", "link": "19_link_settings",
               "customer_setup": "20_customer_setup", "message_box": "21_message_box",
               "file_picker": "22_file_picker", "schedule": "23_schedule", "festival_notice": "24_festival_notice",
               "discount": "25_discount", "refund": "26_refund", "tables": "27_tables",
               "table_manager": "28_table_manager", "kitchen": "29_kitchen_alert",
               "table_character": "30_table_character"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tab", choices=sorted(TAB_TO_SHOT))
    p.add_argument("--out", help="PNG path for --tab")
    p.add_argument("--all", action="store_true")
    p.add_argument("--out-dir", default=os.path.join(ROOT, "docs", "screenshots"))
    a = p.parse_args()
    from app import paths
    from app.ui import shots
    tmp = tempfile.mkdtemp(prefix="salesslip_shot_")
    try:
        paths.set_data_dir(os.path.join(tmp, "data"))   # never the real data/
        if a.all:
            return shots.run(a.out_dir, list(shots.ALL_SHOTS) + ["12_set_menu", "13_categories"]
                             + list(shots.FESTIVAL_SHOTS))
        name = TAB_TO_SHOT[a.tab]
        work = os.path.join(tmp, "png")
        rc = shots.run(work, [name])
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        shutil.copy(os.path.join(work, name + ".png"), a.out)
        return rc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
