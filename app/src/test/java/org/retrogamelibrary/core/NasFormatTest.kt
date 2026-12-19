package org.retrogamelibrary.core

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File
import java.nio.file.Files

/** Values from Cachy Console itself (cachy-console-games, run on the PC). */
class NasFormatTest {
    @Test fun gameIds() {
        assertEquals("f4e52375c8e9", NasFormat.gameId("Wii U/Game.wux"))
        assertEquals("25bbc352388a", NasFormat.gameId("SNES/Super Metroid (USA).sfc"))
        assertEquals("b56ce74abd86", NasFormat.gameId("PlayStation 1/Final Fantasy VII (Disc 1).chd"))
        assertEquals("54f74b3acd0e", NasFormat.gameId("Nintendo 64/Ünïcode Gäme.z64"))
    }

    @Test fun titles() {
        assertEquals("The Legend of Zelda - Skyward Sword", NasFormat.niceTitle("Legend of Zelda, The - Skyward Sword (USA) (En,Fr,Es)"))
        assertEquals("Super Metroid", NasFormat.niceTitle("Super Metroid (Japan, USA) [!]"))
        assertEquals("A Boy and His Blob", NasFormat.niceTitle("A Boy and His Blob"))
        assertEquals("The Adventures of Lolo", NasFormat.niceTitle("Adventures of Lolo, The (USA)"))
        assertEquals("Mario Kart 64", NasFormat.niceTitle("Mario Kart 64"))
    }

    @Test fun safeNames() {
        assertEquals("Pokémon_ Red_Blue_", NasFormat.safeName("Pokémon: Red/Blue?"))
        assertEquals("hidden", NasFormat.safeName("  .hidden. "))
        assertEquals("a_b_c_d_e_f", NasFormat.safeName("a<b>c|d*e\"f"))
        assertEquals("Tab_here", NasFormat.safeName("Tab\there"))
    }

    @Test fun saveHash() {
        val dir = Files.createTempDirectory("rgl").toFile()
        File(dir, "a.srm").writeBytes("save-one\n".toByteArray())
        File(dir, "b.state1").writeBytes(ByteArray(256) { it.toByte() })
        val fs = FileFs(dir)
        assertEquals("fd955b0649820ad838ef56a25231df787860a254", NasFormat.saveHash(mapOf(
            "saves/Game.srm" to (fs to "a.srm"), "states/Game.state1" to (fs to "b.state1"))))
        assertEquals("6e111ef527ad2d5fd911866f51ff4307c71c2fea", NasFormat.saveHash(mapOf(
            "saves/Game.srm" to (fs to "nope"))))
        dir.deleteRecursively()
    }
}
