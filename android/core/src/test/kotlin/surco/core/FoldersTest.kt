package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Qué carpetas del teléfono cuentan como música. */
class FoldersTest {
    private val sample = File(System.getProperty("surco.contrato"), "musica/Compilados/Verano/1.mp3")
    private val root = createTempDirectory("surco").toFile().also { it.deleteOnExit() }
    private val phone = Folder(root)
    private val store = Store(JdbcSql())
    private val library = Library(store, phone)
    private val api = Api(library, store, "1")

    private fun put(vararg paths: String) = paths.forEach { sample.copyTo(File(root, it)) }
    private fun turn(path: String, on: Boolean) = library.choose("$root/$path".trimEnd('/'), on).join()
    private fun songs() = library.shelf().tracks.values.map { it.song.path.removePrefix("$root/") }.toSet()
    private fun status() = JSONObject(api.get("/api/status")!!)

    /** Lo que se vería en esa carpeta: nombre, cuántas canciones entran de cuántas, y + si hay más carpetas adentro. */
    private fun see(inside: String? = null) = JSONArray(api.get("/api/folders" + if (inside == null) "" else "$root/$inside")!!).all().map {
        it as JSONObject
        "${it.getString("name")} ${it.getInt("on")}/${it.getInt("n")}${if (it.getBoolean("more")) " +" else ""}"
    }

    // ---------- las reglas
    @Test fun everyFolderCountsUntilYouSayOtherwise() {
        assertTrue(Folders().on("/a/Music/Rock"))
        val f = Folders().set("/a/Down", false)
        assertEquals(listOf(true, false, false, true, true), listOf("/a/Music", "/a/Down", "/a/Down/Juegos/sfx", "/a/Downloads", "/a").map(f::on))
    }

    @Test fun theNearestOneDecides() {
        val f = Folders().set("/a/Music", false).set("/a/Music/Rock", true).set("/a/Music/Rock/Vivo", false)
        assertEquals(listOf(true, false, false, true, true, false), listOf("/a", "/a/Music", "/a/Music/Pop", "/a/Music/Rock", "/a/Music/Rock/Uno", "/a/Music/Rock/Vivo/1").map(f::on))
    }

    @Test fun aFolderDecidesAgainForEverythingInside() {
        val f = Folders().set("/a/Music/Rock", false).set("/a/Musical", false).set("/a/Music", false).set("/a/Music", true)
        assertTrue(f.on("/a/Music/Rock"))
        assertEquals("{\"/a/Musical\":false}", f.json().replace("\\/", "/"))
    }

    @Test fun theyAreRemembered() {
        val f = Folders.read(Folders().set("/a/Música «&»", false).set("/a/Música «&»/Rock", true).json())
        assertEquals(listOf(false, true, true), listOf("/a/Música «&»", "/a/Música «&»/Rock/1", "/a").map(f::on))
        for (bad in listOf(null, "", "[]", "{\"/a\":\"no\"}")) assertTrue(Folders.read(bad).on("/a"), bad)
    }

    // ---------- la biblioteca
    @Test fun whatIsOffDisappearsAndComesBackWithoutReadingItAgain() {
        put("Music/Rock/1.mp3", "Music/Pop/1.mp3", "Download/1.mp3")
        library.scan()
        turn("Download", false)
        assertEquals(setOf("Music/Rock/1.mp3", "Music/Pop/1.mp3"), songs())
        assertEquals(2, library.status.version)
        library.scan()
        assertEquals(2, library.status.version) // no cambió nada
        turn("Download", true)
        assertEquals(3, songs().size)
        assertEquals(3, phone.opened.get())
        assertEquals("", library.status.error)
    }

    @Test fun whatIsOffIsNotEvenRead() {
        put("Music/1.mp3", "Download/1.mp3")
        turn("Download", false)
        assertEquals(1, phone.opened.get())
        assertEquals(1, library.status.found)
        turn("Download", true)
        assertEquals(2, songs().size)
        assertEquals(2, phone.opened.get())
    }

    @Test fun aNewFolderDoesWhatTheOneAboveDoes() {
        put("Music/1.mp3", "Download/1.mp3")
        turn("Download", false)
        put("Download/Nueva/1.mp3", "Otra/1.mp3")
        library.scan()
        assertEquals(setOf("Music/1.mp3", "Otra/1.mp3"), songs())
    }

    @Test fun isStillOffTheNextTime() {
        put("Music/1.mp3", "Download/1.mp3")
        turn("Download", false)
        assertEquals(1, Library(store, phone).shelf().tracks.size)
    }

    @Test fun whatIsDeletedFromAFolderThatIsOffIsForgotten() {
        put("Music/1.mp3", "Download/1.mp3")
        library.scan()
        turn("Download", false)
        assertEquals(2, store.known().size)
        File(root, "Download/1.mp3").delete()
        library.scan()
        assertEquals(1, store.known().size)
    }

    @Test fun itsListsGoWithIt() {
        put("Music/1.mp3", "Download/1.mp3")
        File(root, "Download/fiesta.m3u8").writeText("1.mp3\n")
        File(root, "Music/calma.m3u8").writeText("1.mp3\n")
        library.scan()
        assertEquals(setOf("fiesta", "calma"), library.lists().map { it.name }.toSet())
        turn("Download", false)
        assertEquals(listOf("calma"), library.lists().map { it.name })
        turn("Download", true)
        assertEquals(2, library.lists().size)
    }

    // ---------- lo que se ve en Configuración
    @Test fun oneLevelAtATime() {
        put("Music/rock/Uno/1.mp3", "Music/rock/Uno/2.mp3", "Music/rock/3.mp3", "Music/Ánimo & más/1.mp3", "Music/Zeta/1.mp3", "Download/1.mp3")
        assertEquals(listOf("Download 1/1", "Music 5/5 +"), see()) // también antes de escanear
        library.scan()
        assertEquals(listOf("Download 1/1", "Music 5/5 +"), see())
        assertEquals(listOf("Ánimo & más 1/1", "rock 3/3 +", "Zeta 1/1"), see("Music"))
        assertEquals(listOf("Uno 2/2"), see("Music/rock"))
        assertEquals(emptyList(), see("Music/rock/Uno"))
        assertEquals(emptyList(), see("Mus"))
        turn("Music/rock/Uno", false)
        assertEquals(listOf("Download 1/1", "Music 3/5 +"), see())
        assertEquals(listOf("Ánimo & más 1/1", "rock 1/3 +", "Zeta 1/1"), see("Music"))
        assertEquals(listOf("Uno 0/2"), see("Music/rock"))
    }

    @Test fun withACardEachMemoryComesFirst() {
        phone.volumes = mapOf("$root/interna" to "Almacenamiento interno", "$root/0A1B" to "Tarjeta SD", "$root/usb" to "USB")
        put("interna/Music/1.mp3", "0A1B/1.mp3", "0A1B/Discos/1.mp3")
        library.scan()
        assertEquals(listOf("Almacenamiento interno 1/1 +", "Tarjeta SD 2/2 +"), see()) // en la USB no hay música
        assertEquals(listOf("Discos 1/1"), see("0A1B"))
        turn("0A1B", false)
        assertEquals(setOf("interna/Music/1.mp3"), songs())
    }

    @Test fun looseSongsAreTurnedOffWithTheirMemory() {
        put("suelta.mp3", "Music/1.mp3")
        library.scan()
        assertEquals(listOf("Memoria 2/2 +"), see())
        turn("", false)
        turn("Music", true)
        assertEquals(setOf("Music/1.mp3"), songs())
        assertEquals(listOf("Memoria 1/2 +"), see())
    }

    // ---------- la API
    @Test fun thePageTurnsThemOnAndOff() {
        put("Music/1.mp3", "Download/1.mp3")
        library.scan()
        assertEquals(0, status().getInt("apagadas"))
        fun ask(path: Any?, on: Any?) = api.post("/api/folders", JSONObject().put("path", path).put("on", on))!!
        assertTrue(ask("$root/Download", false).getBoolean("ok"))
        for (i in 1..100) if (library.status.scanning || library.status.version < 2) Thread.sleep(20)
        assertEquals(setOf("Music/1.mp3"), songs())
        assertEquals(1, status().getInt("apagadas"))
        val before = see()
        for (path in listOf("/etc", "${root}x", "", null, 7)) assertTrue(ask(path, false).has("error"), "$path")
        assertEquals(before, see())
    }
}
