package surco.core

import org.json.JSONObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** La conversación entre la página y el reproductor: el contrato de android/README.md. */
class RemoteTest {
    private class Tape : Engine {
        val calls = ArrayList<String>()
        override var index = 0
        override var playing = false
        override var position = 0.0
        override val duration = 200.0
        override fun open(ids: List<String>, i: Int) { calls += "abrir $ids $i"; index = i; playing = true; position = 0.0 }
        override fun expect(ids: List<String>, i: Int) { calls += "viene $ids $i" }
        override fun swap(ids: List<String>, i: Int) { calls += "cola $ids $i"; index = i }
        override fun play() { playing = true }
        override fun pause() { playing = false }
        override fun seek(t: Double) { position = t }
        override fun level(x: Double) = Unit
        override fun stopAtEnd(on: Boolean) = Unit
    }

    private val tape = Tape()
    private val sent = ArrayList<JSONObject>()
    private val store = Store(JdbcSql())
    private val ear: Ear = Ear({ LONG[it] }, { 1_767_200_000.0 }, {}) { id, at -> remote.count(id, at) }
    private val remote: Remote = Remote(tape, store, { "pk-$it" }, ear = ear) { sent += JSONObject(it) }
    private fun page(json: String) = remote.receive(JSONObject(json))
    private val open = """{"op":"abrir","v":2,"ids":["a","b","c"],"i":1,"luego":0,"ctx":{"album":"x"}}"""

    @Test fun nothingIsSentUntilThePageSaysHello() {
        remote.moved()
        assertTrue(sent.isEmpty())
        page("""{"op":"hola","v":1}""")
        assertEquals("estado", sent.single().getString("ev"))
        assertFalse(sent.single().has("cola"))
    }

    @Test fun everyOrderIsAnsweredWithItsNumber() {
        page("""{"op":"hola","v":1}""")
        page(open)
        page("""{"op":"pausa","v":3}""")
        page("""{"op":"ir","v":4,"t":42.5}""")
        page("""{"op":"play","v":5}""")
        assertEquals(listOf(1, 2, 3, 4, 5), sent.map { it.getInt("v") })
        assertEquals(listOf(false, true, false, false, true), sent.map { it.getBoolean("suena") })
        assertEquals(listOf("abrir [a, b, c] 1"), tape.calls)
        assertEquals(42.5, sent.last().getDouble("t"))
        assertEquals(200.0, sent.last().getDouble("d"))
        assertEquals(1, sent.last().getInt("i"))
    }

    @Test fun whichDiscIsPlayingInFull() {
        assertNull(remote.album)
        page(open)
        assertEquals("x", remote.album)
        assertEquals("x", Remote(Tape(), store, { it }) {}.album)
        page("""{"op":"abrir","v":3,"ids":["a"],"i":0,"luego":0,"ctx":{"list":7}}""")
        assertNull(remote.album)
        page("""{"op":"abrir","v":4,"ids":["a"],"i":0}""")
        assertNull(remote.album)
    }

    /** Lo que se pone completo, venga de la página o de otro lado, va a la repisa de la pantalla de inicio. */
    @Test fun whereTheMusicCameFrom() {
        val put = ArrayList<String>()
        val remote = Remote(Tape(), store, { it }, chosen = { put += it }) {}
        fun open(ctx: String) = remote.receive(JSONObject("""{"op":"abrir","v":3,"ids":["a"],"i":0,"luego":0,"ctx":$ctx}"""))
        assertNull(remote.from)
        open("""{"album":"x"}""")
        assertEquals("disco:x", remote.from)
        open("""{"list":7}""")
        assertEquals("lista:7", remote.from)
        assertEquals("lista:7", Remote(Tape(), store, { it }) {}.from) // también al volver a abrir la app
        open("{}")
        assertNull(remote.from)
        remote.adopt(Order(listOf("b"), 0, JSONObject("""{"list":-4}""")))
        assertEquals("lista:-4", remote.from)
        assertEquals(listOf("disco:x", "lista:7", "lista:-4"), put)
        remote.receive(JSONObject("""{"op":"abrir","v":4,"ids":["a"],"i":9,"ctx":{"album":"y"}}""")) // no se entiende: no hay pista 9
        assertEquals(3, put.size)
    }

    @Test fun someoneChoosesTheMusicFromTheCar() {
        page("""{"op":"hola","v":1}""")
        page(open)
        tape.calls.clear()
        remote.adopt(Order(listOf("x", "y"), 1, JSONObject("""{"album":"otro"}""")))
        assertEquals(listOf("viene [x, y] 1"), tape.calls) // al reproductor se la da Media3
        remote.moved()
        assertEquals("otro", remote.album)
        val m = sent.last()
        assertNull(same("cola", JSONObject("""{"ids":["x","y"],"i":1,"luego":0,"ctx":{"album":"otro"}}"""), m.optJSONObject("cola")))
        assertEquals(2, m.getInt("v")) // la página no dio ninguna orden nueva
        remote.moved()
        assertFalse(sent.last().has("cola"))
        remote.count("y", 1_767_200_000)
        assertEquals("contada" to "y", sent.last().let { it.getString("ev") to it.getString("id") })
        assertEquals(listOf("x", "y") to 1, Remote(Tape(), store, { it }) {}.saved()!!.let { it.ids to it.i })
    }

    @Test fun changingTheQueueDoesNotRestartTheSong() {
        page(open)
        page("""{"op":"cola","v":3,"ids":["b","z"],"i":0,"luego":1}""")
        assertEquals(listOf("abrir [a, b, c] 1", "cola [b, z] 0"), tape.calls)
    }

    @Test fun theSongEndedWhileThePageChangedTheQueue() {
        page(open)
        tape.index = 2 // acaba de empezar «c», pero la página todavía cree que suena «b» y pone «z» después de ella
        page("""{"op":"cola","v":3,"ids":["a","b","z","c"],"i":1,"luego":1}""")
        assertEquals("abrir [a, b, z, c] 2", tape.calls.last())
        page("""{"op":"cola","v":4,"ids":["b","z"],"i":0,"luego":1}""") // ya suena la que sigue: no hay que empezarla otra vez
        assertEquals("cola [b, z] 1", tape.calls.last())
        page("""{"op":"cola","v":5,"ids":["b"],"i":0,"luego":0}""") // quitó todo lo que seguía
        assertEquals("abrir [b] 0", tape.calls.last())
        assertFalse(tape.playing)
    }

    @Test fun aReloadedPageGetsItsQueueBack() {
        page(open)
        page("""{"op":"hola","v":1}""")
        check(listOf(same("cola", JSONObject(open), sent.single().getJSONObject("cola"))))
    }

    @Test fun theQueueSurvivesTheAppBeingKilled() {
        page(open)
        tape.index = 2
        tape.position = 77.0
        remote.mark()
        val later = Remote(Tape(), store, { it }) {}
        assertEquals(Saved(listOf("a", "b", "c"), 2, 77.0), later.saved())
        assertNull(Remote(Tape(), Store(JdbcSql()), { it }) {}.saved())
    }

    @Test fun aSongCountsOnceWhenHalfOfItSounded() {
        page("""{"op":"hola","v":1}""")
        page(open)
        sent.clear()
        fun counted() = sent.filter { it.getString("ev") == "contada" }.map { it.getString("id") }
        repeat(99) { remote.heard(1) }
        assertEquals(emptyList(), counted())
        repeat(80) { remote.heard(1) }
        assertEquals(listOf("b"), counted())
        remote.moved()
        repeat(6) { remote.heard(2) } // una corta
        assertEquals(listOf("b", "c"), counted())
        assertEquals(mapOf("pk-b" to 1, "pk-c" to 1), store.plays())
        assertEquals(setOf("pk-b", "pk-c"), store.lately(9).toSet())
        assertEquals(1_767_199_999.0, store.most().first().last) // cuándo empezó
    }

    @Test fun skippingIsNotListening() {
        page(open)
        repeat(12) { remote.heard(1) }
        remote.moved()
        repeat(4) { remote.heard(2) } // la adelantaron casi al final
        remote.moved()
        assertTrue(store.plays().isEmpty())
    }

    /** Para ListenBrainz cuenta lo que sonó, no en qué segundo va. */
    @Test fun theEarHearsEachSong() {
        val said = ArrayList<String>()
        val remote = Remote(tape, store, { "pk-$it" }, ear = Ear({ 10.0 }, { 100.0 }, { said += "empieza $it" }, { id, _ -> said += id })) {}
        remote.receive(JSONObject(open))
        repeat(4) { remote.heard(1) } // la adelantaron casi al final
        assertEquals(listOf("empieza b"), said)
        remote.heard(1)
        remote.moved()
        repeat(6) { remote.heard(2) }
        remote.receive(JSONObject(open)) // la misma de antes, desde el principio
        repeat(6) { remote.heard(1) }
        assertEquals(listOf("empieza b", "b", "empieza c", "c", "empieza b", "b"), said)
    }

    @Test fun saysWhichSongFailed() {
        page("""{"op":"hola","v":1}""")
        page(open)
        remote.failed(1)
        assertEquals("b", sent.last().getString("id"))
        assertEquals("falla", sent.last().getString("ev"))
    }

    @Test fun aFullPhoneDoesNotStopTheMusic() {
        val sql = Full(JdbcSql())
        val remote = Remote(tape, Store(sql), { "pk-$it" }) { sent += JSONObject(it) }
        sql.full = true
        remote.receive(JSONObject(open))
        remote.moved()
        remote.mark()
        remote.count("b", 1_767_200_000)
        assertTrue(tape.playing)
        assertEquals(listOf("abrir [a, b, c] 1"), tape.calls)
    }

    private companion object {
        val LONG = mapOf("a" to 200.0, "b" to 200.0, "c" to 12.0)
    }

    /** Un teléfono sin espacio: se puede leer, pero no escribir. */
    private class Full(private val sql: Sql) : Sql by sql {
        var full = false
        override fun run(sql: String, vararg args: Any?) = if (full) throw IllegalStateException("database or disk is full") else this.sql.run(sql, *args)
    }

    @Test fun nonsenseIsIgnored() {
        page("""{"op":"hola","v":1}""")
        page(open)
        val before = tape.calls.size
        for (bad in listOf("""{}""", """{"op":"volar","v":9}""", """{"op":"abrir","v":3}""", """{"op":"abrir","v":3,"ids":[],"i":0}""",
            """{"op":"abrir","v":3,"ids":["a"],"i":4}""", """{"op":"ir","v":3,"t":"x"}""", """{"op":7}""")) page(bad)
        assertEquals(before, tape.calls.size)
        assertEquals(0.0, tape.position)
        page("""{"op":"hola","v":1}""")
        assertEquals(3, sent.last().getJSONObject("cola").getJSONArray("ids").length())
    }
}
