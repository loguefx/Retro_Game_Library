"""Notices a card (or USB stick) going in and looks after its game saves.

Listens to udisks, the system service desktops use for drives. A card that
the desktop has already mounted is used where it is; otherwise it is mounted
here the way the desktop would, and stays mounted until it is taken out, so
newer saves can be put on it. Nothing is written to it without a yes. Run from
the desktop session (autostart), so mounting needs no password.
"""
import os
import subprocess
import sys

UD = "org.freedesktop.UDisks2"
UD_PATH = "/org/freedesktop/UDisks2"
FS = UD + ".Filesystem"
BLOCK = UD + ".Block"
DRIVE = UD + ".Drive"
SETTLE_MS = 2500          # let the desktop mount it first if it is going to
SWITCH_EVERY = 6 * 3600   # how often the NAS is looked at for new Switch keys or firmware


def _bytes_str(v):
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).rstrip(b"\0").decode("utf-8", "replace")
    if isinstance(v, list):
        return bytes(v).rstrip(b"\0").decode("utf-8", "replace")
    return str(v or "")


class Watcher:
    def __init__(self, opener=None):
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.busy = {}          # block path -> window process
        self.asking = {}        # block path -> the process that asks about newer saves
        self.opener = opener or self.open_window
        self.bus.signal_subscribe(UD, "org.freedesktop.DBus.ObjectManager", "InterfacesAdded",
                                  UD_PATH, None, Gio.DBusSignalFlags.NONE, self.on_added)

    def props(self, path, iface):
        res = self.bus.call_sync(UD, path, "org.freedesktop.DBus.Properties", "GetAll",
                                 self.GLib.Variant("(s)", (iface,)), None,
                                 self.Gio.DBusCallFlags.NONE, 5000, None)
        return res.unpack()[0]

    def on_added(self, _conn, _sender, _path, _iface, _signal, params):
        obj, ifaces = params.unpack()
        if FS in ifaces:
            self.GLib.timeout_add(SETTLE_MS, self.check, obj)

    def removable(self, block):
        if block.get("HintIgnore") or block.get("HintSystem", True):
            return False
        drive = block.get("Drive") or "/"
        if drive == "/":
            return False
        try:
            d = self.props(drive, DRIVE)
        except Exception:  # noqa: BLE001
            return False
        return bool(d.get("Removable") or d.get("MediaRemovable") or d.get("Ejectable") or
                    d.get("ConnectionBus") in ("usb", "sdio"))

    def check(self, obj):
        try:
            block = self.props(obj, BLOCK)
            fs = self.props(obj, FS)
        except Exception:  # noqa: BLE001 -- taken out again already
            return False
        if obj in self.busy and self.busy[obj].poll() is None:
            return False
        if not self.removable(block):
            return False
        points = [_bytes_str(p) for p in fs.get("MountPoints", [])]
        where = points[0] if points else self.mount(obj)
        if where:
            label = block.get("IdLabel") or os.path.basename(where) or "the card"
            self.busy[obj] = self.opener(where, obj, label)
        return False

    def mount(self, obj):
        """The card mounted as the desktop does it; read-only when it can't be
        written (its lock switch). None when it can't be opened at all."""
        for options in ({}, {"options": self.GLib.Variant("s", "ro")}):
            try:
                res = self.bus.call_sync(
                    UD, obj, FS, "Mount",
                    self.GLib.Variant("(a{sv})", ({
                        **options, "auth.no_user_interaction": self.GLib.Variant("b", True)},)),
                    None, self.Gio.DBusCallFlags.NONE, 30000, None)
                return res.unpack()[0]
            except Exception as exc:  # noqa: BLE001
                err = exc
        print(f"rgl-card: could not open {obj}: {err}", file=sys.stderr, flush=True)
        return None

    def open_window(self, where, obj, label, look=True):
        """Asks about newer saves for the card for as long as it is in, and
        (look) opens the window for copying its saves to the NAS. An Analogue
        Pocket's saves go to the NAS by themselves, so it needs no window."""
        cmd = [sys.executable, os.path.abspath(sys.argv[0])]
        more = [where, "--block", obj, "--label", label]
        old = self.asking.get(obj)
        if old and old.poll() is None:
            old.terminate()
        self.asking[obj] = subprocess.Popen([*cmd, "updates", *more])
        if not look or syncs_itself(where):
            return self.DONE
        return subprocess.Popen([*cmd, "open", *more, "--quiet-if-empty"])

    class DONE:
        """No window was needed."""
        @staticmethod
        def poll():
            return 0

    def cards_in_already(self):
        """Cards that were in before this started (a login): newer saves are
        asked about for them too. Only card readers' media, not every USB disk."""
        try:
            res = self.bus.call_sync(UD, UD_PATH, "org.freedesktop.DBus.ObjectManager",
                                     "GetManagedObjects", None, None,
                                     self.Gio.DBusCallFlags.NONE, 10000, None)
            objects = res.unpack()[0]
        except Exception:  # noqa: BLE001
            return False
        for obj, ifaces in objects.items():
            block = ifaces.get(BLOCK, {})
            drive = objects.get(block.get("Drive"), {}).get(DRIVE, {})
            if FS not in ifaces or not (drive.get("MediaRemovable") or
                                        drive.get("ConnectionBus") == "sdio") or \
                    not self.removable(block) or drive.get("Optical"):
                continue
            points = [_bytes_str(p) for p in ifaces[FS].get("MountPoints", [])]
            where = points[0] if points else self.mount(obj)
            if where:
                self.open_window(where, obj, block.get("IdLabel") or os.path.basename(where),
                                 look=False)
        return False

    def check_switch(self):
        """Switch keys and firmware on the NAS that an emulator here lacks:
        asked about in a window of its own (which closes at once otherwise)."""
        if self.switch_proc is None or self.switch_proc.poll() is not None:
            self.switch_proc = subprocess.Popen(
                [sys.executable, os.path.abspath(sys.argv[0]), "switch", "--ask"])
        return True

    def run(self):
        self.switch_proc = None
        self.GLib.timeout_add(SETTLE_MS, self.cards_in_already)
        self.GLib.timeout_add_seconds(60, lambda: self.check_switch() and False)
        self.GLib.timeout_add_seconds(SWITCH_EVERY, self.check_switch)
        self.GLib.MainLoop().run()


def syncs_itself(where):
    """An Analogue Pocket's card, with Cachy Console's Pocket sync running."""
    from . import cachy
    try:
        g = cachy.mod()
        if not g.is_pocket(where) or not g.is_on(g.config().get("POCKET_SYNC"), default=True):
            return False
        return subprocess.run(["systemctl", "--user", "is-active", "-q",
                               "cachy-console-pocket.service"], timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def unmount(obj):
    """Unmounts a card (by its udisks object); True when it is safe to take out."""
    short = obj.replace(UD_PATH + "/", "")
    r = subprocess.run(["udisksctl", "unmount", "-p", short, "--no-user-interaction"],
                       capture_output=True, text=True)
    return r.returncode == 0 or "not mounted" in (r.stderr or "").lower()


def main():
    print("rgl-card: watching for cards", flush=True)
    Watcher().run()


def read_only(path):
    try:
        return bool(os.statvfs(path).f_flag & os.ST_RDONLY)
    except OSError:
        return True


def mount_writable(obj):
    """Mounts a card for writing (after a read-only look); its new mount point."""
    import re
    short = obj.replace(UD_PATH + "/", "")
    unmount(obj)
    r = subprocess.run(["udisksctl", "mount", "-p", short, "--no-user-interaction"],
                       capture_output=True, text=True)
    m = re.search(r" at (.+?)\.?\s*$", r.stdout or "")
    if r.returncode != 0 or not m:
        raise OSError((r.stderr or r.stdout or "the card could not be opened for writing").strip())
    return m.group(1)
