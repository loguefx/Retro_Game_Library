# rgl-card: game saves from an SD card to the NAS

Put a handheld's SD card (or a USB stick) into the PC: if it has game saves on
it, a window lists them, one row per game, and copies the ticked ones to the
NAS for the player you pick.

    ./install.sh             install for this user (watcher starts with the desktop)
    ./install.sh --remove    take it away again
    rgl-card open [FOLDER]   the window for any folder (or "Copy game saves to the NAS" in the menu)
    rgl-card scan FOLDER     what would be copied, printed, without copying
    rgl-card switch          Switch keys and firmware from the NAS for Ryujinx / Eden

Needs Cachy Console installed and set up on this PC: the NAS folders, players
and library come from it, and saves are written with its own code.

## How it works

- **The card**: the watcher (`rgl-card watch`, started from Plasma's
  autostart) listens to udisks. A card the desktop already mounted is read
  where it is; otherwise it is mounted **read-only** just to look, and
  unmounted again when the window closes. Nothing on the card is written
  unless you choose to bring newer saves onto it (below).
  The window only opens when the card has saves.
- **Finding saves**: the whole card is walked by name. Battery saves
  (`.srm .sav .eep .fla .sra .mpk .dsv .mcd .mcr .rtc`), GameCube `.gci`, Wii
  `title/00010000/<id>/data` and PSP `SAVEDATA` folders (title read from
  `PARAM.SFO`) are found anywhere, with the folders above them (`gba`, `Game
  Boy Advance (GBA)`, `mGBA`, `Snes9x`...) as a hint to the console.
- **Matching**: by name (exactly, then without region tags or scene numbers),
  GameCube and Wii by disc id, PSP by title. When several games fit, the
  window asks which one.
- **Comparing**: "Not on the NAS yet", "Newer on the card" (ticked), "The NAS
  has a newer save" (not ticked; asked again before copying), "Already on the
  NAS" (greyed).
- **Copying**: through Cachy Console's `push_saves`, so the NAS looks exactly
  as if the save had been made on a PC: a new version, the old files in the
  history. Files of the player's save that the card doesn't have (a save state
  made on the PC) stay. This PC's own memory of its saves is not changed, and
  copying is not counted as playing ("carry on" is not offered elsewhere).

- **Newer saves onto the card**: when the NAS has a newer save than the card
  for some games, the window asks "N game saves are out of date on this card:
  get the newest versions?" with the games listed (update all, or tick the
  ones you want). Only then is the card written: opened for writing, each new
  file written beside the old one, read back and checked, then swapped in;
  the card's old files are kept on this PC first, in
  `~/.local/state/retro-game-library/card-backups/<date>-<card>/`.

## Switch keys and firmware

At login (a minute after) and every 6 hours the watcher looks on the NAS for
Switch keys and firmware, by what the files are (a folder with `prod.keys`;
a folder of firmware `.nca` files with `.cnmt.nca` among them), in the Switch
folder or a bios/keys/firmware folder of each games share. The newest firmware
is told by its folder name (`Firmware.22.1.0`). No renaming is needed; only
keep the version in the firmware folder's name.

When Ryujinx or Eden on this PC lacks them (or has different ones), a window
asks "Found Switch firmware and keys on the NAS: add them to Ryujinx?". What
the emulator had is kept first (`prod.keys.bak-<date>`, `registered.bak-<date>`;
one earlier firmware kept), and nothing is changed while it is running.
"Not now" is remembered until the NAS has different keys or firmware.

## What is left on the card

- Save states: they only load in the exact same emulator build.
- Memory cards that hold many games (PS2 `Mcd001.ps2`, DuckStation
  `shared_card_1.mcd`, Dolphin `MemoryCardA.raw`): they can't be given to one game.
- Standalone N64 emulator saves (`.eep .sra .fla .mpk`): RetroArch keeps N64
  saves in one `.srm` of its own layout.
- 3DS, Switch, PS3 and Vita saves: not yet.

## Tests

    python3 tests/test_card.py    # fake cards from several handhelds, a fake NAS
    python3 tests/test_watch.py   # the watcher's choices, with a stand-in for udisks
    python3 tests/test_switch.py  # keys and firmware into a fake Ryujinx and Eden

Both run entirely in a temporary folder (fake HOME, config, state and NAS).
