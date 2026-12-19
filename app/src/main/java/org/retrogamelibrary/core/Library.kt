package org.retrogamelibrary.core

import kotlinx.serialization.Serializable

/**
 * A game on the NAS. `rel` is its path under its games root, so `id` is the
 * same one Cachy Console gives it, and saves and "carry on" line up.
 */
@Serializable
data class Game(
    val id: String,
    val system: String,
    val stem: String,
    val title: String,
    /** Path under the games root: the file, or the game's folder. */
    val rel: String,
    val folder: Boolean,
    /** What is copied, relative to the console folder. */
    val files: List<String>,
    /** What the emulator is given, relative to the console folder. */
    val launch: String,
    val size: Long,
    /** Discs of a merged game, in order; a playlist is written for them. */
    val discs: List<String> = emptyList(),
    /** Which games root it is on, by its position in the list. */
    val root: Int = 0,
)

object Library {
    private val discRe = Regex("\\s*[(\\[](?:disc|disk|cd)\\s*(\\d+)(?:\\s*of\\s*\\d+)?[)\\]]", RegexOption.IGNORE_CASE)
    private val switchId = Regex("(?<![0-9A-Fa-f])(01[0-9A-Fa-f]{14})(?![0-9A-Fa-f])")

    /** Python's os.path.splitext: leading dots aren't an extension. */
    fun ext(name: String): String {
        val base = name.substringAfterLast('/')
        val body = base.trimStart('.')
        val i = body.lastIndexOf('.')
        return if (i <= 0) "" else body.substring(i).lowercase()
    }

    fun stem(name: String): String {
        val base = name.substringAfterLast('/')
        val e = ext(base)
        return if (e.isEmpty()) base else base.dropLast(e.length)
    }

    /** A Switch update or DLC file can't be started on its own. */
    fun startable(system: String, rel: String): Boolean {
        if (system != "switch") return true
        val m = switchId.find(rel.substringAfterLast('/')) ?: return true
        return m.groupValues[1].uppercase().endsWith("000")
    }

    /**
     * Every game under a games root: a folder named after a console holds its
     * games (a file is a game, with whatever its cue sheet names; a folder is
     * one game); other folders are looked inside, up to `depth` levels.
     */
    fun scan(fs: Fs, root: String, rootIndex: Int = 0, depth: Int = 4,
             report: MutableList<String>? = null): List<Game> {
        val games = mutableListOf<Game>()
        fun walk(folder: String, level: Int) {
            for (entry in fs.list(folder)) {
                if (entry.name.startsWith(".") || !entry.isDir) continue
                val path = join(folder, entry.name)
                val key = Systems.norm(entry.name)
                val system = Systems.ofFolder(entry.name)
                if (system != null && system in Systems.extensions) {
                    games += systemGames(fs, root, path, system, rootIndex)
                } else if (system != null) {
                    report?.add("${path.removePrefix(root).trimStart('/')}: no emulator for it on Android")
                } else if (level < depth && Systems.skipWords.none {
                        it in entry.name.lowercase().split(' ') || Systems.norm(it) == key }) {
                    if (hasGameFiles(fs, path)) {
                        report?.add("${path.removePrefix(root).trimStart('/')}: not a console it knows")
                        continue
                    }
                    walk(path, level + 1)
                }
            }
        }
        walk(root, 0)
        val merged = mergeDiscs(games)
        val byTitle = merged.groupBy { it.system to it.title }
        return merged.map { g ->
            if ((byTitle[g.system to g.title]?.size ?: 0) > 1) g.copy(title = g.stem) else g
        }.sortedWith(compareBy({ it.system }, { it.title.lowercase() }))
    }

    private fun hasGameFiles(fs: Fs, folder: String) = fs.list(folder).any { e ->
        !e.isDir && !e.name.startsWith(".") && Systems.notGames.none { e.name.lowercase().endsWith(it) }
    }

    private fun systemGames(fs: Fs, root: String, folder: String, system: String, rootIndex: Int): List<Game> {
        val exts = Systems.extensions.getValue(system)
        val extra = Systems.extraExtensions[system].orEmpty()
        val entries = fs.list(folder)
        val names = entries.map { it.name }.sorted()
        val sizes = entries.associate { it.name to it.size }
        val files = entries.filter { !it.isDir }.map { it.name }
            .sortedWith(compareBy({ ext(it) !in setOf(".m3u", ".cue", ".gdi") }, { it }))
        val taken = HashSet<String>()
        val out = mutableListOf<Game>()
        for (name in files) {
            if (name in taken || ext(name) !in exts || !startable(system, name)) continue
            val comps = companions(fs, folder, name).filter { it !in taken }
            taken += name
            taken += comps
            val unit = listOf(name) + comps
            val rel = join(folder, name).removePrefix(root).trimStart('/')
            val stem = stem(name)
            out += Game(NasFormat.gameId(rel), system, stem, NasFormat.niceTitle(stem), rel, false,
                unit, name, unit.sumOf { sizes[it] ?: fs.stat(join(folder, it))?.size ?: 0L }, root = rootIndex)
        }
        for (name in names) {
            val st = entries.first { it.name == name }
            if (name.startsWith(".") || !st.isDir) continue
            val unit = join(folder, name)
            val all = fs.walk(unit)
            val launch = launchFile(all, exts, system) ?: launchFile(all, extra, system) ?: continue
            val rel = unit.removePrefix(root).trimStart('/')
            out += Game(NasFormat.gameId(rel), system, name, NasFormat.niceTitle(name), rel, true,
                listOf(name), "$name/$launch", all.sumOf { fs.stat(join(unit, it))?.size ?: 0L },
                root = rootIndex)
        }
        return out
    }

    fun launchFile(files: List<String>, exts: Set<String>, system: String): String? {
        val found = files.filter { ext(it) in exts && startable(system, it) }
        if (found.isEmpty()) return null
        val order = Systems.launchOrder
        return found.sortedWith(compareBy<String>(
            { order.indexOf(ext(it)).let { i -> if (i < 0) order.size else i } },
            { it.count { c -> c == '/' } }, { it })).first()
    }

    /** Files a cue sheet, GD-ROM index or playlist names, relative to its folder. */
    fun companions(fs: Fs, folder: String, name: String): List<String> {
        val e = ext(name)
        if (e !in setOf(".cue", ".gdi", ".m3u")) return emptyList()
        val text = try {
            fs.readText(join(folder, name))
        } catch (x: java.io.IOException) {
            return emptyList()
        }
        val base = parentOf(name)
        val out = mutableListOf<String>()
        for (raw in text.lines()) {
            val line = raw.trim()
            val found = when (e) {
                ".cue" -> (Regex("^FILE\\s+\"([^\"]+)\"", RegexOption.IGNORE_CASE).find(line)
                    ?: Regex("^FILE\\s+(\\S+)", RegexOption.IGNORE_CASE).find(line))
                    ?.groupValues?.get(1)
                ".gdi" -> Regex("^\\d+\\s+\\d+\\s+\\d+\\s+\\d+\\s+(?:\"([^\"]+)\"|(\\S+))").find(line)
                    ?.let { m -> m.groupValues[1].ifEmpty { m.groupValues[2] } }
                else -> line.takeIf { it.isNotEmpty() && !it.startsWith("#") }
            } ?: continue
            val rel = join(base, found)
            if (fs.isFile(join(folder, rel))) {
                out += rel
                out += companions(fs, folder, rel)
            }
        }
        return out
    }

    /** "Game (Disc 1)" and "(Disc 2)" side by side: one game, disc 1's id kept. */
    fun mergeDiscs(games: List<Game>): List<Game> {
        val out = mutableListOf<Game>()
        val groups = LinkedHashMap<Triple<String, String, String>, MutableList<Pair<Int, Game>>>()
        for (g in games) {
            val m = if (g.folder) null else discRe.find(g.stem)
            if (m == null) {
                out += g
                continue
            }
            val base = g.stem.replace(discRe, "").trim()
            groups.getOrPut(Triple(g.system, parentOf(g.rel), base.lowercase())) { mutableListOf() } +=
                m.groupValues[1].toInt() to g
        }
        for (discs in groups.values) {
            if (discs.size < 2) {
                out += discs.map { it.second }
                continue
            }
            discs.sortBy { it.first }
            val first = discs.first().second
            val base = first.stem.replace(discRe, "").trim()
            val files = LinkedHashSet<String>()
            discs.forEach { files += it.second.files }
            out += first.copy(stem = base, title = NasFormat.niceTitle(base), files = files.toList(),
                discs = discs.map { it.second.launch }, launch = "$base.m3u",
                size = discs.sumOf { it.second.size })
        }
        return out
    }
}
