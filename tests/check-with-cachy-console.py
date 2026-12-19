#!/usr/bin/env python3
"""Cachy Console's own code reads the NAS the Android save engine wrote.

Run after ./gradlew testDebugUnitTest (which leaves app/build/nas-check):
    tests/check-with-cachy-console.py [path to cachy-console-games]
Reads only; touches nothing of Cachy Console's own.
"""
import importlib.machinery, importlib.util, os, sys

here = os.path.dirname(os.path.abspath(__file__))
nas = os.path.join(here, "..", "app", "build", "nas-check", "saves")
tool = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/Documents/CachyOS_SteamOS/bin/cachy-console-games")
loader = importlib.machinery.SourceFileLoader("ccg", tool)
g = importlib.util.module_from_spec(importlib.util.spec_from_loader("ccg", loader))
loader.exec_module(g)
g.saves_roots = lambda cfg=None: [nas]
g.saves_root = lambda cfg=None: nas

game = {"id": g.game_id("snes/Super Metroid (USA).sfc"), "system": "snes",
        "stem": "Super Metroid (USA)", "title": "Super Metroid"}
fails = 0


def check(what, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("  PASS  " if ok else "  FAIL  ") + what + ("" if ok else f"\n        got {got!r}, want {want!r}"))


rec = g.read_save("Alex", game)
check("save.json found where Cachy Console looks", rec is not None, True)
check("version", g.save_version(rec), 2)
fdir = g.save_files_dir("Alex", game, "retroarch")
check("its folder", os.path.relpath(fdir, nas), "Super Nintendo/Super Metroid (USA)/Alex/retroarch")
files = {k: os.path.join(fdir, k) for k in rec["files"]}
check("hash is Cachy Console's save_hash", g.save_hash(files), rec["hash"])
check("from the phone", rec["from"], "Phone")
conf = g.save_conflicts("Alex", game)
check("the Thor's save listed as a conflict", [c["from"] for c in conf], ["Ayn Thor"])
recent = g.read_json(os.path.join(nas, ".cachy-console", "recent.json"), {})
check("carry on: recent.json", recent.get("players", {}).get("Alex", {}).get("game"), game["id"])
print("All Cachy Console checks passed." if not fails else f"{fails} check(s) failed.")
sys.exit(1 if fails else 0)
