package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.SocketTimeoutException
import java.nio.channels.SocketChannel
import java.nio.file.Files.createTempDirectory
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Bajar música al reloj, contra el Surco de verdad. */
class HaulTest {
    private val music = createTempDirectory("surco-musica").toFile().also { File(System.getProperty("surco.contrato"), "musica").copyRecursively(it) }
    private val pc = RealPc(music)
    private val far = Pc(pc.url, pc.key, app = "Surco reloj")
    private val dir = createTempDirectory("surco-caja").toFile()
    private val crate = Crate(dir)
    private val keys = pc.tracks().associate { it.getString("title") to it.getString("pk") }

    @AfterTest fun close() {
        pc.close()
        dir.deleteRecursively()
        music.deleteRecursively()
    }

    private fun make(name: String, vararg songs: String) = pc.tell("/api/playlists", "name" to name, "keys" to songs.map(keys::getValue))
    private fun list(name: String) = (pc.ask("/api/playlists") as JSONArray).all().map { it as JSONObject }.first { it.getString("name") == name }.getInt("id")
    private fun add(name: String) = far.packs().first { it.title == name }.let { crate.put(far.open(it.id, false)!!) }
    /** Como la agrega el reloj: solo sabe cómo se llama. */
    private fun want(name: String) = far.packs().first { it.title == name }.let { crate.put(Pack(it.id, false, it.title, it.artist, emptyList())) }
    private fun haul(web: Web = Http, room: Long = 0, rest: (Long) -> Unit = {}) = Haul(crate, Pc(pc.url, pc.key, web, "Surco reloj"), room, rest)
    private fun titles() = crate.packs.associate { p -> p.title to p.songs.map { it.title } }
    private fun files() = crate.file("x").parentFile.list().orEmpty().toSet()
    /** Los archivos de una canción en la computadora. */
    private fun original(title: String) = music.walk().filter { it.extension in AUDIO }.filter { f -> FileInput(RandomAccessFile(f, "r")).use { readTags(it, f.extension)[Field.TITLE] } == title }.toList()
    private fun plays(title: String) = pc.tracks().first { it.getString("title") == title }.getInt("plays")

    /** La red de verdad, con lo que cada prueba le haga a las descargas. */
    private class Meddled(private val meddle: (String, File, () -> Unit) -> Unit) : Web {
        override fun ask(url: String, body: ByteArray?, headers: Map<String, String>) = Http.ask(url, body, headers)
        override fun fetch(url: String, body: ByteArray?, headers: Map<String, String>, to: File, keep: () -> Boolean): Reply {
            var r: Reply? = null
            meddle(body!!.decodeToString(), to) { r = Http.fetch(url, body, headers, to, keep) }
            return r!!
        }
    }

    @Test fun whatThereIsToChoose() {
        make("Correr", "Uno", "Tres")
        far.packs().single { it.title == "Correr" }.run { assertEquals(listOf(false, 2, ""), listOf(disc, songs, artist)); assertTrue(seconds > 0) }
        val all = far.discs("alphabeticalByArtist")
        assertEquals((pc.ask("/api/library") as JSONObject).getJSONArray("albums").length(), all.size)
        assertTrue(all.all { it.disc && it.title.isNotEmpty() && it.songs > 0 })
        assertEquals(all.drop(2).map { it.id }, far.discs("alphabeticalByArtist", 2).map { it.id })
        val one = all.first { it.artist.isNotEmpty() }
        assertTrue(one.id in far.search(one.title).map { it.id })
        assertEquals(emptyList(), far.search("esto no está en ninguna parte"))
        far.open(one.id, true)!!.run { assertEquals(listOf(one.id, true, one.title, one.artist, one.songs), listOf(id, disc, title, artist, songs.size)) }
        assertNull(far.open("no-existe", true))
        assertNull(far.open("999", false))
    }

    @Test fun aListComesWhole() {
        make("Correr", "Uno", "Tres", "Tema 1", "Uno")
        add("Correr")
        val told = AtomicInteger()
        assertEquals("", Haul(crate, far, 0, {}) { told.incrementAndGet() }.run())
        assertTrue(told.get() >= 3)
        assertEquals(emptyList(), crate.missing())
        assertEquals(crate.packs[0].songs.map { it.id }.toSet(), files())
        for (t in crate.packs[0].songs) FileInput(RandomAccessFile(crate.file(t.id), "r")).use {
            val said = readTags(it, if (t.light) "mp3" else "opus")
            assertEquals(if (t.light) "MP3" else "Opus", said.codec, t.title)
            assertEquals(t.title, said[Field.TITLE]) // trae sus etiquetas
        }
        for (d in crate.packs[0].songs.map { it.disc }.toSet().filter { it.isNotEmpty() }) assertTrue(crate.cover(d).length() > 0, d)
    }

    /** El reloj apunta cuál quiere y la descarga averigua lo demás: así da igual que se apague la pantalla. */
    @Test fun onlyItsNameIsKnown() {
        make("Correr", "Uno", "Tres")
        want("Correr")
        assertEquals("", haul().run())
        assertEquals(mapOf("Correr" to listOf("Uno", "Tres")), titles())
        assertEquals(emptyList(), crate.missing())
        assertEquals(emptyList(), crate.bare())
    }

    @Test fun deletedThereBeforeItCame() {
        make("Correr", "Uno")
        make("Dormir", "Tema 1")
        want("Correr")
        want("Dormir")
        far.delete("${list("Correr")}")
        assertEquals("", haul().run())
        assertEquals(mapOf("Dormir" to listOf("Tema 1")), titles())
    }

    /** Lo que ya viene comprimido no se vuelve a comprimir. */
    @Test fun lightSongsAreCopied() {
        val title = pc.tracks().first { it.getString("codec") == "MP3" && it.optInt("kbps") in 1..200 }.getString("title")
        make("Ligera", title)
        add("Ligera")
        assertTrue(crate.packs[0].songs[0].light)
        assertEquals("", haul().run())
        assertEquals(original(title).single().length(), crate.file(crate.packs[0].songs[0].id).length())
    }

    @Test fun onlyWhatIsMissing() {
        make("Correr", "Uno", "Tres", "Tema 1")
        add("Correr")
        assertEquals("", haul().run())
        make("Otra", "Tres", "Tema 2")
        add("Otra")
        val asked = ArrayList<String>()
        assertEquals("", haul(Meddled { what, _, go -> synchronized(asked) { asked += what }; go() }).run())
        assertEquals(1, asked.count { "format=" in it })
    }

    /** Se va el Wi-Fi a media canción. */
    @Test fun aCutLeavesNothingByHalves() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        val tries = AtomicInteger()
        val waits = ArrayList<Long>()
        val cut = Meddled { what, to, go ->
            if ("format=" in what) {
                tries.incrementAndGet()
                File(to.path + ".parte").writeText("mitad")
                throw IOException("se cortó")
            } else go()
        }
        assertTrue("¿Está encendida" in haul(cut) { synchronized(waits) { waits += it } }.run())
        assertTrue(tries.get() >= 4 && waits == waits.sorted() || waits.size >= 3, "$tries $waits") // insistió, cada vez con más calma
        assertEquals(2, crate.missing().size)
        val once = AtomicInteger()
        assertEquals("", haul(Meddled { what, _, go -> if ("format=" in what && once.getAndIncrement() == 0) throw IOException("se cortó") else go() }).run())
        assertEquals(emptyList(), crate.missing())
        assertEquals(crate.packs[0].songs.map { it.id }.toSet(), files())
    }

    /** Convertir una canción pesada que está en la nube lleva minutos. La computadora sigue ahí, así que se le espera. */
    @Test fun aComputerThatTakesLong() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        val asked = AtomicInteger()
        val waits = AtomicInteger()
        val slow = Meddled { what, _, go -> if ("format=" in what && asked.getAndIncrement() < 20) throw SocketTimeoutException() else go() }
        assertEquals("", haul(slow) { waits.incrementAndGet() }.run())
        assertEquals(emptyList(), crate.missing())
        assertEquals(0, waits.get()) // cada intento ya la esperó un minuto
    }

    @Test fun aComputerThatNeverAnswers() {
        make("Correr", "Uno")
        add("Correr")
        assertTrue("¿Está encendida" in haul(Meddled { what, _, go -> if ("format=" in what) throw SocketTimeoutException() else go() }).run())
    }

    /** Dormida o fuera de la red no contesta ni que no: eso no es estar ocupada. */
    @Test fun asleepIsNotBusy() {
        ServerSocket(0, 1).use { s ->
            val line = List(4) { SocketChannel.open().apply { configureBlocking(false).also { connect(InetSocketAddress("127.0.0.1", s.localPort)) } } } // ya no cabe nadie más
            val e = assertFailsWith<IOException> { Http.ask("http://127.0.0.1:${s.localPort}/", null, emptyMap()) }
            assertFalse(e is SocketTimeoutException, "$e")
            line.forEach { it.close() }
        }
    }

    /** El Wi-Fi parpadea justo al abrir la lista. */
    @Test fun aBlinkIsNotTheEnd() {
        make("Correr", "Uno")
        want("Correr")
        val once = AtomicInteger()
        val blink = object : Web by Http {
            override fun ask(url: String, body: ByteArray?, headers: Map<String, String>) =
                if ("getPlaylist" in url && once.getAndIncrement() == 0) throw IOException("se cortó") else Http.ask(url, body, headers)
        }
        assertEquals("", haul(blink).run())
        assertEquals(emptyList(), crate.missing())
    }

    /** Una respuesta que dice medir más de lo que llegó. */
    @Test fun aShortAnswerIsNotASong() {
        ServerSocket(0).use { s ->
            Thread {
                s.accept().use { c ->
                    c.getInputStream().read(ByteArray(4000))
                    c.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Type: audio/ogg\r\nContent-Length: 1000\r\n\r\nOggS".toByteArray())
                }
            }.start()
            val to = File(dir, "corta")
            assertNotNull(runCatching { Http.fetch("http://127.0.0.1:${s.localPort}/", "x".toByteArray(), emptyMap(), to) { true } }.exceptionOrNull() as? IOException)
            assertEquals(listOf(false, false), listOf(to.exists(), File(to.path + ".parte").exists()))
        }
    }

    @Test fun stopping() {
        make("Correr", "Uno", "Tres", "Tema 1", "Tema 2", "Parte 1.1")
        add("Correr")
        lateinit var h: Haul
        h = haul(Meddled { what, _, go -> go(); if ("format=" in what) h.stop() })
        assertEquals("", h.run())
        assertTrue(crate.missing().size in 3..4, "${crate.missing().size}")
        assertTrue(files().none { it.endsWith(".parte") })
    }

    /** Detenerse no espera a que la computadora acabe con esa canción. */
    @Test fun stoppingHangsUp() {
        ServerSocket(0).use { s -> // recibe a cualquiera y no contesta nunca
            val keep = AtomicBoolean(true)
            val t = thread { assertFailsWith<IOException> { Http.fetch("http://127.0.0.1:${s.localPort}/", "x".toByteArray(), emptyMap(), File(dir, "lenta")) { keep.get() } } }
            Thread.sleep(500)
            assertTrue(t.isAlive)
            keep.set(false)
            t.join(3_000)
            assertFalse(t.isAlive)
        }
    }

    @Test fun thereIsNoRoom() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        assertEquals("El reloj está casi lleno. Quita algo para que quepa lo demás.", haul(room = Long.MAX_VALUE).run())
        assertEquals(2, crate.missing().size)
    }

    @Test fun theListChangedThere() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        haul().run()
        val uno = crate.packs[0].songs[0].id
        val id = list("Correr")
        pc.tell("/api/playlists/$id/rename", "name" to "Trotar")
        far.change("$id", null, pc.tracks().filter { it.getString("title") in setOf("Tres", "Tema 1") }.sortedByDescending { it.getString("title") }.map { it.getString("id") })
        assertEquals("", haul().run())
        assertEquals(mapOf("Trotar" to listOf("Tres", "Tema 1")), titles())
        assertFalse(crate.file(uno).exists())
        assertEquals(emptyList(), crate.missing())
    }

    /** Borrarla allá no se la quita al reloj; y una carpeta desconectada en la computadora deja las listas vacías por un rato. */
    @Test fun aListThatIsGoneStays() {
        make("Correr", "Uno", "Tres")
        make("Dormir", "Tema 1")
        add("Correr")
        add("Dormir")
        haul().run()
        far.delete("${list("Correr")}")
        far.change("${list("Dormir")}", null, emptyList())
        assertEquals("", haul().run())
        assertEquals(mapOf("Dormir" to listOf("Tema 1"), "Correr" to listOf("Uno", "Tres")), titles())
        assertEquals(3, files().size)
    }

    @Test fun aSongThatCannotCome() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        original("Uno").forEach { it.delete() } // hay copias
        assertEquals("1 canción no se pudo bajar.", haul().run())
        assertEquals(listOf("Uno"), crate.missing().map { it.title })
    }

    @Test fun whatWasHeardIsCountedOnce() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        val (uno, tres) = crate.packs[0].songs.map { it.id }
        crate.heard(uno, 1_767_200_000)
        crate.heard(uno, 1_767_200_300)
        crate.heard(tres, 1_767_200_600)
        haul().run()
        haul().run()
        assertEquals(2 to 1, plays("Uno") to plays("Tres"))
        assertEquals(emptyList(), crate.heard())
        assertEquals(1_767_200_600.0, top().getDouble("created")) // cuándo sonó, no cuándo lo contó el reloj
    }

    private fun top() = (pc.ask("/api/playlists") as JSONArray).all().map { it as JSONObject }.first { it.optBoolean("auto") }

    /** La que se arma sola en la computadora: el reloj la reconoce, y cuando cambia baja lo nuevo y borra lo que salió. */
    @Test fun theListThatFillsItself() {
        make("Correr", "Uno")
        assertEquals(emptyList(), far.packs().filter { it.auto })
        fun hear(times: Int, title: String) = repeat(times) { pc.tell("/api/play", "pk" to keys.getValue(title)) }
        hear(2, "Uno")
        hear(1, "Tres")
        val top = far.packs().single { it.auto }
        assertEquals(listOf("Más escuchadas", 2, false), listOf(top.title, top.songs, top.disc))
        crate.put(Pack(top.id, false, top.title, top.artist, emptyList()))
        assertEquals("", haul().run())
        assertEquals(mapOf("Más escuchadas" to listOf("Uno", "Tres")), titles())
        val before = files()
        hear(3, "Parte 1.1")
        assertEquals("", haul().run())
        assertEquals(mapOf("Más escuchadas" to listOf("Parte 1.1", "Uno", "Tres")), titles())
        assertEquals(3, files().size)
        assertTrue(files().containsAll(before))
    }

    /** Se avisa de cien en cien: si se corta a la mitad, las que ya se contaron no se vuelven a contar. */
    @Test fun aCutWhileTellingWhatWasHeard() {
        make("Correr", "Uno")
        add("Correr")
        repeat(150) { crate.heard(crate.packs[0].songs[0].id, 1_767_200_000L + it) }
        val times = AtomicInteger()
        val cut = object : Web by Http {
            override fun ask(url: String, body: ByteArray?, headers: Map<String, String>) =
                if ("scrobble" in url && times.getAndIncrement() > 0) throw IOException("se cortó") else Http.ask(url, body, headers)
        }
        assertTrue(haul(cut).run().isNotEmpty())
        haul().run()
        assertEquals(150, plays("Uno"))
    }

    @Test fun droppedWhileItWasComing() {
        make("Correr", "Uno", "Tres")
        add("Correr")
        assertEquals("", haul(Meddled { what, _, go -> go(); if ("format=" in what) crate.packs.firstOrNull()?.let { crate.drop(it.key) } }).run())
        assertEquals(emptyList(), crate.packs)
        assertEquals(emptySet(), files())
    }

    @Test fun addedWhileAnotherWasComing() {
        make("Correr", "Uno", "Tres")
        make("Dormir", "Tema 1")
        add("Correr")
        val once = AtomicInteger()
        assertEquals("", haul(Meddled { what, _, go -> go(); if ("format=" in what && once.getAndIncrement() == 0) want("Dormir") }).run())
        assertEquals(mapOf("Dormir" to listOf("Tema 1"), "Correr" to listOf("Uno", "Tres")), titles())
        assertEquals(emptyList(), crate.missing())
        assertEquals(emptyList(), crate.bare())
        assertEquals(3, files().size)
    }

    @Test fun theyChangedThePassword() {
        make("Correr", "Uno")
        add("Correr")
        pc.tell("/api/subsonic/newkey")
        assertEquals("La contraseña no es la que dice tu computadora.", haul().run())
    }
}
