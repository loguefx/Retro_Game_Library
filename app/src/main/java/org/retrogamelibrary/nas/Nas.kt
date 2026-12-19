package org.retrogamelibrary.nas

import com.hierynomus.msdtyp.AccessMask
import com.hierynomus.msfscc.FileAttributes
import com.hierynomus.mserref.NtStatus
import com.hierynomus.mssmb2.SMB2CreateDisposition
import com.hierynomus.mssmb2.SMB2ShareAccess
import com.hierynomus.mssmb2.SMBApiException
import com.hierynomus.security.bc.BCSecurityProvider
import com.hierynomus.smbj.SMBClient
import com.hierynomus.smbj.SmbConfig
import com.hierynomus.smbj.auth.AuthenticationContext
import com.hierynomus.smbj.connection.Connection
import com.hierynomus.smbj.session.Session
import com.hierynomus.smbj.share.DiskShare
import org.retrogamelibrary.core.Entry
import org.retrogamelibrary.core.Fs
import org.retrogamelibrary.core.Place
import org.retrogamelibrary.core.join
import org.retrogamelibrary.core.parentOf
import java.io.FilterInputStream
import java.io.FilterOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.util.EnumSet
import java.util.concurrent.TimeUnit

/** How to reach the NAS. Folders are "Share/path/inside", several allowed. */
data class NasLogin(
    val host: String,
    val user: String,
    val password: String,
    val domain: String = "",
    val games: List<String>,
    val saves: List<String>,
) {
    /** Saves default to <first games folder>/saves, as in Cachy Console. */
    val savesFolders get() = saves.ifEmpty { games.take(1).map { join(it, "saves") } }
}

/**
 * The NAS over SMB (Windows file sharing), the same shares Cachy Console
 * mounts. One connection; a share is opened the first time it's used and
 * everything reconnects after the network drops.
 */
class Nas(private val login: NasLogin) : AutoCloseable {
    private val client = SMBClient(SmbConfig.builder()
        .withSecurityProvider(BCSecurityProvider())
        .withTimeout(20, TimeUnit.SECONDS)
        .withSoTimeout(30, TimeUnit.SECONDS)
        .withMultiProtocolNegotiate(true)
        .build())
    private var connection: Connection? = null
    private var session: Session? = null
    private val shares = HashMap<String, DiskShare>()

    @Synchronized
    fun share(name: String): DiskShare {
        shares[name]?.takeIf { it.isConnected }?.let { return it }
        val s = session?.takeIf { connection?.isConnected == true } ?: run {
            runCatching { connection?.close() }
            shares.clear()
            // "nas" or "nas:1445" (a share on another port).
            val host = login.host.substringBefore(':')
            val port = login.host.substringAfter(':', "").toIntOrNull()
            val c = if (port != null) client.connect(host, port) else client.connect(host)
            connection = c
            c.authenticate(AuthenticationContext(login.user, login.password.toCharArray(), login.domain))
                .also { session = it }
        }
        return (s.connectShare(name) as? DiskShare ?: throw IOException("$name is not a folder share"))
            .also { shares[name] = it }
    }

    /** "Share/a/b" -> where that is. */
    fun place(folder: String): Place {
        val clean = join(folder)
        val share = clean.substringBefore('/')
        return Place(ShareFs(this, share), clean.substringAfter('/', ""))
    }

    fun games() = login.games.map(::place)
    fun saves() = login.savesFolders.map(::place)

    override fun close() {
        runCatching { connection?.close() }
        runCatching { client.close() }
    }
}

/** One share as a tree of files. */
class ShareFs(private val nas: Nas, private val shareName: String) : Fs {
    private val share get() = nas.share(shareName)
    private fun p(path: String) = path.replace('/', '\\')

    private fun <T> io(block: () -> T): T = try {
        block()
    } catch (e: SMBApiException) {
        throw IOException(e.message, e)
    } catch (e: com.hierynomus.protocol.transport.TransportException) {
        throw IOException(e.message, e)
    }

    private fun missing(e: SMBApiException) = e.status in setOf(NtStatus.STATUS_OBJECT_NAME_NOT_FOUND,
        NtStatus.STATUS_OBJECT_PATH_NOT_FOUND, NtStatus.STATUS_NO_SUCH_FILE, NtStatus.STATUS_NOT_FOUND)

    override fun list(path: String): List<Entry> = try {
        share.list(p(path)).filter { it.fileName != "." && it.fileName != ".." }.map {
            Entry(it.fileName, it.fileAttributes and FileAttributes.FILE_ATTRIBUTE_DIRECTORY.value != 0L,
                it.endOfFile, it.lastWriteTime.toEpochMillis())
        }.sortedBy { it.name }
    } catch (e: SMBApiException) {
        if (missing(e)) emptyList() else throw IOException(e.message, e)
    }

    override fun stat(path: String): Entry? = try {
        val info = share.getFileInformation(p(path))
        Entry(path.substringAfterLast('/'), info.standardInformation.isDirectory,
            info.standardInformation.endOfFile, info.basicInformation.lastWriteTime.toEpochMillis())
    } catch (e: SMBApiException) {
        if (missing(e)) null else throw IOException(e.message, e)
    }

    override fun open(path: String): InputStream = io {
        val f = share.openFile(p(path), EnumSet.of(AccessMask.GENERIC_READ), null,
            SMB2ShareAccess.ALL, SMB2CreateDisposition.FILE_OPEN, null)
        object : FilterInputStream(f.inputStream) {
            override fun close() {
                try { super.close() } finally { f.close() }
            }
        }
    }

    override fun create(path: String): OutputStream = io {
        parentOf(path).takeIf { it.isNotEmpty() }?.let(::mkdirs)
        val f = share.openFile(p(path), EnumSet.of(AccessMask.GENERIC_WRITE), null,
            SMB2ShareAccess.ALL, SMB2CreateDisposition.FILE_OVERWRITE_IF, null)
        object : FilterOutputStream(f.outputStream) {
            override fun write(b: ByteArray, off: Int, len: Int) = out.write(b, off, len)
            override fun close() {
                try { super.close() } finally { f.close() }
            }
        }
    }

    override fun mkdirs(path: String) = io {
        var cur = ""
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            cur = join(cur, part)
            if (!share.folderExists(p(cur))) share.mkdir(p(cur))
        }
    }

    override fun rename(from: String, to: String) = io {
        parentOf(to).takeIf { it.isNotEmpty() }?.let(::mkdirs)
        val entry = share.open(p(from), EnumSet.of(AccessMask.DELETE, AccessMask.GENERIC_READ), null,
            SMB2ShareAccess.ALL, SMB2CreateDisposition.FILE_OPEN, null)
        entry.use { it.rename(p(to), true) }
    }

    override fun delete(path: String) = io {
        val st = stat(path) ?: return@io
        if (st.isDir) share.rmdir(p(path), false) else share.rm(p(path))
    }
}
