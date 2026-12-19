package org.retrogamelibrary.service

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.retrogamelibrary.App
import org.retrogamelibrary.R
import org.retrogamelibrary.core.Emulators
import org.retrogamelibrary.core.Game
import org.retrogamelibrary.core.PushResult
import org.retrogamelibrary.core.SaveEngine
import org.retrogamelibrary.core.SaveWatcher
import org.retrogamelibrary.core.join
import org.retrogamelibrary.ui.MainActivity

/**
 * Saves go up as soon as they're made: every 10 seconds the emulators' save
 * folders are looked at, and a save that hasn't changed for 30 seconds is sent
 * to the NAS (rule 5), however the game was started. A save made away from
 * home waits and goes when the NAS is back. Every 15 minutes, games whose
 * emulator has been quiet get their player's newer save from the NAS.
 */
class SaveService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val watchers = HashMap<String, SaveWatcher>()
    private val lastChange = HashMap<String, Long>()
    private var status = "Watching for new saves"
    private var running = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val app = application as App
        if (!app.prefs.saveWatch) {
            stopSelf()
            return START_NOT_STICKY
        }
        show()
        if (!running) {
            running = true
            scope.launch { loop(app) }
        }
        return START_STICKY
    }

    private fun show() {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, App.SAVES_CHANNEL)
            .setSmallIcon(R.drawable.ic_launcher)
            .setContentTitle("Saves go to your NAS")
            .setContentText(status)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(1, n)
    }

    private fun say(text: String) {
        status = text
        show()
    }

    private suspend fun loop(app: App) {
        var lastFetch = 0L
        var lastRetry = 0L
        for (emu in Emulators.all) watchers[emu.key] = SaveWatcher(30_000)
        while (scope.isActive && app.prefs.saveWatch) {
            val now = System.currentTimeMillis()
            runCatching { tick(app, now) }
            if (now - lastRetry > 60_000) {
                lastRetry = now
                runCatching { retryPending(app) }
            }
            if (now - lastFetch > 15 * 60_000) {
                lastFetch = now
                runCatching { fetchAhead(app, now) }
            }
            delay(10_000)
        }
        stopSelf()
    }

    private fun games(app: App): Map<String, Game> = app.store.here() + app.store.library().associateBy { it.id }
        .filterKeys { it !in app.store.here() }

    private fun tick(app: App, now: Long) {
        val installed = app.device.installed()
        val state = app.sync.state()
        val known = games(app)
        for (emu in Emulators.all) {
            if (emu.key !in installed) continue
            val seen = HashMap<String, Pair<Long, Long>>()
            for ((label, place) in app.device.labels(emu)) {
                walkStat(place.fs, place.path) { rel, size, mod ->
                    if (!rel.endsWith(".rgl-new") && !rel.endsWith(".cc-new")) seen["$label/$rel"] = size to mod
                }
            }
            val settled = watchers.getValue(emu.key).tick(seen, now)
            if (settled.isNotEmpty()) lastChange[emu.key] = now
            if (settled.isEmpty()) continue
            val mine = state.games.filter { it.value.emulator == emu.key && it.value.owner.isNotEmpty() }
            val left = settled.toMutableSet()
            val byGame = HashMap<String, Set<String>>()
            for ((id, mem) in mine) {
                val game = known[id] ?: continue
                val keys = SaveEngine.filesOf(game, mem, settled)
                if (keys.isNotEmpty()) {
                    byGame[id] = keys
                    left -= keys
                }
            }
            // New files no game has had (a first save, a GameCube card file):
            // the game this emulator last started from here.
            if (left.isNotEmpty()) app.prefs.lastLaunched(emu.key)?.takeIf { it in mine }?.let {
                byGame[it] = (byGame[it] ?: emptySet()) + left
            }
            for ((id, keys) in byGame) {
                val game = known[id] ?: continue
                when (val r = app.sync.push(game, keys)) {
                    is PushResult.Sent -> say("${game.title}: saved to the NAS")
                    is PushResult.Conflict -> say("${game.title}: also changed on ${r.otherDevice}; both kept")
                    PushResult.Same -> Unit
                    null -> say("${game.title}: waiting for the NAS")
                }
            }
        }
    }

    private fun retryPending(app: App) {
        val known = games(app)
        for ((id, mem) in app.sync.state().games) {
            if (!mem.pending) continue
            val game = known[id] ?: continue
            if (app.sync.push(game, mem.files) is PushResult.Sent) say("${game.title}: saved to the NAS")
        }
    }

    private fun fetchAhead(app: App, now: Long) {
        val known = games(app)
        for ((id, mem) in app.sync.state().games) {
            if (mem.pending || mem.syncedVersion == null) continue
            // An emulator that wrote saves in the last 10 minutes may still be open.
            if (now - (lastChange[mem.emulator] ?: 0L) < 10 * 60_000) continue
            val game = known[id] ?: continue
            runCatching { app.sync.fetch(game) }
        }
    }

    private fun walkStat(fs: org.retrogamelibrary.core.Fs, top: String, f: (String, Long, Long) -> Unit) {
        fun go(rel: String, depth: Int) {
            if (depth > 12) return
            for (e in fs.list(join(top, rel))) {
                val r = join(rel, e.name)
                if (e.isDir) go(r, depth + 1) else f(r, e.size, e.modified)
            }
        }
        go("", 0)
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        fun start(context: Context) {
            val app = context.applicationContext as App
            if (!app.prefs.saveWatch || app.prefs.login == null) return
            context.startForegroundService(Intent(context, SaveService::class.java))
        }
    }
}

/** The save service again after the device restarts or the app updates. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        runCatching { SaveService.start(context) }
    }
}
