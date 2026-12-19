#!/usr/bin/env python3
"""The card watcher's choices, against a stand-in for udisks (no real drive)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import GLib  # noqa: E402

from rgl_card import watch  # noqa: E402

CARD = "/org/freedesktop/UDisks2/block_devices/mmcblk0p1"
DISK = "/org/freedesktop/UDisks2/block_devices/nvme0n1p2"


class FakeBus:
    def __init__(self, mounted):
        self.mounted, self.calls = mounted, []
        self.objects = {
            CARD: {watch.BLOCK: {"HintSystem": False, "HintIgnore": False, "IdLabel": "MUOS",
                                 "Drive": "/org/freedesktop/UDisks2/drives/SD"},
                   watch.FS: {"MountPoints": [b"/run/media/me/MUOS\0"] if mounted else []}},
            DISK: {watch.BLOCK: {"HintSystem": True, "Drive": "/org/freedesktop/UDisks2/drives/NVME"},
                   watch.FS: {"MountPoints": [b"/\0"]}},
            "/org/freedesktop/UDisks2/drives/SD": {watch.DRIVE: {"Removable": True,
                                                                 "ConnectionBus": "sdio"}},
            "/org/freedesktop/UDisks2/drives/NVME": {watch.DRIVE: {"Removable": False}},
        }

    def call_sync(self, _name, path, iface, method, params, *_a):
        if method == "GetAll":
            (which,) = params.unpack()
            return GLib.Variant("(a{sv})", ({k: _v(v) for k, v in self.objects[path][which].items()},))
        self.calls.append((path, iface, method, params.unpack()))
        return GLib.Variant("(s)", ("/run/media/me/MUOS-ro",))


def _v(v):
    if isinstance(v, bool):
        return GLib.Variant("b", v)
    if isinstance(v, str):
        return GLib.Variant("o" if v.startswith("/org/") else "s", v)
    if isinstance(v, list):
        return GLib.Variant("aay", [list(x) for x in v])
    raise TypeError(v)


def watcher(bus):
    w = watch.Watcher.__new__(watch.Watcher)
    from gi.repository import Gio
    w.Gio, w.GLib, w.bus, w.busy = Gio, GLib, bus, {}
    w.opened = []
    w.opener = lambda where, obj, ours, label: w.opened.append((where, obj, ours, label)) or _Done()
    return w


class _Done:
    def poll(self):
        return 0


class WatchTest(unittest.TestCase):
    def test_card_mounted_by_the_desktop_is_read_where_it_is(self):
        bus = FakeBus(mounted=True)
        w = watcher(bus)
        w.check(CARD)
        self.assertEqual(w.opened, [("/run/media/me/MUOS", CARD, False, "MUOS")])
        self.assertEqual(bus.calls, [])

    def test_card_not_mounted_is_mounted_read_only(self):
        bus = FakeBus(mounted=False)
        w = watcher(bus)
        w.check(CARD)
        self.assertEqual(w.opened, [("/run/media/me/MUOS-ro", CARD, True, "MUOS")])
        (path, iface, method, (opts,)), = bus.calls
        self.assertEqual((path, iface, method), (CARD, watch.FS, "Mount"))
        self.assertEqual(opts["options"], "ro")
        self.assertTrue(opts["auth.no_user_interaction"])

    def test_internal_disk_is_left_alone(self):
        bus = FakeBus(mounted=True)
        w = watcher(bus)
        w.check(DISK)
        self.assertEqual(w.opened, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
