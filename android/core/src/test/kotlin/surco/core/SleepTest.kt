package surco.core

import org.json.JSONObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** El temporizador para dormir. */
class SleepTest {
    private class Tape : Engine {
        override var index = 0
        override var playing = true
        override val position = 0.0
        override val duration = 200.0
        var level = 1.0
        var stops = false
        override fun open(ids: List<String>, i: Int) = Unit
        override fun swap(ids: List<String>, i: Int) = Unit
        override fun play() { playing = true }
        override fun pause() { playing = false }
        override fun seek(t: Double) = Unit
        override fun expect(ids: List<String>, i: Int) = Unit
        override fun level(x: Double) { level = x }
        override fun stopAtEnd(on: Boolean) { stops = on }
    }

    private val tape = Tape()
    private var now = 1000.0
    private var alarm: Double? = null
    private val sent = ArrayList<JSONObject>()
    private val remote = Remote(tape, Store(JdbcSql()), { it }, { now }, { alarm = now + it }) { sent += JSONObject(it) }.apply { receive(JSONObject("""{"op":"hola"}""")) }
    private fun set(json: String) = remote.receive(JSONObject("""{"op":"dormir",$json}""".replace(",}", "}")))
    private val left get() = sent.last().opt("duerme").let { (it as? Number)?.toDouble() ?: it }

    /** Deja pasar el tiempo, y despierta al temporizador cuando lo pidió. Lo que se oía en cada momento: (segundo, volumen). */
    private fun pass(seconds: Double): List<Pair<Double, Double>> {
        val heard = ArrayList<Pair<Double, Double>>()
        val end = now + seconds
        while (alarm != null && alarm!! <= end) {
            now = alarm!!
            alarm = null
            remote.sleep.tick()
            if (tape.playing) heard += now - 1000 to tape.level
        }
        now = end
        return heard
    }

    @Test fun theMusicGoesDownAndStops() {
        set(""""min":30""")
        assertEquals(1800.0, left)
        assertTrue(pass(1789.0).isEmpty())
        remote.tell()
        assertEquals(11.0, left)
        val down = pass(10.9)
        assertTrue(down.first().first >= 1790 && down.size > 50, "$down")
        assertTrue(down.zipWithNext().all { (a, b) -> a.second >= b.second && a.second - b.second < 0.05 }, "$down")
        assertTrue(down.last().second < 0.05 && tape.playing)
        pass(0.2)
        assertFalse(tape.playing)
        assertFalse(sent.last().has("duerme"))
        pass(5.0)
        assertEquals(1.0, tape.level) // la próxima vez suena como siempre
        assertNull(alarm)
    }

    @Test fun ifItWasAlreadyPausedNothingHappens() {
        set(""""min":1""")
        tape.playing = false
        pass(100.0)
        assertFalse(sent.last().has("duerme"))
        assertEquals(1.0, tape.level)
        tape.playing = true
        pass(1000.0)
        assertTrue(tape.playing)
    }

    @Test fun changingYourMind() {
        set(""""min":1""")
        pass(55.0)
        assertTrue(tape.level < 0.6)
        set(""""min":15""") // un rato más
        assertEquals(1.0, tape.level)
        assertEquals(900.0, left)
        pass(895.0)
        set("")
        assertEquals(1.0, tape.level)
        assertFalse(sent.last().has("duerme"))
        pass(10_000.0)
        assertTrue(tape.playing)
    }

    @Test fun whenTheSongEnds() {
        set(""""min":1""")
        set(""""fin":true""")
        assertEquals("fin", left)
        assertTrue(tape.stops)
        pass(1000.0)
        assertTrue(tape.playing)
        tape.playing = false
        remote.slept() // el reproductor se detuvo al terminar la pista
        assertFalse(sent.last().has("duerme"))
        assertFalse(tape.stops)
        set(""""fin":true""")
        set("")
        assertFalse(tape.stops)
    }

    @Test fun nonsenseTurnsItOff() {
        for (bad in listOf(""""min":0""", """"min":-3""", """"min":"x"""", """"min":null""", """"fin":false""")) {
            set(""""min":5""")
            set(bad)
            assertFalse(sent.last().has("duerme"), bad)
        }
    }
}
