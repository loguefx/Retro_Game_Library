# Checking on the first device

The save rules, library scan, NAS format and SMB code are tested on the PC
(including against Cachy Console's own code and a real Samba server). The
Android-only parts can only be checked on a device:

1. **Install**: `adb install app/build/outputs/apk/debug/app-debug.apk`
   (or copy the APK over and open it).
2. **Setup screen**: all-files access, NAS sign-in (✓ or ✗, saved only on ✓),
   players drop-down from the NAS, device name.
3. **Each emulator** (the app IDs are confirmed from the real APKs; the
   launch details come from their manifests and from how other front ends start them):
   - RetroArch: starts the game with the core; saves land in
     `Emulation/saves/retroarch/saves`. Cores are downloaded once in RetroArch.
   - Dolphin: is the game started from `AutoStartFile` with a shared link?
     Is Dolphin's folder offered in the file picker's side menu?
   - Azahar: user folder `Emulation/storage/azahar`; saves under `sdmc`.
   - melonDS: starts from `LAUNCH_ROM`; the save folder set in its settings.
   - PPSSPP: memory stick folder `Emulation/storage/ppsspp`.
   - ARMSX2: does it accept a data folder in shared storage?
   - DuckStation: where does the new Android version keep memory cards?
   - Eden: is its folder offered in the file picker? Keys from the NAS.
4. **A save round trip**: play, save, wait about 30 s: Cachy Console's
   Library shows the save from this device; play on the PC, then open the game
   here: the PC's save is fetched first.
5. **Away from home**: save with Wi-Fi off; it goes up when you're back.

Whatever differs on a device is fixed in `core/Emulators.kt` (one entry per emulator).
