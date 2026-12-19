package org.retrogamelibrary.core

import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest

/** One entry of a folder listing. */
data class Entry(val name: String, val isDir: Boolean, val size: Long, val modified: Long)

/**
 * A tree of files reached by "/"-separated paths from its top ("" is the top).
 *
 * The NAS (over SMB), the device's own storage and an emulator's folder shared
 * through Android's document picker are all one of these, so the save rules are
 * written once and tested on this PC with plain folders.
 */
interface Fs {
    /** The folder's entries, or empty when it isn't there. */
    fun list(path: String): List<Entry>
    fun stat(path: String): Entry?
    fun open(path: String): InputStream
    /** A new file (parents made), replacing one already there. */
    fun create(path: String): OutputStream
    fun mkdirs(path: String)
    /** Moved to `to`, replacing a file there. */
    fun rename(from: String, to: String)
    /** A file, or an empty folder. */
    fun delete(path: String)
}

fun join(vararg parts: String): String =
    parts.flatMap { it.split('/') }.filter { it.isNotEmpty() }.joinToString("/")

fun parentOf(path: String): String = path.substringBeforeLast('/', "")

fun Fs.exists(path: String) = stat(path) != null
fun Fs.isDir(path: String) = stat(path)?.isDir == true
fun Fs.isFile(path: String) = stat(path)?.isDir == false
fun Fs.readBytes(path: String): ByteArray = open(path).use { it.readBytes() }
fun Fs.readText(path: String): String = String(readBytes(path), Charsets.UTF_8)
fun Fs.writeBytes(path: String, bytes: ByteArray) = create(path).use { it.write(bytes) }

/** Written beside, then swapped in: a reader never sees half a file. */
fun Fs.writeTextSafely(path: String, text: String) {
    val tmp = "$path.rgl-new"
    writeBytes(tmp, text.toByteArray(Charsets.UTF_8))
    rename(tmp, path)
}

fun Fs.sha1(path: String): String = open(path).use { sha1Hex(it) }

/** Every file under `path`, as paths relative to it, sorted. */
fun Fs.walk(path: String): List<String> {
    val out = mutableListOf<String>()
    fun go(rel: String) {
        for (e in list(join(path, rel))) {
            val r = join(rel, e.name)
            if (e.isDir) go(r) else out += r
        }
    }
    go("")
    return out.sorted()
}

fun Fs.deleteTree(path: String) {
    val st = stat(path) ?: return
    if (st.isDir) for (e in list(path)) deleteTree(join(path, e.name))
    delete(path)
}

/** Copied to another tree; the copy is read back and compared. */
fun Fs.copyChecked(src: String, to: Fs, dst: String, progress: (Long) -> Unit = {}) {
    val digest = MessageDigest.getInstance("SHA-1")
    to.create(dst).use { out ->
        open(src).use { input ->
            val buf = ByteArray(1 shl 20)
            var done = 0L
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                out.write(buf, 0, n)
                digest.update(buf, 0, n)
                done += n
                progress(done)
            }
        }
    }
    if (to.sha1(dst) != hex(digest.digest())) {
        runCatching { to.delete(dst) }
        throw java.io.IOException("$src did not arrive intact")
    }
}

fun sha1Hex(input: InputStream): String {
    val d = MessageDigest.getInstance("SHA-1")
    val buf = ByteArray(1 shl 16)
    while (true) {
        val n = input.read(buf)
        if (n < 0) break
        d.update(buf, 0, n)
    }
    return hex(d.digest())
}

fun sha1Hex(bytes: ByteArray): String = hex(MessageDigest.getInstance("SHA-1").digest(bytes))

fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it) }

/** A plain folder: the device's own storage, and the tests' stand-in NAS. */
class FileFs(val root: File) : Fs {
    private fun f(path: String) = if (path.isEmpty()) root else File(root, path)

    override fun list(path: String): List<Entry> =
        (f(path).listFiles() ?: emptyArray()).sortedBy { it.name }
            .map { Entry(it.name, it.isDirectory, it.length(), it.lastModified()) }

    override fun stat(path: String): Entry? {
        val file = f(path)
        return if (file.exists()) Entry(file.name, file.isDirectory, file.length(), file.lastModified()) else null
    }

    override fun open(path: String): InputStream = FileInputStream(f(path))

    override fun create(path: String): OutputStream {
        val file = f(path)
        file.parentFile?.mkdirs()
        return FileOutputStream(file)
    }

    override fun mkdirs(path: String) {
        f(path).mkdirs()
    }

    override fun rename(from: String, to: String) {
        val dst = f(to)
        dst.parentFile?.mkdirs()
        try {
            Files.move(f(from).toPath(), dst.toPath(), StandardCopyOption.REPLACE_EXISTING,
                StandardCopyOption.ATOMIC_MOVE)
        } catch (e: java.nio.file.AtomicMoveNotSupportedException) {
            Files.move(f(from).toPath(), dst.toPath(), StandardCopyOption.REPLACE_EXISTING)
        }
    }

    override fun delete(path: String) {
        f(path).delete()
    }
}
