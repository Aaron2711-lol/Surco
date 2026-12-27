package surco.core

import org.json.JSONObject
import org.junit.After
import org.junit.Before
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.random.Random
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** La app en un teléfono que no está en español. Los textos salen de web/en.json, el de la página. */
class EnglishTest {
    private val json = File(System.getProperty("surco.ingles")).readText()
    private var n = 0
    private fun song(path: String, title: String?, artist: String? = null, album: String? = null, genre: String? = null) =
        Song(path, 1, 1, (++n).toLong(), title, artist, null, album, genre, null, n, 1, 60.0, "FLAC", 44100, 16, 2, 0, 0, null, Loudness(null, null, null, null))

    private fun discs() = assemble(listOf(
        song("/m/The Lanterns/High Tide/1.flac", "One", "The Lanterns", "High Tide", "Rock"), song("/m/The Lanterns/High Tide/2.flac", "Two", "The Lanterns", "High Tide", "Rock"),
        song("/m/Mix/1.flac", "Ash", "Ana", "Mixtape"), song("/m/Mix/2.flac", "Birch", "Bo", "Mixtape"), song("/m/Mix/3.flac", "Cedar", "Cy", "Mixtape"), song("/m/Mix/4.flac", "Dogwood", "Di", "Mixtape"),
        song("/0/suelta.flac", null),
    ).also { n = 0 }, listOf("/m", "/0"), setOf("/0"))

    @Before fun english() = English.use(json)
    @After fun backToSpanish() = English.use(null)

    @Test fun texts() {
        assertEquals("Invalid positions.", tr("Posiciones no válidas."))
        assertEquals("1 song" to "7 songs", many(1, "1 canción", "{0} canciones") to many(7, "1 canción", "{0} canciones"))
        assertEquals("un texto que nadie tradujo", tr("un texto que nadie tradujo"))
        val name = "{0} \$1 «x»" // lo que trae la música no se vuelve a interpretar
        assertEquals("I couldn’t find “$name” in your music.", tr("No encontré «{0}» en tu música.", name))
        English.use(null)
        assertEquals("No encontré «$name» en tu música.", tr("No encontré «{0}» en tu música.", name))
    }

    /** Los nombres que Surco inventa se traducen al mostrarlos; los identificadores y las claves de las listas son los mismos en cualquier idioma. */
    @Test fun inventedNames() {
        val en = discs()
        English.use(null)
        val es = discs()
        assertEquals(listOf("High Tide", "Mixtape", "Untitled"), en.map { it.title })
        assertEquals(listOf("High Tide", "Mixtape", "Sin título"), es.map { it.title })
        assertEquals(listOf("The Lanterns", "Various artists", "Unknown artist") to listOf("Rock", "Uncategorized", "Uncategorized"), en.map { it.artist } to en.map { it.genre })
        assertEquals(listOf("The Lanterns", "Varios artistas", "Artista desconocido") to listOf("Rock", "Sin clasificar", "Sin clasificar"), es.map { it.artist } to es.map { it.genre })
        assertEquals(es.map { d -> d.id to d.tracks.map { it.id to it.pk } }, en.map { d -> d.id to d.tracks.map { it.id to it.pk } })
    }

    @Test fun answers() {
        val store = Store(JdbcSql())
        val api = Api(Library(store, Folder(createTempDirectory("surco").toFile())), store, "1")
        fun post(path: String, body: String) = api.post(path, JSONObject(body))!!
        assertEquals("That playlist no longer exists.", post("/api/playlists/9/delete", "{}").getString("error").ifEmpty { "" })
        assertEquals("Untitled playlist", post("/api/playlists", """{"name":" "}""").getJSONObject("playlist").getString("name"))
        assertEquals("Favorites", post("/api/playlists/star", """{"keys":["a"]}""").getJSONObject("playlist").getString("name"))
        assertEquals("I couldn’t find that track.", JSONObject(api.get("/api/lyrics/x")!!).getString("error"))
    }

    @Test fun theCar() {
        val shelf = Shelf(discs())
        val lists = listOf(Playlist(1, "Night drive", 1.0, listOf(shelf.tracks.values.first().pk), false))
        val rack = Rack({ shelf }, { lists }, Random(1))
        fun titles(id: String) = rack.rows(id)!!.map { it.title }
        assertEquals(listOf("Playlists", "Albums", "Artists", "Genres"), titles(Rack.ROOT))
        assertEquals(listOf("Shuffle all" to "7 songs", "Night drive" to "1 song"), rack.rows("listas")!!.map { it.title to it.sub })
        assertEquals(listOf("Rock", "Uncategorized"), titles("generos")) // lo que no tiene género, al final
        assertEquals("Shuffle", titles("lista:1")[0])
        assertEquals(listOf("Playlists", "Artists", "Albums", "Songs"), listOf("night", "lanterns", "tide", "birch").map { rack.find(it).single().group })
        val empty = Rack({ Shelf(emptyList()) }, { emptyList() })
        val only = empty.rows(Rack.ROOT)!!.single()
        assertEquals("No music" to listOf("Open Surco on your phone to look for it"), only.title to empty.rows(only.id)!!.map { it.title })
    }

    @Test fun aHugeLibrary() {
        val many = Shelf(assemble(List(450) { song("/m/Band/Big/$it.flac", "Song %03d".format(it), "Band", "Big") }.also { n = 0 }, listOf("/m")))
        val rows = Rack({ many }, { emptyList() }).rows("artista:band")!!
        assertEquals(listOf("Shuffle", "1 to 200", "201 to 400", "401 to 450"), rows.map { it.title })
        assertEquals("From “Song 000” to “Song 199”", rows[1].sub)
    }

    /** Se puede pedir en inglés esté como esté el teléfono: el asistente tiene su propio idioma. */
    @Test fun byVoice() {
        val shelf = Shelf(discs())
        val lists = listOf(Playlist(1, "Night drive", 1.0, listOf(shelf.tracks.values.first { it.title == "Two" }.pk), false))
        val rack = Rack({ shelf }, { lists }, Random(1))
        fun say(text: String) = rack.speak(Wish(text))?.let { o -> o.ids.map { shelf.tracks[it]!!.title }.let { if (o.i == 0 && o.ctx.length() == 0) it.toSet() else it[o.i] } }
        for (lang in listOf(json, null)) {
            English.use(lang)
            for (text in listOf("The Lanterns", "play the lanterns", "music by The Lanterns", "play some songs by the lanterns", "songs from the lanterns", "the band the lanterns", "the lanterns songs", "I want to listen to the lanterns"))
                assertEquals(setOf("One", "Two"), say(text), text)
            for (text in listOf("high tide", "the album High Tide", "the high tide album", "play the album high tide by the lanterns", "High Tide by The Lanterns")) assertEquals("One", say(text), text)
            for (text in listOf("two", "the song two", "play the track two by the lanterns", "Two by The Lanterns")) assertEquals("Two", say(text), text)
            for (text in listOf("night drive", "my playlist night drive", "my night drive playlist", "play the playlist night drive")) assertEquals("Two", say(text), text)
            for (text in listOf("rock music", "the genre rock", "some rock")) assertEquals(setOf("One", "Two"), say(text), text)
            for (text in listOf("nothing like this", "the album two")) assertNull(say(text), text)
            for (text in listOf("play music", "some music", "something")) assertEquals(7, (say(text) as Set<*>).size, text)
        }
    }

    /** Cambiaron el idioma del teléfono con la app viva. */
    @Test fun theLanguageChanges() {
        val root = createTempDirectory("surco").toFile()
        val from = File(System.getProperty("surco.contrato"), "musica").walk().first { it.extension == "mp3" }
        repeat(1) { from.copyTo(File(root, "$it.mp3")) }
        var told = 0
        val folder = Folder(root)
        val library = Library(Store(JdbcSql()), folder) { told++ }
        English.use(null)
        library.scan()
        val before = library.status.version to folder.opened.get()
        val genres = library.shelf().discs.map { it.genre }
        English.use(json)
        library.relabel().join()
        assertEquals(before.first + 1 to before.second, library.status.version to folder.opened.get()) // sin volver a leer la música
        assertTrue(told >= 4)
        assertEquals(genres.map { tr(it) }, library.shelf().discs.map { it.genre })
        library.scan()
        assertEquals(before.first + 1, library.status.version) // una sola vez
    }
}
