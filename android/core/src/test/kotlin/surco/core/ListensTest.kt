package surco.core

import org.json.JSONObject
import java.io.File
import java.io.IOException
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Cuándo cuenta una canción como escuchada. */
class EarTest {
    private var time = 5000.0
    private val said = ArrayList<String>()
    private val ear = Ear({ LONG[it] }, { time }, { said += "empieza $it" }, { id, at -> said += "$id $at" })
    private fun play(id: String, seconds: Int) = repeat(seconds) {
        time++
        ear.second(id)
    }

    @Test fun halfOfTheSong() {
        play("corta", 49)
        assertEquals(listOf("empieza corta"), said)
        play("corta", 51)
        assertEquals(listOf("empieza corta", "corta 5000"), said) // con la hora en que empezó, y una sola vez
    }

    @Test fun orFourMinutes() {
        play("larga", 239)
        assertEquals(1, said.size)
        play("larga", 1)
        assertEquals("larga 5000", said.last())
    }

    @Test fun aPauseDoesNotChangeWhenItBegan() {
        play("corta", 30)
        time += 3600
        play("corta", 20)
        assertEquals("corta 5000", said.last())
    }

    @Test fun aFileThatDoesNotSayHowLongItIs() {
        play("rara", 239)
        assertEquals(listOf("empieza rara"), said)
        play("rara", 1)
        assertEquals("rara 5000", said.last())
    }

    @Test fun eachTimeItStartsIsAnother() {
        play("corta", 60)
        ear.fresh()
        play("corta", 60)
        assertEquals(listOf("empieza corta", "corta 5000", "empieza corta", "corta 5060"), said)
        ear.fresh()
        play("nadie", 60) // ya no está en la biblioteca
        assertEquals("empieza nadie", said.last())
    }

    private companion object {
        val LONG = mapOf("corta" to 100.0, "larga" to 3000.0, "rara" to 0.0)
    }
}

/** El complemento de ListenBrainz, contra un servicio de mentiras que contesta como dice su documentación. */
class ListensTest {
    private class Ask(val url: String, val body: JSONObject?, val headers: Map<String, String>)

    private val file = File.createTempFile("surco", ".json").also { it.delete() }
    private val store = Store(JdbcSql())
    private val library = Library(store, Folder(File(System.getProperty("surco.contrato"), "musica"))).also { it.scan() }
    private var time = 1_767_200_000.0
    private val asked = ArrayList<Ask>()
    private val rested = ArrayList<Double>()
    private var told = 0
    private val waiting = ArrayDeque<() -> Unit>()
    private var later = false
    private var answer: (Ask) -> Reply = { a ->
        if ("validate-token" in a.url) Reply(200, if (a.headers["Authorization"] == "Token bueno") """{"code":200,"message":"Token valid.","valid":true,"user_name":"ana"}"""
            else """{"code":200,"message":"Token invalid.","valid":false}""")
        else Reply(200, """{"status":"ok"}""")
    }

    private val web = Web { url, body, headers -> Ask(url, body?.let { JSONObject(it.decodeToString()) }, headers).let { asked += it; answer(it) } }
    private fun open() = Listens(Secrets(file), store, "9.9", web, { time }, { rested += it; time += it }, { if (later) waiting += it else it() }) { told++ }
    private val brainz = open()

    @AfterTest fun clean() { file.delete() }

    private fun set(vararg body: Pair<String, Any>) = brainz.set(JSONObject(body.toMap()))
    private fun alone(s: Song) = assemble(listOf(s), listOf("/Music")).single().tracks.single()
    private fun connect() = set("token" to " bueno ").also { asked.clear() }
    private val some = library.shelf().tracks.values.first { it.artist.isNotEmpty() && it.song.album != null }
    private fun payload(i: Int = asked.lastIndex) = asked[i].body!!.getJSONArray("payload").all().map { it as JSONObject }

    @Test fun itIsOffUntilAsked() {
        brainz.began(some)
        brainz.heard(some, 1_767_199_900)
        brainz.wake()
        assertTrue(asked.isEmpty())
        assertNull(same("estado", JSONObject("""{"enabled":false,"user":"","waiting":0,"busy":false,"error":""}"""), brainz.json()))
        set("enabled" to true) // todavía no hay cuenta
        brainz.heard(some, 1_767_199_900)
        assertTrue(asked.isEmpty())
        assertEquals(0, store.waiting())
    }

    @Test fun connecting() {
        val r = set("token" to " bueno ")
        assertEquals("https://api.listenbrainz.org/1/validate-token", asked.single().url)
        assertNull(asked[0].body)
        assertNull(same("estado", JSONObject("""{"enabled":true,"user":"ana","waiting":0,"busy":false,"error":""}"""), r))
        assertFalse("bueno" in r.toString())
        assertTrue(Regex("""Surco/9\.9 \( https://\S+ \)""").matches(asked[0].headers["User-Agent"]!!))
        assertEquals("ana", open().json().getString("user")) // se recuerda
    }

    @Test fun aWrongToken() {
        assertEquals("Falta el token.", assertFailsWith<Refused> { set("token" to "  ") }.message)
        assertEquals("Ese token no está bien copiado.", assertFailsWith<Refused> { set("token" to "a\r\nX: y") }.message)
        assertTrue(asked.isEmpty())
        val r = set("token" to "malo")
        assertEquals("ListenBrainz no reconoce tu token. Cópialo otra vez.", r.getString("error"))
        assertEquals("", r.getString("user"))
        connect()
        assertEquals("ana", set("token" to "malo").getString("user")) // no se pierde el que servía
    }

    @Test fun withoutInternetItCannotConnect() {
        answer = { throw IOException() }
        assertEquals("No pude conectarme a ListenBrainz.", set("token" to "bueno").getString("error"))
    }

    @Test fun whatIsSent() {
        connect()
        brainz.began(some)
        assertEquals("https://api.listenbrainz.org/1/submit-listens", asked.single().url)
        assertEquals("Token bueno", asked[0].headers["Authorization"])
        assertEquals("application/json", asked[0].headers["Content-Type"])
        assertEquals("playing_now", asked[0].body!!.getString("listen_type"))
        val about = JSONObject().put("artist_name", some.artist).put("track_name", some.title).put("release_name", some.home.title).put("additional_info", JSONObject()
            .put("media_player", "Surco").put("media_player_version", "9.9").put("submission_client", "Surco").put("submission_client_version", "9.9")
            .put("duration_ms", Math.round(some.song.duration * 1000)).put("tracknumber", "${some.track}"))
        assertNull(same("ahora", JSONObject().put("track_metadata", about), payload().single()))
        brainz.heard(some, 1_767_199_900)
        assertEquals("single", asked.last().body!!.getString("listen_type"))
        assertNull(same("escuchada", JSONObject().put("listened_at", 1_767_199_900).put("track_metadata", about), payload().single()))
        assertEquals(0, store.waiting())
    }

    /** Lo que Surco deduce de las carpetas para mostrar algo no es información: en ListenBrainz solo ensuciaría. */
    @Test fun whatIsNotKnownIsNotSent() {
        connect()
        val nobody = alone(some.song.copy(path = "/Music/x/suelta.mp3", artist = null, albumartist = null, album = null))
        assertEquals("Music" to "x", nobody.home.let { it.artist to it.title })
        brainz.began(nobody)
        brainz.heard(nobody, 1_767_199_900)
        assertTrue(asked.isEmpty())
        brainz.heard(alone(some.song.copy(path = "/Music/x/suelta.mp3", artist = null, albumartist = "Banda", album = null)), 1_767_199_900)
        val about = payload().single().getJSONObject("track_metadata")
        assertEquals("Banda", about.getString("artist_name"))
        assertFalse(about.has("release_name"))
    }

    @Test fun withoutInternetTheyWait() {
        connect()
        answer = { throw IOException() }
        for (i in 0 until 150) brainz.heard(some, 1_767_000_000L + i)
        assertEquals(150, brainz.json().getInt("waiting"))
        assertEquals("No pude conectarme a ListenBrainz.", brainz.json().getString("error"))
        asked.clear()
        answer = { Reply(200, "{}") }
        brainz.wake()
        assertEquals(listOf("import" to 100, "import" to 50), asked.map { it.body!!.getString("listen_type") to it.body.getJSONArray("payload").length() })
        assertEquals((0 until 150).map { 1_767_000_000L + it }, payload(0).plus(payload(1)).map { it.getLong("listened_at") }) // las más viejas primero
        assertEquals(0, brainz.json().getInt("waiting"))
        assertEquals("", brainz.json().getString("error"))
        assertTrue(rested.any { it > 0.9 }) // nunca más de una petición por segundo
        asked.clear()
        brainz.wake()
        assertTrue(asked.isEmpty())
    }

    /** Una que ListenBrainz no acepta no debe detener a las demás. */
    @Test fun aRefusedOneIsDropped() {
        connect()
        answer = { throw IOException() }
        for (i in 0 until 100) brainz.heard(some, if (i == 37) 7 else 1_767_000_000L + i)
        asked.clear()
        val arrived = ArrayList<Long>()
        answer = { a ->
            val at = a.body!!.getJSONArray("payload").all().map { (it as JSONObject).getLong("listened_at") }
            if (7L in at) Reply(400, """{"code":400,"error":"Value for key listened_at is too low."}""") else Reply(200, "{}").also { arrived += at }
        }
        brainz.wake()
        assertEquals((0 until 100).filter { it != 37 }.map { 1_767_000_000L + it }, arrived)
        assertEquals(0, store.waiting())
        assertTrue(asked.size < 20, "${asked.size} peticiones")
    }

    @Test fun theTokenStopsWorking() {
        connect()
        answer = { Reply(401, """{"code":401,"error":"Invalid authorization token."}""") }
        brainz.heard(some, 1_767_199_900)
        val r = brainz.json()
        assertEquals(listOf("", "ListenBrainz no reconoce tu token. Cópialo otra vez.", 1), listOf(r.getString("user"), r.getString("error"), r.getInt("waiting")))
        asked.clear()
        brainz.wake()
        assertTrue(asked.isEmpty())
        answer = { if ("validate" in it.url) Reply(200, """{"valid":true,"user_name":"ana"}""") else Reply(200, "{}") }
        set("token" to "otro") // y se va lo que esperaba
        assertEquals(0, store.waiting())
        assertEquals("Token otro", asked.last().headers["Authorization"])
    }

    @Test fun whenTheyAskToWait() {
        connect()
        var no = 2
        answer = { if (no-- > 0) Reply(429, "{}") { h -> if (h == "X-RateLimit-Reset-In") "7" else null } else Reply(200, "{}") }
        brainz.heard(some, 1_767_199_900)
        assertEquals(0, store.waiting())
        assertEquals(2, rested.count { it >= 7 })
        rested.clear()
        answer = { Reply(200, "{}") { h -> mapOf("X-RateLimit-Remaining" to "0", "X-RateLimit-Reset-In" to "4")[h] } }
        brainz.heard(some, 1_767_199_901)
        time += 1
        brainz.heard(some, 1_767_199_902)
        assertTrue(rested.last() in 3.0..4.5, "$rested")
    }

    @Test fun theirErrors() {
        connect()
        answer = { Reply(503, "<html>mantenimiento</html>") }
        brainz.heard(some, 1_767_199_900)
        assertEquals("ListenBrainz contestó con un error (503).", brainz.json().getString("error"))
        assertEquals(1, asked.size)
        assertEquals(1, store.waiting())
        answer = { Reply(200, "<html>el módem</html>") } // el Wi-Fi de un hotel, que contesta por todos
        assertEquals("ListenBrainz contestó con un error (200).", set("token" to "bueno").getString("error"))
        assertEquals(1, store.waiting())
    }

    @Test fun thePageAsksLikeAnythingElse() {
        val api = Api(library, store, "9.9", listens = brainz)
        assertFalse(JSONObject(api.get("/api/listenbrainz")!!).getBoolean("enabled"))
        assertEquals("Falta el token.", api.post("/api/listenbrainz/config", JSONObject("""{"token":""}"""))!!.getString("error"))
        assertEquals("ana", api.post("/api/listenbrainz/config", JSONObject("""{"token":"bueno"}"""))!!.getString("user"))
    }

    @Test fun offKeepsWhatWasWaiting() {
        connect()
        answer = { throw IOException() }
        brainz.heard(some, 1_767_199_900)
        set("enabled" to false)
        answer = { Reply(200, "{}") }
        asked.clear()
        brainz.heard(some, 1_767_199_950)
        brainz.wake()
        assertTrue(asked.isEmpty())
        assertEquals("ana", set("enabled" to true).getString("user"))
        assertEquals(listOf(1_767_199_900L), payload().map { it.getLong("listened_at") })
    }

    /** La red va por su cuenta: para cuando le toque, quizá ya suena otra. */
    @Test fun nowPlayingIsOnlyTheLastOne() {
        connect()
        later = true
        val other = library.shelf().tracks.values.last { it.artist.isNotEmpty() }
        brainz.began(some)
        brainz.began(other)
        while (waiting.isNotEmpty()) waiting.removeFirst()()
        assertEquals(listOf(other.title), asked.map { it.body!!.getJSONArray("payload").getJSONObject(0).getJSONObject("track_metadata").getString("track_name") })
    }

    @Test fun anotherServerThatSpeaksTheSame() {
        set("token" to "bueno", "url" to "http://192.168.1.71:42010/apis/listenbrainz/")
        assertEquals("http://192.168.1.71:42010/apis/listenbrainz/1/validate-token", asked.single().url)
        set("token" to "bueno")
        assertEquals("https://api.listenbrainz.org/1/validate-token", asked.last().url)
    }

    @Test fun endlessNamesFit() {
        connect()
        val song = some.song.copy(title = "ñ".repeat(9000), artist = "漢".repeat(9000), album = "🎵".repeat(9000))
        brainz.heard(alone(song), 1_767_199_900)
        assertTrue(payload().single().toString().toByteArray().size < 10_240)
    }
}
