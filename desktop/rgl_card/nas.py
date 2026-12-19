"""Saves found on a card, matched to the games in the NAS library, compared with
the player's save there, and copied over the way Cachy Console sends a save."""
import hashlib
import os
import re
import shutil
import tempfile

from . import cachy


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _names(g, stem):
    """The ways a name is compared: exactly (letters and digits), then without
    region and version tags ("Metroid Fusion (USA, Australia)" = "Metroid Fusion")."""
    exact = g.norm(stem)
    loose = g.norm(re.sub(r"^\d{3,4}\s*-\s*", "", g._plain_title(stem)))   # "0339 - Sonic Advance"
    return exact, loose


def match(found, games):
    """[(entry, [candidate games, best first])] for every save found."""
    g = cachy.mod()
    exact, loose = {}, {}
    for game in games:
        for n in {game["stem"], game["title"]}:
            e, l_ = _names(g, n)
            exact.setdefault(e, []).append(game)
            loose.setdefault(l_, []).append(game)
        loose.setdefault(g.norm(g.nice_title(game["stem"])), []).append(game)
    ids = None
    out = []
    for e in found:
        if e["kind"] == "battery":
            ex, lo = _names(g, e["stem"])
            cands = exact.get(ex) or loose.get(lo) or loose.get(g.norm(g.nice_title(e["stem"]))) or []
        elif e["kind"] == "psp":
            t = e.get("title") or ""
            cands = [c for c in loose.get(g.norm(g._plain_title(t)), []) if c["system"] == "psp"] \
                if t else []
        else:
            if ids is None:
                ids = g.disc_ids(games)
            want = "gc" if e["kind"] == "gci" else "wii"
            cands = [c for c in games if (ids.get(c["id"]) or "")[:4] == e["id4"]]
            cands.sort(key=lambda c: c["system"] != want)
        cands = list({c["id"]: c for c in cands}.values())
        hint = e.get("hint")
        if hint and any(c["system"] == hint for c in cands):
            cands = [c for c in cands if c["system"] == hint]
        cands.sort(key=lambda c: (c["system"] != hint, c["stem"] != e.get("stem")))
        out.append((e, cands))
    return out


# A standalone N64 emulator's separate save parts; RetroArch keeps all of them in
# one .srm laid out its own way, so they are not handed to it as they are.
N64_PARTS = (".eep", ".sra", ".fla", ".mpk")


def targets(e, game, emu, card):
    """{key in the emulator's save folders: file on the card} for one save, or
    {} when that emulator can't use it."""
    g = cachy.mod()
    if e["kind"] == "psp":
        if emu != "ppsspp" or not e.get("dir"):
            return {}
        return {f"saves/{e['dir']}/{os.path.basename(f)}": os.path.join(card, f)
                for f in e["files"]}
    if emu == "retroarch" and game["system"] == "n64" and e["kind"] == "battery" and \
            os.path.splitext(e["path"])[1].lower() in N64_PARTS:
        return {}
    out = {}
    for key, src in g.found_targets(e, game, emu).items():
        if emu == "retroarch" and e["kind"] == "battery" and key.lower().endswith(".sav") \
                and game["system"] != "nds":
            # A cartridge save is the same bytes whatever it is called; RetroArch
            # looks for <game>.srm. (DS cores keep their own .sav name.)
            key = key[:-4] + ".srm"
        out[key] = os.path.join(card, src)
    return out


def emulators_to_try(game, entries, player, cfg, parsers):
    g = cachy.mod()
    order = []
    rec = g.read_save(player, game, cfg) if player else None
    if rec and rec.get("emulator"):
        order.append(rec["emulator"])
    try:
        emu = g.game_emulator(game, parsers)
    except Exception:  # noqa: BLE001 -- no EmuDeck parsers here: go by the save's kind
        emu = None
    if emu:
        order.append(emu)
    kinds = {e["kind"] for e in entries}
    if "psp" in kinds:
        order.append("ppsspp")
    if kinds & {"gci", "wii"}:
        order.append("dolphin")
    order.append("retroarch")
    return list(dict.fromkeys(order))


class Row:
    """One game with saves on the card."""

    def __init__(self, game, cands, entries):
        self.game, self.cands, self.entries = game, cands, entries
        self.emu, self.files, self.status, self.nas_updated = None, {}, "unusable", 0
        self.why = ""

    @property
    def updated(self):
        return max(e["updated"] for e in self.entries)

    def resolve(self, player, card, cfg, parsers):
        """Which emulator the save goes to, its files, and how it compares with
        the player's save on the NAS: "new", "newer", "older", "same", or
        "unusable" (no emulator here can use it)."""
        g = cachy.mod()
        self.emu, self.files = None, {}
        for emu in emulators_to_try(self.game, self.entries, player, cfg, parsers):
            files = {}
            ok = True
            # Oldest first, so the newest of two saves for the same file wins.
            for e in sorted(self.entries, key=lambda e: e["updated"]):
                t = targets(e, self.game, emu, card)
                if not t:
                    ok = False
                    break
                files.update(t)
            if ok and files:
                self.emu, self.files = emu, files
                break
        if not self.emu:
            self.status = "unusable"
            n64 = any(os.path.splitext(e["path"])[1].lower() in N64_PARTS for e in self.entries)
            self.why = ("A standalone N64 emulator's save: RetroArch here keeps N64 saves in "
                        "its own format, so it's left on the card" if n64 else
                        "No emulator on this PC can use this save")
            return self
        rec = g.read_save(player, self.game, cfg) if player else None
        self.nas_updated = (rec or {}).get("updated", 0)
        if not rec:
            self.status = "new"
            return self
        if rec.get("emulator") == self.emu:
            fdir = g.save_files_dir(player, self.game, self.emu, cfg)
            try:
                if all(_sha1(src) == _sha1(os.path.join(fdir, key))
                       for key, src in self.files.items()):
                    self.status = "same"
                    return self
            except OSError:
                pass
        self.status = "newer" if self.updated > self.nas_updated else "older"
        return self


def plan(card, games, player, cfg, parsers):
    """(rows: one per game, unmatched: saves that are no game in the library)."""
    found = cachy_scan(card)
    by_game, unmatched = {}, []
    for e, cands in match(found["saves"], games):
        if not cands:
            unmatched.append(e)
            continue
        gid = cands[0]["id"]
        if gid not in by_game:
            by_game[gid] = Row(cands[0], cands, [])
        by_game[gid].entries.append(e)
        for c in cands:
            if c not in by_game[gid].cands:
                by_game[gid].cands.append(c)
    rows = sorted(by_game.values(), key=lambda r: (r.game["system"], r.game["title"].lower()))
    for r in rows:
        r.resolve(player, card, cfg, parsers)
    return rows, unmatched, found


def cachy_scan(card):
    from . import scan
    return scan.scan(card)


def copy(row, player, device, cfg, log=lambda m: None):
    """The card's save for one game as the player's save on the NAS.

    What the player's save there already has for the same emulator stays
    (a save state made on the PC, say); the card's files replace the files of
    the same name, and the old ones go to the NAS history first. Nothing on the
    card is changed. Returns what happened, in a few words."""
    if not row.emu or not row.files:
        raise ValueError("no emulator here can use this save")
    work = tempfile.mkdtemp(prefix="rgl-card-")
    try:
        with cachy.card_copy(device) as g:
            game = row.game
            before = g.read_save(player, game, cfg)
            keys = set()
            if before and before.get("emulator") == row.emu:
                fdir = g.save_files_dir(player, game, row.emu, cfg)
                for key in before.get("files", []):
                    src = os.path.join(fdir, key)
                    if key not in row.files and os.path.isfile(src):
                        dst = os.path.join(work, key)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(src, dst)
                        keys.add(key)
            for key, src in row.files.items():
                dst = os.path.join(work, key)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                if g._sha1(dst) != g._sha1(src):
                    raise OSError(f"{os.path.basename(src)} could not be read from the card")
                keys.add(key)
            roots = {label: os.path.join(work, label) for label in os.listdir(work)}
            g.push_saves(game, player, row.emu, roots, sorted(keys), cfg, log=log)
            after = g.read_save(player, game, cfg)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if g.save_version(after) > g.save_version(before):
        return "Copied" + (" (the NAS's older save is in its history)" if before else "")
    return "Already on the NAS"


# ---- the other way: newer saves from the NAS onto the card ---------------------

def card_updates(row, player, cfg):
    """{file on the card: newer file on the NAS} for a game whose save on the
    NAS is newer than the card's, or {} when there is nothing to bring over (or
    the NAS's save is for an emulator the card's save can't be swapped with)."""
    g = cachy.mod()
    if row.status != "older" or not row.emu:
        return {}
    rec = g.read_save(player, row.game, cfg)
    if not rec or rec.get("emulator") != row.emu:
        return {}
    fdir = g.save_files_dir(player, row.game, row.emu, cfg)
    out = {}
    for key, src in row.files.items():
        nas_file = os.path.join(fdir, key)
        if os.path.isfile(nas_file) and key in rec.get("files", []):
            try:
                if _sha1(nas_file) != _sha1(src):
                    out.setdefault(src, nas_file)
            except OSError:
                pass
    # A PSP or Wii save is a folder: files the NAS's save has there that the
    # card's doesn't (a second save slot) come too.
    folders = {}
    for key, src in row.files.items():
        if any(e["kind"] in ("psp", "wii") for e in row.entries):
            folders[os.path.dirname(key)] = os.path.dirname(src)
    for key in rec.get("files", []):
        d = os.path.dirname(key)
        for kd, cd in folders.items():
            if d == kd or d.startswith(kd + "/"):
                dst = os.path.join(cd, os.path.relpath(key, kd))
                if dst not in out and not os.path.exists(dst):
                    out[dst] = os.path.join(fdir, key)
    return out


def update_card(changes, backup_dir):
    """Writes newer saves onto the card. Each file is written beside the old
    one, read back and checked, and only then swapped in; the card's old file
    is kept on this PC in `backup_dir` first. Returns the number of files."""
    staged = []
    try:
        for dst, src in sorted(changes.items()):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".rgl-new"
            shutil.copyfile(src, tmp)
            with open(tmp, "rb+") as fh:
                os.fsync(fh.fileno())
            if _sha1(tmp) != _sha1(src):
                raise OSError(f"{os.path.basename(dst)} did not arrive on the card intact")
            staged.append((tmp, dst))
        for _tmp, dst in staged:
            if os.path.isfile(dst):
                keep = os.path.join(backup_dir, dst.lstrip("/"))
                os.makedirs(os.path.dirname(keep), exist_ok=True)
                shutil.copy2(dst, keep)
    except OSError:
        for tmp, _dst in staged:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise
    for tmp, dst in staged:
        os.replace(tmp, dst)
    os.sync()
    return len(staged)


BACKUPS = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                       "retro-game-library", "card-backups")


def backup_dir(label):
    import time
    return os.path.join(BACKUPS, time.strftime("%Y-%m-%d_%H%M%S") + "-" +
                        re.sub(r"[^\w.-]+", "_", label))
