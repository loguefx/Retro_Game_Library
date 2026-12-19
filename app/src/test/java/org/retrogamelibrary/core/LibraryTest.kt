package org.retrogamelibrary.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class LibraryTest {
    private fun put(root: File, rel: String, text: String = "x") =
        File(root, rel).apply { parentFile.mkdirs(); writeText(text) }

    @Test fun scansLikeCachyConsole() {
        val root = Files.createTempDirectory("rgl-lib").toFile()
        put(root, "SNES/Super Metroid (USA).sfc")
        put(root, "SNES/notes.txt")
        put(root, "PlayStation 1/Final Fantasy VII (USA) (Disc 1).cue", "FILE \"Final Fantasy VII (USA) (Disc 1).bin\" BINARY\n")
        put(root, "PlayStation 1/Final Fantasy VII (USA) (Disc 1).bin")
        put(root, "PlayStation 1/Final Fantasy VII (USA) (Disc 2).cue", "FILE \"Final Fantasy VII (USA) (Disc 2).bin\" BINARY\n")
        put(root, "PlayStation 1/Final Fantasy VII (USA) (Disc 2).bin")
        put(root, "Nintendo/gamecube/Wind Waker/game.rvz")
        put(root, "Nintendo/gamecube/Wind Waker/readme.txt")
        put(root, "bios/scph1001.bin")
        put(root, "Wii U/Game.wux")
        put(root, "Switch/Game [0100000000010000].nsp")
        put(root, "Switch/Game Update [0100000000010800].nsp")
        val report = mutableListOf<String>()
        val games = Library.scan(FileFs(root), "", report = report)
        val byTitle = games.associateBy { it.title }
        assertEquals(setOf("Super Metroid", "Final Fantasy VII", "Wind Waker", "Game"), byTitle.keys)
        assertEquals(NasFormat.gameId("SNES/Super Metroid (USA).sfc"), byTitle.getValue("Super Metroid").id)
        val ff = byTitle.getValue("Final Fantasy VII")
        assertEquals("disc 1's id kept", NasFormat.gameId("PlayStation 1/Final Fantasy VII (USA) (Disc 1).cue"), ff.id)
        assertEquals(4, ff.files.size)
        assertEquals("Final Fantasy VII (USA).m3u", ff.launch)
        assertEquals(2, ff.discs.size)
        val ww = byTitle.getValue("Wind Waker")
        assertTrue(ww.folder)
        assertEquals("Wind Waker/game.rvz", ww.launch)
        assertEquals(NasFormat.gameId("Nintendo/gamecube/Wind Waker"), ww.id)
        assertEquals("the update isn't a game of its own", 1, games.count { it.system == "switch" })
        assertTrue(report.any { it.startsWith("Wii U") })
        root.deleteRecursively()
    }
}
