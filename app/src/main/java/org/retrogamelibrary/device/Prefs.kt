package org.retrogamelibrary.device

import android.content.Context
import android.content.SharedPreferences
import android.os.Build
import android.provider.Settings
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.retrogamelibrary.nas.NasLogin

/**
 * This device's settings. The NAS login is kept encrypted with a key held by
 * Android's keystore; nothing of it is ever written in plain text.
 */
class Prefs(private val context: Context) {
    private val plain: SharedPreferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private val secret: SharedPreferences by lazy {
        EncryptedSharedPreferences.create(context, "nas-login",
            MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM)
    }

    private fun list(s: String) = s.split(';').map { it.trim().trim('/') }.filter { it.isNotEmpty() }

    var login: NasLogin?
        get() {
            val host = secret.getString("host", "") ?: ""
            if (host.isEmpty()) return null
            return NasLogin(host, secret.getString("user", "") ?: "", secret.getString("password", "") ?: "",
                secret.getString("domain", "") ?: "", list(secret.getString("games", "") ?: ""),
                list(secret.getString("saves", "") ?: ""))
        }
        set(v) {
            secret.edit().apply {
                if (v == null) clear() else {
                    putString("host", v.host); putString("user", v.user); putString("password", v.password)
                    putString("domain", v.domain); putString("games", v.games.joinToString(";"))
                    putString("saves", v.saves.joinToString(";"))
                }
            }.apply()
        }

    /** Who plays on this device: their saves are used without asking. Empty: ask each time. */
    var player: String
        get() = plain.getString("player", "") ?: ""
        set(v) = plain.edit().putString("player", v).apply()

    /** How this device is named in a save's history ("Ayn Thor"). */
    var deviceName: String
        get() = plain.getString("device_name", null)?.takeIf { it.isNotBlank() } ?: defaultName()
        set(v) = plain.edit().putString("device_name", v.trim()).apply()

    private fun defaultName(): String =
        Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)?.takeIf { it.isNotBlank() }
            ?: "${Build.MANUFACTURER.replaceFirstChar { it.uppercase() }} ${Build.MODEL}".trim()

    /** Saves go up as soon as they're made (the background service). */
    var saveWatch: Boolean
        get() = plain.getBoolean("save_watch", true)
        set(v) = plain.edit().putBoolean("save_watch", v).apply()

    /**
     * Where an emulator's own folder is, for emulators that keep their saves in
     * one folder: a path under shared storage, or "tree:<uri>" for a folder
     * shared through Android's file picker (Dolphin, Eden).
     */
    fun emulatorFolder(key: String): String? = plain.getString("folder_$key", null)
    fun setEmulatorFolder(key: String, value: String?) =
        plain.edit().apply { if (value == null) remove("folder_$key") else putString("folder_$key", value) }.apply()

    /** The game each emulator last started from here: its new save files are that game's. */
    fun lastLaunched(emuKey: String): String? = plain.getString("launched_$emuKey", null)
    fun setLastLaunched(emuKey: String, gameId: String) = plain.edit().putString("launched_$emuKey", gameId).apply()
}
