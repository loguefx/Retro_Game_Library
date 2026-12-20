# Using Retro Game Library with Cachy Console

Retro Game Library is the Game Library from [Cachy Console](https://github.com/loguefx/CachyOS_SteamOS)
for Android phones and handhelds, plus a PC helper for SD cards. All of them
use **one NAS, in one format**: there is nothing to sync between them and
nothing to convert. A game saved on the TV carries on on the phone, a save
made on a handheld's SD card goes to the NAS from the PC, and the other way
round.

```
                 ┌──────────────── NAS ────────────────┐
                 │ Games/…            your games       │
                 │ Games/saves/…      everyone's saves │
                 │   .cachy-console/  players, recent  │
                 └──▲───────────────▲───────────────▲──┘
                    │               │               │
           Cachy Console     Retro Game Library   rgl-card (PC)
           (TV / desk PC,    (Android phones,     SD cards from any
            Steam Deck)       Ayn Thor, Retroid)  handheld
```

## What is shared

| On the NAS | Written by | Read by |
|---|---|---|
| The games folders (one folder per console) | you | all |
| `saves/<console>/<game>/<player>/<emulator>/…` and `save.json` | Cachy Console, the Android app, rgl-card | all |
| `saves/…/<player>/history/`, `conflicts/` | all | all |
| `saves/.cachy-console/players.json` (the player list) | Cachy Console | all |
| `saves/.cachy-console/recent.json` ("carry on where you left off") | Cachy Console, the Android app | all |

The exact rules (game ids, folder names, versions, conflicts, history) are in
[nas-format.md](nas-format.md). Both projects follow them, and the tests check
it: `tests/check-with-cachy-console.py` has Cachy Console's own code read a
NAS the Android code wrote.

## Setting it up

1. **Cachy Console first** (on the PC): `cachy-console-games setup` connects
   the NAS and adds the players. Its Settings → Emulators shows the two
   folders the Android app needs: *Where your games are on the NAS*
   (`GAMES_LIBRARY`) and *Where game saves go on the NAS* (`GAMES_SAVES`).
2. **The Android app**, step 2 of its setup, with the same NAS:

   | Android app field | Cachy Console | Example |
   |---|---|---|
   | NAS name or address | the NAS in `GAMES_LIBRARY` (`//nas/Share/…`) | `mynas.local` |
   | User, Password | the NAS login Cachy Console mounts with | |
   | Games folder | `GAMES_LIBRARY` as *Share/folder*; several separated by `;` | `Games/Game_Roms;Games2/Game_Roms` |
   | Saves folder | `GAMES_SAVES` as *Share/folder*, or empty when Cachy Console's is empty too (both then use `saves` in the first games folder) | `Games/Game_Roms/saves` |

   Cachy Console shows `GAMES_LIBRARY` as the folder it is mounted on
   (`/mnt/nas/games/Game_Roms`); the Android app wants the share name and the
   path inside it (`Games/Game_Roms`). The password stays on the device,
   encrypted.
3. **Players**: the app lists the players Cachy Console added (step 3 of its
   setup). Players are added in Cachy Console for now; the app reads the list.
4. **Device name**: each device names itself in a save's history ("Living
   room TV", "Ayn Thor"), so you can tell where a save was made.

## How a save moves

- **Play on the TV, carry on on the phone**: Cachy Console sends the save
  when the game is closed (and about 30 seconds after each save while
  playing). Starting the game on the phone fetches it first.
- **Play away from home**: the phone keeps the save and sends it when it can
  reach the NAS again. Nothing waits on the NAS to play.
- **Two devices played the same game in between**: neither save is
  overwritten. Both are kept (`conflicts/`), and the player chooses the next
  time they start the game, on either device.
- **Every replaced save** is kept in `history/` first (the newest 20, then one
  a month), on whichever device replaced it.

## Emulators

- **On the PC**, EmuDeck installs the emulators and Cachy Console keeps them up
  to date (Settings → Emulators → *Keep the emulators up to date*,
  `EMULATOR_UPDATES`, on by default). For the Switch it uses Eden, which it
  installs itself (EmuDeck no longer does) with the keys and firmware from the
  NAS, and points at the NAS's Switch update and DLC folders.
- **On Android**, the app installs the emulators from their official downloads
  (step 4 of its setup), in an `Emulation/` folder laid out like EmuDeck's, so
  each save lands where the emulator on the PC expects it. Android asks you
  to confirm each install; that can't be skipped by any app.
- The emulator a save is for is in its `save.json`; a device starts the game
  with that emulator when it has it.

## The PC helper: saves from SD cards (`desktop/`)

`rgl-card` runs on a PC with Cachy Console set up. It uses Cachy Console's
settings, library and save code as they are (it never changes Cachy
Console's files), so what it copies is exactly what Cachy Console would have
written.

    cd desktop && ./install.sh          # the watcher starts with the desktop

- **A handheld's SD card goes in**: its saves are found (read-only; RetroArch,
  muOS, Onion, MinUI, Batocera/Knulli/ROCKNIX, ArkOS, EmuDeck, PPSSPP,
  Dolphin), matched to your library, and a window offers to copy them to the
  NAS for the player you pick. A save the NAS already had is kept in its
  history.
- **The NAS has newer saves than the card**: it asks whether to put the
  newest versions on the card (all, or the games you tick). The card's old
  files are kept on the PC first.
- **Switch keys and firmware** found on the NAS (by what the files are; no
  particular folder names) are offered to Eden when it lacks them (and to
  Ryujinx, if it is installed).

Copying a card's save doesn't change the PC's own record of which save it
has, and isn't counted as playing (no "carry on" offer elsewhere).

See [desktop/README.md](../desktop/README.md) for the details.

## Where to look when something is off

| Symptom | Look at |
|---|---|
| The app doesn't list the games Cachy Console shows | the *Games folder* field: share name first (`Games/Game_Roms`), not the PC's mount (`/mnt/nas/...`) |
| A save from the PC doesn't arrive on the phone | the *Saves folder* field: the same folder as `GAMES_SAVES`, or both empty |
| Different player lists | both must use the same saves folder (the list is in its `.cachy-console/` folder) |
| "Both saves were kept" | two devices played the same game in between; pick one when starting it |
| A card's save isn't offered | `rgl-card scan /run/media/$USER/<card>` lists what was found and why something was left |
