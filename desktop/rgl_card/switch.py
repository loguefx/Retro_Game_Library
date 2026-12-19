"""Switch keys and firmware from the NAS, added to the Switch emulators on this PC.

The NAS is searched by what the files are, not what the folders are called: a
folder with prod.keys in it (title.keys beside it if there is one), and a
folder of firmware .nca files (with .cnmt.nca among them). They are looked for
in the Switch games folder and in bios/keys/firmware folders of each games
share. A firmware folder's version is read from its name ("Firmware.22.1.0").

Ryujinx keeps keys in <config>/system/ and firmware as
bis/system/Contents/registered/<name>.nca/00; Eden keeps keys in keys/ and
firmware as nand/system/Contents/registered/<name>.nca. What is there is kept
(keys as .bak-<date>, the firmware folder as registered.bak-<date>) before
anything new goes in, and nothing is changed while the emulator is running.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from . import cachy

HOME = os.path.expanduser("~")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"),
                     "retro-game-library", "switch.json")
LOOK_IN = {"bios", "keys", "firmware", "switchkeys", "system", "nintendo"}
MAX_DEPTH = 5


class Emulator:
    def __init__(self, key, name, base, keys, registered, nca_in_folder, process):
        self.key, self.name, self.base = key, name, base
        self.keys = os.path.join(base, keys)
        self.registered = os.path.join(base, registered)
        self.nca_in_folder = nca_in_folder      # Ryujinx: <name>.nca/00
        self.process = process

    def installed(self):
        return os.path.isdir(self.base)

    def running(self):
        r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-i", "-f", self.process],
                           capture_output=True, text=True)
        return any(pid.strip() and int(pid) != os.getpid() for pid in r.stdout.split())


def emulators():
    out = []
    for base in (os.path.join(HOME, ".config", "Ryujinx"),
                 os.path.join(HOME, ".var", "app", "io.github.ryubing.Ryujinx", "config", "Ryujinx")):
        if os.path.isdir(base):
            out.append(Emulator("ryujinx", "Ryujinx", base, "system",
                                "bis/system/Contents/registered", True, r"publish/Ryujinx|Ryujinx\.sh|ryubing"))
            break
    for base in (os.path.join(HOME, ".local", "share", "eden"),
                 os.path.join(HOME, ".var", "app", "dev.eden_emu.eden", "data", "eden")):
        if os.path.isdir(base):
            out.append(Emulator("eden", "Eden", base, "keys",
                                "nand/system/Contents/registered", False, r"eden(\.AppImage)?( |$)"))
            break
    return out


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _version(name):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", name)
    return tuple(int(x or 0) for x in m.groups()) if m else ()


def find_on_nas(cfg=None):
    """{"keys": folder with prod.keys, "firmware": folder of .nca files,
    "version": "22.1.0" or ""} for the newest of each on the NAS, or None."""
    g = cachy.mod()
    cfg = cfg or g.config()
    keys, firmware = [], []
    for root in g.library_roots(cfg):
        if not g.reachable(root):
            continue
        for top, dirs, files in os.walk(root):
            rel = os.path.relpath(top, root)
            parts = [] if rel == "." else rel.split(os.sep)
            if len(parts) >= MAX_DEPTH:
                dirs[:] = []
            switchy = any(g.system_of_folder(p) == "switch" or g.norm(p) in LOOK_IN or
                          "key" in p.lower() or "firmware" in p.lower() for p in parts)
            # Only go down into folders that could hold them (not every game folder).
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and (
                len(parts) < 2 or switchy or g.system_of_folder(d) == "switch" or
                g.norm(d) in LOOK_IN or "key" in d.lower() or "firmware" in d.lower()))
            lower = {f.lower(): f for f in files}
            if "prod.keys" in lower and (switchy or not parts or len(parts) < 2):
                p = os.path.join(top, lower["prod.keys"])
                keys.append((os.stat(p).st_mtime, top))
            ncas = [f for f in files if f.lower().endswith(".nca")]
            if len(ncas) >= 20 and any(f.lower().endswith(".cnmt.nca") for f in ncas):
                firmware.append((_version(os.path.basename(top)), top))
    if not keys and not firmware:
        return None
    fw = max(firmware)[1] if firmware else None
    return {"keys": max(keys)[1] if keys else None, "firmware": fw,
            "version": ".".join(map(str, max(firmware)[0])) if firmware and max(firmware)[0] else ""}


def key_files(found):
    if not found or not found.get("keys"):
        return {}
    out = {}
    for f in os.listdir(found["keys"]):
        if f.lower() in ("prod.keys", "title.keys"):
            out[f.lower()] = os.path.join(found["keys"], f)
    return out


def firmware_files(found):
    if not found or not found.get("firmware"):
        return {}
    return {f: os.path.join(found["firmware"], f) for f in os.listdir(found["firmware"])
            if f.lower().endswith(".nca")}


def installed_firmware(emu):
    try:
        return set(n for n in os.listdir(emu.registered) if n.lower().endswith(".nca"))
    except OSError:
        return set()


def status(emu, found):
    """{"keys": True/False/None (none on the NAS), "firmware": same}."""
    keys = key_files(found)
    if keys:
        ok = True
        for name, src in keys.items():
            dst = os.path.join(emu.keys, name)
            try:
                ok = ok and os.path.isfile(dst) and _sha1(dst) == _sha1(src)
            except OSError:
                ok = False
        k = ok
    else:
        k = None
    fw = firmware_files(found)
    f = (installed_firmware(emu) == set(fw)) if fw else None
    return {"keys": k, "firmware": f}


def fingerprint(found):
    h = hashlib.sha1()
    for name, src in sorted(key_files(found).items()):
        h.update(name.encode() + _sha1(src).encode())
    for name in sorted(firmware_files(found)):
        h.update(name.encode())
    return h.hexdigest()


def _read_state():
    try:
        with open(STATE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def note_not_now(emu_key, fp):
    st = _read_state()
    st.setdefault("not_now", {})[emu_key] = fp
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(st, fh, indent=1)
    os.replace(tmp, STATE)


def needs_asking(found, emus=None):
    """The emulators that lack the NAS's keys or firmware and haven't been
    answered "Not now" for exactly these."""
    if not found:
        return []
    fp = fingerprint(found)
    said = _read_state().get("not_now", {})
    out = []
    for emu in emus if emus is not None else emulators():
        st = status(emu, found)
        if (st["keys"] is False or st["firmware"] is False) and said.get(emu.key) != fp:
            out.append(emu)
    return out


def install(emu, found, log=lambda m: None):
    """Adds the NAS's keys and firmware to one emulator."""
    if emu.running():
        raise RuntimeError(f"{emu.name} is running: close it first")
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    st = status(emu, found)
    if st["keys"] is False:
        os.makedirs(emu.keys, exist_ok=True)
        for name, src in key_files(found).items():
            dst = os.path.join(emu.keys, name)
            tmp = dst + ".rgl-new"
            shutil.copyfile(src, tmp)
            if _sha1(tmp) != _sha1(src):
                os.unlink(tmp)
                raise OSError(f"{name} did not copy intact")
            if os.path.isfile(dst):
                shutil.copy2(dst, f"{dst}.bak-{stamp}")
            os.replace(tmp, dst)
        log("Keys added.")
    if st["firmware"] is False:
        files = firmware_files(found)
        new = emu.registered + ".rgl-new"
        shutil.rmtree(new, ignore_errors=True)
        os.makedirs(new)
        for i, (name, src) in enumerate(sorted(files.items()), 1):
            dst = os.path.join(new, name, "00") if emu.nca_in_folder else os.path.join(new, name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            if os.path.getsize(dst) != os.path.getsize(src):
                shutil.rmtree(new, ignore_errors=True)
                raise OSError(f"{name} did not copy intact")
            if i % 20 == 0:
                log(f"Firmware: {i} of {len(files)} files…")
        parent = os.path.dirname(emu.registered)
        for old in os.listdir(parent) if os.path.isdir(parent) else []:
            if old.startswith("registered.bak-"):      # one earlier firmware is kept, not every one
                shutil.rmtree(os.path.join(parent, old), ignore_errors=True)
        if os.path.isdir(emu.registered):
            os.rename(emu.registered, f"{emu.registered}.bak-{stamp}")
        os.makedirs(parent, exist_ok=True)
        os.rename(new, emu.registered)
        log("Firmware added.")
    return status(emu, found)
