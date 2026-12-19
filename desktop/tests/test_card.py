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
