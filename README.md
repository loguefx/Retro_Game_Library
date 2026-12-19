# Retro Game Library (Android)

The Game Library from Cachy Console, for Android phones and handhelds (Ayn Thor,
Samsung phones and tablets, Retroid, Odin, AYANEO...): every game on your NAS,
downloaded to the device with your save, played in the emulators on it, and
every save sent back to the NAS about 30 seconds after you make it.

It uses the same NAS as Cachy Console, with no conversion and no second copy:
the same games folders, players and saves, with the same versions. A game
saved on the TV carries on on the phone, and the other way round. Nothing is
ever overwritten without being kept.

## What it does

- **Sets up the device**: an `Emulation/` folder laid out like EmuDeck's
  (`roms/`, `saves/`, `storage/`, `bios/`), and the emulators installed from
  their own official downloads (RetroArch, Azahar, melonDS, ARMSX2 and Eden
  directly; Dolphin, PPSSPP and DuckStation from their store pages). Android
  asks you to confirm each install.
- **The library**: every game on the NAS, in sections by console, with search;
  download a game (checked as it arrives), play it, remove it.
- **Saves**: the newest save of whoever is playing is fetched before the game
  starts; a background service sends each new save to the NAS; saves made away
  from home wait until the NAS is back; two devices that both played are both
  kept, never overwritten.

## On the PC: saves from SD cards (`desktop/`)

Put a handheld's SD card in the PC and a window offers to copy its game saves
to the NAS: it looks through the whole card (read-only), finds the saves
whatever handheld wrote them (RetroArch on Android, muOS, Onion, MinUI,
Batocera/Knulli/ROCKNIX, ArkOS, EmuDeck's layout, PPSSPP, Dolphin), matches
each to a game in the NAS library, and shows how it compares with the
player's save there. Tick the games, pick the player, copy. They go to the NAS
through Cachy Console's own save code, so an older save there is kept in the
history. When the NAS has newer saves than the card, it offers to put them on
the card (the card's old ones kept on the PC). It also offers the NAS's Switch keys
and firmware to Ryujinx and Eden. See [desktop/README.md](desktop/README.md).

## With Cachy Console

Retro Game Library is built to work alongside
[Cachy Console](https://github.com/loguefx/CachyOS_SteamOS): set Cachy Console
up on the PC first, then give the Android app the same NAS, games folder and
saves folder. Players, saves, history and "carry on" are then shared by every
device, with nothing to sync. The field-by-field setup, how a save moves
between devices, and what to check when something is off are in
[docs/cachy-console.md](docs/cachy-console.md).

## Documents

- [docs/cachy-console.md](docs/cachy-console.md): using it with Cachy Console

- [docs/nas-format.md](docs/nas-format.md): what is on the NAS, exactly; the
  rules this app and Cachy Console both follow
- [docs/plan.md](docs/plan.md): how the app is built, and in what order
- [docs/first-device.md](docs/first-device.md): what to check on the first real device

## Building

Needs the Android SDK (`local.properties`: `sdk.dir=...`) and Java 17 or later.

    ./gradlew testDebugUnitTest          # the save rules, library scan and NAS format
    tests/check-with-cachy-console.py    # Cachy Console's own code reads what the tests wrote
    tests/smb-test.sh                    # the NAS code against a throwaway Samba (docker)
    ./gradlew assembleDebug              # app/build/outputs/apk/debug/app-debug.apk

Status: first version; tested on this PC, not yet on a device.
