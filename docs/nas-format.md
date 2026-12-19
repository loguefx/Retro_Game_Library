# The NAS, as Cachy Console keeps it

Both Cachy Console (`cachy-console-games`) and this app read and write this
layout. Anything here that changes must change in both.

## Games

```
<games root>/                 e.g. //nas/Share/Game_Roms (SMB)
  <console folder>/           any usual name: "GameCube", "gc", "PlayStation 1"...
    <game file or folder>
  library.json                optional: {"folders": {"My Arcade": "mame"}}
```

- Several games roots are allowed (a second drive); games from all of them show
  together.
- A game's **id** is the first 12 hex digits of SHA-1 of its path relative to
  its games root, with `/` separators (UTF-8): `sha1("Wii U/Game.wux")[:12]`.
- A folder holding several files is one game; what to launch goes by this
  order: .m3u .cue .gdi .ccd .toc .chd .rvz .iso .cso .pbp .xci .nsp .3ds .cci
  .wua .wux .wud.
- **stem**: the file name without its extension (a folder game: the folder's
  name). Titles: `"Legend of Zelda, The - X (USA)"` -> `"The Legend of Zelda - X"`.
- A file that says in its header how big it should be (.wux .wud .nsp .xci .3ds
  .cia .rvz .gcz .chd .cso .iso .7z .zip) and is shorter is "cut off" and never
  copied.

## Saves

```
<saves root>/                 default <games root>/saves; several allowed (";")
  .cachy-console/             on the LAST saves drive that has it
    players.json              {"players": ["Alex", "Sam"]}
    recent.json               {"players": {"Alex": {game, system, stem, title,
                                           when, device, with: [...]}}}
  <console folder>/<game stem>/<player>/
    save.json                 the save's record (below)
    <emulator>/<key>          the save's files, e.g. retroarch/saves/Game.srm
    history/<YYYY-MM-DD_HHMMSS>/<emulator>/<key>   what each new save replaced
    conflicts/<YYYY-MM-DD_HHMMSS>-<device>/        a save that couldn't go in
      save.json, <emulator>/<key>
```

- Names on disk: `\x00-\x1f / \ : * ? " < > |` become `_`, and leading or
  trailing spaces and dots are dropped.
- With several saves drives, a player's save for a game lives where its highest
  version is (the later drive on a tie); a full drive moves it on whole.

### save.json

```json
{"game": "3f2a9c01b2d4", "title": "Super Metroid", "system": "snes",
 "emulator": "retroarch", "files": ["saves/Super Metroid.srm"],
 "updated": 1766140000.0, "from": "Steam Deck",
 "version": 7, "base": 6, "hash": "<sha1>", "conflicts": []}
```

- **version** goes up by exactly one with each save sent. **base** is the
  version the sending device started from.
- **hash**: SHA-1 over the files in key order, each as
  `key + "\0" + sha1_hex(file)`, where `\0` is the two characters backslash and zero (not a NUL byte), and a missing file counts as the text `missing`. Keys sort by code point.
- **files** are keys `<folder label>/<path>`; the labels are the emulator's
  save folders, the same on every device (RetroArch: `saves`, `states`).

### The rules (never by file times: clocks lie)

1. A device remembers, per game, the version and hash it last had
   (`synced_version`, `synced_hash`).
2. **Sending**: if the NAS's version is still the one the device started from,
   write the files beside the old ones, read them back and compare, keep each old
   file in `history/`, swap the new ones in, then write save.json with
   version + 1. If the NAS has moved on (someone else saved meanwhile) and the
   files differ, put this device's save in `conflicts/` instead and list it in
   save.json's `conflicts`: the player picks one later. Same files as the NAS:
   nothing is written.
3. **Fetching**: only a higher version than the device has. If the device's
   files changed since it last synced (hash differs), send them first (rule 2).
   Whatever a fetch replaces on the device is set aside, never deleted.
4. A game whose emulator is open is never written to.
5. A save goes up about 30 seconds after the game stops writing it.

## Emulator keys

The `<emulator>` folder names and save folder labels, shared by every device:

| Emulator | key | save folder labels |
|---|---|---|
| RetroArch | `retroarch` | `saves`, `states` |
| Dolphin | `dolphin` | `GC`, `Wii`, `StateSaves` |
| DuckStation | `duckstation` | `saves`, `states` |
| PCSX2 (NetherSX2 on Android) | `pcsx2` | `saves`, `states` |
| PPSSPP | `ppsspp` | `saves`, `states` |
| melonDS | `melonds` | `saves`, `states` |
| Azahar | `azahar` | `saves`, `states` |
| Eden (Switch) | `eden` | `saves` |

The labels name the emulator's folder that is meant (for PPSSPP, `saves` is its
SAVEDATA folder), so the same key points at the same file on every device. On
Android each label is mapped to that emulator's folder on the device.
Ryujinx, RPCS3, Cemu, xemu and xenia are PC-only here.
