package org.retrogamelibrary.core

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.util.Date

/** A folder somewhere: on the NAS, or on the device. */
data class Place(val fs: Fs, val path: String)

/** What this device remembers about one game's save. */
@Serializable
data class Memory(
    val owner: String = "",
    val emulator: String = "",
    val system: String = "",
    val stem: String = "",
    val title: String = "",
    /** The save's keys when last synced. */
    val files: List<String> = emptyList(),
    /** Every key this game has ever had here: its save files, whatever they're called. */
    val known: List<String> = emptyList(),
    val syncedVersion: Int? = null,
    val syncedHash: String? = null,
    /** A save waiting for the NAS. */
    val pending: Boolean = false,
)

@Serializable
data class DeviceState(val games: MutableMap<String, Memory> = mutableMapOf())

/** A save.json, read loosely: fields Cachy Console adds are kept as they are. */
class SaveRecord(val raw: JsonObject) {
    private fun s(k: String) = (raw[k] as? JsonPrimitive)?.contentOrNull
    val emulator get() = s("emulator") ?: ""
    val from get() = s("from") ?: ""
    val hash get() = s("hash")
    val updated get() = (raw["updated"] as? JsonPrimitive)?.doubleOrNull ?: 0.0
    /** As Cachy Console's save_version: a record without one is version 1. */
    val version get() = (raw["version"] as? JsonPrimitive)?.intOrNull?.takeIf { it != 0 } ?: 1
    val files: List<String>
        get() = (raw["files"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull } ?: emptyList()
    val conflicts: List<String>
        get() = (raw["conflicts"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull } ?: emptyList()
}

sealed class PushResult {
    /** The NAS already has this save (or there's no save yet): nothing written. */
    object Same : PushResult()
    data class Sent(val version: Int, val changed: Int) : PushResult()
    /** The NAS moved on meanwhile: this save kept beside it, under this name. */
    data class Conflict(val name: String, val otherDevice: String) : PushResult()
}

sealed class FetchResult {
    object UpToDate : FetchResult()
    data class Fetched(val version: Int, val from: String, val setAside: String?) : FetchResult()
    /** Changed here since the last sync: sent instead (rule 3). */
    data class SentFirst(val push: PushResult) : FetchResult()
}

val json = Json { ignoreUnknownKeys = true; prettyPrint = true; prettyPrintIndent = " "; encodeDefaults = true }

private fun sorted(obj: Map<String, JsonElement>) = JsonObject(obj.toSortedMap())

private fun str(v: String) = JsonPrimitive(v)

/**
 * The save rules of docs/nas-format.md, as Cachy Console's _push_saves and
 * fetch_ahead follow them. `roots` are the saves drives in order; `labels`
 * map an emulator's save folder labels ("saves", "states", "GC"...) to where
 * that folder is on this device.
 */
class SaveEngine(
    val roots: List<Place>,
    val state: DeviceState,
    val device: String,
    val setAside: Place,
    val now: () -> Date = { Date() },
) {
    private val consoleDirs = HashMap<Pair<Place, String>, String>()

    fun consoleDir(root: Place, system: String): String = consoleDirs.getOrPut(root to system) {
        val name = root.fs.list(root.path).firstOrNull {
            it.isDir && !it.name.startsWith(".") && Systems.ofFolder(it.name) == system
        }?.name ?: system
        join(root.path, name)
    }

    fun playerDir(root: Place, player: String, game: Game) =
        join(consoleDir(root, game.system), NasFormat.safeName(game.stem), NasFormat.safeName(player))

    fun readSave(player: String, game: Game, root: Place = home(player, game)): SaveRecord? = try {
        val path = join(playerDir(root, player, game), "save.json")
        if (!root.fs.isFile(path)) null
        else (Json.parseToJsonElement(root.fs.readText(path)) as? JsonObject)?.let(::SaveRecord)
    } catch (e: Exception) {
        if (e is java.io.IOException) throw e
        null
    }

    /** The drive a player's save is on: where its highest version is (the later drive on a tie). */
    fun home(player: String, game: Game): Place {
        var best = roots.first()
        var bestV = -1
        for (root in roots) {
            if (roots.size > 1 && !root.fs.isDir(root.path)) continue
            val rec = readSave(player, game, root) ?: continue
            if (rec.version >= bestV) {
                best = root
                bestV = rec.version
            }
        }
        return best
    }

    /** The meta folder: on the last saves drive that has it, else the first. */
    fun metaDir(): Place {
        for (root in roots.reversed()) if (root.fs.isDir(join(root.path, NasFormat.META)))
            return Place(root.fs, join(root.path, NasFormat.META))
        return Place(roots.first().fs, join(roots.first().path, NasFormat.META))
    }

    fun players(): List<String> = try {
        val m = metaDir()
        val obj = Json.parseToJsonElement(m.fs.readText(join(m.path, "players.json"))).jsonObject
        obj["players"]?.jsonArray?.mapNotNull { it.jsonPrimitive.contentOrNull } ?: emptyList()
    } catch (e: Exception) {
        emptyList()
    }

    private fun hashOf(keys: Collection<String>, labels: Map<String, Place>): String =
        NasFormat.saveHash(keys.associateWith { k ->
            val p = keyPlace(k, labels)!!
            p.fs to p.path
        })

    /** Where a key ("saves/Game.srm") is on this device, or null when its label isn't set up. */
    fun keyPlace(key: String, labels: Map<String, Place>): Place? {
        val label = key.substringBefore('/')
        val rel = key.substringAfter('/', "")
        val root = labels[label] ?: return null
        return Place(root.fs, join(root.path, rel))
    }

    private fun remember(game: Game, f: (Memory) -> Memory) {
        val old = state.games[game.id] ?: Memory()
        state.games[game.id] = f(old).copy(system = game.system, stem = game.stem, title = game.title)
    }

    /** Rule 2: send a player's save; never over a newer one. */
    fun push(game: Game, player: String, emuKey: String, labels: Map<String, Place>,
             keys: Collection<String>): PushResult {
        val home = home(player, game)
        val gdir = playerDir(home, player, game)
        val fdir = join(gdir, emuKey)
        val nas = home.fs
        val want = keys.filter { k -> keyPlace(k, labels)?.let { it.fs.isFile(it.path) } == true }
            .sortedWith(NasFormat.codePointOrder)
        val cur = readSave(player, game, home)
        val curV = if (cur == null) 0 else cur.version
        val mem = state.games[game.id]
        val base = if (mem?.owner == player) mem.syncedVersion ?: curV else curV
        val hash = hashOf(want, labels)
        val same = (want.isEmpty() && cur == null) || (cur != null && curV == base &&
            want == cur.files.sortedWith(NasFormat.codePointOrder) && hash == cur.hash)
        if (same) {
            remember(game) { it.copy(owner = player, emulator = emuKey, files = want, pending = false,
                syncedVersion = if (cur != null) curV else it.syncedVersion,
                syncedHash = cur?.hash ?: it.syncedHash) }
            return PushResult.Same
        }
        if (cur != null && curV > base && hash != cur.hash) {
            val name = keepConflict(home, gdir, emuKey, want, labels, base, cur)
            remember(game) { it.copy(owner = player, emulator = emuKey, files = want, pending = false) }
            return PushResult.Conflict(name, cur.from.ifEmpty { "another device" })
        }
        // All or nothing: each new file beside the old one, read back and checked,
        // each old one copied to history; only then are the new ones swapped in.
        val have = nas.walk(fdir).filter { !it.endsWith(".cc-new") }.toSet()
        val history = historyDir(nas, gdir)
        val staged = mutableListOf<Pair<String, String>>()
        try {
            for (key in want) {
                val src = keyPlace(key, labels)!!
                val dst = join(fdir, key)
                val dstStat = nas.stat(dst)
                val srcStat = src.fs.stat(src.path)!!
                if (dstStat != null && !dstStat.isDir && dstStat.size == srcStat.size &&
                    nas.sha1(dst) == src.fs.sha1(src.path)) continue
                val tmp = "$dst.cc-new"
                staged += tmp to dst
                src.fs.copyChecked(src.path, nas, tmp)
                if (dstStat != null && !dstStat.isDir) nas.copyChecked(dst, nas, join(history, emuKey, key))
            }
        } catch (e: java.io.IOException) {
            for ((tmp, _) in staged) runCatching { nas.delete(tmp) }
            throw e
        }
        for ((tmp, dst) in staged) nas.rename(tmp, dst)
        for (key in have - want.toSet()) nas.rename(join(fdir, key), join(history, emuKey, key))
        if (cur != null && nas.isDir(history)) {
            nas.writeTextSafely(join(history, "save.json"), json.encodeToString(JsonObject.serializer(),
                sorted(cur.raw.filterKeys { it in setOf("from", "updated", "emulator") })))
        }
        runCatching { noteRecent(player, game) }
        val newHash = NasFormat.saveHash(want.associateWith { nas to join(fdir, it) })
        val fields = LinkedHashMap<String, JsonElement>(cur?.raw ?: emptyMap())
        fields.putAll(mapOf(
            "game" to str(game.id), "title" to str(game.title), "system" to str(game.system),
            "emulator" to str(emuKey), "files" to JsonArray(want.map(::str)),
            "updated" to JsonPrimitive(now().time / 1000.0), "from" to str(device),
            "version" to JsonPrimitive(curV + 1), "base" to JsonPrimitive(curV),
            "hash" to str(newHash), "conflicts" to JsonArray((cur?.conflicts ?: emptyList()).map(::str))))
        nas.writeTextSafely(join(gdir, "save.json"), json.encodeToString(JsonObject.serializer(), sorted(fields)) + "\n")
        pruneHistory(nas, gdir)
        remember(game) { it.copy(owner = player, emulator = emuKey, files = want, pending = false,
            syncedVersion = curV + 1, syncedHash = newHash, known = (it.known + want).distinct().sorted()) }
        return PushResult.Sent(curV + 1, staged.size)
    }

    private fun historyDir(fs: Fs, gdir: String): String {
        val base = join(gdir, "history", NasFormat.stamp(now()))
        var path = base
        var n = 2
        while (fs.exists(path)) path = "$base-${n++}"
        return path
    }

    private fun keepConflict(home: Place, gdir: String, emuKey: String, want: List<String>,
                             labels: Map<String, Place>, base: Int, cur: SaveRecord): String {
        val nas = home.fs
        val name = "${NasFormat.stamp(now())}-${NasFormat.safeName(device)}"
        val cdir = join(gdir, "conflicts", name)
        for (key in want) {
            val src = keyPlace(key, labels)!!
            src.fs.copyChecked(src.path, nas, join(cdir, emuKey, key))
        }
        nas.writeTextSafely(join(cdir, "save.json"), json.encodeToString(JsonObject.serializer(), sorted(mapOf(
            "emulator" to str(emuKey), "files" to JsonArray(want.map(::str)),
            "updated" to JsonPrimitive(now().time / 1000.0), "from" to str(device),
            "base" to JsonPrimitive(base)))))
        val fields = LinkedHashMap<String, JsonElement>(cur.raw)
        fields["conflicts"] = JsonArray((cur.conflicts + name).toSortedSet().map(::str))
        nas.writeTextSafely(join(gdir, "save.json"), json.encodeToString(JsonObject.serializer(), sorted(fields)) + "\n")
        return name
    }

    /** The newest 20 history saves kept as they are; of older ones, the newest of each month. */
    private fun pruneHistory(fs: Fs, gdir: String, keep: Int = 20) {
        val base = join(gdir, "history")
        val names = fs.list(base).map { it.name }.filter { Regex("^\\d{4}-\\d\\d-\\d\\d_.*").matches(it) }
            .sortedDescending()
        val months = names.take(keep).map { it.take(7) }.toMutableSet()
        for (name in names.drop(keep)) {
            if (name.take(7) in months) fs.deleteTree(join(base, name)) else months += name.take(7)
        }
    }

    private fun noteRecent(player: String, game: Game) {
        val meta = metaDir()
        val path = join(meta.path, "recent.json")
        val data = try {
            Json.parseToJsonElement(meta.fs.readText(path)).jsonObject
        } catch (e: Exception) {
            JsonObject(emptyMap())
        }
        val players = LinkedHashMap((data["players"] as? JsonObject) ?: emptyMap())
        players[player] = sorted(mapOf("game" to str(game.id), "system" to str(game.system),
            "stem" to str(game.stem), "title" to str(game.title),
            "when" to JsonPrimitive(now().time / 1000.0), "device" to str(device), "with" to JsonArray(emptyList())))
        meta.fs.writeTextSafely(path, json.encodeToString(JsonObject.serializer(),
            JsonObject(mapOf("players" to sorted(players)))))
    }

    /**
     * Rule 3: the player's newer save from the NAS, onto this device. A save
     * changed here since it last synced is sent first instead. Whatever a fetch
     * replaces is set aside, never deleted.
     */
    fun fetch(game: Game, player: String, emuKey: String, labels: Map<String, Place>): FetchResult {
        val mem = state.games[game.id]
        val nasRec = readSave(player, game) ?: return FetchResult.UpToDate
        if (nasRec.emulator != emuKey) return FetchResult.UpToDate
        val synced = if (mem?.owner == player) mem.syncedVersion ?: 0 else 0
        if (nasRec.version <= synced) return FetchResult.UpToDate
        val here = (mem?.files ?: emptyList()).filter { k -> keyPlace(k, labels)?.let { it.fs.isFile(it.path) } == true }
        if (mem?.owner == player && mem.syncedHash != null && here.isNotEmpty() && hashOf(here, labels) != mem.syncedHash) {
            return FetchResult.SentFirst(push(game, player, emuKey, labels, mem.files))
        }
        val home = home(player, game)
        val fdir = join(playerDir(home, player, game), emuKey)
        val replaced = ((mem?.files ?: emptyList()) + (mem?.known ?: emptyList()) + nasRec.files).distinct()
            .filter { k -> keyPlace(k, labels)?.let { it.fs.isFile(it.path) } == true }
        val aside = copyAside(game, emuKey, labels, replaced)
        for (key in nasRec.files) {
            val dst = keyPlace(key, labels) ?: continue
            val tmp = "${dst.path}.rgl-new"
            home.fs.copyChecked(join(fdir, key), dst.fs, tmp)
            dst.fs.rename(tmp, dst.path)
        }
        for (key in replaced - nasRec.files.toSet()) keyPlace(key, labels)?.let { runCatching { it.fs.delete(it.path) } }
        val got = nasRec.files.filter { keyPlace(it, labels) != null }
        remember(game) { it.copy(owner = player, emulator = emuKey, files = got, pending = false,
            syncedVersion = nasRec.version, syncedHash = if (got.isEmpty()) null else hashOf(got, labels),
            known = (it.known + got).distinct().sorted()) }
        return FetchResult.Fetched(nasRec.version, nasRec.from, aside)
    }

    /** Copies of these save files, kept in the set-aside folder; where they went, or null. */
    fun copyAside(game: Game, emuKey: String, labels: Map<String, Place>, keys: Collection<String>): String? {
        val here = keys.filter { k -> keyPlace(k, labels)?.let { it.fs.isFile(it.path) } == true }
        if (here.isEmpty()) return null
        val aside = join(setAside.path, "${NasFormat.stamp(now())}-${NasFormat.safeName(game.stem)}")
        for (key in here) {
            val p = keyPlace(key, labels)!!
            p.fs.copyChecked(p.path, setAside.fs, join(aside, emuKey, key))
        }
        return aside
    }

    /**
     * Another player is about to play: the last player's save goes up first,
     * then their files are moved aside, so the new player never
     * starts from, or sends as their own, someone else's save.
     */
    fun handOver(game: Game, emuKey: String, labels: Map<String, Place>): String? {
        val mem = state.games[game.id] ?: return null
        val keys = (mem.files + mem.known).distinct()
        // Throws when the NAS is away: then nothing changes, and the last
        // player's save stays where it is until it can go up.
        if (mem.owner.isNotEmpty() && mem.files.isNotEmpty()) push(game, mem.owner, mem.emulator, labels, mem.files)
        val aside = copyAside(game, emuKey, labels, keys)
        for (key in keys) keyPlace(key, labels)?.let { runCatching { it.fs.delete(it.path) } }
        state.games[game.id] = (state.games[game.id] ?: Memory()).copy(owner = "", files = emptyList(),
            syncedVersion = null, syncedHash = null, pending = false)
        return aside
    }

    companion object {
        /** Which changed keys belong to a game: ones it has had, or named after it (Game.srm, Game.state1). */
        fun filesOf(game: Game, mem: Memory?, keys: Collection<String>): Set<String> {
            val mine = (mem?.files.orEmpty() + mem?.known.orEmpty()).toSet()
            return keys.filter { k ->
                val name = k.substringAfterLast('/')
                k in mine || name == game.stem || name.startsWith(game.stem + ".")
            }.toSet()
        }

        fun load(text: String?): DeviceState =
            text?.let { runCatching { json.decodeFromString(DeviceState.serializer(), it) }.getOrNull() } ?: DeviceState()

        fun dump(state: DeviceState): String = json.encodeToString(DeviceState.serializer(), state)
    }
}

/**
 * Rule 5: a save goes up about 30 s after the game stops writing it. Called
 * every few seconds with what the emulator folders hold now; says which
 * games' saves have settled and should be sent.
 */
class SaveWatcher(val settleMillis: Long = 30_000) {
    private var last: Map<String, Pair<Long, Long>> = emptyMap()
    private val changedAt = HashMap<String, Long>()
    private var first = true

    /** `seen`: every key under the watched labels with its (size, modified). Returns settled keys. */
    fun tick(seen: Map<String, Pair<Long, Long>>, nowMillis: Long): Set<String> {
        if (first) {
            first = false
            last = seen
            return emptySet()
        }
        for ((k, v) in seen) if (last[k] != v) changedAt[k] = nowMillis
        last = seen
        val ready = changedAt.filterValues { nowMillis - it >= settleMillis }.keys.toSet()
        // A save is several files written together: wait for all of them.
        if (ready.isEmpty() || changedAt.values.any { nowMillis - it < settleMillis }) return emptySet()
        ready.forEach { changedAt.remove(it) }
        return ready
    }
}
