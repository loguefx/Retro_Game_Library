"""Finding game saves on a card (or any folder), whatever handheld wrote it.

Handhelds keep saves in many places:
  RetroArch (Android, Miyoo stock)   RetroArch/saves, RetroArch/.retroarch/saves
  muOS                               MUOS/save/file/<core>/
  Onion OS, spruce                   Saves/CurrentProfile/saves/<core>/, Saves/saves/<core>/
  MinUI, NextUI                      Saves/<GBA, GB, PS...>/
  Batocera, Knulli, ROCKNIX, JELOS   saves/<console>/
  ArkOS, AmberELEC, Garlic           next to the game in roms/<console>/
  EmuDeck, Retro Game Library        Emulation/saves/<emulator>/<label>/
  PPSSPP                             PSP/SAVEDATA/<game>/  (title read from PARAM.SFO)
  Dolphin                            GC/<region>/Card A/*.gci, Wii/title/00010000/<id>/data
So the whole card is walked (names only, quickly) and every file is judged by
what it is, with the folders above it as a hint to which console it is for.
The card is only ever read.
"""
import os
import re
import struct

from . import cachy

# Folders that never hold saves, or hold someone else's things.
SKIP_DIRS = {"lost.dir", "system volume information", "$recycle.bin", ".trashes",
             ".spotlight-v100", ".fseventsd", ".thumbnails", "thumbnails", "obb",
             "bios", "firmware", "screenshots", "dcim", "music", "movies", "pictures",
             "podcasts", "ringtones", "alarms", "notifications", "overlays", "shaders",
             "cheats", "thumbnails", "boxart", "media", "downloaded_images"}
HIDDEN_OK = {".retroarch", ".config"}
MAX_DEPTH = 12

# Libretro cores and handheld folder tags, as a hint to the console.
CORES = {
    "mgba": "gba", "gpsp": "gba", "vbam": "gba", "vbanext": "gba", "meteor": "gba",
    "gambatte": "gb", "sameboy": "gb", "gearboy": "gb", "tgbdual": "gb",
    "snes9x": "snes", "snes9x2002": "snes", "snes9x2005": "snes", "snes9x2005plus": "snes",
    "snes9x2010": "snes", "bsnes": "snes", "bsneshdbeta": "snes", "bsnesmercury": "snes",
    "mesens": "snes", "supafaust": "snes", "beetlesupafaust": "snes",
    "nestopia": "nes", "nestopiaue": "nes", "fceumm": "nes", "quicknes": "nes", "mesen": "nes",
    "fc": "nes",
    "genesisplusgx": "genesis", "genesisplusgxwide": "genesis", "picodrive": "genesis",
    "blastem": "genesis", "gpgx": "genesis", "md": "genesis",
    "pcsxrearmed": "psx", "beetlepsx": "psx", "beetlepsxhw": "psx", "mednafenpsx": "psx",
    "mednafenpsxhw": "psx", "swanstation": "psx", "duckstation": "psx", "ps": "psx",
    "mupen64plus": "n64", "mupen64plusnext": "n64", "parallen64": "n64", "parallel64": "n64",
    "melonds": "nds", "melondsds": "nds", "desmume": "nds", "desmume2015": "nds",
    "drastic": "nds",
    "ppsspp": "psp",
    "flycast": "dreamcast", "reicast": "dreamcast", "redream": "dreamcast",
    "beetlepce": "pcengine", "beetlepcefast": "pcengine", "mednafenpce": "pcengine",
    "mednafenpcefast": "pcengine", "pce": "pcengine",
    "beetlesaturn": "saturn", "yabause": "saturn", "yabasanshiro": "saturn", "kronos": "saturn",
    "fbneo": "fbneo", "fbalpha": "fbneo", "fbalpha2012": "fbneo", "mame2003plus": "mame",
    "mame2003": "mame", "mame2010": "mame",
    "gearsystem": "mastersystem", "smsplus": "mastersystem", "gg": "gamegear",
    "stella": "atari2600", "stella2014": "atari2600", "handy": "atarilynx",
    "beetlelynx": "atarilynx", "beetlewswan": "wonderswan", "beetlecygne": "wonderswan",
    "race": "ngpc", "beetleneopop": "ngpc",
}

# Memory cards that hold many games at once: they can't be given to one game.
SHARED_CARD = re.compile(
    r"^(shared_card_\d+|epsxe\d+|mcd\d+|memorycard\d*|card\d?|slot\d|memcard\d*)"
    r"\.(mcd|mcr|mc|srm|ps2|raw)$", re.I)
GC_RAW_CARD = re.compile(r"^MemoryCard[AB].*\.raw$", re.I)
MINUI_STATE = re.compile(r"\.st\d$", re.I)


def system_hint(parts):
    """The console the folders above a save are named after, nearest first."""
    g = cachy.mod()
    for part in reversed(parts):
        for name in (part, *re.findall(r"\(([^)]+)\)", part)):
            s = g.system_of_folder(name) or CORES.get(g.norm(name))
            if s:
                return s
    return None


def read_sfo(path):
    """A PlayStation PARAM.SFO as {key: value}; {} when it isn't one."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(64 * 1024)
    except OSError:
        return {}
    if len(data) < 20 or data[:4] != b"\0PSF":
        return {}
    key_start, data_start, count = struct.unpack_from("<III", data, 8)
    out = {}
    for i in range(min(count, 256)):
        at = 20 + i * 16
        if at + 16 > len(data):
            break
        key_off, fmt, length, _max, data_off = struct.unpack_from("<HHIII", data, at)
        k0 = key_start + key_off
        k1 = data.find(b"\0", k0)
        if k0 >= len(data) or k1 < 0:
            continue
        key = data[k0:k1].decode("ascii", "replace")
        v0 = data_start + data_off
        raw = data[v0:v0 + length]
        if fmt == 0x0404 and len(raw) >= 4:
            out[key] = struct.unpack_from("<I", raw)[0]
        else:
            out[key] = raw.split(b"\0", 1)[0].decode("utf-8", "replace").strip()
    return out


def scan(root):
    """Everything on the card that is a save:
    {"saves": [entry], "states": number of save states seen, "shared": [entry]}.

    An entry: {"kind": "battery" | "gci" | "wii" | "psp", "path": its place on the
    card, "files": [paths], "updated", "size", "hint": a console or None, plus
    "stem" (battery), "id4" (gci, wii) or "title" and "dir" (psp)}. Paths are
    relative to `root`. "shared": memory cards that hold many games (left as
    they are, with a reason)."""
    g = cachy.mod()
    root = os.path.abspath(root)
    saves, shared, wii = [], [], {}
    states = 0
    for top, dirs, files in os.walk(root, followlinks=False):
        rel_top = os.path.relpath(top, root).replace(os.sep, "/")
        rel_top = "" if rel_top == "." else rel_top
        parts = rel_top.split("/") if rel_top else []
        if len(parts) >= MAX_DEPTH:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs
                         if d.lower() not in SKIP_DIRS and
                         (not d.startswith(".") or d.lower() in HIDDEN_OK))
        hint = system_hint(parts)

        def rel(name):
            return f"{rel_top}/{name}" if rel_top else name

        def stat(name):
            try:
                return os.stat(os.path.join(top, name))
            except OSError:
                return None

        sfo_name = next((f for f in files if f.upper() == "PARAM.SFO"), None)
        if sfo_name:
            sfo = read_sfo(os.path.join(top, sfo_name))
            if sfo.get("CATEGORY") == "MS":         # a PSP game's save
                names = sorted(f for f in files if not f.startswith("."))
                sts = [s for s in (stat(f) for f in names) if s]
                saves.append({"kind": "psp", "path": rel_top, "dir": parts[-1] if parts else "",
                              "files": [rel(f) for f in names],
                              "title": sfo.get("TITLE") or sfo.get("SAVEDATA_TITLE") or "",
                              "updated": max((s.st_mtime for s in sts), default=0),
                              "size": sum(s.st_size for s in sts), "hint": "psp"})
            elif sfo:
                shared.append({"kind": "other", "path": rel_top, "files": [],
                               "updated": 0, "size": 0, "hint": None,
                               "why": "PlayStation 3 or Vita save: not copied yet"})
            dirs[:] = []
            continue
        for name in sorted(files):
            if name.startswith("."):
                continue
            r = rel(name)
            m = g.WII_DATA_RE.search(r)
            if m:
                st = stat(name)
                if not st:
                    continue
                key = r[:m.end()]
                e = wii.setdefault(key, {"kind": "wii", "path": key, "files": [], "updated": 0,
                                         "size": 0, "id4": g._hex_id(m.group(1)), "hint": "wii"})
                e["files"].append(r)
                e["updated"] = max(e["updated"], st.st_mtime)
                e["size"] += st.st_size
                continue
            low = name.lower()
            if SHARED_CARD.match(name) or GC_RAW_CARD.match(name) or low.endswith(".ps2"):
                st = stat(name)
                what = ("GameCube memory card" if low.endswith(".raw") else
                        "PlayStation 2 memory card" if low.endswith(".ps2") else
                        "PlayStation memory card")
                shared.append({"kind": "card", "path": r, "files": [r],
                               "updated": st.st_mtime if st else 0,
                               "size": st.st_size if st else 0, "hint": hint,
                               "why": f"{what} that holds many games: it can't be "
                                      "given to one game"})
                continue
            if g.STATE_RE.search(name) or MINUI_STATE.search(name):
                states += 1
                continue
            gci = g.GCI_RE.match(name)
            if gci:
                st = stat(name)
                if st:
                    saves.append({"kind": "gci", "path": r, "files": [r], "id4": gci.group(1).upper(),
                                  "updated": st.st_mtime, "size": st.st_size, "hint": "gc"})
                continue
            if low.endswith(g.SAVE_FILE_EXT):
                st = stat(name)
                if st and st.st_size > 0:
                    saves.append({"kind": "battery", "path": r, "files": [r],
                                  "stem": os.path.splitext(name)[0], "updated": st.st_mtime,
                                  "size": st.st_size, "hint": hint})
    saves += [e for e in wii.values() if e["id4"]]
    return {"saves": saves, "states": states, "shared": shared}
