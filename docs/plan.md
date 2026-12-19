# Plan

## What it is

One Android app, two parts:

1. **The Game Library**: a controller-friendly grid of every game on the NAS
   (sections by console, search, box art), the same players, "Who's playing?",
   and a game downloaded with its save, then started in the emulator on the
   device.
2. **The save service**: runs in the background, sends each save to the NAS
   about 30 s after the game wrote it, fetches newer saves while on the home
   network, keeps saves made away from home until the NAS is back. The rules in
   nas-format.md, exactly as Cachy Console follows them.

Plus RetroAchievements: your achievements per game in the Library, counts on
the cards, and an unlock popup over the game.

## Setting up the emulators

The app sets up the device the way EmuDeck sets up a PC, so every game and save
has a known place:

```
/storage/emulated/0/Emulation/        (or the SD card's)
  roms/<console>/        games downloaded from the NAS
  saves/<emulator>/      each emulator's saves, by the labels in nas-format.md
  states/<emulator>/
  bios/                  BIOS and keys, copied from the NAS's bios folder
```

1. **Installing the emulators.** Our own setup step was chosen. The two ways considered:
   - **Our own setup step**: the app downloads each emulator from its own
     official place (GitHub releases, the project's website) and Android asks
     you to tap Install for each, which is required on every phone; there is no
     silent install. Emulators only on the Play Store open their store page.
   - **EmuDeck for Android** (open beta since March 2026; reports differ on
     whether it needs a paid Patreon tier until release): EmuDeck installs and
     configures the emulators and makes its own `Emulation/` folder; this app
     then works with EmuDeck's layout, as Cachy Console does with EmuDeck on a PC.
2. **Pointing each emulator at those folders.** Android 11 and later keep every
   app out of the others' private folders (`Android/data`), so no app can write
   another emulator's settings there. Where an emulator keeps its settings or
   user folder in shared storage (RetroArch, Azahar, PPSSPP, NetherSX2, Dolphin
   with its user folder moved), the app writes the paths itself. For the rest
   it shows one screen per emulator: "Open Dolphin, choose this folder".
   Done once per device.
3. **BIOS and keys** come from the NAS's bios folder to `Emulation/bios`.

With every save in `Emulation/saves/<emulator>/`, the save service only has to
watch one folder tree, and a key like `retroarch/saves/Game.srm` is the same file
on the phone, the handheld and the PC.

## Choices (confirmed 2026-12-19)

- **Kotlin with Jetpack Compose**, Android 8 (API 26) and up: the Ayn Thor
  (Android 13), Samsung phones and most handhelds.
- **The NAS over SMB** (the shares Cachy Console uses), with the smbj library.
  The login is kept with Android's encrypted storage, never in plain text.
- **Installed from a file (APK)**, not the Play Store at first: the save
  service needs "All files access" to see the emulators' save folders, which the
  Play Store only allows for a few kinds of app.
- **Saves folder per emulator**: Android 11 and later keep apps out of
  `Android/data`, so each emulator's saves must be in shared storage. Most let
  you choose (RetroArch, NetherSX2, Azahar, PPSSPP, Dolphin's user folder).
  The app finds the usual places and asks once for any it can't.
- **Starting games**: each emulator's own launch intent (RetroArch with the
  core, Dolphin's AutoStartFile, the others by opening the file).
- **RetroAchievements**: the Web API key, as in Cachy Console (read only); the
  emulators earn the achievements. The popup is a small overlay card, which
  needs the "Display over other apps" permission.

## Order

1. **Read the NAS**: sign in to the share, list the games, players and saves;
   the library screen with search and sections. (Proves the format and SMB.)
2. **Download and play**: copy a game with checks, its save into the emulator,
   start it.
3. **The save service**: watching, sending, fetching, conflicts, offline queue;
   tests against a copy of the NAS layout made by Cachy Console's own tests.
4. **RetroAchievements**: menu, counts, popup.
5. **Handheld polish**: controller navigation everywhere, the device's own
   name in saves ("Ayn Thor"), battery-friendly background work.

## Done (first version)

Steps 1-3 are written: NAS sign-in, library, download and play, the save
service, emulator installs. Tested on the PC: the core rules (with Cachy
Console's own code reading the result) and the SMB code against a real Samba.
Next: the first device (docs/first-device.md), then RetroAchievements (step 4).
