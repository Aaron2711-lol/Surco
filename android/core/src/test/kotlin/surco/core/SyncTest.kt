package surco.core

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import com.sun.net.httpserver.HttpServer
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.URL
import java.nio.file.Files.createTempDirectory
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Surco en una computadora, el de verdad: el mismo programa, sin ventana. ask y tell son su propia página. */
class RealPc(music: File) : AutoCloseable {
    private val port = ServerSocket(0).use { it.localPort }
    private val data = createTempDirectory("surco-pc").toFile()
    private val program = ProcessBuilder("python3", "-W", "ignore", System.getProperty("surco.programa"), "--no-window", "--port", "$port", "--music", music.path)
        .apply { environment() += mapOf("XDG_DATA_HOME" to data.path, "LC_ALL" to "es_MX.UTF-8") }
        .redirectOutput(ProcessBuilder.Redirect.DISCARD).redirectError(ProcessBuilder.Redirect.DISCARD).start()
    val url: String
    val key: String

    init {
        until("que abra la biblioteca") { try { tracks().isNotEmpty() } catch (_: IOException) { false } }
        val s = tell("/api/subsonic/config", "enabled" to true, "port" to ServerSocket(0).use { it.localPort })
        url = "http://127.0.0.1:${s.getInt("port")}"
        key = s.getString("password")
    }

    fun ask(path: String): Any = JSONTokener(URL("http://127.0.0.1:$port$path").readText()).nextValue()

    fun tell(path: String, vararg body: Pair<String, Any>): JSONObject {
        val c = URL("http://127.0.0.1:$port$path").openConnection() as HttpURLConnection
        c.doOutput = true
        c.setRequestProperty("X-Surco", "1")
        c.outputStream.use { it.write(JSONObject(body.toMap()).toString().toByteArray()) }
        return JSONObject((if (c.responseCode < 400) c.inputStream else c.errorStream).readBytes().decodeToString())
    }

    fun tracks() = (ask("/api/library") as JSONObject).getJSONArray("albums").all().flatMap { (it as JSONObject).getJSONArray("tracks").all() }.map { it as JSONObject }

    /** Abre otra carpeta de música. */
    fun move(music: File) {
        val was = (ask("/api/status") as JSONObject).getInt("version")
        tell("/api/dirs", "dirs" to listOf(music.path))
        until("que escanee") { (ask("/api/status") as JSONObject).let { !it.getBoolean("scanning") && it.getInt("version") > was } }
    }

    override fun close() {
        program.destroy()
        program.waitFor()
        data.deleteRecursively()
    }
}

fun until(what: String, seconds: Int = 30, ready: () -> Boolean) {
    val end = System.nanoTime() + seconds * 1_000_000_000L
    while (!ready()) {
        check(System.nanoTime() < end) { "Se acabó el tiempo esperando $what" }
        Thread.sleep(50)
    }
}

/** Las listas, los favoritos y las reproducciones, entre un teléfono y una computadora que no tienen la misma música. */
class SyncTest {
    private val music = File(System.getProperty("surco.contrato"), "musica")
    private val here = createTempDirectory("surco-musica").toFile() // la de la computadora: no tiene «Straße»
    private var clock = 0.0
    private val phone = Store(JdbcSql()) { clock }
    private val folder = Folder(music).also { it.away = "$music/Compilados" } // al teléfono le falta «Verano»
    private val library = Library(phone, folder).also { it.scan() }
    private val pc: RealPc

    init {
        music.copyRecursively(here)
        File(here, "Straße").deleteRecursively()
        pc = RealPc(here)
    }

    @AfterTest fun close() {
        pc.close()
        here.deleteRecursively()
    }

    // ---------- los dos lados, con las canciones por su título
    private val titles = HashMap<String, String>() // clave → título
    private val keys: Map<String, String> = run {
        library.shelf().tracks.values.forEach { titles.putIfAbsent(it.pk, it.title) }
        pc.tracks().forEach { titles.putIfAbsent(it.getString("pk"), it.getString("title")) }
        titles.entries.associate { it.value to it.key }
    }

    private fun keys(vararg songs: String) = songs.map(keys::getValue)
    private fun names(keys: List<String>) = keys.map { titles[it] ?: it }

    private fun onPhone() = phone.playlists().associate { (if (it.favorites) "★ " else "") + it.name to names(it.items) }
    private fun everyList(from: RealPc = pc) = (from.ask("/api/playlists") as JSONArray).all().map { it as JSONObject }
    private fun lists(from: RealPc = pc) = everyList(from).filter { !it.optBoolean("auto") } // la que se arma sola no viaja: cada lado hace la suya
    private fun onPc(from: RealPc = pc) = lists(from).associate { (if (it.optBoolean("fav")) "★ " else "") + it.getString("name") to names(it.getJSONArray("items").all().map { k -> k as String }) }

    private fun mine(name: String) = phone.playlists().first { it.name == name }
    private fun theirs(name: String) = lists().first { it.getString("name") == name }.getInt("id")
    private fun make(name: String, vararg songs: String) = pc.tell("/api/playlists", "name" to name, "keys" to keys(*songs))
    private fun play(times: Int, song: String) = repeat(times) { pc.tell("/api/play", "pk" to keys.getValue(song)) }
    private fun playsOnPc(song: String, from: RealPc = pc) = from.tracks().first { it.getString("pk") == keys[song] }.getInt("plays")
    private fun playsHere(song: String) = phone.plays()[keys[song]] ?: 0

    private fun sync(web: Web = Http, with: RealPc = pc) = Sync(phone, library::shelf).run { run(Pc(with.url, with.key, web)); news }

    /** Lo que se le pide a la computadora. */
    private class Watched(private val meddle: (String) -> Unit = {}) : Web {
        val asked = ArrayList<String>()
        override fun ask(url: String, body: ByteArray?, headers: Map<String, String>) =
            Http.ask(url, body, headers).also { asked += url.substringAfterLast('/'); meddle(asked.last()) }
    }

    private val writes = setOf("createPlaylist", "updatePlaylist", "deletePlaylist", "star", "unstar", "scrobble")

    // ---------- la primera vez
    @Test fun theFirstTimeBothEndUpWithEverything() {
        phone.create("Viaje", keys("Uno", "Tres"))
        phone.create("rock", keys("Uno", "Parte 1.1"))
        phone.star(keys("Uno"), true)
        repeat(2) { phone.played(keys.getValue("Uno")) }
        make("Rock", "Parte 1.1", "Tres", "Tema 1")
        make("De la PC", "Tema 2", "Tres")
        pc.tell("/api/playlists/star", "keys" to keys("Tres"), "on" to true)
        play(3, "Uno")
        play(1, "Tres")

        assertTrue(sync())
        val rock = listOf("Uno", "Parte 1.1", "Tres", "Tema 1") // el teléfono se acuerda de «Tema 1» aunque no la tenga
        assertEquals(mapOf("Viaje" to listOf("Uno", "Tres"), "rock" to rock, "★ Favoritos" to listOf("Uno", "Tres"), "De la PC" to listOf("Tema 2", "Tres")), onPhone())
        assertEquals(mapOf("Viaje" to listOf("Uno", "Tres"), "Rock" to rock, "★ Favoritos" to listOf("Uno", "Tres"), "De la PC" to listOf("Tema 2", "Tres")), onPc())
        assertEquals(listOf(5, 1), listOf(playsOnPc("Uno"), playsOnPc("Tres")))
        assertEquals(listOf(5, 1), listOf(playsHere("Uno"), playsHere("Tres")))
    }

    @Test fun favoritesThatOnlyThePhoneHas() {
        phone.star(keys("Tres", "Uno"), true)
        sync()
        assertEquals(mapOf("★ Favoritos" to listOf("Tres", "Uno")), onPc())
        phone.star(keys("Parte 1.1"), true)
        phone.star(keys("Tres"), false)
        sync()
        assertEquals(mapOf("★ Favoritos" to listOf("Uno", "Parte 1.1")), onPc())
        assertEquals(onPc(), onPhone())
    }

    @Test fun anotherListWithTheSameSongsIsNotTheFavorites() {
        pc.tell("/api/playlists/star", "keys" to keys("Uno", "Tres"), "on" to true)
        Thread.sleep(1100) // Subsonic dice las fechas en segundos
        make("Igual", "Uno", "Tres")
        pc.tell("/api/playlists/${theirs("Favoritos")}/rename", "name" to "Las buenas")
        sync()
        assertEquals(mapOf("★ Favoritos" to listOf("Uno", "Tres"), "Igual" to listOf("Uno", "Tres")), onPhone())
    }

    // ---------- después
    @Test fun laterOnlyWhatChangedTravels() {
        phone.create("Viaje", keys("Uno", "Tres"))
        make("Rock", "Parte 1.1", "Tres", "Tema 1")
        make("Vieja", "Tema 2", "Uno")
        pc.tell("/api/playlists/star", "keys" to keys("Tres"), "on" to true)
        sync()

        phone.add(mine("Viaje").id, keys("Parte 2.1"))
        phone.remove(mine("Rock").id, listOf(0))
        pc.tell("/api/playlists/${theirs("Rock")}/add", "keys" to keys("Uno"))
        pc.tell("/api/playlists/${theirs("Vieja")}/rename", "name" to "Nueva")
        pc.tell("/api/playlists/${theirs("Nueva")}/move", "from" to 1, "to" to 0)
        pc.tell("/api/playlists/star", "keys" to keys("Tres"), "on" to false)
        phone.star(keys("Uno"), true)
        repeat(2) { phone.played(keys.getValue("Uno")) }
        play(3, "Uno")

        assertTrue(sync())
        val want = mapOf("Viaje" to listOf("Uno", "Tres", "Parte 2.1"), "Rock" to listOf("Tres", "Tema 1", "Uno"), "Nueva" to listOf("Uno", "Tema 2"), "★ Favoritos" to listOf("Uno"))
        assertEquals(want, onPhone())
        assertEquals(want, onPc())
        assertEquals(5 to 5, playsHere("Uno") to playsOnPc("Uno"))
    }

    @Test fun whenNothingChangedNothingIsWritten() {
        phone.create("Viaje", keys("Uno") + titles.entries.first { "straße" in it.key }.key)
        phone.create("Vacía", emptyList())
        phone.create("Solo del teléfono", titles.keys.filter { "straße" in it })
        phone.star(keys("Tres"), true)
        phone.played(keys.getValue("Uno"))
        sync()
        val quiet = Watched()
        assertFalse(sync(quiet))
        assertEquals(emptyList(), quiet.asked.filter { it in writes })
        assertEquals(setOf("Viaje", "★ Favoritos"), onPc().keys) // a la computadora no le sirve una lista de la que no tiene nada
    }

    @Test fun aDeletedListIsDeletedThereToo() {
        phone.create("Una", keys("Uno"))
        phone.create("Dos", keys("Tres"))
        phone.create("Tres", keys("Uno", "Tres"))
        sync()
        phone.delete(mine("Una").id)
        pc.tell("/api/playlists/${theirs("Dos")}/delete")
        assertTrue(sync())
        assertEquals(mapOf("Tres" to listOf("Uno", "Tres")), onPhone())
        assertEquals(onPhone(), onPc())
    }

    @Test fun aListThatChangedInTheOtherSideSurvives() {
        phone.create("Una", keys("Uno"))
        phone.create("Dos", keys("Tres"))
        phone.create("Tres", keys("Uno", "Tres"))
        sync()
        phone.delete(mine("Una").id)
        pc.tell("/api/playlists/${theirs("Una")}/add", "keys" to keys("Tema 1"))
        pc.tell("/api/playlists/${theirs("Dos")}/delete")
        phone.add(mine("Dos").id, keys("Uno"))
        sync()
        val want = mapOf("Una" to listOf("Uno", "Tema 1"), "Dos" to listOf("Tres", "Uno"), "Tres" to listOf("Uno", "Tres"))
        assertEquals(want, onPhone())
        assertEquals(want, onPc())
    }

    @Test fun aListMadeAgainWithTheSameNameIsAnother() {
        phone.create("Viaje", keys("Uno", "Tres"))
        play(1, "Uno")
        sync()
        pc.tell("/api/playlists/${theirs("Viaje")}/delete")
        make("Viaje", "Tema 1", "Tres")
        sync()
        assertEquals(mapOf("Viaje" to listOf("Tema 1", "Tres")), onPhone())
        assertEquals(onPhone(), onPc())
    }

    // ---------- música que solo tiene uno
    @Test fun aSongTheComputerDoesNotHaveStaysInThePhone() {
        val own = titles.keys.first { "straße" in it }
        phone.create("Viaje", listOf(own) + keys("Uno"))
        repeat(2) { sync() }
        assertEquals(mapOf("Viaje" to listOf("Uno")), onPc())
        pc.tell("/api/playlists/${theirs("Viaje")}/add", "keys" to keys("Tres"))
        sync()
        assertEquals(listOf(own) + keys("Uno", "Tres"), mine("Viaje").items)
        pc.move(music) // ahora sí la tiene
        sync()
        assertEquals(mapOf("Viaje" to names(listOf(own) + keys("Uno", "Tres"))), onPc())
    }

    @Test fun aComputerThatCannotFindItsMusicTakesNothingAway() {
        phone.create("Viaje", keys("Uno", "Tres"))
        phone.star(keys("Uno"), true)
        make("De la PC", "Tema 1", "Tres")
        sync()
        val before = onPhone()
        val empty = createTempDirectory("surco-nada").toFile()
        pc.move(empty) // el disco externo está desconectado
        assertEquals(emptyList(), pc.tracks())
        sync()
        assertEquals(before, onPhone())
        pc.move(here)
        sync()
        assertEquals(before, onPhone())
        assertEquals(before, onPc())
        empty.delete()
    }

    @Test fun aListWithNothingToPlayWaitsForItsMusic() {
        make("Verano", "Tema 1", "Tema 2")
        sync()
        assertEquals(emptyMap(), onPhone())
        folder.away = null
        library.scan()
        sync()
        assertEquals(mapOf("Verano" to listOf("Tema 1", "Tema 2")), onPhone())
    }

    /** Si faltan todas las listas a la vez y no hay cómo saber si es la misma computadora, no se borra nada. */
    @Test fun anotherComputerDeletesNothing() {
        phone.create("Viaje", keys("Uno", "Tres"))
        sync()
        RealPc(here).use { new ->
            sync(with = new)
            assertEquals(mapOf("Viaje" to listOf("Uno", "Tres")), onPhone())
            assertEquals(onPhone(), onPc(new))
        }
    }

    @Test fun aComputerThatStartedOverGetsItBack() {
        phone.create("Viaje", keys("Uno", "Tres"))
        phone.create("Otra", keys("Tres"))
        play(4, "Uno")
        phone.played(keys.getValue("Uno"))
        sync()
        val before = onPhone()
        RealPc(here).use { new ->
            sync(with = new)
            assertEquals(before, onPhone())
            assertEquals(before, onPc(new))
            assertEquals(5 to 5, playsHere("Uno") to playsOnPc("Uno", new))
        }
    }

    // ---------- las más escuchadas
    private val api = Api(library, phone, "9.9")
    private fun topHere() = api.playlists().firstOrNull { it.auto }?.let { names(it.items) }.orEmpty()
    private fun topThere() = everyList().firstOrNull { it.optBoolean("auto") }?.let { names(it.getJSONArray("items").all().map { k -> k as String }) }.orEmpty()

    /** Conecta la computadora a un ListenBrainz de mentiras, donde otra app apuntó estas canciones: cuántas veces cada una. */
    private fun elsewhere(vararg heard: Pair<String, Int>, body: () -> Unit) {
        var at = 1_767_200_000L
        val listens = heard.flatMap { (title, n) -> List(n) { title } }.map { title ->
            val track = JSONObject().put("track_name", title).put("artist_name", keys.getValue(title).substringBefore('|')).put("additional_info", JSONObject())
            JSONObject().put("listened_at", at++).put("track_metadata", track)
        }
        val site = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        site.createContext("/1/") { x ->
            val since = Regex("min_ts=(\\d+)").find(x.requestURI.query.orEmpty())?.groupValues?.get(1)?.toLong()
            val said = if (since == null) JSONObject().put("valid", true).put("user_name", "ana")
                else JSONObject().put("payload", JSONObject().put("listens", JSONArray(listens.filter { it.getLong("listened_at") > since })))
            val bytes = said.toString().toByteArray()
            x.sendResponseHeaders(200, bytes.size.toLong())
            x.responseBody.use { it.write(bytes) }
        }
        site.start()
        try {
            pc.tell("/api/listenbrainz/config", "enabled" to true, "token" to "bueno", "url" to "http://127.0.0.1:${site.address.port}")
            until("que lea el historial") { (pc.ask("/api/listenbrainz") as JSONObject).let { !it.getBoolean("busy") && !it.optBoolean("reading") && it.getString("user") == "ana" } }
            body()
        } finally {
            site.stop(0)
        }
    }

    @Test fun theMostPlayedAreTheSameOnBothSides() {
        assertEquals(emptyList(), topHere())
        play(4, "Uno")
        play(2, "Tema 1") // el teléfono no la tiene
        play(1, "Parte 1.1")
        repeat(3) { phone.played(keys.getValue("Tres")) }
        assertEquals(listOf("Tres"), topHere())
        assertTrue(sync())
        assertEquals(listOf("Uno", "Tres", "Tema 1", "Parte 1.1"), topThere())
        assertEquals(listOf("Uno", "Tres", "Parte 1.1"), topHere())
        assertEquals(emptyMap(), onPc()) // no se manda como si fuera una lista más
        assertEquals(emptyMap(), onPhone())
        assertFalse(sync())
        assertTrue(api.playlists().first().run { auto && id == 0L && name == "Más escuchadas" })
    }

    /** Lo que se oyó en otras apps se enseña igual en los dos lados, pero nunca se suma a lo que contó Surco: ListenBrainz también recibe eso. */
    @Test fun whatWasHeardElsewhere() = elsewhere("Uno" to 5, "Parte 2.1" to 2) {
        repeat(3) { phone.played(keys.getValue("Uno")) }
        play(1, "Tres")
        assertTrue(sync())
        assertEquals(3, playsHere("Uno"))
        assertEquals(listOf("Uno", "Parte 2.1", "Tres"), topHere())
        assertEquals(topThere(), topHere())
        fun shown(song: String) = JSONObject(library.json()).getJSONArray("albums").all().flatMap { (it as JSONObject).getJSONArray("tracks").all() }
            .map { it as JSONObject }.first { it.getString("pk") == keys[song] }.getInt("plays")
        assertEquals(listOf(5, 2, 1), listOf("Uno", "Parte 2.1", "Tres").map(::shown))
        assertEquals(listOf(5, 2, 1), listOf("Uno", "Parte 2.1", "Tres").map { playsOnPc(it) })
        val quiet = Watched()
        assertFalse(sync(quiet)) // otra vez: ni se cuenta doble ni cambia nada
        assertEquals(emptyList(), quiet.asked.filter { it in writes })
        repeat(4) { phone.played(keys.getValue("Uno")) }
        assertEquals(7, shown("Uno"))
        sync()
        assertEquals(7 to 7, playsHere("Uno") to playsOnPc("Uno"))
    }

    /** Que en la computadora se sepa cuándo sonó, no cuándo se sincronizó. */
    @Test fun theHourTravelsToo() {
        clock = 1_767_200_000.0
        phone.played(keys.getValue("Uno"))
        clock += 86400
        phone.played(keys.getValue("Tres"))
        sync()
        assertEquals(listOf("Tres", "Uno"), topThere())
        assertEquals(clock, everyList().first { it.optBoolean("auto") }.getDouble("created"))
        assertFalse(sync())
    }

    // ---------- la red falla y la gente no espera
    @Test fun aLostAnswerDoesNotCountTwice() {
        phone.create("Viaje", keys("Uno", "Tres"))
        repeat(3) { phone.played(keys.getValue("Uno")) }
        for (lost in listOf("scrobble", "createPlaylist")) {
            assertFailsWith<Trouble>(lost) { sync(Watched { if (it == lost) throw IOException("se cortó") }) }
        }
        sync()
        assertEquals(3 to 3, playsHere("Uno") to playsOnPc("Uno"))
        assertEquals(mapOf("Viaje" to listOf("Uno", "Tres")), onPc())
        assertEquals(onPc(), onPhone())
    }

    @Test fun playsThatNeverArrivedAreSentLater() {
        repeat(3) { phone.played(keys.getValue("Uno")) }
        val deaf = Web { url, body, headers -> if (url.endsWith("scrobble")) throw IOException("se cortó") else Http.ask(url, body, headers) }
        assertFailsWith<Trouble> { sync(deaf) }
        assertEquals(0, playsOnPc("Uno"))
        phone.played(keys.getValue("Uno"))
        sync()
        assertEquals(4 to 4, playsHere("Uno") to playsOnPc("Uno"))
    }

    @Test fun whatChangesInThePhoneMeanwhileIsNotLost() {
        val id = phone.create("Viaje", keys("Uno")).id
        make("Viaje", "Tres")
        var once = true
        sync(Watched { if (it == "createPlaylist" && once) phone.add(id, keys("Parte 1.1")).also { once = false } })
        assertEquals(keys("Uno", "Parte 1.1"), phone.playlist(id).items)
        sync()
        assertEquals(setOf("Uno", "Tres", "Parte 1.1"), names(phone.playlist(id).items).toSet())
        assertEquals(onPhone(), onPc())
    }

    @Test fun aListDeletedInThePhoneMeanwhileDoesNotStopTheRest() {
        val id = phone.create("Viaje", keys("Uno")).id
        phone.create("Otra", keys("Tres"))
        sync()
        phone.add(id, keys("Tres"))
        phone.add(mine("Otra").id, keys("Uno"))
        var once = true
        sync(Watched { if (it == "createPlaylist" && once) phone.delete(id).also { once = false } })
        assertEquals(mapOf("Otra" to listOf("Tres", "Uno")), onPhone())
        sync()
        assertEquals(onPhone(), onPc())
    }

    @Test fun manyPlaysTravelTogether() {
        repeat(450) { phone.played(keys.getValue("Uno")) }
        val w = Watched()
        sync(w)
        assertEquals(450, playsOnPc("Uno"))
        assertTrue(w.asked.count { it == "scrobble" } < 10)
    }
}
