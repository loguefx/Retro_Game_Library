package org.retrogamelibrary

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import org.retrogamelibrary.core.DeviceState
import org.retrogamelibrary.core.FileFs
import org.retrogamelibrary.core.FetchResult
import org.retrogamelibrary.core.Game
import org.retrogamelibrary.core.Memory
import org.retrogamelibrary.core.PushResult
import org.retrogamelibrary.core.SaveEngine
import org.retrogamelibrary.core.writeTextSafely
import org.retrogamelibrary.device.Device
import org.retrogamelibrary.device.GameStore
import org.retrogamelibrary.device.Installer
import org.retrogamelibrary.device.Launcher
import org.retrogamelibrary.device.Prefs
import org.retrogamelibrary.nas.Nas
import org.retrogamelibrary.nas.NasLogin
import java.io.File
import java.io.IOException

class App : Application() {
    lateinit var prefs: Prefs
    lateinit var device: Device
    lateinit var store: GameStore
    lateinit var installer: Installer
    lateinit var launcher: Launcher
    lateinit var sync: Sync

    private var nas: Nas? = null
    private var nasFor: NasLogin? = null

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        device = Device(this, prefs)
        store = GameStore(this, device)
        installer = Installer(this)
        launcher = Launcher(this, device)
        sync = Sync(this)
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(SAVES_CHANNEL, "Saves", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Sending saves to your NAS"
                setShowBadge(false)
            })
    }

    /** The NAS for the saved login; null until it's set up. */
    @Synchronized
    fun nas(): Nas? {
        val login = prefs.login ?: return null
        if (login != nasFor) {
            nas?.close()
            nas = Nas(login)
            nasFor = login
        }
        return nas
    }

    companion object {
        const val SAVES_CHANNEL = "saves"
    }
}

/**
 * Every save operation goes through here, one at a time (as Cachy Console's
 * push lock): the app, the background service and a fetch never write a save
 * at once.
 */
class Sync(private val app: App) {
    private val lock = Any()
    private val stateFile get() = File(app.filesDir, "device-state.json")

    fun state(): DeviceState = synchronized(lock) {
        SaveEngine.load(runCatching { stateFile.readText() }.getOrNull())
    }

    private fun <T> withEngine(block: (SaveEngine) -> T): T = synchronized(lock) {
        val nas = app.nas() ?: throw IOException("Set up your NAS first")
        val state = SaveEngine.load(runCatching { stateFile.readText() }.getOrNull())
        val engine = SaveEngine(nas.saves(), state, app.prefs.deviceName, app.device.setAside)
        try {
            block(engine)
        } finally {
            FileFs(app.filesDir).writeTextSafely("device-state.json", SaveEngine.dump(state))
        }
    }

    private fun edit(gameId: String, f: (Memory) -> Memory) = synchronized(lock) {
        val state = SaveEngine.load(runCatching { stateFile.readText() }.getOrNull())
        state.games[gameId] = f(state.games[gameId] ?: Memory())
        FileFs(app.filesDir).writeTextSafely("device-state.json", SaveEngine.dump(state))
    }

    fun players(): List<String> = withEngine { it.players() }

    /** The player's save on the NAS for a game, for the game page. */
    fun nasSave(game: Game, player: String) = withEngine { it.readSave(player, game) }

    /** Before playing: the player's newest save, onto this device. */
    fun beforePlay(game: Game, player: String, emuKey: String): FetchResult {
        val emu = org.retrogamelibrary.core.Emulators.byKey(emuKey) ?: return FetchResult.UpToDate
        val labels = app.device.labels(emu)
        val mem = state().games[game.id]
        if (mem != null && mem.owner.isNotEmpty() && (mem.owner != player || mem.emulator != emuKey)) {
            withEngine { it.handOver(game, mem.emulator.ifEmpty { emuKey }, labels) }
        }
        edit(game.id) { m ->
            if (m.owner == player && m.emulator == emuKey) m
            else m.copy(owner = player, emulator = emuKey, system = game.system, stem = game.stem,
                title = game.title, syncedVersion = null, syncedHash = null, files = emptyList())
        }
        app.prefs.setLastLaunched(emuKey, game.id)
        return try {
            withEngine { it.fetch(game, player, emuKey, labels) }
        } catch (e: IOException) {
            FetchResult.UpToDate        // away from home: plays the save on this device
        }
    }

    /** A save that settled: sent now, or kept waiting when the NAS is away. */
    fun push(game: Game, keys: Collection<String>): PushResult? {
        val mem = state().games[game.id] ?: return null
        val emu = org.retrogamelibrary.core.Emulators.byKey(mem.emulator) ?: return null
        val all = (mem.files + keys).distinct()
        return try {
            withEngine { it.push(game, mem.owner, mem.emulator, app.device.labels(emu), all) }
        } catch (e: IOException) {
            edit(game.id) { it.copy(pending = true, files = all) }
            null
        }
    }

    fun fetch(game: Game): FetchResult? {
        val mem = state().games[game.id] ?: return null
        if (mem.owner.isEmpty() || mem.syncedVersion == null) return null
        val emu = org.retrogamelibrary.core.Emulators.byKey(mem.emulator) ?: return null
        return withEngine { it.fetch(game, mem.owner, mem.emulator, app.device.labels(emu)) }
    }
}
