package org.retrogamelibrary.core

/** Where an emulator's installer comes from: always its own official place. */
sealed class Source {
    /** The newest GitHub release; the APK whose name matches `asset(sdk)`. */
    data class GitHub(val repo: String, val asset: (Int) -> Regex) : Source()
    /** A Forgejo/Gitea server's newest release (same shape as GitHub's). */
    data class Forgejo(val api: String, val asset: (Int) -> Regex) : Source()
    /** libretro's buildbot: the newest stable folder's android/RetroArch.apk. */
    object Libretro : Source()
    /** Only from its website or the Play Store: opened for the person to install. */
    data class Page(val url: String) : Source()
}

/** How a game is handed to the emulator. */
sealed class Launch {
    /** RetroArch: its activity with the game, the core and our settings file. */
    data class RetroArch(val cores: Map<String, String>) : Launch()
    /** An activity with the game's file path in a string extra. */
    data class PathExtra(val activity: String, val extra: String) : Launch()
    /** An activity opened on the game (a content:// link we share with it). */
    data class View(val activity: String?) : Launch()
    /** An action with the game's link in a string extra. */
    data class ActionExtra(val action: String, val activity: String, val extra: String) : Launch()
}

/**
 * Where an emulator keeps its saves on the device, as save labels.
 *
 * Ours: we choose the folders (Emulation/saves/<key>/<label>), and the emulator
 * is pointed at them. UserFolder: the emulator keeps everything in one folder
 * the person picks when it first starts (or shares through Android's file
 * picker); each label is a folder inside it, as EmuDeck links them on a PC.
 */
sealed class SaveFolders {
    abstract val labels: List<String>
    data class Ours(override val labels: List<String>) : SaveFolders()
    data class UserFolder(val sub: Map<String, String>) : SaveFolders() {
        override val labels get() = sub.keys.toList()
    }
}

data class Emulator(
    /** The NAS's emulator key: the same as Cachy Console's, so saves carry over. */
    val key: String,
    val name: String,
    val systems: List<String>,
    /** Android app ids, the first the one we install. */
    val packages: List<String>,
    val source: Source,
    val playStore: String?,
    val saves: SaveFolders,
    val launch: Launch,
    /** One line for the setup screen: what to do in the emulator itself, once. */
    val setupNote: String,
)

object Emulators {
    private const val RA_CORES = "/data/data/com.retroarch/cores/"

    val retroarchCores = mapOf(
        "nes" to "fceumm", "snes" to "snes9x", "n64" to "mupen64plus_next_gles3",
        "gb" to "gambatte", "gbc" to "gambatte", "gba" to "mgba",
        "genesis" to "genesis_plus_gx", "mastersystem" to "genesis_plus_gx",
        "gamegear" to "genesis_plus_gx", "segacd" to "genesis_plus_gx", "sega32x" to "picodrive",
        "psx" to "pcsx_rearmed", "saturn" to "yabasanshiro", "dreamcast" to "flycast",
        "mame" to "mame2003_plus", "fbneo" to "fbneo", "atari2600" to "stella",
        "atarilynx" to "handy", "pcengine" to "mednafen_pce_fast", "pcenginecd" to "mednafen_pce_fast",
        "ngp" to "mednafen_ngp", "ngpc" to "mednafen_ngp", "wonderswan" to "mednafen_wswan",
        "wonderswancolor" to "mednafen_wswan", "virtualboy" to "mednafen_vb",
    ).mapValues { RA_CORES + it.value + "_libretro_android.so" }

    val all = listOf(
        Emulator("retroarch", "RetroArch", retroarchCores.keys.toList(), listOf("com.retroarch"),
            Source.Libretro, "com.retroarch",
            SaveFolders.Ours(listOf("saves", "states")),
            Launch.RetroArch(retroarchCores),
            "Download each console's core once: Main Menu → Online Updater → Core Downloader."),
        Emulator("dolphin", "Dolphin", listOf("gc", "wii"), listOf("org.dolphinemu.dolphinemu"),
            Source.Page("https://dolphin-emu.org/download/"), "org.dolphinemu.dolphinemu",
            SaveFolders.UserFolder(mapOf("GC" to "GC", "Wii" to "Wii", "StateSaves" to "StateSaves")),
            Launch.PathExtra("org.dolphinemu.dolphinemu.ui.main.MainActivity", "AutoStartFile"),
            "Pick Dolphin's folder in the next step: choose \"Dolphin\" in the file picker's side menu."),
        Emulator("azahar", "Azahar", listOf("n3ds"), listOf("org.azahar_emu.azahar", "io.github.lime3ds.android"),
            Source.GitHub("azahar-emu/azahar") { Regex("azahar-android-vanilla-.*\\.apk$") }, "io.github.lime3ds.android",
            SaveFolders.UserFolder(mapOf("saves" to "sdmc", "states" to "states")),
            Launch.View("org.citra.citra_emu.activities.EmulationActivity"),
            "When Azahar first asks for its user folder, choose Emulation/storage/azahar."),
        Emulator("melonds", "melonDS", listOf("nds"), listOf("me.magnum.melonds"),
            Source.GitHub("rafaelvcaetano/melonDS-android") { Regex("\\.apk$") }, "me.magnum.melonds",
            SaveFolders.Ours(listOf("saves", "states")),
            Launch.ActionExtra("me.magnum.melonds.LAUNCH_ROM", "me.magnum.melonds.ui.emulator.EmulatorActivity", "uri"),
            "Settings → Save files: a custom folder, Emulation/saves/melonds/saves; save states: Emulation/saves/melonds/states."),
        Emulator("ppsspp", "PPSSPP", listOf("psp"), listOf("org.ppsspp.ppsspp", "org.ppsspp.ppssppgold"),
            Source.Page("https://www.ppsspp.org/download/"), "org.ppsspp.ppsspp",
            SaveFolders.UserFolder(mapOf("saves" to "PSP/SAVEDATA", "states" to "PSP/PPSSPP_STATE")),
            Launch.View("org.ppsspp.ppsspp.PpssppActivity"),
            "Settings → System → Memory Stick folder: choose Emulation/storage/ppsspp."),
        Emulator("pcsx2", "ARMSX2", listOf("ps2"), listOf("com.armsx2"),
            Source.GitHub("ARMSX2/ARMSX2") { sdk ->
                when {
                    sdk >= 35 -> Regex("-a15-.*sdk35\\.apk$")
                    sdk >= 33 -> Regex("-a13-.*sdk33\\.apk$")
                    sdk >= 30 -> Regex("-a11-.*sdk30\\.apk$")
                    else -> Regex("-legacy-.*\\.apk$")
                }
            }, null,
            SaveFolders.UserFolder(mapOf("saves" to "memcards", "states" to "sstates")),
            Launch.View("com.armsx2.MainActivity"),
            "Choose Emulation/storage/pcsx2 as ARMSX2's data folder. PS2 memory cards are the same as PCSX2's on a PC."),
        Emulator("duckstation", "DuckStation", listOf("psx"), listOf("com.github.stenzek.duckstation"),
            Source.Page("https://www.duckstation.org/"), "com.github.stenzek.duckstation",
            SaveFolders.UserFolder(mapOf("saves" to "memcards", "states" to "savestates")),
            Launch.View(null),
            "Choose Emulation/storage/duckstation as DuckStation's data folder, if it asks."),
        Emulator("eden", "Eden", listOf("switch"), listOf("dev.eden.eden_emulator"),
            Source.Forgejo("https://git.eden-emu.dev/api/v1/repos/eden-emu/eden") { Regex("-standard\\.apk$") }, null,
            SaveFolders.UserFolder(mapOf("saves" to "nand/user/save")),
            Launch.View("org.yuzu.yuzu_emu.activities.EmulationActivity"),
            "Pick Eden's folder in the next step: choose \"Eden\" in the file picker's side menu. Switch keys come from the NAS bios folder."),
    )

    fun byKey(key: String) = all.firstOrNull { it.key == key }

    /**
     * Which emulator plays a game here: the one its NAS save is from when
     * that's on the device (so the save carries on), else the first installed
     * one for the console.
     */
    fun pick(system: String, saveEmulator: String?, installed: Set<String>): Emulator? {
        saveEmulator?.let { k -> byKey(k)?.takeIf { system in it.systems && k in installed }?.let { return it } }
        // A console's own emulator before RetroArch, as EmuDeck sets them up.
        return all.sortedBy { it.key == "retroarch" }.firstOrNull { system in it.systems && it.key in installed }
    }
}
