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


def n64_parts(entries, card):
    """The files on the card that make up one N64 save, as [(form, path)]: the
    newest save and what lies beside it under the same name (a Controller Pak,
    an emulator's .eep/.sra/.fla). The form is what Cachy Console's converter
    calls it: ".sav" is a file in the console's own order (the Pocket, an
    EverDrive), ".srm" RetroArch's."""
    g = cachy.mod()
    newest = max(entries, key=lambda e: e["updated"])

    def form(path):
        ext = os.path.splitext(path)[1].lower()
        if ext == ".srm" and os.path.getsize(os.path.join(card, path)) in g.N64_CHIPS:
            return ".sav"
        if ext in (".sra", ".fla", ".eep") and "ed64" in path.lower():
            return ".sav"
        return ext
    if form(newest["path"]) == ".srm":
        return [(".srm", os.path.join(card, newest["path"]))]
    here = (os.path.dirname(newest["path"]), newest["stem"])
    out = {}
    for e in sorted(entries, key=lambda e: e["updated"]):
        if (os.path.dirname(e["path"]), e["stem"]) == here and form(e["path"]) != ".srm":
            out[form(e["path"])] = os.path.join(card, e["path"])
    return sorted(out.items())


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


class Memory:
    """What each card and the NAS held the last time they were the same, so
    which of them changed since is known without trusting a handheld's clock:
    {card: {"player": name, "saves": {player/key: {"card": sha1, "version": n}}}}."""
    path = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                        "retro-game-library", "cards.json")

    def __init__(self, card):
        g = cachy.mod()
        top = os.path.abspath(card)
        while not os.path.ismount(top):
            top = os.path.dirname(top)
        rel = os.path.relpath(os.path.abspath(card), top)
        self.id = g.card_id(card) + ("" if rel == "." else ":" + rel)

    def _all(self):
        return cachy.mod().read_json(self.path, {})

    def get(self, player, game):
        return self._all().get(self.id, {}).get("saves", {}).get(f"{player}/{game['id']}")

    def put(self, player, game, sha, version):
        new = {"card": sha, "version": version}
        if self.get(player, game) != new:
            data = self._all()
            data.setdefault(self.id, {}).setdefault("saves", {})[f"{player}/{game['id']}"] = new
            cachy.mod().write_json(self.path, data)

    @property
    def player(self):
        return self._all().get(self.id, {}).get("player", "")

    @player.setter
    def player(self, name):
        data = self._all()
        if data.setdefault(self.id, {}).get("player") != name:
            data[self.id]["player"] = name
            cachy.mod().write_json(self.path, data)


def targets(e, game, emu, card):
    """{key in the emulator's save folders: file on the card} for one save, or
    {} when that emulator can't use it."""
    g = cachy.mod()
    if e["kind"] == "psp":
        if emu != "ppsspp" or not e.get("dir"):
            return {}
        return {f"saves/{e['dir']}/{os.path.basename(f)}": os.path.join(card, f)
                for f in e["files"]}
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
        self.sure = False       # older/newer is known, not judged by the card's clock
        self.parts = {}         # key -> [(form, path)]: the files one save is made of

    def made(self, key, base=None, cfg=None):
        """The card's save for `key` as the NAS keeps it. base: the NAS's now."""
        g = cachy.mod()
        parts = self.parts.get(key)
        if not parts:
            return _read(self.files[key])
        files = {form: _read(path) for form, path in parts}
        if self.game["system"] != "n64" and ".sav" not in files:
            return files.popitem()[1]           # RetroArch's own file
        return g.to_library(self.game["system"], files, base, g.game_path(self.game, cfg))

    def _in_step(self, nas, key, cfg):
        g = cachy.mod()
        if key not in self.parts:
            return self.made(key) == nas
        if self.game["system"] == "n64":
            return self.made(key, nas, cfg) == g.library_form("n64", nas)
        return any(g.same_save(self.game["system"], mine(), nas) for mine in (
            lambda: _read(self.files[key]), lambda: self.made(key, nas, cfg)))

    def card_hash(self):
        h = hashlib.sha1()
        for path in sorted({p for parts in self.parts.values() for _f, p in parts} |
                           set(self.files.values())):
            h.update(_sha1(path).encode())
        return h.hexdigest()

    @property
    def updated(self):
        return max(e["updated"] for e in self.entries)

    def resolve(self, player, card, cfg, parsers):
        """Which emulator the save goes to, its files, and how it compares with
        the player's save on the NAS: "new", "newer", "older", "same", or
        "unusable" (no emulator here can use it)."""
        g = cachy.mod()
        self.emu, self.files, self.parts, self.sure, self.why = None, {}, {}, False, ""
        for emu in emulators_to_try(self.game, self.entries, player, cfg, parsers):
            files, parts = {}, {}
            ok = True
            # Oldest first, so the newest of two saves for the same file wins.
            for e in sorted(self.entries, key=lambda e: e["updated"]):
                t = targets(e, self.game, emu, card)
                if not t:
                    ok = False
                    break
                files.update(t)
                if emu == "retroarch" and e["kind"] == "battery":
                    for key, src in t.items():
                        parts[key] = [(os.path.splitext(src)[1].lower(), src)]
            if ok and files:
                if emu == "retroarch" and self.game["system"] == "n64":
                    parts = {key: n64_parts(self.entries, card) for key in files}
                    files = {key: p[0][1] for key, p in parts.items()}
                self.emu, self.files, self.parts = emu, files, parts
                break
        if not self.emu:
            self.status = "unusable"
            self.why = "No emulator on this PC can use this save"
            return self
        rec = g.read_save(player, self.game, cfg) if player else None
        self.nas_updated = (rec or {}).get("updated", 0)
        try:
            return self._compare(player, card, cfg, rec)
        except ValueError as exc:       # a form that isn't known is never guessed
            self.status, self.why = "unusable", str(exc)[:1].upper() + str(exc)[1:]
            self.emu, self.files, self.parts = None, {}, {}
            return self

    def _compare(self, player, card, cfg, rec):
        g = cachy.mod()
        if not rec:
            for key in self.parts:
                self.made(key, None, cfg)
            self.status = "new"
            return self
        version, memory = g.save_version(rec), Memory(card)
        sha = self.card_hash()
        if rec.get("emulator") == self.emu:
            fdir = g.save_files_dir(player, self.game, self.emu, cfg)
            try:
                nas = {key: _read(os.path.join(fdir, key)) for key in self.files}
            except OSError:
                nas = None
            if nas and all(self._in_step(nas[key], key, cfg) for key in self.files):
                if self.emu == "retroarch" and any(
                        g.library_form(self.game["system"], nas[k]) != nas[k] for k in self.parts):
                    self.status = "newer"   # copied there as it was once: sent again, put right
                    return self
                memory.put(player, self.game, sha, version)
                self.status, self.sure = "same", True
                return self
            last = memory.get(player, self.game)
            card_moved = not last or sha != last["card"]
            nas_moved = not last or version > last["version"]
            if last and card_moved != nas_moved:
                self.status, self.sure = ("newer" if card_moved else "older"), True
                return self
            if self.parts and g.was_on_nas(
                    player, self.game,
                    lambda old: all(self._in_step(old, key, cfg) for key in self.parts), cfg):
                self.status, self.sure = "older", True
                return self
            if last and card_moved and nas_moved:
                self.status, self.sure = "both", True
                return self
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
                if key in row.parts:
                    base = None
                    if before and before.get("emulator") == row.emu:
                        old = os.path.join(g.save_files_dir(player, game, row.emu, cfg), key)
                        base = _read(old) if os.path.isfile(old) else None
                    data = row.made(key, base, cfg)
                    st = os.stat(dst)
                    g.write_checked(dst, data)
                    os.utime(dst, (st.st_atime, st.st_mtime))
                elif g._sha1(dst) != g._sha1(src):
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
    """{file on the card: its new contents} for a game whose save on the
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
                data = _read(nas_file)
                for path, new in _for_card(row, key, data, cfg).items():
                    if _read(path) != new:
                        out.setdefault(path, new)
            except OSError:
                pass
            except ValueError:
                return {}               # a form this card's isn't known in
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
                    out[dst] = _read(os.path.join(fdir, key))
    return out


def _for_card(row, key, data, cfg):
    """{path on the card: bytes} of one save from the NAS, as that card keeps it."""
    g = cachy.mod()
    system, parts = row.game["system"], row.parts.get(key)
    if not parts:
        return {row.files[key]: data}
    paths = dict(parts)
    if system != "n64" and ".sav" not in paths:
        return {row.files[key]: data}
    have = {form: _read(path) for form, path in parts}
    new = g.for_device(system, data, have, g.game_path(row.game, cfg))
    return {paths[form]: part for form, part in new.items() if form in paths}


def update_card(changes, backup_dir):
    """Writes newer saves onto the card. Each file is written beside the old
    one, read back and checked, and only then swapped in; the card's old file
    is kept on this PC in `backup_dir` first. Returns the number of files."""
    staged = []
    try:
        for dst, data in sorted(changes.items()):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".rgl-new"
            staged.append((tmp, dst))
            cachy.mod().write_checked(tmp, data)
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


# ---- what a card that is in could get, asked again and again ---------------------

def roms_on(card, games):
    """{game id: path} of the library's games that are on the card."""
    from . import scan
    by_name = {}
    for game in games:
        by_name.setdefault(game["stem"], []).append(game)
    out = {}
    for top, dirs, files in os.walk(card):
        dirs[:] = [d for d in dirs if d.lower() not in scan.SKIP_DIRS and not d.startswith(".")]
        rel = os.path.relpath(top, card)
        hint = scan.system_hint([] if rel == "." else rel.split(os.sep))
        for name in files:
            stem, ext = os.path.splitext(name)
            for game in by_name.get(stem, ()):
                if hint == game["system"] and ext.lower() in (
                        os.path.splitext(game["launch"])[1].lower(), ".zip", ".7z"):
                    out.setdefault(game["id"], os.path.join(top, name))
    return out


class Updates:
    """Newer saves on the NAS for one card: pending() lists them, apply() puts
    the chosen ones on it. An Analogue Pocket's go through Cachy Console's own
    sync; any other card's through the rows above."""

    def __init__(self, card, parsers=()):
        self.g = cachy.mod()
        self.card, self.parsers = card, list(parsers)
        self.rows = self.roms = None
        self.changes = {}

    @property
    def pocket(self):
        return self.g.is_pocket(self.card)

    def player(self, cfg):
        if self.pocket:
            return self.g.pocket_player(cfg)
        players = self.g.load_players(cfg)
        name = Memory(self.card).player
        return name if name in players else (
            self.g.device_player(cfg) or (players[0] if players else ""))

    def pending(self):
        """[{"key", "title", "system", "updated", "from", "version", "sure", "new"}].
        Raises OSError/ValueError when the NAS can't be read now."""
        cfg = self.g.config()
        if not any(self.g.reachable(r) for r in self.g.saves_roots(cfg)):
            raise OSError("the NAS is not reachable")
        if self.pocket:
            if not self.g.is_on(cfg.get("POCKET_SYNC"), default=True):
                return []
            res = self.g.sync_pocket(self.card, dry_run=True, cfg=cfg, to_card=False)
            return [{**w, "key": w["id"], "sure": True} for w in res["waiting"]]
        player = self.player(cfg)
        games = self.g.read_library()
        if self.rows is None:           # the card itself is walked once
            self.rows, _un, _found = plan(self.card, games, player, cfg, self.parsers)
            self.roms = roms_on(self.card, games) if self.rows else {}
        else:
            for r in self.rows:
                r.resolve(player, self.card, cfg, self.parsers)
        self.changes, out = {}, []

        def add(game, changes, rec, sure, new):
            self.changes[game["id"]] = (game, changes)
            out.append({"key": game["id"], "title": game["title"], "system": game["system"],
                        "updated": rec.get("updated", 0), "from": rec.get("from", ""),
                        "version": self.g.save_version(rec), "sure": sure, "new": new})
        for r in self.rows:
            ch = card_updates(r, player, cfg)
            if ch:
                add(r.game, ch, self.g.read_save(player, r.game, cfg) or {}, r.sure, False)
        for game, changes, rec in self._first_saves(games, player, cfg):
            add(game, changes, rec, True, True)
        return out

    def _first_saves(self, games, player, cfg):
        """Games on the card with a save on the NAS and none on the card yet:
        only where the card shows how it keeps that console's saves."""
        ways = {}
        for r in self.rows:
            for e in r.entries:
                if e["kind"] == "battery" and r.status != "unusable":
                    path = os.path.join(self.card, e["path"])
                    ways.setdefault(r.game["system"], set()).add(
                        (os.path.dirname(path), os.path.splitext(path)[1]))
        have = {c["id"] for r in self.rows for c in r.cands}
        for game in games:
            way = ways.get(game["system"], ())
            if game["id"] in have or game["id"] not in self.roms or len(way) != 1:
                continue
            (folder, ext), = way
            src, _key, rec = self.g.nas_battery(player, game, cfg)
            dst = os.path.join(folder, game["stem"] + ext)
            if not src or ext.lower() not in (".srm", ".sav") or os.path.exists(dst) or \
                    (game["system"] == "n64" and ext.lower() != ".srm"):
                continue
            try:
                data = self.g.library_form(game["system"], _read(src))
                if ext.lower() == ".sav":
                    data = self.g.for_device(game["system"], data, {},
                                             self.roms[game["id"]])[".sav"]
            except (OSError, ValueError, KeyError):
                continue
            if not self.g._blank(data):
                yield game, {dst: data}, rec

    def apply(self, keys, label):
        """(titles put on the card, ["title: why not"])."""
        if self.pocket:
            res = self.g.sync_pocket(self.card, to_card=set(keys))
            return res["to_pocket"], res["failed"]
        self.pending()                  # as things are now, not when it was asked
        backup = backup_dir(label)
        done, failed = [], []
        for key in keys:
            if key not in self.changes:
                continue
            game, changes = self.changes[key]
            try:
                update_card(changes, backup)
                done.append(game["title"])
            except OSError as exc:
                failed.append(f"{game['title']}: {exc}")
        self.rows = None
        return done, failed
