package org.retrogamelibrary.device

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.retrogamelibrary.core.Emulator
import org.retrogamelibrary.core.Source
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Installs emulators from their own official release pages. Android shows its
 * own "Install?" screen for each one: an app can never install another
 * silently. Emulators only on a website or the Play Store are opened there.
 */
class Installer(private val context: Context) {
    companion object {
        /** "1.22.2" after "1.9.9". */
        val versionOrder = Comparator<String> { a, b ->
            val x = a.split('.').map { it.toIntOrNull() ?: 0 }
            val y = b.split('.').map { it.toIntOrNull() ?: 0 }
            for (i in 0 until maxOf(x.size, y.size)) {
                val c = x.getOrElse(i) { 0 }.compareTo(y.getOrElse(i) { 0 })
                if (c != 0) return@Comparator c
            }
            0
        }
    }

    sealed class Plan {
        data class Apk(val url: String, val name: String) : Plan()
        data class OpenPage(val url: String) : Plan()
    }

    private fun get(url: String): String {
        val c = URL(url).openConnection() as HttpURLConnection
        c.setRequestProperty("User-Agent", "RetroGameLibrary/0.1")
        c.setRequestProperty("Accept", "application/json, text/html")
        c.connectTimeout = 15_000
        c.readTimeout = 30_000
        try {
            if (c.responseCode !in 200..299) throw IOException("$url: ${c.responseCode}")
            return c.inputStream.bufferedReader().readText()
        } finally {
            c.disconnect()
        }
    }

    private fun newestAsset(api: String, pattern: Regex): Plan {
        val rel = Json.parseToJsonElement(get(api)).jsonObject
        val asset = rel["assets"]?.jsonArray?.map { it.jsonObject }?.firstOrNull {
            pattern.containsMatchIn(it["name"]?.jsonPrimitive?.contentOrNull ?: "")
        } ?: throw IOException("The newest release has no Android download for this device")
        return Plan.Apk(asset["browser_download_url"]!!.jsonPrimitive.content, asset["name"]!!.jsonPrimitive.content)
    }

    /** Where this emulator's newest installer is. Network: call off the main thread. */
    fun plan(emu: Emulator): Plan = when (val s = emu.source) {
        is Source.GitHub -> newestAsset("https://api.github.com/repos/${s.repo}/releases/latest", s.asset(Build.VERSION.SDK_INT))
        is Source.Forgejo -> newestAsset("${s.api}/releases/latest", s.asset(Build.VERSION.SDK_INT))
        is Source.Libretro -> {
            val index = get("https://buildbot.libretro.com/stable/")
            val newest = Regex("href=\"/stable/([0-9.]+)/\"").findAll(index).map { it.groupValues[1] }
                .maxWithOrNull(versionOrder)
                ?: throw IOException("libretro's download page has changed")
            Plan.Apk("https://buildbot.libretro.com/stable/$newest/android/RetroArch.apk", "RetroArch-$newest.apk")
        }
        is Source.Page -> Plan.OpenPage(emu.playStore?.let { "market://details?id=$it" } ?: s.url)
    }

    fun download(plan: Plan.Apk, progress: (Long, Long) -> Unit): File {
        val dir = File(context.cacheDir, "apks").apply { mkdirs() }
        val out = File(dir, plan.name)
        val part = File(dir, plan.name + ".part")
        var url = URL(plan.url)
        var c: HttpURLConnection
        var hops = 0
        while (true) {
            c = url.openConnection() as HttpURLConnection
            c.instanceFollowRedirects = false
            c.setRequestProperty("User-Agent", "RetroGameLibrary/0.1")
            c.connectTimeout = 15_000
            c.readTimeout = 60_000
            if (c.responseCode in 300..399 && hops++ < 8) {
                url = URL(url, c.getHeaderField("Location"))
                c.disconnect()
                continue
            }
            break
        }
        try {
            if (c.responseCode !in 200..299) throw IOException("Download failed: ${c.responseCode}")
            val total = c.contentLengthLong
            c.inputStream.use { input ->
                part.outputStream().use { o ->
                    val buf = ByteArray(1 shl 16)
                    var done = 0L
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        o.write(buf, 0, n)
                        done += n
                        progress(done, total)
                    }
                }
            }
        } finally {
            c.disconnect()
        }
        if (!part.renameTo(out)) throw IOException("Couldn't keep the download")
        return out
    }

    /** Hands the APK to Android, which asks the person to confirm. */
    fun install(apk: File) {
        val pi = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        val id = pi.createSession(params)
        pi.openSession(id).use { session ->
            apk.inputStream().use { input ->
                session.openWrite("base.apk", 0, apk.length()).use { out ->
                    input.copyTo(out)
                    session.fsync(out)
                }
            }
            val intent = Intent(context, InstallReceiver::class.java)
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            session.commit(PendingIntent.getBroadcast(context, id, intent, flags).intentSender)
        }
    }

    fun canInstall(): Boolean = context.packageManager.canRequestPackageInstalls()

    fun openPage(url: String) {
        val i = Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(i)
        } catch (e: android.content.ActivityNotFoundException) {
            // No Play Store (many handhelds): the project's own page instead.
            if (url.startsWith("market://")) context.startActivity(Intent(Intent.ACTION_VIEW,
                Uri.parse("https://play.google.com/store/apps/details?" + url.substringAfter("?")))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}

/** Android's answer to an install: its confirmation screen, shown when it asks for one. */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33)
                    intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                confirm?.let { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            else -> Unit
        }
    }
}
