package org.retrogamelibrary.device

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.StatFs
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import org.retrogamelibrary.core.Emulator
import org.retrogamelibrary.core.Emulators
import org.retrogamelibrary.core.FileFs
import org.retrogamelibrary.core.Game
import org.retrogamelibrary.core.Place
import org.retrogamelibrary.core.SaveFolders
import org.retrogamelibrary.core.Systems
import org.retrogamelibrary.core.copyChecked
import org.retrogamelibrary.core.deleteTree
import org.retrogamelibrary.core.join
import org.retrogamelibrary.core.json
import org.retrogamelibrary.core.parentOf
import org.retrogamelibrary.core.walk
import org.retrogamelibrary.core.writeTextSafely
import java.io.File
import java.io.IOException

/**
 * The device's own storage, laid out as EmuDeck lays out a PC, so every game
 * and save has a known place:
 *
 *   Emulation/roms/<console>/      games from the NAS
 *   Emulation/saves/<emulator>/    saves of emulators whose folders we choose
 *   Emulation/storage/<emulator>/  user folders of emulators that keep one
 *   Emulation/bios/                BIOS and keys from the NAS
 *   Emulation/config/              settings files we hand to emulators
 */
class Device(val context: Context, val prefs: Prefs) {
    val top: File = Environment.getExternalStorageDirectory()
    val storage = FileFs(top)
    val setAside = Place(storage, "Emulation/.set-aside")

    fun hasStorageAccess(): Boolean = if (Build.VERSION.SDK_INT >= 30) Environment.isExternalStorageManager()
    else context.checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED

    fun romsDir(system: String) = "Emulation/roms/$system"

    fun userFolder(emu: Emulator): String = prefs.emulatorFolder(emu.key) ?: "Emulation/storage/${emu.key}"

    /** Where each of an emulator's save labels is on this device. */
    fun labels(emu: Emulator): Map<String, Place> = when (val s = emu.saves) {
        is SaveFolders.Ours -> s.labels.associateWith { Place(storage, "Emulation/saves/${emu.key}/$it") }
        is SaveFolders.UserFolder -> {
            val base = userFolder(emu)
            if (base.startsWith("tree:")) {
                val fs = runCatching { TreeFs(context, Uri.parse(base.removePrefix("tree:"))) }.getOrNull()
                if (fs == null) emptyMap() else s.sub.mapValues { Place(fs, it.value) }
            } else s.sub.mapValues { Place(storage, join(base, it.value)) }
        }
    }

    fun packageOf(emu: Emulator): String? = emu.packages.firstOrNull { pkg ->
        runCatching { context.packageManager.getPackageInfo(pkg, 0) }.isSuccess
    }

    fun installed(): Set<String> = Emulators.all.filter { packageOf(it) != null }.map { it.key }.toSet()

    /** The folders, made once; harmless to run again. */
    fun makeFolders() {
        for (system in Systems.extensions.keys) File(top, romsDir(system)).mkdirs()
        for (emu in Emulators.all) {
            when (val s = emu.saves) {
                is SaveFolders.Ours -> s.labels.forEach { File(top, "Emulation/saves/${emu.key}/$it").mkdirs() }
                is SaveFolders.UserFolder -> if (prefs.emulatorFolder(emu.key) == null)
                    File(top, "Emulation/storage/${emu.key}").mkdirs()
            }
        }
        File(top, "Emulation/bios").mkdirs()
        File(top, "Emulation/config").mkdirs()
    }

    fun freeBytes(): Long = StatFs(top.path).availableBytes
}

/** The library from the NAS, and which games are on this device. */
class GameStore(private val context: Context, private val device: Device) {
    private val libraryFile = File(context.filesDir, "library.json")
    private val hereFile = File(context.filesDir, "here.json")
    private val gameList = ListSerializer(Game.serializer())
    private val hereMap = MapSerializer(String.serializer(), Game.serializer())

    fun library(): List<Game> = runCatching { json.decodeFromString(gameList, libraryFile.readText()) }
        .getOrDefault(emptyList())

    fun saveLibrary(games: List<Game>) = FileFs(context.filesDir).writeTextSafely("library.json",
        json.encodeToString(gameList, games))

    fun here(): Map<String, Game> = runCatching { json.decodeFromString(hereMap, hereFile.readText()) }
        .getOrDefault(emptyMap())

    private fun saveHere(map: Map<String, Game>) = FileFs(context.filesDir).writeTextSafely("here.json",
        json.encodeToString(hereMap, map))

    fun isHere(game: Game) = here().containsKey(game.id) && File(device.top, launchPath(game)).exists()

    /** The file the emulator is given, under shared storage. */
    fun launchPath(game: Game) = join(device.romsDir(game.system), game.launch)

    /**
     * Copied from the NAS, each file read back and checked, under a temporary
     * name until all of it is here: a dropped network never leaves half a game.
     */
    fun download(games: Place, game: Game, progress: (Long, Long) -> Unit) {
        if (device.freeBytes() < game.size + (256L shl 20))
            throw IOException("Not enough room on this device for ${game.title}")
        val from = Place(games.fs, join(games.path, parentOf(game.rel)))
        val to = device.romsDir(game.system)
        val files = game.files.flatMap { f ->
            if (game.folder) from.fs.walk(join(from.path, f)).map { join(f, it) } else listOf(f)
        }
        var done = 0L
        val parts = mutableListOf<Pair<String, String>>()
        try {
            for (f in files) {
                val dst = join(to, f)
                val part = "$dst.rgl-part"
                val before = done
                from.fs.copyChecked(join(from.path, f), device.storage, part) { n -> progress(before + n, game.size) }
                done += device.storage.stat(part)?.size ?: 0
                parts += part to dst
            }
        } catch (e: IOException) {
            parts.forEach { runCatching { device.storage.delete(it.first) } }
            throw e
        }
        for ((part, dst) in parts) device.storage.rename(part, dst)
        if (game.discs.isNotEmpty()) {
            device.storage.writeTextSafely(join(to, game.launch), game.discs.joinToString("\n") + "\n")
        }
        saveHere(here() + (game.id to game))
    }

    /** Off this device; its saves stay on the NAS (and in the emulator). */
    fun remove(game: Game) {
        val to = device.romsDir(game.system)
        for (f in game.files) device.storage.deleteTree(join(to, f))
        if (game.discs.isNotEmpty()) device.storage.delete(join(to, game.launch))
        saveHere(here() - game.id)
    }
}
