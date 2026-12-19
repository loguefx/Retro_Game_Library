package org.retrogamelibrary.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.retrogamelibrary.nas.Nas
import org.retrogamelibrary.nas.NasLogin
import java.io.File
import java.nio.file.Files

/**
 * Against a real SMB server: tests/smb-test.sh starts a throwaway Samba in a
 * container and sets RGL_SMB=host:port;user;password;share. Skipped otherwise.
 */
class SmbTest {
    private val conf = System.getenv("RGL_SMB")?.split(';')

    @Test fun filesOverSmb() {
        assumeTrue(conf != null)
        val (host, user, pass, share) = conf!!
        Nas(NasLogin(host, user, pass, "", listOf("$share/Game_Roms"), emptyList())).use { nas ->
            val p = nas.place("$share/t")
            val fs = p.fs
            fs.deleteTree("t")
            fs.writeBytes("t/a/b/one.txt", "hello".toByteArray())
            assertEquals("hello", fs.readText("t/a/b/one.txt"))
            assertEquals(listOf("one.txt"), fs.list("t/a/b").map { it.name })
            assertTrue(fs.isDir("t/a"))
            assertEquals(5L, fs.stat("t/a/b/one.txt")!!.size)
            fs.writeBytes("t/two.txt", "second".toByteArray())
            fs.rename("t/two.txt", "t/a/b/one.txt")             // replaces
            assertEquals("second", fs.readText("t/a/b/one.txt"))
            assertEquals(null, fs.stat("t/two.txt"))
            fs.writeTextSafely("t/x.json", "{}")
            assertEquals(listOf("a/b/one.txt", "x.json"), fs.walk("t"))
            val big = ByteArray(3_000_000) { (it * 7).toByte() }
            fs.writeBytes("t/big.bin", big)
            assertEquals(sha1Hex(big), fs.sha1("t/big.bin"))
            fs.deleteTree("t")
            assertEquals(null, fs.stat("t"))
        }
    }

    @Test fun libraryAndSavesOverSmb() {
        assumeTrue(conf != null)
        val (host, user, pass, share) = conf!!
        Nas(NasLogin(host, user, pass, "", listOf("$share/Game_Roms"), emptyList())).use { nas ->
            val games = nas.games().first()
            games.fs.deleteTree("Game_Roms")
            games.fs.writeBytes("Game_Roms/Game Boy Advance/Minish Cap (USA).gba", ByteArray(1024))
            games.fs.writeBytes("Game_Roms/gamecube/Wind Waker/game.rvz", ByteArray(2048))
            val found = Library.scan(games.fs, games.path)
            assertEquals(setOf("Minish Cap", "Wind Waker"), found.map { it.title }.toSet())
            assertEquals(NasFormat.gameId("Game Boy Advance/Minish Cap (USA).gba"), found.first { it.system == "gba" }.id)

            val dev = FileFs(Files.createTempDirectory("rgl-smb").toFile())
            val labels = mapOf("saves" to Place(dev, "s"), "states" to Place(dev, "t"))
            val game = found.first { it.system == "gba" }
            val state = DeviceState()
            val engine = SaveEngine(nas.saves(), state, "Phone", Place(dev, "aside"))
            dev.writeBytes("s/Minish Cap (USA).srm", "picori".toByteArray())
            assertEquals(PushResult.Sent(1, 1), engine.push(game, "Alex", "retroarch", labels,
                listOf("saves/Minish Cap (USA).srm")))
            dev.writeBytes("s/Minish Cap (USA).srm", "picori-2".toByteArray())
            assertEquals(PushResult.Sent(2, 1), engine.push(game, "Alex", "retroarch", labels,
                listOf("saves/Minish Cap (USA).srm")))
            val dir = "Game_Roms/saves/gba/Minish Cap (USA)/Alex"     // no console folder there yet: its short name
            assertEquals("picori-2", games.fs.readText("$dir/retroarch/saves/Minish Cap (USA).srm"))
            assertTrue(games.fs.walk("$dir/history").any { it.endsWith(".srm") })

            val other = FileFs(Files.createTempDirectory("rgl-smb2").toFile())
            val e2 = SaveEngine(nas.saves(), DeviceState(), "Thor", Place(other, "aside"))
            val l2 = mapOf("saves" to Place(other, "s"), "states" to Place(other, "t"))
            assertTrue(e2.fetch(game, "Alex", "retroarch", l2) is FetchResult.Fetched)
            assertEquals("picori-2", other.readText("s/Minish Cap (USA).srm"))
            // Left on the share for Cachy Console's own check of an SMB-written save.
            dev.root.deleteRecursively(); other.root.deleteRecursively()
        }
    }
}
