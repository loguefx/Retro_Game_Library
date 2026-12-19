package org.retrogamelibrary.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.retrogamelibrary.App
import org.retrogamelibrary.core.Emulator
import org.retrogamelibrary.core.Emulators
import org.retrogamelibrary.core.FetchResult
import org.retrogamelibrary.core.Game
import org.retrogamelibrary.core.Library
import org.retrogamelibrary.core.PushResult
import org.retrogamelibrary.core.isDir
import org.retrogamelibrary.core.join
import org.retrogamelibrary.device.Installer
import org.retrogamelibrary.nas.Nas
import org.retrogamelibrary.nas.NasLogin
import org.retrogamelibrary.service.SaveService

sealed class Screen {
    object Setup : Screen()
    object Library : Screen()
    data class GamePage(val id: String) : Screen()
}

/** A save on the NAS, as the game page shows it. */
data class NasSaveInfo(val version: Int, val from: String, val emulator: String, val conflicts: Int)

class Model(application: Application) : AndroidViewModel(application) {
    val app = application as App

    var screen by mutableStateOf<Screen>(if (app.prefs.login == null) Screen.Setup else Screen.Library)
    var message by mutableStateOf<String?>(null)
    var busy by mutableStateOf<String?>(null)

    // Setup
    var storageOk by mutableStateOf(app.device.hasStorageAccess())
    var installed by mutableStateOf(app.device.installed())
    var nasResult by mutableStateOf<Pair<Boolean, String>?>(null)
    var players by mutableStateOf<List<String>>(emptyList())
    val progress = mutableStateMapOf<String, Float>()

    // Library
    var games by mutableStateOf(app.store.library())
    var here by mutableStateOf(app.store.here().keys)
    var onlyHere by mutableStateOf(app.store.here().isNotEmpty())
    var query by mutableStateOf("")
    var scanning by mutableStateOf(false)
    var nasSave by mutableStateOf<NasSaveInfo?>(null)
    var askPlayerFor by mutableStateOf<Game?>(null)

    fun refreshDevice() {
        storageOk = app.device.hasStorageAccess()
        installed = app.device.installed()
        here = app.store.here().keys.filter { id -> app.store.here()[id]?.let(app.store::isHere) == true }.toSet()
        if (storageOk) runCatching { app.device.makeFolders() }
    }

    private fun work(label: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            busy = label
            try {
                block()
            } catch (e: Exception) {
                message = e.message ?: e.toString()
            } finally {
                busy = null
            }
        }
    }

    /** Signed in only when it works: a wrong password is never kept. */
    fun connect(host: String, user: String, password: String, games: String, saves: String) = work("Connecting to your NAS…") {
        val login = NasLogin(host.trim().removePrefix("smb://").removePrefix("\\\\").trim('/', '\\'),
            user.trim(), password, "", games.split(';').map { it.trim().trim('/') }.filter { it.isNotEmpty() },
            saves.split(';').map { it.trim().trim('/') }.filter { it.isNotEmpty() })
        nasResult = withContext(Dispatchers.IO) {
            try {
                if (login.games.isEmpty()) return@withContext false to "Enter the folder with your games, e.g. Games/Game_Roms"
                Nas(login).use { nas ->
                    for (g in login.games) {
                        val p = nas.place(g)
                        if (!p.fs.isDir(p.path)) return@withContext false to "$g isn't a folder on ${login.host}"
                    }
                    val saves = nas.saves().first()
                    saves.fs.mkdirs(saves.path)
                    app.prefs.login = login
                    true to "Connected. Your games and saves are on ${login.host}."
                }
            } catch (e: Exception) {
                false to "Couldn't connect: ${e.message ?: e.javaClass.simpleName}"
            }
        }
        if (nasResult?.first == true) {
            loadPlayers()
            scan()
            SaveService.start(app)
        }
    }

    fun loadPlayers() = viewModelScope.launch {
        players = withContext(Dispatchers.IO) { runCatching { app.sync.players() }.getOrDefault(emptyList()) }
    }

    fun scan() {
        if (scanning) return
        scanning = true
        viewModelScope.launch {
            try {
                val found = withContext(Dispatchers.IO) {
                    val nas = app.nas() ?: return@withContext null
                    nas.games().flatMapIndexed { i, place -> Library.scan(place.fs, place.path, i) }
                }
                if (found != null) {
                    app.store.saveLibrary(found)
                    games = found
                }
            } catch (e: Exception) {
                message = "The NAS isn't reachable: showing the games from last time."
            } finally {
                scanning = false
            }
        }
    }

    fun install(emu: Emulator) = viewModelScope.launch {
        try {
            if (!app.installer.canInstall()) {
                app.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${app.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                message = "Allow Retro Game Library to install apps, then choose Install again."
                return@launch
            }
            progress[emu.key] = 0f
            withContext(Dispatchers.IO) {
                when (val plan = app.installer.plan(emu)) {
                    is Installer.Plan.OpenPage -> withContext(Dispatchers.Main) { app.installer.openPage(plan.url) }
                    is Installer.Plan.Apk -> {
                        val apk = app.installer.download(plan) { done, total ->
                            if (total > 0) progress[emu.key] = done.toFloat() / total
                        }
                        app.installer.install(apk)
                    }
                }
            }
        } catch (e: Exception) {
            message = "${emu.name}: ${e.message}"
        } finally {
            progress.remove(emu.key)
        }
    }

    fun setFolder(emu: Emulator, uri: Uri) {
        app.contentResolver.takePersistableUriPermission(uri,
            Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        app.prefs.setEmulatorFolder(emu.key, "tree:$uri")
        message = "${emu.name}'s saves will be found there."
    }

    fun shown(): List<Game> {
        val q = query.trim().lowercase()
        return games.filter { (!onlyHere || it.id in here) && (q.isEmpty() || q in it.title.lowercase()) }
    }

    fun game(id: String) = games.firstOrNull { it.id == id } ?: app.store.here()[id]

    fun openGame(game: Game) {
        screen = Screen.GamePage(game.id)
        nasSave = null
        val player = app.prefs.player.ifEmpty { app.sync.state().games[game.id]?.owner ?: "" }
        if (player.isEmpty()) return
        viewModelScope.launch {
            nasSave = withContext(Dispatchers.IO) {
                runCatching { app.sync.nasSave(game, player) }.getOrNull()?.let {
                    NasSaveInfo(it.version, it.from, it.emulator, it.conflicts.size)
                }
            }
        }
    }

    fun download(game: Game) = viewModelScope.launch {
        progress[game.id] = 0f
        try {
            withContext(Dispatchers.IO) {
                val nas = app.nas() ?: throw java.io.IOException("Set up your NAS first")
                app.store.download(nas.games()[game.root], game) { done, total ->
                    if (total > 0) progress[game.id] = done.toFloat() / total
                }
            }
            refreshDevice()
        } catch (e: Exception) {
            message = "${game.title}: ${e.message}"
        } finally {
            progress.remove(game.id)
        }
    }

    fun remove(game: Game) {
        app.store.remove(game)
        refreshDevice()
        message = "${game.title} is off this device. Your saves are on the NAS."
    }

    fun emulatorFor(game: Game): Emulator? = Emulators.pick(game.system, nasSave?.emulator, installed)

    /** Play: whose save, the newest of it from the NAS, then the emulator. */
    fun play(game: Game, chosen: String? = null) {
        val player = chosen ?: app.prefs.player
        if (player.isEmpty()) {
            loadPlayers()
            askPlayerFor = game
            return
        }
        askPlayerFor = null
        val emu = emulatorFor(game) ?: run {
            message = "No emulator for ${org.retrogamelibrary.core.Systems.name(game.system)} on this device yet: install one in Setup."
            return
        }
        work("Getting $player's newest save…") {
            val r = withContext(Dispatchers.IO) { app.sync.beforePlay(game, player, emu.key) }
            when (r) {
                is FetchResult.Fetched -> message = "$player's save from ${r.from} is ready."
                is FetchResult.SentFirst -> if (r.push is PushResult.Conflict)
                    message = "This device's save and the NAS's both changed: both kept."
                else -> Unit
            }
            SaveService.start(app)
            app.launcher.start(emu, game.system, app.store.launchPath(game))
        }
    }

    fun romsFolderOf(game: Game) = join("Emulation/roms", game.system)
}
