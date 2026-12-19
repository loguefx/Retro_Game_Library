#!/usr/bin/env python3
"""Switch keys and firmware from a fake NAS into a fake Ryujinx and Eden.
Everything is in a temporary folder (fake HOME, config and NAS)."""
import os
import shutil
import sys
import tempfile
import unittest

TMP = tempfile.mkdtemp(prefix="rgl-switch-test-")
HOME = os.path.join(TMP, "home")
os.makedirs(HOME)
os.environ["HOME"] = HOME
os.environ["XDG_CONFIG_HOME"] = os.path.join(HOME, ".config")
os.environ["XDG_STATE_HOME"] = os.path.join(HOME, ".local", "state")
os.environ["RGL_CACHY_GAMES"] = os.path.realpath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "CachyOS_SteamOS", "bin",
    "cachy-console-games"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from rgl_card import switch  # noqa: E402

NAS = os.path.join(TMP, "nas", "Game_Roms")


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def firmware(folder, n, tag):
    for i in range(n):
        write(os.path.join(folder, f"{i:032x}{'.cnmt' if i % 3 == 0 else ''}.nca"), tag + bytes([i]))


class SwitchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        write(os.path.join(HOME, ".config", "cachy-console", "config"),
              f"GAMES_LIBRARY={NAS}\n".encode())
        keys = os.path.join(NAS, "Nintendo", "Switch", "Switch Eden Keys")
        write(os.path.join(keys, "ProdKeys.NET-v22.0.0", "prod.keys"), b"prod-new")
        write(os.path.join(keys, "ProdKeys.NET-v22.0.0", "title.keys"), b"title-new")
        firmware(os.path.join(keys, "Firmware.21.0.0"), 30, b"old")
        firmware(os.path.join(keys, "Firmware.22.1.0"), 40, b"new")
        write(os.path.join(NAS, "Nintendo", "Switch", "Some Game [0100000000010000][v0].nsp"), b"game")
        # Ryujinx with old keys and old firmware; Eden with nothing yet.
        ryu = os.path.join(HOME, ".config", "Ryujinx")
        write(os.path.join(ryu, "system", "prod.keys"), b"prod-old")
        firmware(os.path.join(TMP, "oldfw"), 5, b"x")
        reg = os.path.join(ryu, "bis", "system", "Contents", "registered")
        for f in os.listdir(os.path.join(TMP, "oldfw")):
            write(os.path.join(reg, f, "00"), b"x")
        os.makedirs(os.path.join(HOME, ".local", "share", "eden"))

    def test_1_found_by_contents_newest_firmware(self):
        found = switch.find_on_nas()
        self.assertTrue(found["keys"].endswith("ProdKeys.NET-v22.0.0"))
        self.assertTrue(found["firmware"].endswith("Firmware.22.1.0"))
        self.assertEqual(found["version"], "22.1.0")

    def test_2_asks_for_both_emulators(self):
        found = switch.find_on_nas()
        emus = switch.emulators()
        self.assertEqual([e.key for e in emus], ["ryujinx", "eden"])
        self.assertEqual([e.key for e in switch.needs_asking(found, emus)], ["ryujinx", "eden"])
        self.assertEqual(switch.status(emus[0], found), {"keys": False, "firmware": False})

    def test_3_install_ryujinx_layout_and_backups(self):
        found = switch.find_on_nas()
        ryu = switch.emulators()[0]
        ryu.running = lambda: False
        self.assertEqual(switch.install(ryu, found), {"keys": True, "firmware": True})
        self.assertEqual(read(os.path.join(ryu.keys, "prod.keys")), b"prod-new")
        self.assertEqual(read(os.path.join(ryu.keys, "title.keys")), b"title-new")
        baks = [f for f in os.listdir(ryu.keys) if f.startswith("prod.keys.bak-")]
        self.assertEqual(len(baks), 1)
        self.assertEqual(read(os.path.join(ryu.keys, baks[0])), b"prod-old")
        names = sorted(os.listdir(ryu.registered))
        self.assertEqual(len(names), 40)
        self.assertEqual(read(os.path.join(ryu.registered, names[1], "00")), b"new\x01")
        parent = os.path.dirname(ryu.registered)
        self.assertEqual(len([d for d in os.listdir(parent) if d.startswith("registered.bak-")]), 1)
        self.assertFalse(os.path.exists(ryu.registered + ".rgl-new"))

    def test_4_install_eden_flat_files(self):
        found = switch.find_on_nas()
        eden = switch.emulators()[1]
        eden.running = lambda: False
        self.assertEqual(switch.install(eden, found), {"keys": True, "firmware": True})
        names = sorted(os.listdir(eden.registered))
        self.assertTrue(os.path.isfile(os.path.join(eden.registered, names[0])))
        self.assertEqual(read(os.path.join(eden.keys, "prod.keys")), b"prod-new")

    def test_5_nothing_left_to_ask_and_not_now_is_remembered(self):
        found = switch.find_on_nas()
        self.assertEqual(switch.needs_asking(found), [])
        # New firmware on the NAS: asked again, until "Not now" for exactly that.
        firmware(os.path.join(NAS, "Nintendo", "Switch", "Switch Eden Keys", "Firmware.22.2.0"), 41, b"newer")
        found = switch.find_on_nas()
        self.assertEqual(found["version"], "22.2.0")
        self.assertEqual([e.key for e in switch.needs_asking(found)], ["ryujinx", "eden"])
        fp = switch.fingerprint(found)
        switch.note_not_now("ryujinx", fp)
        switch.note_not_now("eden", fp)
        self.assertEqual(switch.needs_asking(found), [])

    def test_6_not_while_running(self):
        found = switch.find_on_nas()
        ryu = switch.emulators()[0]
        ryu.running = lambda: True
        with self.assertRaises(RuntimeError):
            switch.install(ryu, found)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
