package org.retrogamelibrary.core

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * The names and fingerprints Cachy Console uses on the NAS, exactly
 * (docs/nas-format.md). The tests check each against values from Cachy
 * Console itself: a difference here would split one game's saves in two.
 */
object NasFormat {
    const val META = ".cachy-console"

    /** First 12 hex digits of SHA-1 of the path under its games root. */
    fun gameId(rel: String): String = sha1Hex(rel.toByteArray(Charsets.UTF_8)).take(12)

    private val unsafe = Regex("[\\x00-\\x1f/\\\\:*?\"<>|]")

    fun safeName(text: String): String =
        text.replace(unsafe, "_").trim(' ', '.').ifEmpty { "_" }

    private val tags = Regex("\\s*\\[[^\\]]*\\]")
    private val endParens = Regex("(\\s*\\([^)]*\\))+\\s*$")
    private val article = Regex("^(.*?), (The|A|An)(\\b.*)$")
    private val switchBits = Regex("\\b01[0-9A-Fa-f]{14}\\b|\\s+v\\d+(?:\\.\\d+)*\\b")
    private val spaces = Regex("\\s{2,}")

    /** "Legend of Zelda, The - Skyward Sword (USA)" -> "The Legend of Zelda - Skyward Sword". */
    fun niceTitle(stem: String): String {
        var title = stem.replace(tags, "")
        title = title.replace(endParens, "").trim().ifEmpty { stem }
        article.find(title)?.let { m ->
            title = "${m.groupValues[2]} ${m.groupValues[1]}${m.groupValues[3]}"
        }
        if (' ' !in title && title.count { it == '.' } > 1) title = title.replace('.', ' ')
        title = title.replace(switchBits, "")
        return title.replace(spaces, " ").trim().ifEmpty { stem }
    }

    /**
     * One fingerprint for a save's files ({key: where it is}): SHA-1 over the
     * keys in order, each followed by the two characters backslash and zero and
     * then its file's SHA-1 in hex, or "missing".
     */
    fun saveHash(files: Map<String, Pair<Fs, String>>): String {
        val d = java.security.MessageDigest.getInstance("SHA-1")
        for (key in files.keys.sortedWith(codePointOrder)) {
            d.update(key.toByteArray(Charsets.UTF_8))
            d.update("\\0".toByteArray(Charsets.UTF_8))
            val (fs, path) = files.getValue(key)
            val sum = try {
                fs.sha1(path)
            } catch (e: java.io.IOException) {
                "missing"
            }
            d.update(sum.toByteArray(Charsets.UTF_8))
        }
        return hex(d.digest())
    }

    /** Python's string order, which is by code point (not UTF-16 unit). */
    val codePointOrder = Comparator<String> { a, b ->
        val x = a.codePoints().toArray()
        val y = b.codePoints().toArray()
        for (i in 0 until minOf(x.size, y.size)) if (x[i] != y[i]) return@Comparator x[i].compareTo(y[i])
        x.size.compareTo(y.size)
    }

    /** History folder names: "2026-12-19_034500", local time, as Cachy Console. */
    fun stamp(now: Date = Date()): String =
        SimpleDateFormat("yyyy-MM-dd_HHmmss", Locale.ROOT).format(now)
}
