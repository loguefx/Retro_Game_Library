package org.retrogamelibrary.core

/**
 * Consoles, by EmuDeck's folder names, as in Cachy Console's ALIASES and the
 * file types of EmuDeck's ROM parsers. Consoles no Android emulator plays
 * (Wii U, PS3, Xbox...) are known, so their folders are recognised, but have
 * no file types: their games aren't listed on this device.
 */
object Systems {
    val aliases: Map<String, List<String>> = linkedMapOf(
        "nes" to listOf("nes", "famicom", "nintendoentertainmentsystem"),
        "snes" to listOf("snes", "supernintendo", "supernes", "superfamicom", "sfc"),
        "n64" to listOf("n64", "nintendo64"),
        "gb" to listOf("gb", "gameboy"),
        "gbc" to listOf("gbc", "gameboycolor", "gameboycolour"),
        "gba" to listOf("gba", "gameboyadvance", "gameboyadvanced"),
        "nds" to listOf("nds", "ds", "nintendods"),
        "n3ds" to listOf("n3ds", "3ds", "nintendo3ds"),
        "gc" to listOf("gc", "gamecube", "ngc", "nintendogamecube"),
        "wii" to listOf("wii", "nintendowii"),
        "wiiu" to listOf("wiiu", "nintendowiiu"),
        "switch" to listOf("switch", "nintendoswitch"),
        "virtualboy" to listOf("virtualboy"),
        "psx" to listOf("psx", "ps1", "psone", "playstation1", "sonyplaystation"),
        "ps2" to listOf("ps2", "playstation2"),
        "ps3" to listOf("ps3", "playstation3"),
        "psp" to listOf("psp", "playstationportable"),
        "psvita" to listOf("psvita", "vita", "playstationvita"),
        "xbox" to listOf("xbox", "microsoftxbox", "originalxbox"),
        "xbox360" to listOf("xbox360", "x360"),
        "genesis" to listOf("genesis", "megadrive", "segagenesis", "segamegadrive"),
        "mastersystem" to listOf("mastersystem", "segamastersystem", "sms"),
        "gamegear" to listOf("gamegear", "segagamegear"),
        "segacd" to listOf("segacd", "megacd"),
        "sega32x" to listOf("sega32x", "32x"),
        "saturn" to listOf("saturn", "segasaturn"),
        "dreamcast" to listOf("dreamcast", "segadreamcast", "dc"),
        "mame" to listOf("mame", "arcade"),
        "fbneo" to listOf("fbneo", "finalburnneo"),
        "neogeo" to listOf("neogeo"),
        "atari2600" to listOf("atari2600", "2600"),
        "atarilynx" to listOf("atarilynx", "lynx"),
        "atarijaguar" to listOf("atarijaguar", "jaguar"),
        "pcengine" to listOf("pcengine", "turbografx16", "tg16"),
        "pcenginecd" to listOf("pcenginecd", "turbografxcd", "tgcd"),
        "3do" to listOf("3do", "panasonic3do"),
        "ngp" to listOf("ngp", "neogeopocket"),
        "ngpc" to listOf("ngpc", "neogeopocketcolor"),
        "wonderswan" to listOf("wonderswan"),
        "wonderswancolor" to listOf("wonderswancolor"),
        "dos" to listOf("dos", "msdos"),
        "scummvm" to listOf("scummvm"),
        "c64" to listOf("c64", "commodore64"),
        "amiga" to listOf("amiga"),
    )

    val display = mapOf(
        "nes" to "NES", "snes" to "Super Nintendo", "n64" to "Nintendo 64", "gb" to "Game Boy",
        "gbc" to "Game Boy Color", "gba" to "Game Boy Advance", "nds" to "Nintendo DS",
        "n3ds" to "Nintendo 3DS", "gc" to "GameCube", "wii" to "Wii", "wiiu" to "Wii U",
        "switch" to "Nintendo Switch", "psx" to "PlayStation", "ps2" to "PlayStation 2",
        "ps3" to "PlayStation 3", "psp" to "PSP", "psvita" to "PS Vita", "xbox" to "Xbox",
        "xbox360" to "Xbox 360", "genesis" to "Genesis", "mastersystem" to "Master System",
        "gamegear" to "Game Gear", "segacd" to "Sega CD", "sega32x" to "32X", "saturn" to "Saturn",
        "dreamcast" to "Dreamcast", "mame" to "Arcade", "fbneo" to "Arcade (FBNeo)",
    )

    fun name(system: String) = display[system] ?: system

    private fun e(vararg x: String) = x.toSet()

    /** File types that are games, from EmuDeck's parsers (Android-playable consoles). */
    val extensions: Map<String, Set<String>> = mapOf(
        "nes" to e(".7z", ".fds", ".nes", ".unf", ".unif", ".zip"),
        "snes" to e(".7z", ".bs", ".fig", ".sfc", ".smc", ".swc", ".zip"),
        "n64" to e(".7z", ".bin", ".n64", ".ndd", ".u1", ".v64", ".z64", ".zip"),
        "gb" to e(".7z", ".dmg", ".gb", ".zip"),
        "gbc" to e(".7z", ".gb", ".gbc", ".zip"),
        "gba" to e(".7z", ".gba", ".zip"),
        "nds" to e(".7z", ".app", ".dsi", ".ids", ".nds", ".zip"),
        "n3ds" to e(".3ds", ".3dsx", ".app", ".axf", ".cci", ".cii", ".cxi", ".elf", ".z3dsx", ".zcci", ".zcxi"),
        "gc" to e(".ciso", ".dol", ".elf", ".gcm", ".gcz", ".iso", ".json", ".m3u", ".nkit.gcz", ".nkit.iso", ".rvz", ".wad", ".wia"),
        "wii" to e(".ciso", ".dol", ".elf", ".gcm", ".gcz", ".iso", ".json", ".m3u", ".nkit.iso", ".rvz", ".wad", ".wbfs", ".wia"),
        "switch" to e(".kip", ".nca", ".nro", ".nso", ".nsp", ".nsz", ".xci"),
        "virtualboy" to e(".7z", ".bin", ".vb", ".vboy", ".zip"),
        "psx" to e(".chd", ".cue", ".ecm", ".img", ".iso", ".m3u", ".mds", ".pbp"),
        "ps2" to e(".bin", ".chd", ".cso", ".dump", ".gz", ".img", ".iso", ".mdf", ".nrg", ".zso"),
        "psp" to e(".7z", ".chd", ".cso", ".elf", ".iso", ".pbp", ".prx"),
        "genesis" to e(".7z", ".bin", ".cue", ".gen", ".md", ".smd", ".zip"),
        "mastersystem" to e(".7z", ".sms", ".zip"),
        "gamegear" to e(".7z", ".gg", ".zip"),
        "segacd" to e(".7z", ".chd", ".cue", ".iso", ".m3u", ".zip"),
        "sega32x" to e(".32x", ".7z", ".bin", ".zip"),
        "saturn" to e(".7z", ".chd", ".cue", ".iso", ".m3u", ".zip"),
        "dreamcast" to e(".7z", ".cdi", ".chd", ".cue", ".gdi", ".m3u"),
        "mame" to e(".zip"),
        "fbneo" to e(".7z", ".zip"),
        "atari2600" to e(".7z", ".a26", ".bin", ".zip"),
        "atarilynx" to e(".7z", ".lnx", ".zip"),
        "pcengine" to e(".7z", ".bin", ".pce", ".zip"),
        "pcenginecd" to e(".7z", ".ccd", ".chd", ".cue", ".iso", ".zip"),
        "ngp" to e(".7z", ".ngc", ".ngp", ".npc", ".zip"),
        "ngpc" to e(".7z", ".ngc", ".ngp", ".npc", ".zip"),
        "wonderswan" to e(".7z", ".pc2", ".ws", ".wsc", ".zip"),
        "wonderswancolor" to e(".7z", ".pc2", ".ws", ".wsc", ".zip"),
    )

    /** Opened by the emulator, left out of the parsers so cue tracks aren't games too. */
    val extraExtensions = mapOf(
        "psx" to setOf(".bin"), "ps2" to setOf(".bin"), "segacd" to setOf(".bin"),
        "saturn" to setOf(".bin"), "pcenginecd" to setOf(".bin"),
    )

    /** What to start when a game folder holds several files. */
    val launchOrder = listOf(".m3u", ".cue", ".gdi", ".ccd", ".toc", ".chd", ".rvz", ".iso", ".cso",
        ".pbp", ".xci", ".nsp", ".3ds", ".cci", ".wua", ".wux", ".wud")

    val notGames = listOf(".txt", ".xml", ".json", ".nfo", ".jpg", ".jpeg", ".png", ".webp", ".md",
        ".pdf", ".url", ".ini", ".db")

    val skipWords = listOf("bios", "saves", "save", "keys", "firmware", "prodkeys")

    fun norm(name: String) = name.lowercase().replace(Regex("[^a-z0-9]"), "")

    private val byName: Map<String, String> by lazy {
        val m = HashMap<String, String>()
        for ((system, names) in aliases) {
            m.putIfAbsent(norm(system), system)
            for (n in names) m.putIfAbsent(n, system)
        }
        m
    }

    fun ofFolder(name: String): String? = byName[norm(name)]
}
