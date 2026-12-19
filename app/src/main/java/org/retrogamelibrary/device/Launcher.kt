package org.retrogamelibrary.device

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import org.retrogamelibrary.core.Emulator
import org.retrogamelibrary.core.Launch
import java.io.File
import java.io.IOException

/** Starts a game on this device in its emulator. */
class Launcher(private val context: Context, private val device: Device) {
    private fun share(file: File, pkg: String): Uri {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
        context.grantUriPermission(pkg, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        return uri
    }

    fun intent(emu: Emulator, system: String, path: String): Intent {
        val pkg = device.packageOf(emu) ?: throw IOException("${emu.name} isn't installed")
        val file = File(device.top, path)
        val flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK or
            Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
        return when (val l = emu.launch) {
            is Launch.RetroArch -> Intent(Intent.ACTION_MAIN).apply {
                component = ComponentName(pkg, "com.retroarch.browser.retroactivity.RetroActivityFuture")
                putExtra("ROM", file.path)
                putExtra("LIBRETRO", l.cores[system] ?: throw IOException("No RetroArch core is set for this console"))
                putExtra("CONFIGFILE", RetroArchConfig.prepare(device).path)
                putExtra("IME", "com.android.inputmethod.latin/.LatinIME")
                putExtra("DATADIR", "/data/data/$pkg")
                putExtra("SDCARD", device.top.path)
                addFlags(flags)
            }
            is Launch.PathExtra -> Intent(Intent.ACTION_MAIN).apply {
                component = ComponentName(pkg, l.activity)
                putExtra(l.extra, share(file, pkg).toString())
                addFlags(flags)
            }
            is Launch.View -> Intent(Intent.ACTION_VIEW).apply {
                if (l.activity != null) component = ComponentName(pkg, l.activity) else setPackage(pkg)
                setDataAndType(share(file, pkg), "application/octet-stream")
                addFlags(flags)
            }
            is Launch.ActionExtra -> Intent(l.action).apply {
                component = ComponentName(pkg, l.activity)
                putExtra(l.extra, share(file, pkg).toString())
                addFlags(flags)
            }
        }
    }

    fun start(emu: Emulator, system: String, path: String) = context.startActivity(intent(emu, system, path))
}

/**
 * RetroArch's settings file for games started from here, in shared storage
 * (RetroArch's own is in private storage, which no other app may write). Only
 * the folders are set; RetroArch fills in and keeps everything else in it.
 */
object RetroArchConfig {
    fun prepare(device: Device): File {
        val file = File(device.top, "Emulation/config/retroarch/retroarch.cfg")
        file.parentFile?.mkdirs()
        val want = linkedMapOf(
            "savefile_directory" to File(device.top, "Emulation/saves/retroarch/saves").path,
            "savestate_directory" to File(device.top, "Emulation/saves/retroarch/states").path,
            "system_directory" to File(device.top, "Emulation/bios").path,
            // Flat folders, as EmuDeck sets RetroArch up on a PC: the same key on every device.
            "savefiles_in_content_dir" to "false", "savestates_in_content_dir" to "false",
            "sort_savefiles_enable" to "false", "sort_savestates_enable" to "false",
            "sort_savefiles_by_content_enable" to "false", "sort_savestates_by_content_enable" to "false",
        )
        val lines = if (file.exists()) file.readLines().toMutableList() else mutableListOf()
        for ((k, v) in want) {
            val line = "$k = \"$v\""
            val i = lines.indexOfFirst { Regex("^\\s*${Regex.escape(k)}\\s*=").containsMatchIn(it) }
            if (i >= 0) lines[i] = line else lines += line
        }
        val tmp = File(file.path + ".rgl-new")
        tmp.writeText(lines.joinToString("\n") + "\n")
        if (!tmp.renameTo(file)) throw IOException("Couldn't write RetroArch's settings")
        return file
    }
}
