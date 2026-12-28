package surco.core

import com.sun.net.httpserver.HttpServer
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/** Encontrar a la computadora y saber quién contestó. */
class PcTest {
    @Test fun addressesAsPeopleWriteThem() {
        for ((typed, want) in mapOf(
            "192.168.1.71" to "http://192.168.1.71:4533",
            "  192.168.1.71:4600 " to "http://192.168.1.71:4600",
            "http://192.168.1.71:4533/" to "http://192.168.1.71:4533",
            "HTTP://MiPC.local" to "http://MiPC.local:4533",
            "https://surco.ejemplo.mx/" to "https://surco.ejemplo.mx",
            "https://ejemplo.mx:8443/surco/" to "https://ejemplo.mx:8443/surco",
            "[fd00::7]" to "http://[fd00::7]:4533",
        )) assertEquals(want to null, readAddress(typed), typed)
    }

    /** Lo que dice el código QR trae la contraseña; y el botón de esa página abre la app con lo mismo. */
    @Test fun theCodeBringsThePassword() {
        assertEquals("http://192.168.1.71:4533" to "a-b_C9", readAddress("http://192.168.1.71:4533/#a-b_C9"))
        assertEquals("http://192.168.1.71:4533" to "ñ #", readAddress("surco://192.168.1.71:4533/#%C3%B1%20%23"))
    }

    @Test fun nonsenseIsRefused() {
        for (typed in listOf("", "   ", "hola mundo", "http://", "ftp://192.168.1.71", "javascript:alert(1)", "http://alguien:clave@192.168.1.71", "192.168.1.71:puerto", "file:///etc/passwd"))
            assertFailsWith<Refused>(typed) { readAddress(typed) }
    }

    @Test fun whoLivesAtHome() {
        fun home(ip: String) = isHome(InetAddress.getByName(ip))
        for (ip in listOf("192.168.1.71", "10.0.0.5", "172.16.0.1", "172.31.255.9", "169.254.3.4", "127.0.0.1", "100.64.0.1", "100.127.9.9", "fd12::1", "fe80::1", "::1")) assertTrue(home(ip), ip)
        for (ip in listOf("8.8.8.8", "172.32.0.1", "192.169.1.1", "100.63.0.1", "100.128.0.1", "2606:4700::1111")) assertTrue(!home(ip), ip)
    }

    @Test fun withoutEncryptionItNeverLeavesHome() {
        val e = assertFailsWith<Refused> { Http.ask("http://1.1.1.1/rest/ping", ByteArray(0), emptyMap()) }
        assertTrue("https" in e.message!!, e.message)
    }

    /** Un servidor que siempre contesta lo mismo. */
    private fun serving(code: Int, text: String, headers: Map<String, String> = emptyMap(), body: (String) -> Unit) {
        val s = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        s.createContext("/") { x ->
            assertTrue(x.requestBody.readBytes().isNotEmpty())
            headers.forEach(x.responseHeaders::set)
            x.sendResponseHeaders(code, text.toByteArray().size.toLong().let { if (it == 0L) -1 else it })
            x.responseBody.use { it.write(text.toByteArray()) }
        }
        s.start()
        try {
            body("http://127.0.0.1:${s.address.port}")
        } finally {
            s.stop(0)
        }
    }

    private fun answer(url: String) = assertFailsWith<Trouble>(url) { Pc(url, "clave").songs() }.message!!

    @Test fun whoAnswersIsNotSurco() {
        val other = "En esa dirección no contestó Surco."
        for ((code, text) in listOf(200 to "<html>El módem</html>", 404 to "", 500 to "ay", 200 to "{}", 200 to """{"subsonic-response":{"status":"ok","type":"navidrome"}}"""))
            serving(code, text) { assertEquals(other, answer(it), text) }
    }

    /** Mandar a otro lado es quedarse con la contraseña, o con el equipo de alguien más. */
    @Test fun aRedirectIsNotFollowed() {
        val hits = AtomicInteger()
        val s = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        s.createContext("/") { hits.incrementAndGet(); it.sendResponseHeaders(204, -1); it.close() }
        s.start()
        serving(302, "", mapOf("Location" to "http://127.0.0.1:${s.address.port}/rest/ping")) { answer(it) }
        s.stop(0)
        assertEquals(0, hits.get())
    }

    @Test fun nobodyIsThere() {
        val free = ServerSocket(0).use { it.localPort }
        assertTrue("¿Está encendida" in answer("http://127.0.0.1:$free"))
        assertTrue("¿Está encendida" in answer("http://no-existe.invalid:4533"))
    }

    @Test fun thePasswordIsWrong() = serving(200, """{"subsonic-response":{"status":"failed","type":"surco","error":{"code":40,"message":"x"}}}""") {
        assertEquals("La contraseña no es la que dice tu computadora.", answer(it))
    }

    @Test fun otherComplaintsAreRepeated() = serving(429, """{"subsonic-response":{"status":"failed","type":"surco","error":{"code":40,"message":"Demasiados intentos"}}}""") {
        assertEquals("Demasiados intentos", answer(it))
    }

    @Test fun hugeListsGoInParts() {
        val asked = ArrayList<Pair<String, List<String>>>()
        val web = Web { url, body, _ ->
            asked += url.substringAfterLast('/') to Regex("&song\\w+=(\\d+)").findAll(body!!.decodeToString()).map { it.groupValues[1] }.toList()
            Reply(200, """{"subsonic-response":{"status":"ok","type":"surco","playlist":{"id":"7","name":"x","created":"y"}}}""")
        }
        val songs = List(12_000) { "$it" }
        Pc("http://x", "clave", web).change("7", null, songs)
        assertEquals(listOf("createPlaylist", "updatePlaylist", "updatePlaylist", "getPlaylist"), asked.map { it.first })
        assertEquals(songs, asked.flatMap { it.second })
    }

    @Test fun theSameSongWithOtherTags() {
        fun song(title: String, artist: String, album: String, seconds: Double) = Song("/m/$artist/$album/$title.mp3", 0, 0, 0, title, artist, artist, album, null, null, 0, 0, seconds, "MP3", 0, 0, 0, 0, 0, null, Loudness(null, null, null, null))
        val shelf = Shelf(assemble(listOf(song("Norte", "Los Faros", "Marea", 200.0), song("Sur", "Los Faros", "Marea", 100.0), song("Este", "Los Faros", "Marea", 300.0)), listOf("/m")))
        val id = shelf.tracks.values.associate { it.title to it.id }
        fun far(id: String, title: String, album: String, seconds: Int) = FarSong(id, title, "Los Faros", album, "Los Faros", seconds, 0, 0, 0, null)
        val twins = Pairs(shelf, listOf(
            far(id.getValue("Norte"), "Norte", "Marea", 200), // la misma
            far("1", "norte", "Los éxitos", 200), // ya tiene pareja: esta es otra
            far("2", "SUR", "Marea (Deluxe)", 102), // la misma, de otra edición
            far("3", "Este", "En vivo", 380), // otra versión: dura más
        ))
        val key = shelf.tracks.values.associate { it.title to it.pk }
        assertEquals(mapOf(id.getValue("Norte") to key["Norte"], "1" to "los faros|los éxitos|norte", "2" to key["Sur"], "3" to "los faros|en vivo|este"), twins.key)
        assertEquals("2", twins.far[key["Sur"]])
        assertEquals(null, twins.far[key["Este"]])
    }
}
