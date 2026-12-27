package surco.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Random
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Lo que se le hace al sonido antes de darlo a la salida, muestra por muestra. */
class MixerTest {
    private val random = Random(3)

    private fun bytes(n: Int, fill: (ByteBuffer) -> Unit): ByteBuffer = ByteBuffer.allocate(n).order(ByteOrder.LITTLE_ENDIAN).also(fill).also { it.flip() }
    private fun floats(x: FloatArray) = bytes(x.size * 4) { b -> x.forEach { b.putFloat(it) } }
    private fun noise(n: Int) = FloatArray(n) { random.nextFloat() * 2 - 1 }

    /** Lo que sale, sacándolo en pedazos de cualquier tamaño. */
    private fun Mixer.drain(into: ArrayList<Float>) {
        while (true) {
            val b = bytes(channels * 4 * (1 + random.nextInt(700))) { it.position(it.limit()) }
            b.clear()
            if (take(b) == 0) return
            b.flip()
            while (b.hasRemaining()) into += b.getFloat()
        }
    }

    /** Mete la pista completa, a ratos y a pedazos, y va sacando lo que se pueda oír. */
    private fun Mixer.play(all: ByteBuffer, frame: Int, into: ArrayList<Float>) {
        while (all.hasRemaining()) {
            val some = all.duplicate().order(ByteOrder.LITTLE_ENDIAN)
            some.limit(minOf(all.limit(), all.position() + frame * (1 + random.nextInt(900))))
            put(some)
            all.position(some.position())
            drain(into)
        }
    }

    private fun near(want: FloatArray, got: List<Float>, off: Float = 0f) {
        assertEquals(want.size, got.size)
        val bad = want.indices.firstOrNull { abs(want[it] - got[it]) > off }
        assertEquals(null, bad, "la muestra $bad: quería ${bad?.let { want[it] }} y salió ${bad?.let { got[it] }}")
    }

    @Test fun everySampleAtItsLevel() {
        val x = noise(20_000)
        val out = ArrayList<Float>()
        val m = Mixer(44100, 2, 1000)
        m.start(Reel(44100, 2, 32, float = true, level = 0.25f))
        m.play(floats(x), 8, out)
        m.finish()
        m.drain(out)
        near(FloatArray(x.size) { x[it] * 0.25f }, out)
        assertEquals(0, m.ready + m.held)
    }

    @Test fun everyKindOfSample() {
        val want = floatArrayOf(0f, 0.5f, -0.5f, -1f, 0.25f, 0.75f)
        val kinds = mapOf(
            Reel(48000, 2, 8, false) to bytes(6) { b -> want.forEach { b.put((it * 128 + 128).toInt().toByte()) } },
            Reel(48000, 2, 16, false) to bytes(12) { b -> want.forEach { b.putShort((it * 32768).toInt().toShort()) } },
            Reel(48000, 2, 24, false) to bytes(18) { b -> want.forEach { val v = (it * 8388608).toInt(); b.put(v.toByte()).put((v shr 8).toByte()).put((v shr 16).toByte()) } },
            Reel(48000, 2, 32, false) to bytes(24) { b -> want.forEach { b.putInt((it * 2147483648.0).toInt()) } },
            Reel(48000, 2, 32, true) to floats(want),
        )
        for ((reel, data) in kinds) {
            val out = ArrayList<Float>()
            val m = Mixer(48000, 2, 100)
            m.start(reel)
            m.play(data, 2 * reel.bits / 8, out)
            near(want, out)
        }
    }

    @Test fun oneChannelGoesToBothEars() {
        val out = ArrayList<Float>()
        val m = Mixer(48000, 2, 100)
        m.start(Reel(48000, 1, 32, true, level = 2f))
        m.play(floats(floatArrayOf(0.1f, -0.2f)), 4, out)
        near(floatArrayOf(0.2f, 0.2f, -0.4f, -0.4f), out)
    }

    @Test fun theFillingOfTheEncoderIsNotHeard() {
        val x = noise(6000)
        val out = ArrayList<Float>()
        val m = Mixer(44100, 2, 900)
        m.start(Reel(44100, 2, 32, true, skip = 576, drop = 300))
        m.play(floats(x), 8, out)
        assertEquals(0, m.ready + m.held) // y al final hay algo que puede ser relleno: ni se oye ni se cuenta
        m.finish()
        m.drain(out)
        near(x.copyOfRange(576 * 2, x.size - 300 * 2), out)
    }

    @Test fun oneSongAfterAnotherWithoutAGap() {
        val a = noise(5000)
        val b = noise(5000)
        val out = ArrayList<Float>()
        val m = Mixer(44100, 2, 700)
        m.start(Reel(44100, 2, 32, true, drop = 100, level = 0.5f))
        m.play(floats(a), 8, out)
        assertEquals(2400, m.start(Reel(44100, 2, 32, true, skip = 50))) // en qué cuadro empieza a oírse
        m.play(floats(b), 8, out)
        m.finish()
        m.drain(out)
        near(FloatArray(4800) { a[it] * 0.5f } + b.copyOfRange(100, 5000), out)
    }

    @Test fun startingOverForgetsWhatWasWaiting() {
        val out = ArrayList<Float>()
        val m = Mixer(44100, 2, 700)
        m.start(Reel(44100, 2, 32, true))
        m.put(floats(noise(1000)))
        m.clear()
        assertEquals(0, m.ready + m.held)
        m.drain(out)
        assertEquals(emptyList(), out)
        val x = noise(100)
        assertEquals(0, m.start(Reel(44100, 2, 32, true)))
        m.play(floats(x), 8, out)
        near(x, out)
    }

    @Test fun aFileThatLiesAboutItsFillingDoesNotStopTheMusic() {
        val out = ArrayList<Float>()
        val m = Mixer(44100, 2, 700)
        m.start(Reel(44100, 2, 32, true, drop = 1_000_000))
        m.play(floats(noise(10_000)), 8, out)
        assertTrue(out.size > 8000)
    }

    @Test fun theClockFollowsWhatIsHeard() {
        val m = Marks()
        m.put(0, 5_000)
        m.put(1_000, 90_000)
        m.put(3_000, 0)
        assertEquals(listOf(5_000L, 5_999L, 90_000L, 90_250L, 0L, 7L), listOf(0L, 999L, 1_000L, 1_250L, 3_000L, 3_007L).map(m::real))
        m.clear()
        m.put(70, 100)
        assertEquals(130, m.real(100))
    }

    // ---------- mezclar una canción con la siguiente
    private fun quiet(n: Int) = FloatArray(n) { random.nextFloat() * 0.6f - 0.3f }

    /** Una pista de n cuadros, que dice durar length. */
    private fun reel(n: Int, blend: Boolean = true, length: Int = n, rate: Int = 1000, drop: Int = 0) =
        Reel(rate, 2, 32, true, drop = drop, length = length.toLong(), left = length.toLong(), blend = blend)

    /** Como en el teléfono: siempre hay música guardada, y solo sale un poco cuando ya no cabe más. */
    private fun together(vararg songs: Pair<FloatArray, Reel>, fade: Int = 600): Pair<List<Float>, List<Long>> {
        val out = ArrayList<Float>()
        val m = Mixer(1000, 2, fade + 400, fade)
        val starts = songs.map { (x, r) ->
            val all = floats(x)
            m.start(r).also {
                m.put(all)
                while (all.hasRemaining()) {
                    val b = bytes(80 * 8) { it.position(it.limit()) }.apply { clear() }
                    assertTrue(m.take(b) > 0, "se atoró")
                    b.flip()
                    while (b.hasRemaining()) out += b.getFloat()
                    m.put(all)
                }
            }
        }
        m.finish()
        m.drain(out)
        return out to starts
    }

    /** Lo que debe salir donde se juntan n cuadros. */
    private fun blended(a: FloatArray, b: FloatArray, n: Int) = FloatArray(a.size + b.size - n * 2) { i ->
        val j = i - (a.size - n * 2)
        if (j < 0) a[i] else if (i >= a.size) b[j] else ((j / 2 + 0.5) / n * PI / 2).let { (a[i] * cos(it) + b[j] * sin(it)).toFloat() }
    }

    @Test fun oneSongFadesIntoTheNext() {
        val a = quiet(5000)
        val b = quiet(4000)
        val (out, starts) = together(a to reel(2500), b to reel(2000))
        near(blended(a, b, 600), out, 1e-6f)
        assertEquals(listOf(0L, 1900L), starts)
    }

    @Test fun theSongsOfADiscFollowEachOtherUntouched() {
        val a = quiet(5000)
        val b = quiet(4000)
        val (out, starts) = together(a to reel(2500), b to reel(2000, blend = false))
        near(a + b, out)
        assertEquals(listOf(0L, 2500L), starts)
    }

    @Test fun aShortSongIsAtLeastHalfHeard() {
        val a = quiet(5000)
        val b = quiet(600)
        val c = quiet(5000)
        val (out, starts) = together(a to reel(2500), b to reel(300), c to reel(2500))
        near(blended(blended(a, b, 150), c, 150), out, 1e-6f)
        assertEquals(listOf(0L, 2350L, 2500L), starts)
    }

    @Test fun theLengthMayBeWrong() {
        val a = quiet(5000)
        val b = quiet(4000)
        for (length in listOf(2400, 2600, 5000)) near(blended(a, b, 600), together(a to reel(2500, length = length), b to reel(2000)).first, 1e-6f)
        near(a + b, together(a to reel(2500, length = 0), b to reel(2000)).first) // no lo dice: no se arriesga
    }

    @Test fun theFillingOfTheEncoderIsNotMixed() {
        val a = quiet(5000)
        val b = quiet(4000)
        val (out, _) = together((a + quiet(200)) to reel(2600, drop = 100), b to reel(2000))
        near(blended(a, b, 600), out, 1e-6f)
    }

    @Test fun onlyTheEndWaits() {
        val m = Mixer(1000, 2, 800, 600)
        val out = ArrayList<Float>()
        m.start(reel(2500))
        val x = floats(quiet(5000))
        m.put(x)
        m.drain(out)
        assertEquals(1600, out.size) // la música empieza de inmediato, no cuando ya hay para mezclar
        m.play(x.slice().order(ByteOrder.LITTLE_ENDIAN).also { it.limit(1200 * 8) }, 8, out)
        assertEquals(1900 * 2, out.size)
        assertEquals(0 to 100, m.ready.toInt() to m.held.toInt())
        m.hurry() // la que sigue no llegó: lo guardado sale, y ya no se mezcla
        assertEquals(100 to 0, m.ready.toInt() to m.held.toInt())
        assertEquals(2000, m.start(reel(2000)))
    }

    @Test fun comingInNearTheEnd() {
        val a = quiet(800)
        val b = quiet(4000)
        val m = Mixer(1000, 2, 800, 600)
        val out = ArrayList<Float>()
        m.start(Reel(1000, 2, 32, true, length = 2500, left = 400)) // un salto a mano a los últimos 400 cuadros
        m.play(floats(a), 8, out)
        assertEquals(200, m.start(reel(2000)))
        m.play(floats(b), 8, out)
        m.finish()
        m.drain(out)
        near(blended(a, b, 200), out, 1e-6f)
    }

    @Test fun aBrokenSongInTheMiddle() {
        val a = quiet(5000)
        val b = quiet(4000)
        val (out, _) = together(a to reel(2500), quiet(100) to reel(2000), b to reel(2000)) // decía 2000 y traía 50
        assertTrue(out.size >= (2500 - 600 * 2 + 2000) * 2 && out.all { abs(it) < 0.6 })
        assertEquals(b.takeLast(2000), out.takeLast(2000))
    }

    @Test fun twoLoudSongsDoNotBreak() {
        val loud = FloatArray(5000) { 1f }
        val (out, _) = together(loud to reel(2500), loud to reel(2500))
        assertTrue(out.all { it in 0.9f..1f }, "de ${out.min()} a ${out.max()}")
        assertTrue(out.zipWithNext().all { (a, b) -> abs(a - b) < 0.05 })
    }

    @Test fun whileMixingItIsNeitherLouderNorQuieter() {
        val (out, _) = together(quiet(40_000) to reel(20_000), quiet(40_000) to reel(20_000), fade = 8000)
        fun power(from: Int) = sqrt(out.subList(from, from + 8000).sumOf { (it * it).toDouble() } / 8000)
        for (at in 0 until 60_000 step 4000) assertEquals(1.0, power(at) / (0.3 / sqrt(3.0)), 0.05)
    }

    @Test fun songsOfDifferentRates() {
        fun tone(rate: Int, n: Int) = FloatArray(n * 2) { (0.3 * sin(2 * PI * 440 * (it / 2) / rate)).toFloat() }
        val out = ArrayList<Float>()
        val m = Mixer(48000, 2, 30_000, 4800)
        val a = tone(48000, 48000)
        val b = tone(44100, 44100)
        val c = tone(96000, 96000)
        val starts = listOf(a to 48000, b to 44100, c to 96000).map { (x, rate) ->
            m.start(Reel(rate, 2, 32, true, length = rate.toLong(), left = rate.toLong(), blend = true)).also { m.play(floats(x), 8, out) }
        }
        m.finish()
        m.drain(out)
        assertEquals(listOf(0L, 43200L, 86400L), starts)
        assertEquals((48000 * 3 - 4800 * 2) * 2, out.size)
        val same = tone(48000, 48000)
        for (start in listOf(43200, 86400)) for (i in 10_000 until 80_000) assertEquals(same[i], out[start * 2 + i], 1e-4f, "$start $i")
    }

    @Test fun aDiscOfAnotherRateHasNoSeams() {
        val x = FloatArray(40_000) { (0.3 * sin(2 * PI * 440 * (it / 2) / 44100)).toFloat() }
        val out = ArrayList<Float>()
        val m = Mixer(48000, 2, 10_000, 3000)
        for (part in listOf(x.copyOfRange(0, 21_000), x.copyOfRange(21_000, 40_000))) {
            m.start(Reel(44100, 2, 32, true, length = part.size / 2L, left = part.size / 2L))
            m.play(floats(part), 8, out)
        }
        m.finish()
        m.drain(out)
        for (i in 1000 until 42_000) assertEquals((0.3 * sin(2 * PI * 440 * (i / 2) / 48000)).toFloat(), out[i], 1e-4f, "$i")
    }
}
