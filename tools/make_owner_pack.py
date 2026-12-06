"""Make / open the owner's locked data file (app/owner.py).

The owner's real data (menu, prices, settings, ad pictures) lives only in the
owner's repository as one locked file. To change it:

    python tools/make_owner_pack.py unpack jihye22.pack folder     # open it
    (edit folder/menu.json, put pictures in folder/ads/)
    python tools/make_owner_pack.py build folder jihye22.pack      # lock it again
    (commit jihye22.pack to the owner's repository)

The password is asked for (or read from the OWNER_PASSWORD environment
variable). It is never written anywhere.

folder/
  menu.json   {"version": 1, "shop_name": "...", "products": [{"name", "price",
              "category", "quick"}], "sets": [{"name", "price", "category",
              "quick", "parts": [[["메뉴" or "음료1", "음료2" (pick one)], qty]]}],
              "settings": {"group_sets": "1", ...}}
  ads/        pictures shown on the customer screen
  source/     anything else to keep with it (not used by the program)
"""
import getpass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import owner  # noqa: E402


def password(confirm: bool) -> str:
    pw = os.environ.get("OWNER_PASSWORD")
    if pw:
        return pw
    pw = getpass.getpass("owner password: ")
    if confirm and getpass.getpass("again: ") != pw:
        sys.exit("passwords differ")
    return pw


def build(src: str, out: str) -> None:
    with open(os.path.join(src, "menu.json"), encoding="utf-8") as f:
        menu = json.load(f)

    def files(sub):
        d = os.path.join(src, sub)
        found = {}
        for root, _dirs, names in os.walk(d):
            for n in sorted(names):
                p = os.path.join(root, n)
                rel = os.path.relpath(p, d).replace(os.sep, "/")
                with open(p, "rb") as fh:
                    found[rel] = fh.read()
        return found
    ads = {n: b for n, b in files("ads").items() if "/" not in n and n.lower().endswith(owner.AD_EXTS)}
    extra = {"source/" + n: b for n, b in files("source").items()}
    data = owner.build_zip(menu, ads, extra)
    owner.read_zip(data)                                  # it must read back
    blob = owner.seal(data, password(confirm=True))
    tmp = out + ".tmp"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.replace(tmp, out)
    print(f"{out}: {len(menu.get('products', []))} products, {len(menu.get('sets', []))} sets, "
          f"{len(ads)} ads, {len(extra)} other files, {len(blob)} bytes")


def unpack(pack: str, out: str) -> None:
    import io
    import zipfile
    with open(pack, "rb") as f:
        data = owner.unseal(f.read(), password(confirm=False))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            target = os.path.realpath(os.path.join(out, info.filename))
            if not target.startswith(os.path.realpath(out) + os.sep):
                continue
            z.extract(info, out)
    print("opened into", out)


def main(argv):
    if len(argv) != 3 or argv[0] not in ("build", "unpack"):
        print(__doc__)
        return 2
    try:
        (build if argv[0] == "build" else unpack)(argv[1], argv[2])
    except owner.OwnerError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
