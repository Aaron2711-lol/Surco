package surco.core

import org.json.JSONObject
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** La portada de los discos que no la traen adentro: la imagen de su carpeta, que solo Android puede ver. */
class FaceTest {
    private val music = File(System.getProperty("surco.contrato"), "musica")
    private val root = createTempDirectory("surco").toFile().also { it.deleteOnExit() }
    private val phone = Folder(root)
    private var time = 1e9
    private val store = Store(JdbcSql()) { time }
    private var told = 0
    private val library = Library(store, phone) { told++ }

    private fun put(path: String, with: String = "Compilados/Verano/1.mp3") { File(music, with).copyTo(File(root, path)) }
    private fun image(dir: String) = File(root, dir).apply { mkdirs() }.resolve("cover.jpg").writeText("una imagen")
    private fun covers() = library.shelf().discs.associate { d -> parent(d.tracks[0].song.path).removePrefix("$root/") to d.cover?.path?.removePrefix("$root/") }

    @Test fun theImageOfTheFolderIsTheCover() {
        put("Con/1.mp3")
        put("Con/2.mp3", "Compilados/Verano/2.mp3")
        put("Sin/1.mp3")
        image("Con")
        library.scan()
        assertEquals(mapOf("Con" to "Con/1.mp3", "Sin" to null), covers())
        assertEquals(0, library.shelf().discs.first { it.cover != null }.cover!!.picLen)
        val said = JSONObject(library.json()).getJSONArray("albums").all().map { (it as JSONObject).getBoolean("cover") }
        assertEquals(setOf(true, false), said.toSet())
    }

    @Test fun theLibraryShowsFirstAndTheCoversLater() {
        put("Con/1.mp3")
        image("Con")
        var first: Boolean? = null
        phone.looking = { first = library.status.scanning; assertEquals(1, library.shelf().discs.size); assertEquals(1, library.status.version) }
        library.scan()
        assertEquals(false, first)
        assertEquals(2, library.status.version)
        assertEquals(3, told) // empezó, terminó, y luego las portadas
    }

    @Test fun theOneInsideIsBetter() {
        put("Con/1.flac", "Los Faros/Marea alta/02 Dos [Explicit].flac")
        image("Con")
        library.scan()
        assertTrue(library.shelf().discs[0].cover!!.picLen > 0)
        assertEquals(0, phone.looked.get())
        assertEquals(1, library.status.version)
    }

    @Test fun asksOncePerFolder() {
        put("Con/1.mp3")
        put("Con/2.mp3", "Compilados/Verano/2.mp3")
        put("Sin/1.mp3")
        image("Con")
        library.scan()
        library.scan()
        assertEquals(2, phone.looked.get())
        assertEquals(2, library.status.version)
        val again = Library(store, phone) // y no se le olvida al cerrar la app
        assertEquals(1, again.shelf().discs.count { it.cover != null })
        again.scan()
        assertEquals(2, phone.looked.get())
    }

    @Test fun whatHadNoImageIsAskedAgainInAWeek() {
        put("Con/1.mp3")
        library.scan()
        image("Con") // la pusieron después
        library.scan()
        assertNull(covers()["Con"])
        time += 8 * 86400
        library.scan()
        assertEquals("Con/1.mp3", covers()["Con"])
        time += 8 * 86400
        library.scan()
        assertEquals(2, phone.looked.get()) // la que sí tenía ya no se pregunta
    }

    @Test fun rescanningByHandAsksAgain() {
        put("Con/1.mp3")
        put("Otra/1.mp3")
        image("Otra")
        library.scan()
        image("Con")
        File(root, "Otra/cover.jpg").delete()
        library.rescan(anew = true).join()
        assertEquals(mapOf("Con" to "Con/1.mp3", "Otra" to null), covers())
    }

    @Test fun aDiscInSeveralFolders() {
        put("Doble/CD 1/1.mp3", "Los Faros/Doble (2003)/CD 1/1 - Parte 1.1.mp3")
        put("Doble/CD 2/1.mp3", "Los Faros/Doble (2003)/CD 2/1 - Parte 2.1.mp3")
        image("Doble/CD 2")
        library.scan()
        assertEquals(1, library.shelf().discs.size)
        assertEquals("Doble/CD 2/1.mp3", covers()["Doble/CD 1"])
    }

    @Test fun aFolderMadeAgainIsAnotherOne() {
        put("Con/1.mp3")
        image("Con")
        library.scan()
        File(root, "Con").deleteRecursively()
        library.scan()
        put("Con/1.mp3")
        library.scan()
        assertNull(covers()["Con"])
    }

    /** Buscar las imágenes puede tardar: si llega música nueva no tiene por qué esperar. */
    @Test fun newMusicDoesNotWait() {
        for (i in 1..9) put("Con $i/1.mp3").also { image("Con $i") }
        val order = ArrayList<Int>()
        phone.looking = {
            order += library.shelf().discs.size
            if (order.size == 2) {
                put("Nueva/1.mp3")
                library.scan()
            }
        }
        library.scan()
        assertEquals(listOf(9, 9) + List(8) { 10 }, order) // a la tercera ya se veía el disco nuevo
        assertEquals(9, library.shelf().discs.count { it.cover != null })
    }

    /** Si Android no contestó ni qué música hay, tampoco es de fiar lo que diga de las imágenes. Se pregunta en el siguiente escaneo. */
    @Test fun aFailedScanDoesNotAsk() {
        put("Con/1.mp3")
        library.scan()
        image("Con")
        phone.broken = true
        library.rescan(anew = true).join()
        assertEquals(1, phone.looked.get())
        phone.broken = false
        library.scan()
        assertEquals("Con/1.mp3", covers()["Con"])
    }

    @Test fun aFailureIsNotAnAnswer() {
        put("Con/1.mp3")
        image("Con")
        phone.looking = { throw IllegalStateException("se cayó MediaStore") }
        library.scan()
        assertEquals("", library.status.error)
        phone.looking = {}
        library.scan()
        assertEquals("Con/1.mp3", covers()["Con"])
    }
}
