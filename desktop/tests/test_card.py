#!/usr/bin/env python3
"""The card helper against fake cards from several handhelds and a fake NAS.

Everything lives in a temporary folder: HOME, Cachy Console's config and state
and the NAS are all fakes, so no real file is read or written.
    python3 desktop/tests/test_card.py
"""
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest

TMP = tempfile.mkdtemp(prefix="rgl-card-test-")
HOME = os.path.join(TMP, "home")
os.makedirs(HOME)
os.environ["HOME"] = HOME
os.environ["XDG_CONFIG_HOME"] = os.path.join(HOME, ".config")
os.environ["XDG_STATE_HOME"] = os.path.join(HOME, ".local", "state")
os.environ.setdefault("RGL_CACHY_GAMES", os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "CachyOS_SteamOS", "bin",
    "cachy-console-games"))
os.environ["RGL_CACHY_GAMES"] = os.path.realpath(os.environ["RGL_CACHY_GAMES"])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from rgl_card import cachy, nas, scan  # noqa: E402

NAS = os.path.join(TMP, "nas", "Game_Roms")
SAVES = os.path.join(NAS, "saves")
CARD = os.path.join(TMP, "card")
NOW = time.time()


def write(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def sfo(entries):
    """A PARAM.SFO with string entries."""
    keys = b""
    data = b""
    index = b""
    for k, v in entries.items():
        raw = v.encode() + b"\0"
        raw += b"\0" * (-len(raw) % 4)
        index += struct.pack("<HHIII", len(keys), 0x0204, len(v) + 1, len(raw), len(data))
        keys += k.encode() + b"\0"
        data += raw
    keys += b"\0" * (-len(keys) % 4)
    key_start = 20 + len(index)
    return b"\0PSF" + struct.pack("<IIII", 0x101, key_start, key_start + len(keys),
                                  len(entries)) + index + keys + data


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def sha(path):
    return hashlib.sha1(read(path)).hexdigest()


def tree_sums(root):
    out = {}
    for r, _d, files in os.walk(root):
        for f in files:
            p = os.path.join(r, f)
            out[os.path.relpath(p, root)] = (sha(p), os.stat(p).st_mtime)
    return out


GAMES = [
    ("gba", "Metroid Fusion (USA)", ".gba"),
    ("gba", "Pokemon Emerald (USA, Europe)", ".gba"),
    ("snes", "Super Metroid (USA)", ".sfc"),
    ("gb", "Tetris (World)", ".gb"),
    ("nes", "Tetris (USA)", ".nes"),
    ("psp", "Monster Hunter Freedom Unite (USA)", ".iso"),
    ("gc", "Legend of Zelda, The - The Wind Waker (USA)", ".rvz"),
    ("wii", "Super Mario Galaxy (USA)", ".rvz"),
    ("n64", "Banjo-Kazooie (USA) (Rev 1)", ".z64"),
    ("gba", "0339 - Sonic Advance (E)(Lightforce)", ".gba"),
]


def setup_world():
    g = cachy.mod()
    write(os.path.join(os.environ["XDG_CONFIG_HOME"], "cachy-console", "config"),
          f"GAMES_LIBRARY={NAS}\nGAMES_DEVICE_NAME=Test PC\n")
    games = []
    for system, stem, ext in GAMES:
        rel = f"{system}/{stem}{ext}"
        body = b"rom"
        if system in ("gc", "wii"):
            body = b"\0" * 0x58 + (b"GZLE01" if system == "gc" else b"RMGE01") + b"\0" * 64
        write(os.path.join(NAS, rel), body)
        games.append({"id": g.game_id(rel), "system": system, "stem": stem,
                      "title": g.nice_title(stem), "rel": rel, "root": NAS,
                      "launch": f"{stem}{ext}", "size": len(body)})
    write(g.LIBRARY_CACHE, json.dumps({"games": games}))
    write(os.path.join(SAVES, ".cachy-console", "players.json"),
          json.dumps({"players": ["Alex", "Sam"]}))
    return games


def make_card():
    old, new = NOW - 86400 * 30, NOW - 3600
    # muOS
    write(f"{CARD}/MUOS/save/file/mGBA/Metroid Fusion (USA).srm", b"fusion-new", new)
    write(f"{CARD}/MUOS/save/state/mGBA/Metroid Fusion (USA).state1", b"state", new)
    write(f"{CARD}/MUOS/save/file/Gambatte/Tetris (World).srm", b"tetris-gb", new)
    # ArkOS: an older copy next to the game
    write(f"{CARD}/roms/gba/Metroid Fusion (USA).srm", b"fusion-old", old)
    # Onion OS
    write(f"{CARD}/Saves/CurrentProfile/saves/Snes9x/Super Metroid (USA).srm", b"sm-card", new)
    # MinUI: .sav, and a name with different region tags
    write(f"{CARD}/Saves/GBA/Pokemon Emerald (USA).sav", b"emerald", new)
    # RetroArch on Android, a game that isn't in the library
    write(f"{CARD}/RetroArch/saves/Some Homebrew.srm", b"hb", new)
    # PPSSPP
    write(f"{CARD}/PSP/SAVEDATA/ULUS10391DATA00/PARAM.SFO",
          sfo({"CATEGORY": "MS", "TITLE": "Monster Hunter Freedom Unite"}), new)
    write(f"{CARD}/PSP/SAVEDATA/ULUS10391DATA00/DATA.BIN", b"mhfu", new)
    # Dolphin on Android, in EmuDeck's layout on the card
    write(f"{CARD}/Emulation/saves/dolphin/GC/USA/Card A/01-GZLE-gczelda2.gci", b"ww", new)
    wii = "524d4745"  # RMGE
    write(f"{CARD}/Emulation/saves/dolphin/Wii/title/00010000/{wii}/data/GameData.bin",
          b"smg", new)
    # A standalone N64 emulator's save, and a scene-numbered game
    write(f"{CARD}/mupen64plus/save/Banjo-Kazooie (USA).eep", b"bk", new)
    write(f"{CARD}/Saves/GBA/Sonic Advance (Europe).sav", b"sonic", new)
    # Shared memory cards
    write(f"{CARD}/AetherSX2/memcards/Mcd001.ps2", b"ps2" * 10, new)
    write(f"{CARD}/duckstation/memcards/shared_card_1.mcd", b"\0" * 1024, new)
    # Things that are not saves
    write(f"{CARD}/LOST.DIR/x.srm", b"junk", new)
    write(f"{CARD}/roms/gba/Metroid Fusion (USA).gba", b"rom", new)


class CardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = setup_world()
        make_card()
        cls.g = cachy.mod()
        cls.cfg = cls.g.config()
        cls.card_before = tree_sums(CARD)

    def plan(self, player="Alex"):
        rows, unmatched, found = nas.plan(CARD, self.g.read_library(), player, self.cfg, [])
        return {r.game["stem"]: r for r in rows}, unmatched, found

    def test_1_scan_finds_each_layout(self):
        found = scan.scan(CARD)
        paths = sorted(e["path"] for e in found["saves"])
        self.assertIn("MUOS/save/file/mGBA/Metroid Fusion (USA).srm", paths)
        self.assertIn("Saves/CurrentProfile/saves/Snes9x/Super Metroid (USA).srm", paths)
        self.assertIn("Saves/GBA/Pokemon Emerald (USA).sav", paths)
        self.assertIn("PSP/SAVEDATA/ULUS10391DATA00", paths)
        self.assertNotIn("LOST.DIR/x.srm", paths)
        self.assertEqual(found["states"], 1)
        self.assertEqual(sorted(e["path"] for e in found["shared"]),
                         ["AetherSX2/memcards/Mcd001.ps2",
                          "duckstation/memcards/shared_card_1.mcd"])
        psp = next(e for e in found["saves"] if e["kind"] == "psp")
        self.assertEqual(psp["title"], "Monster Hunter Freedom Unite")

    def test_2_matched_to_games_and_emulators(self):
        rows, unmatched, _ = self.plan()
        self.assertEqual([e["path"] for e in unmatched], ["RetroArch/saves/Some Homebrew.srm"])
        fusion = rows["Metroid Fusion (USA)"]
        self.assertEqual(fusion.emu, "retroarch")
        self.assertEqual(list(fusion.files), ["saves/Metroid Fusion (USA).srm"])
        # The newer of the two copies on the card wins.
        self.assertTrue(fusion.files["saves/Metroid Fusion (USA).srm"].endswith(
            "MUOS/save/file/mGBA/Metroid Fusion (USA).srm"))
        self.assertEqual(list(rows["Pokemon Emerald (USA, Europe)"].files),
                         ["saves/Pokemon Emerald (USA, Europe).srm"])
        # Gambatte is a Game Boy core: the Game Boy Tetris, not the NES one.
        self.assertIn("Tetris (World)", rows)
        self.assertNotIn("Tetris (USA)", rows)
        self.assertEqual(rows["Monster Hunter Freedom Unite (USA)"].emu, "ppsspp")
        self.assertEqual(sorted(rows["Monster Hunter Freedom Unite (USA)"].files),
                         ["saves/ULUS10391DATA00/DATA.BIN", "saves/ULUS10391DATA00/PARAM.SFO"])
        ww = rows["Legend of Zelda, The - The Wind Waker (USA)"]
        self.assertEqual((ww.emu, list(ww.files)), ("dolphin", ["GC/USA/Card A/01-GZLE-gczelda2.gci"]))
        smg = rows["Super Mario Galaxy (USA)"]
        self.assertEqual(list(smg.files),
                         ["Wii/title/00010000/524d4745/data/GameData.bin"])
        self.assertEqual(list(rows["0339 - Sonic Advance (E)(Lightforce)"].files),
                         ["saves/0339 - Sonic Advance (E)(Lightforce).srm"])
        bk = rows["Banjo-Kazooie (USA) (Rev 1)"]
        self.assertEqual((bk.status, bk.files), ("unusable", {}))
        self.assertIn("N64", bk.why)
        self.assertTrue(all(r.status == "new" for k, r in rows.items() if k != bk.game["stem"]))

    def test_3_copy_as_cachy_console_writes_it(self):
        g = self.g
        state_file = g.LOCAL_STATE
        before_state = open(state_file).read() if os.path.exists(state_file) else None
        rows, _, _ = self.plan()
        row = rows["Metroid Fusion (USA)"]
        msg = nas.copy(row, "Alex", "SD card (MUOS)", self.cfg)
        self.assertEqual(msg, "Copied")
        rec = g.read_save("Alex", row.game, self.cfg)
        self.assertEqual(rec["version"], 1)
        self.assertEqual(rec["emulator"], "retroarch")
        self.assertEqual(rec["from"], "SD card (MUOS)")
        self.assertEqual(rec["files"], ["saves/Metroid Fusion (USA).srm"])
        fdir = g.save_files_dir("Alex", row.game, "retroarch", self.cfg)
        self.assertEqual(read(os.path.join(fdir, rec["files"][0])), b"fusion-new")
        self.assertEqual(g.save_hash({k: os.path.join(fdir, k) for k in rec["files"]}),
                         rec["hash"])
        self.assertEqual(os.path.relpath(fdir, SAVES),
                         "Game Boy Advance/Metroid Fusion (USA)/Alex/retroarch"
                         if os.path.isdir(os.path.join(SAVES, "Game Boy Advance"))
                         else "gba/Metroid Fusion (USA)/Alex/retroarch")
        # This PC's own save memory and the carry-on list are left alone.
        after_state = open(state_file).read() if os.path.exists(state_file) else None
        self.assertEqual(before_state, after_state)
        self.assertFalse(os.path.exists(os.path.join(SAVES, ".cachy-console", "recent.json")))
        # And now it's the same as the NAS.
        rows, _, _ = self.plan()
        self.assertEqual(rows["Metroid Fusion (USA)"].status, "same")
        # Another player has no save for it yet.
        rows, _, _ = self.plan("Sam")
        self.assertEqual(rows["Metroid Fusion (USA)"].status, "new")

    def test_4_keeps_the_pcs_state_and_history(self):
        g = self.g
        game = next(x for x in g.read_library() if x["stem"] == "Super Metroid (USA)")
        # A save made on the PC first: the game save and a save state.
        pc = os.path.join(TMP, "pc")
        write(f"{pc}/saves/Super Metroid (USA).srm", b"sm-pc")
        write(f"{pc}/states/Super Metroid (USA).state", b"sm-state")
        with cachy.card_copy("Test PC"):
            g.push_saves(game, "Alex", "retroarch", {"saves": f"{pc}/saves", "states": f"{pc}/states"},
                         ["saves/Super Metroid (USA).srm", "states/Super Metroid (USA).state"],
                         self.cfg, log=lambda m: None)
        # ...two days ago, so the card's (an hour old) is newer.
        gdir = g.player_save_dir("Alex", game, self.cfg)
        rec = g.read_save("Alex", game, self.cfg)
        rec["updated"] = NOW - 2 * 86400
        g.write_json(os.path.join(gdir, "save.json"), rec)
        rows, _, _ = self.plan()
        row = rows["Super Metroid (USA)"]
        self.assertEqual(row.status, "newer")
        self.assertEqual(nas.copy(row, "Alex", "SD card", self.cfg),
                         "Copied (the NAS's older save is in its history)")
        rec = g.read_save("Alex", game, self.cfg)
        self.assertEqual(rec["version"], 2)
        self.assertEqual(rec["files"], ["saves/Super Metroid (USA).srm",
                                        "states/Super Metroid (USA).state"])
        fdir = g.save_files_dir("Alex", game, "retroarch", self.cfg)
        self.assertEqual(read(f"{fdir}/saves/Super Metroid (USA).srm"), b"sm-card")
        self.assertEqual(read(f"{fdir}/states/Super Metroid (USA).state"), b"sm-state")
        hist = g.history_dir(g.player_save_dir("Alex", game, self.cfg))
        olds = [os.path.join(r, f) for r, _d, fs in os.walk(os.path.dirname(hist)) for f in fs
                if f == "Super Metroid (USA).srm"]
        self.assertTrue(any(read(p) == b"sm-pc" for p in olds))

    def test_5_older_on_card(self):
        g = self.g
        game = next(x for x in g.read_library() if x["stem"] == "Tetris (World)")
        pc = os.path.join(TMP, "pc2")
        write(f"{pc}/saves/Tetris (World).srm", b"tetris-pc")
        with cachy.card_copy("Test PC"):
            g.push_saves(game, "Alex", "retroarch", {"saves": f"{pc}/saves"},
                         ["saves/Tetris (World).srm"], self.cfg, log=lambda m: None)
        rows, _, _ = self.plan()
        self.assertEqual(rows["Tetris (World)"].status, "older")

    def test_6_psp_and_dolphin_copy(self):
        g = self.g
        rows, _, _ = self.plan()
        for stem in ("Monster Hunter Freedom Unite (USA)",
                     "Legend of Zelda, The - The Wind Waker (USA)", "Super Mario Galaxy (USA)"):
            self.assertEqual(nas.copy(rows[stem], "Alex", "SD card", self.cfg), "Copied")
            rec = g.read_save("Alex", rows[stem].game, self.cfg)
            self.assertEqual(rec["files"], sorted(rows[stem].files))

    def test_9_card_never_changed(self):
        self.assertEqual(tree_sums(CARD), self.card_before)

    def test_z_newer_nas_save_onto_the_card(self):
        # Tetris: the NAS's save is newer (test 5). Bring it onto the card.
        rows, _, _ = self.plan()
        row = rows["Tetris (World)"]
        self.assertEqual(row.status, "older")
        changes = nas.card_updates(row, "Alex", self.cfg)
        card_file = f"{CARD}/MUOS/save/file/Gambatte/Tetris (World).srm"
        self.assertEqual(list(changes), [card_file])
        backup = os.path.join(TMP, "backup")
        self.assertEqual(nas.update_card(changes, backup), 1)
        self.assertEqual(read(card_file), b"tetris-pc")
        self.assertEqual(read(os.path.join(backup, card_file.lstrip("/"))), b"tetris-gb")
        self.assertFalse(os.path.exists(card_file + ".rgl-new"))
        rows, _, _ = self.plan()
        self.assertEqual(rows["Tetris (World)"].status, "same")
        self.assertEqual(nas.card_updates(rows["Tetris (World)"], "Alex", self.cfg), {})
        # Games whose card save is newer or the same are not offered.
        self.assertEqual(nas.card_updates(rows["Metroid Fusion (USA)"], "Alex", self.cfg), {})

    def _play_on_pc(self, row, data):
        """A newer save for this game reaches the NAS from another device."""
        g = self.g
        pc = tempfile.mkdtemp(dir=TMP)
        key = f"saves/{row.game['stem']}.srm"
        write(os.path.join(pc, key), data)
        with cachy.card_copy("Deck"):
            g.push_saves(row.game, "Alex", "retroarch", {"saves": f"{pc}/saves"}, [key],
                         self.cfg, log=lambda m: None)

    def test_z_never_seen_before(self):
        """A card and a NAS with different saves that were never the same: which is
        newer goes only by the card's clock, so it is listed but not ticked."""
        g = self.g
        card = os.path.join(TMP, "stranger")
        game = next(x for x in g.read_library() if x["stem"] == "Tetris (World)")
        write(f"{card}/gb/Tetris (World).srm", b"mine", NOW - 9000)
        rows, _, _ = nas.plan(card, [game], "Pat", self.cfg, [])
        nas.copy(rows[0], "Pat", "SD card", self.cfg)
        write(f"{card}/gb/Tetris (World).srm", b"another one", NOW - 9000)
        rows, _, _ = nas.plan(card, [game], "Pat", self.cfg, [])
        self.assertEqual((rows[0].status, rows[0].sure), ("older", False))

    def test_z_every_n64_form(self):
        g = self.g
        game = next(x for x in g.read_library() if x["system"] == "n64")
        eep, fla = bytes(range(256)) * 8, bytes(range(255, -1, -1)) * 512
        forms = {"emulator": {".eep": eep, ".fla": g._swap4(fla)}, "pocket": {".sav": fla},
                 "retroarch": {".srm": g.to_library("n64", {".sav": fla})}}
        for name, files in forms.items():
            card = os.path.join(TMP, "n64-" + name)
            for ext, data in files.items():
                write(f"{card}/N64/{game['stem']}{ext}", data, NOW - 50)
            player = name.title()
            rows, _, _ = nas.plan(card, [game], player, self.cfg, [])
            self.assertEqual([r.status for r in rows], ["new"], name)
            nas.copy(rows[0], player, "SD card", self.cfg)
            src = g.nas_battery(player, game, self.cfg)[0]
            self.assertEqual(read(src), g.to_library("n64", files), name)
            rows[0].resolve(player, card, self.cfg, [])
            self.assertEqual(rows[0].status, "same", name)
            # Played on: each card gets it back in its own form.
            new = g.to_library("n64", {".sav": fla[::-1]}, read(src))
            write(src, new)
            rec = g.read_save(player, game, self.cfg)
            rec.update(version=2, updated=1)     # whatever the clocks say
            g.write_json(os.path.join(g.player_save_dir(player, game, self.cfg), "save.json"), rec)
            rows[0].resolve(player, card, self.cfg, [])
            self.assertEqual((rows[0].status, rows[0].sure), ("older", True), name)
            changes = nas.card_updates(rows[0], player, self.cfg)
            nas.update_card(changes, os.path.join(TMP, "b-" + name))
            for ext, data in files.items():
                self.assertEqual(os.path.getsize(f"{card}/N64/{game['stem']}{ext}"), len(data))
            rows[0].resolve(player, card, self.cfg, [])
            self.assertEqual(rows[0].status, "same", name)

    def test_zz_asked_while_the_card_stays_in(self):
        g = self.g
        for r in self.plan()[0].values():
            if r.status in ("new", "newer") and r.emu:
                nas.copy(r, "Alex", "SD card", self.cfg)
        up = nas.Updates(CARD)
        up.apply([i["key"] for i in up.pending()], "MUOS")     # what earlier tests left
        self.assertEqual(up.pending(), [])
        row = self.plan()[0]["Super Metroid (USA)"]
        self._play_on_pc(row, b"sm-further")
        items = up.pending()
        self.assertEqual([(i["title"], i["from"], i["sure"]) for i in items],
                         [("Super Metroid", "Deck", True)])
        # A game that is on the card and has no save there yet.
        write(f"{CARD}/roms/snes/F-Zero (USA).sfc", b"rom")
        fz = {"id": "fzero0000000", "system": "snes", "stem": "F-Zero (USA)", "title": "F-Zero",
              "rel": "snes/F-Zero (USA).sfc", "root": NAS, "launch": "F-Zero (USA).sfc", "size": 3}
        lib = json.loads(read(g.LIBRARY_CACHE))
        lib["games"].append(fz)
        write(g.LIBRARY_CACHE, json.dumps(lib))
        library, g.read_library = g.read_library, lambda *a, **k: lib["games"]
        try:
            row.game = fz
            self._play_on_pc(row, b"fz")
            up.rows = None
            self.assertEqual(sorted(i["title"] for i in up.pending()), ["F-Zero", "Super Metroid"])
            done, failed = up.apply([i["key"] for i in up.pending()], "MUOS")
            self.assertEqual((sorted(done), failed), (["F-Zero", "Super Metroid"], []))
            folder = f"{CARD}/Saves/CurrentProfile/saves/Snes9x"
            self.assertEqual(read(f"{folder}/Super Metroid (USA).srm"), b"sm-further")
            self.assertEqual(read(f"{folder}/F-Zero (USA).srm"), b"fz")
            self.assertEqual(up.pending(), [])
            # Played on the card and elsewhere: never offered as a replacement.
            write(f"{folder}/Super Metroid (USA).srm", b"sm-on-the-card")
            row = self.plan()[0]["Super Metroid (USA)"]
            self.assertEqual(row.status, "newer")
            self._play_on_pc(row, b"sm-elsewhere")
            self.assertEqual(self.plan()[0]["Super Metroid (USA)"].status, "both")
            self.assertEqual(up.pending(), [])
        finally:
            g.read_library = library

    def test_z_the_question(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtCore, QtWidgets
        from rgl_card import updates_ui
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        applied = []

        class Fake:
            card, pocket, rows = CARD, False, [1]

            def apply(self, keys, _label):
                applied.append(keys)
                return ["Game " + k for k in keys], []

        def item(key, version=1, sure=True):
            return {"key": key, "title": "Game " + key, "system": "gba", "updated": NOW,
                    "from": "Deck", "version": version, "sure": sure, "new": False}
        w = updates_ui.Asker(CARD, "MUOS", None, Fake())
        w.show_found([])
        self.assertFalse(w.isVisible())
        w.show_found([item("a")])
        self.assertTrue(w.isVisible())
        w.list.topLevelItem(0).setCheckState(0, QtCore.Qt.Unchecked)
        w.show_found([item("a"), item("b"), item("c", sure=False)])
        self.assertEqual((w.list.topLevelItemCount(), w.ticked()), (3, ["b"]))
        w.close()
        w.show_found([item("a"), item("b"), item("c", sure=False)])
        self.assertFalse(w.isVisible(), "not now: not asked again")
        w.show_found([item("a", 2), item("b")])
        self.assertEqual((w.isVisible(), w.ticked()), (True, ["a"]))
        w.apply()
        for _ in range(200):
            app.processEvents()
            if not w.writing:
                break
            time.sleep(0.01)
        self.assertEqual(applied, [["a"]])
        self.assertIn("1 save added", w.head.text())

    def test_z_psp_folder_gets_new_files(self):
        g = self.g
        rows, _, _ = self.plan()
        row = rows["Monster Hunter Freedom Unite (USA)"]
        # A second save slot made on the PC, newer than the card.
        fdir = g.save_files_dir("Alex", row.game, "ppsspp", self.cfg)
        write(f"{fdir}/saves/ULUS10391DATA00/DATA.BIN", b"mhfu-pc")
        write(f"{fdir}/saves/ULUS10391DATA00/SLOT2.BIN", b"slot2")
        gdir = g.player_save_dir("Alex", row.game, self.cfg)
        rec = g.read_save("Alex", row.game, self.cfg)
        rec["files"] = sorted(set(rec["files"]) | {"saves/ULUS10391DATA00/SLOT2.BIN"})
        rec["updated"] = NOW + 60
        g.write_json(os.path.join(gdir, "save.json"), rec)
        rows, _, _ = self.plan()
        row = rows["Monster Hunter Freedom Unite (USA)"]
        self.assertEqual(row.status, "older")
        d = f"{CARD}/PSP/SAVEDATA/ULUS10391DATA00"
        self.assertEqual(sorted(nas.card_updates(row, "Alex", self.cfg)),
                         [f"{d}/DATA.BIN", f"{d}/SLOT2.BIN"])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
