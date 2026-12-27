package surco.core

import org.json.JSONArray
import org.junit.Before
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Las listas .m3u8 que ya están en el teléfono aparecen solas y siguen a su archivo. */
class ListFilesTest {
    private val root = createTempDirectory("surco").toFile().also { it.deleteOnExit() }
    private val store = Store(JdbcSql())
    private val phone = Folder(root)
    private val library = Library(store, phone)
    private val api = Api(library, store, "1")
    private val file = File(root, "Listas/01 - Viaje.m3u8")
    private fun lists() = JSONArray(api.get("/api/playlists")).let { a -> List(a.length()) { a.getJSONObject(it) } }
    private val one = "#EXTM3U\n#EXTINF:3,Los Faros - Uno\n../Los Faros/Marea alta/01 Uno.flac\n../Nadie/Nada/9. No está.flac\n"
    private val two = one + "../Los Faros/Marea alta/03 Tres.flac\n"

    @Before fun copy() {
        File(System.getProperty("surco.contrato"), "musica").copyRecursively(root, overwrite = true)
        file.parentFile.mkdirs()
        file.writeText(one)
        library.scan()
    }

    @Test fun aFileIsAList() {
        store.create("Mía", emptyList())
        val (mine, its) = lists()
        assertEquals("Mía", mine.getString("name")) // primero las propias
        assertFalse(mine.has("archivo"))
        assertEquals("01 - Viaje", its.getString("name"))
        assertEquals("01 - Viaje.m3u8", its.getString("archivo"))
        assertEquals("""["los faros|marea alta|uno"]""", its.getJSONArray("items").toString())
        assertEquals(1, its.getInt("faltan"))
        assertTrue(its.getLong("id") < 0) // no choca con las de la base
    }

    @Test fun itFollowsItsFile() {
        val id = lists().single().getLong("id")
        library.scan()
        assertEquals(1, library.status.version) // si nada cambió, la página no tiene que volver a pedirlas
        file.writeText(two)
        library.scan()
        assertEquals(2, library.status.version)
        assertEquals(2, lists().single().getJSONArray("items").length())
        assertEquals(id, lists().single().getLong("id"))
        file.delete()
        library.scan()
        assertEquals(3, library.status.version)
        assertEquals(0, lists().size)
    }

    @Test fun itFillsWhenTheMusicArrives() {
        lists()
        File(root, "Los Faros/Marea alta/01 Uno.flac").let { it.copyTo(File(root, "Nadie/Nada/9. No está.flac")) }
        library.scan()
        assertEquals(0, lists().single().optInt("faltan"))
    }

    /** Así, para editarla basta con hacerle una copia; y exportar una lista propia no la repite. */
    @Test fun anOwnListWithTheSameNameWins() {
        val mine = store.create("01 - VIAJE", emptyList())
        assertEquals(listOf(mine.id), lists().map { it.getLong("id") })
        store.delete(mine.id)
        assertEquals("01 - Viaje.m3u8", lists().single().getString("archivo"))
    }

    @Test fun theSameListTwiceIsOne() {
        file.copyTo(File(root, "Respaldo/01 - Viaje.m3u8"))
        File(root, "Listas/02 - Viaje.m3u8").writeText(one)
        library.scan()
        assertEquals(listOf("01 - Viaje", "02 - Viaje"), lists().map { it.getString("name") })
    }

    @Test fun listsOfOtherMusicStayOut() {
        File(root, "Listas/ajena.m3u").writeText("/otra/parte/x.mp3\nhttp://radio.example/en-vivo\n")
        library.scan()
        assertEquals(listOf("01 - Viaje"), lists().map { it.getString("name") })
    }

    @Test fun aListThatCannotBeReadDoesNotHideTheRest() {
        val library = Library(store, object : Files by Folder(root) {
            override fun open(path: String) = if (path.endsWith("01 - Viaje.m3u8")) throw java.io.IOException("no se deja") else Folder(root).open(path)
        })
        File(root, "Listas/02 - Otra.m3u8").writeText(two)
        assertEquals(listOf("02 - Otra"), library.lists().map { it.name })
    }

    /** Pasa cuando Android reinicia su servicio de archivos: las propias siguen ahí, y las otras vuelven en cuanto conteste. */
    @Test fun androidDoesNotAnswer() {
        store.create("Mía", emptyList())
        phone.broken = true
        assertEquals(listOf("Mía"), lists().map { it.getString("name") })
        phone.broken = false
        assertEquals(listOf("Mía", "01 - Viaje"), lists().map { it.getString("name") }) // sin esperar a otro escaneo
        library.scan()
        assertEquals(2, library.status.version) // la página ya había oído que no había ninguna: que vuelva a preguntar
        library.scan()
        assertEquals(2, library.status.version)
    }

    @Test fun aFailedScanDoesNotForgetWhatThePageKnows() {
        lists()
        phone.broken = true
        library.scan()
        assertEquals(1, library.status.version)
        phone.broken = false
        file.writeText(two)
        library.scan()
        assertEquals(2, library.status.version)
    }
}
