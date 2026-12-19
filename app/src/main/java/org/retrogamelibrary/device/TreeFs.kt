package org.retrogamelibrary.device

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import androidx.documentfile.provider.DocumentFile
import org.retrogamelibrary.core.Entry
import org.retrogamelibrary.core.Fs
import org.retrogamelibrary.core.parentOf
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/**
 * A folder another app shares through Android's file picker: Dolphin and Eden
 * keep their saves in their own private storage, and share it this way.
 */
class TreeFs(private val context: Context, treeUri: Uri) : Fs {
    private val top = DocumentFile.fromTreeUri(context, treeUri)
        ?: throw IOException("That folder can't be opened")
    private val resolver get() = context.contentResolver

    private fun find(path: String): DocumentFile? {
        var cur: DocumentFile = top
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            cur = cur.findFile(part) ?: return null
        }
        return cur
    }

    private fun dir(path: String): DocumentFile {
        var cur: DocumentFile = top
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            cur = cur.findFile(part)?.takeIf { it.isDirectory }
                ?: cur.createDirectory(part) ?: throw IOException("Can't make $part")
        }
        return cur
    }

    override fun list(path: String): List<Entry> =
        (find(path)?.takeIf { it.isDirectory }?.listFiles() ?: emptyArray())
            .map { Entry(it.name ?: "", it.isDirectory, it.length(), it.lastModified()) }
            .sortedBy { it.name }

    override fun stat(path: String): Entry? =
        find(path)?.let { Entry(it.name ?: "", it.isDirectory, it.length(), it.lastModified()) }

    override fun open(path: String): InputStream {
        val f = find(path) ?: throw FileNotFoundException(path)
        return resolver.openInputStream(f.uri) ?: throw IOException("Can't read $path")
    }

    override fun create(path: String): OutputStream {
        val parent = dir(parentOf(path))
        val name = path.substringAfterLast('/')
        val f = parent.findFile(name) ?: parent.createFile("application/octet-stream", name)
            ?: throw IOException("Can't make $path")
        return resolver.openOutputStream(f.uri, "wt") ?: throw IOException("Can't write $path")
    }

    override fun mkdirs(path: String) {
        dir(path)
    }

    override fun rename(from: String, to: String) {
        val src = find(from) ?: throw FileNotFoundException(from)
        val name = to.substringAfterLast('/')
        if (parentOf(from) == parentOf(to)) {
            find(to)?.delete()
            if (DocumentsContract.renameDocument(resolver, src.uri, name) == null) throw IOException("Can't rename $from")
        } else {
            create(to).use { out -> resolver.openInputStream(src.uri)!!.use { it.copyTo(out) } }
            src.delete()
        }
    }

    override fun delete(path: String) {
        find(path)?.delete()
    }
}
