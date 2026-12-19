package org.retrogamelibrary.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.util.Date

/**
 * Two devices and one NAS, all plain folders: a save goes up, comes down on
 * the other device, and a save made on an older version is kept, not lost.
 */
class SaveEngineTest {
    private val game = Game(NasFormat.gameId("snes/Super Metroid (USA).sfc"), "snes", "Super Metroid (USA)",
        "Super Metroid", "snes/Super Metroid (USA).sfc", false, listOf("Super Metroid (USA).sfc"),
        "Super Metroid (USA).sfc", 10)
    private var clock = 1_766_140_000_000L

    private inner class Device(val name: String, top: File, nas: Place) {
        val fs = FileFs(File(top, name).apply { mkdirs() })
        val state = DeviceState()
        val engine = SaveEngine(listOf(nas), state, name, Place(fs, "Emulation/.set-aside")) { Date(clock) }
        val labels = mapOf("saves" to Place(fs, "Emulation/saves/retroarch/saves"),
            "states" to Place(fs, "Emulation/saves/retroarch/states"))
        fun write(text: String) = fs.writeBytes("Emulation/saves/retroarch/saves/Super Metroid (USA).srm", text.toByteArray())
        fun read() = fs.readText("Emulation/saves/retroarch/saves/Super Metroid (USA).srm")
        fun push() = engine.push(game, "Alex", "retroarch", labels, listOf("saves/Super Metroid (USA).srm"))
        fun fetch() = engine.fetch(game, "Alex", "retroarch", labels)
    }

    @Test fun twoDevicesOneNas() {
        val top = Files.createTempDirectory("rgl-saves").toFile()
        val nasFs = FileFs(File(top, "nas").apply { mkdirs() })
        File(top, "nas/saves/Super Nintendo").mkdirs()          // an existing console folder, other name
        val nas = Place(nasFs, "saves")
        val thor = Device("Ayn Thor", top, nas)
        val phone = Device("Phone", top, nas)

        thor.write("brinstar")
        assertEquals(PushResult.Sent(1, 1), thor.push())
        val dir = "saves/Super Nintendo/Super Metroid (USA)/Alex"
        assertTrue("existing console folder used", nasFs.isFile("$dir/save.json"))
        assertEquals("brinstar", nasFs.readText("$dir/retroarch/saves/Super Metroid (USA).srm"))
        assertEquals(PushResult.Same, thor.push())

        val got = phone.fetch()
        assertTrue(got is FetchResult.Fetched)
        assertEquals("brinstar", phone.read())
        assertEquals(FetchResult.UpToDate, phone.fetch())

        clock += 60_000
        phone.write("norfair")
        assertEquals(PushResult.Sent(2, 1), phone.push())
        assertTrue("the replaced save is in history", nasFs.walk("$dir/history").any { it.endsWith(".srm") })

        // The Thor played offline from version 1 meanwhile: kept beside, not over.
        clock += 60_000
        thor.write("maridia")
        val c = thor.push()
        assertTrue(c is PushResult.Conflict)
        assertEquals("norfair", nasFs.readText("$dir/retroarch/saves/Super Metroid (USA).srm"))
        val rec = Json.parseToJsonElement(nasFs.readText("$dir/save.json")).jsonObject
        assertEquals("1 conflict listed", 1, rec.getValue("conflicts").toString().count { it == ',' } + 1)
        assertTrue(nasFs.walk("$dir/conflicts").any { it.endsWith("Super Metroid (USA).srm") })

        // The phone's newer save, onto the Thor once its own is safe: set aside first.
        val thor2 = Device("Ayn Thor", top, nas)
        thor2.state.games[game.id] = thor.state.games.getValue(game.id).copy(syncedHash = null)
        val f = thor2.fetch()
        assertTrue(f is FetchResult.Fetched)
        assertEquals("norfair", thor2.read())
        assertTrue(thor2.fs.walk("Emulation/.set-aside").any { it.endsWith(".srm") })

        // Leave a copy for Cachy Console's own check (tests/check-with-cachy-console.py).
        System.getProperty("rgl.out")?.let { out ->
            val o = File(out).apply { deleteRecursively(); mkdirs() }
            File(top, "nas").copyRecursively(o, overwrite = true)
        }
        top.deleteRecursively()
    }

    @Test fun changedHereIsSentBeforeFetching() {
        val top = Files.createTempDirectory("rgl-saves2").toFile()
        val nas = Place(FileFs(File(top, "nas").apply { mkdirs() }), "saves")
        val a = Device("A", top, nas)
        val b = Device("B", top, nas)
        a.write("one"); a.push()
        b.fetch()
        clock += 1000
        a.write("two"); a.push()                // NAS is at 2
        b.write("b-offline")                    // B changed its copy of 1
        val r = b.fetch()
        assertTrue(r is FetchResult.SentFirst && r.push is PushResult.Conflict)
        assertEquals("B's own save is still there", "b-offline", b.read())
        top.deleteRecursively()
    }

    @Test fun watcherWaitsForTheSaveToSettle() {
        val w = SaveWatcher(30_000)
        assertEquals(emptySet<String>(), w.tick(mapOf("saves/a.srm" to (1L to 1L)), 0))
        assertEquals(emptySet<String>(), w.tick(mapOf("saves/a.srm" to (2L to 2L)), 10_000))
        assertEquals(emptySet<String>(), w.tick(mapOf("saves/a.srm" to (2L to 2L)), 30_000))
        assertEquals(setOf("saves/a.srm"), w.tick(mapOf("saves/a.srm" to (2L to 2L)), 41_000))
        assertEquals(emptySet<String>(), w.tick(mapOf("saves/a.srm" to (2L to 2L)), 80_000))
    }

    @Test fun pickKeepsTheSavesEmulator() {
        assertEquals("duckstation", Emulators.pick("psx", null, setOf("retroarch", "duckstation"))?.key)
        assertEquals("retroarch", Emulators.pick("psx", "retroarch", setOf("retroarch", "duckstation"))?.key)
        assertEquals("retroarch", Emulators.pick("psx", "duckstation", setOf("retroarch"))?.key)
    }
}

class HandOverTest {
    @Test fun anotherPlayerNeverGetsTheLastPlayersSave() {
        val top = Files.createTempDirectory("rgl-hand").toFile()
        val nasFs = FileFs(File(top, "nas").apply { mkdirs() })
        val dev = FileFs(File(top, "dev").apply { mkdirs() })
        val game = Game("g1", "gba", "Minish Cap", "Minish Cap", "gba/Minish Cap.gba", false,
            listOf("Minish Cap.gba"), "Minish Cap.gba", 1)
        val state = DeviceState()
        val e = SaveEngine(listOf(Place(nasFs, "saves")), state, "Thor", Place(dev, "aside"))
        val labels = mapOf("saves" to Place(dev, "s"), "states" to Place(dev, "t"))
        dev.writeBytes("s/Minish Cap.srm", "alex-progress".toByteArray())
        e.push(game, "Alex", "retroarch", labels, listOf("saves/Minish Cap.srm"))
        dev.writeBytes("s/Minish Cap.srm", "alex-more".toByteArray())     // not sent yet
        e.handOver(game, "retroarch", labels)
        assertEquals("Alex's newest save went up first", "alex-more",
            nasFs.readText("saves/gba/Minish Cap/Alex/retroarch/saves/Minish Cap.srm"))
        assertTrue("and is no longer in the emulator's folder", !dev.exists("s/Minish Cap.srm"))
        assertTrue("a copy is set aside", dev.walk("aside").isNotEmpty())
        top.deleteRecursively()
    }
}
