package surco.core

import java.io.File
import java.io.IOException
import java.nio.file.Files.createTempDirectory
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Lo que lleva el reloj: qué listas y discos, cuáles canciones ya están y qué se ha escuchado. */
class CrateTest {
    private val dir = createTempDirectory("surco-caja").toFile()

    @AfterTest fun close() {
        dir.deleteRecursively()
    }

    private fun tune(id: String, disc: String = "d1") = Tune(id, "Canción $id", "Los Faros", disc, 200, false)
    private fun pack(id: String, vararg songs: String, disc: Boolean = false, title: String = "Lista $id") = Pack(id, disc, title, "", songs.map { tune(it) })
    private fun Crate.bring(vararg songs: String) = songs.forEach { file(it).writeText("música"); arrived(it) }
    private fun Crate.names() = packs.map { it.title to it.songs.map(Tune::id) }

    @Test fun itRemembersEverything() {
        Crate(dir).apply {
            put(pack("7", "a", "b"))
            put(Pack("9", true, "Marea «alta»", "Björk", listOf(Tune("c", "Ñandú", "Björk", "d9", 61, true))))
            bring("a")
            cover("d9").writeText("portada")
            paint(mapOf("d9" to 0xFF336699.toInt()))
            heard("a", 1_767_200_000)
            heard("a", 1_767_200_300)
        }
        val c = Crate(dir)
        assertEquals(listOf("Marea «alta»" to listOf("c"), "Lista 7" to listOf("a", "b")), c.names()) // lo último que se agregó va arriba
        val t = c.packs[0].songs[0]
        assertEquals(listOf("c", "Ñandú", "Björk", "d9", 61, true), listOf(t.id, t.title, t.artist, t.disc, t.seconds, t.light))
        assertEquals("Björk" to true, c.packs[0].artist to c.packs[0].disc)
        assertEquals(listOf(true, false, false), listOf("a", "b", "c").map(c::has))
        assertEquals(0xFF336699.toInt() to null, c.color("d9") to c.color("d1"))
        assertEquals(listOf(Heard("a", 1_767_200_000), Heard("a", 1_767_200_300)), c.heard())
    }

    @Test fun aListAndADiscWithTheSameNumber() {
        val c = Crate(dir)
        c.put(pack("7", "a"))
        c.put(pack("7", "b", disc = true))
        assertEquals(2, c.packs.size)
        c.drop(c.packs[0].key)
        assertEquals(listOf("Lista 7" to listOf("a")), c.names())
    }

    @Test fun aListThatChangedStaysInItsPlace() {
        val c = Crate(dir)
        c.put(pack("1", "a", "b"))
        c.put(pack("2", "b"))
        c.bring("a", "b")
        c.put(pack("1", "b", "c", title = "Otro nombre"))
        assertEquals(listOf("Lista 2" to listOf("b"), "Otro nombre" to listOf("b", "c")), c.names())
        assertEquals(listOf("c"), c.missing().map { it.id })
        assertFalse(c.file("a").exists()) // ya no está en ninguna
        assertTrue(c.has("b"))
    }

    @Test fun droppingKeepsWhatAnotherListUses() {
        val c = Crate(dir)
        c.put(pack("1", "a", "b"))
        c.put(pack("2", "b", "c"))
        c.bring("a", "b", "c")
        c.cover("d1").writeText("portada")
        c.drop(c.packs[0].key)
        assertEquals(listOf(true, true, false), listOf("a", "b", "c").map { c.file(it).exists() })
        assertTrue(c.cover("d1").exists())
        c.drop(c.packs[0].key)
        assertEquals(emptyList(), c.packs)
        assertFalse(c.cover("d1").exists())
        assertEquals(0, Crate(dir).size)
    }

    @Test fun whatIsMissingGoesInOrderAndOnce() {
        val c = Crate(dir)
        c.put(pack("1", "a", "b", "a"))
        c.put(pack("2", "c", "b"))
        c.bring("c")
        assertEquals(listOf("b", "a"), c.missing().map { it.id })
    }

    /** Se apagó a media descarga: los pedazos no cuentan y se limpian. */
    @Test fun leftoversAreNotMusic() {
        Crate(dir).put(pack("1", "a", "b"))
        val c = Crate(dir)
        File(c.file("a").path + ".parte").writeText("mitad")
        File(c.file("a").parentFile, "vieja").writeText("de una lista que ya no está")
        val again = Crate(dir)
        assertFalse(again.has("a"))
        again.sweep()
        assertEquals(emptyList(), again.file("a").parentFile.list()!!.toList())
    }

    @Test fun aDamagedFileIsAnEmptyCrate() {
        for (text in listOf("", "{", "[]", """{"packs":[{"id":"x"}]}""", """{"packs":[{"id":"1","songs":["a"]}],"songs":{}}""")) {
            File(dir, "caja.json").writeText(text)
            Crate(dir).run { put(pack("1", "a")); assertEquals(1, packs.size, text) }
            dir.listFiles()!!.forEach { it.deleteRecursively() }
        }
    }

    /** Escribir gasta la batería y la memoria: si no cambió nada, no escribe. */
    @Test fun theSameThingIsNotWrittenAgain() {
        val c = Crate(dir)
        c.put(pack("1", "a"))
        val file = File(dir, "caja.json")
        file.setLastModified(1_000_000)
        c.put(pack("1", "a"))
        c.drop("lista:99")
        assertEquals(1_000_000, file.lastModified())
    }

    @Test fun whichCoversStillNeedTheirColor() {
        val c = Crate(dir)
        c.put(Pack("1", false, "Lista", "", listOf(tune("a", "d1"), tune("b", "d2"), tune("c", ""))))
        assertEquals(listOf("d1", "d2"), c.bare())
        c.cover("d1").writeText("portada")
        c.cover("d2").writeText("portada")
        assertEquals(emptyList(), c.bare())
        assertEquals(listOf("d1", "d2"), c.plain())
        c.paint(mapOf("d1" to 5))
        assertEquals(listOf("d2"), c.plain())
    }

    @Test fun whatWasSentIsForgotten() {
        val c = Crate(dir)
        listOf("a", "b", "c").forEach { c.heard(it, 1_767_200_000) }
        c.sent(2)
        assertEquals(listOf(Heard("c", 1_767_200_000)), Crate(dir).heard())
    }

    @Test fun howMuchItWeighs() {
        val c = Crate(dir)
        c.put(pack("1", "a", "b"))
        c.file("a").writeBytes(ByteArray(1000))
        c.arrived("a")
        assertEquals(1000, c.size)
        assertEquals(1000, Crate(dir).size)
    }

    /** Un disco lleno no debe dejarla sin su lista. */
    @Test fun ifItCannotBeWrittenTheOldOneStays() {
        val c = Crate(dir)
        c.put(pack("1", "a"))
        File(dir, "caja.json.nuevo").mkdirs()
        try {
            c.put(pack("2", "b"))
        } catch (_: IOException) {
        }
        File(dir, "caja.json.nuevo").delete()
        assertEquals(listOf("Lista 1" to listOf("a")), Crate(dir).names())
    }

    @Test fun theColorOfACover() {
        val red = 0xFFC81E1E.toInt()
        val gray = 0xFF808080.toInt()
        val white = 0xFFFFFFFF.toInt()
        assertEquals(red, dominant(IntArray(100) { if (it < 40) red else gray })) // un color vivo gana aunque haya más gris
        assertEquals(gray, dominant(IntArray(100) { if (it < 30) gray else white })) // y el blanco de la orilla no cuenta tanto
        assertEquals(white, dominant(IntArray(9) { white }))
        assertEquals(0xFF646464.toInt(), dominant(intArrayOf(0xFF626262.toInt(), 0xFF666666.toInt()))) // los parecidos se promedian
    }
}
