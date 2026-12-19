"""Notices a card (or USB stick) going in and opens the saves window for it.

Listens to udisks, the system service desktops use for drives. A card that
the desktop has already mounted is read where it is; otherwise it is mounted
read-only here, so nothing can change on it, and unmounted again when the
window closes. Run from the desktop session (autostart), so mounting needs no
password.
"""
import os
import subprocess
import sys

UD = "org.freedesktop.UDisks2"
UD_PATH = "/org/freedesktop/UDisks2"
FS = UD + ".Filesystem"
BLOCK = UD + ".Block"
DRIVE = UD + ".Drive"
SETTLE_MS = 2500
SWITCH_EVERY = 6 * 3600   # how often the NAS is looked at for new Switch keys or firmware        # let the desktop mount it first if it is going to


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
        ours = False
        if points:
            where = points[0]
        else:
            try:
                res = self.bus.call_sync(
                    UD, obj, FS, "Mount",
                    self.GLib.Variant("(a{sv})", ({
                        "options": self.GLib.Variant("s", "ro"),
                        "auth.no_user_interaction": self.GLib.Variant("b", True)},)),
                    None, self.Gio.DBusCallFlags.NONE, 30000, None)
                where, ours = res.unpack()[0], True
            except Exception as exc:  # noqa: BLE001
                print(f"rgl-card: could not open {obj}: {exc}", file=sys.stderr, flush=True)
                return False
        label = block.get("IdLabel") or os.path.basename(where) or "the card"
        self.busy[obj] = self.opener(where, obj, ours, label)
        return False

    def open_window(self, where, obj, ours, label):
        cmd = [sys.executable, os.path.abspath(sys.argv[0]), "open", where,
               "--block", obj, "--label", label, "--quiet-if-empty"]
        if ours:
            cmd.append("--ours")
        return subprocess.Popen(cmd)

    def check_switch(self):
        """Switch keys and firmware on the NAS that an emulator here lacks:
        asked about in a window of its own (which closes at once otherwise)."""
        if self.switch_proc is None or self.switch_proc.poll() is not None:
            self.switch_proc = subprocess.Popen(
                [sys.executable, os.path.abspath(sys.argv[0]), "switch", "--ask"])
        return True

    def run(self):
        self.switch_proc = None
        self.GLib.timeout_add_seconds(60, lambda: self.check_switch() and False)
        self.GLib.timeout_add_seconds(SWITCH_EVERY, self.check_switch)
        self.GLib.MainLoop().run()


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
