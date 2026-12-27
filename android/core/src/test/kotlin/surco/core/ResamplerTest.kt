package surco.core

import java.util.Random
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Cambiar de frecuencia sin que se note. */
class ResamplerTest {
    private val random = Random(5)

    /** Lo convierte a pedazos de cualquier tamaño, con el final incluido. */
    private fun convert(x: FloatArray, from: Int, to: Int, channels: Int = 1): FloatArray {
        val r = Resampler(from, to, channels)
        val out = ArrayList<Float>()
        fun feed(some: FloatArray?, n: Int) = r.convert(some, n) { o, k -> for (i in 0 until k * channels) out += o[i] }
        var at = 0
        while (at < x.size / channels) {
            val n = minOf(1 + random.nextInt(900), x.size / channels - at)
            feed(x.copyOfRange(at * channels, (at + n) * channels), n)
            at += n
        }
        feed(null, 0)
        return out.toFloatArray()
    }

    private fun tone(hz: Double, rate: Int, n: Int, level: Double = 0.5) = FloatArray(n) { (level * sin(2 * PI * hz * it / rate)).toFloat() }

    /** Cuántos decibeles debajo de lo que se quería está el error, sin contar las orillas. */
    private fun error(want: FloatArray, got: FloatArray): Double {
        var bad = 0.0
        var all = 0.0
        for (i in 400 until want.size - 400) {
            bad += (got[i] - want[i]).toDouble().let { it * it }
            all += want[i].toDouble().let { it * it }
        }
        return 10 * log10(bad / all)
    }

    private val pairs = listOf(44100 to 48000, 48000 to 44100, 96000 to 44100, 44100 to 96000, 192000 to 48000, 22050 to 44100, 88200 to 48000)

    @Test fun whatIsHeardStaysTheSame() {
        for ((from, to) in pairs) for (hz in listOf(100.0, 1000.0, 9973.0, 18000.0).filter { it < from * 0.42 }) {
            val got = convert(tone(hz, from, from / 4), from, to)
            assertTrue(abs(got.size - to / 4) <= 1, "$from a $to: salieron ${got.size}")
            val e = error(tone(hz, to, to / 4 - 1), got)
            assertTrue(e < -85, "$from a $to, $hz Hz: el error está a ${e.roundToInt()} dB")
        }
    }

    @Test fun whatDoesNotFitIsRemovedInsteadOfBecomingNoise() {
        for ((from, to, hz) in listOf(Triple(96000, 44100, 30000.0), Triple(96000, 44100, 25000.0), Triple(192000, 48000, 70000.0))) {
            val got = convert(tone(hz, from, from / 4), from, to)
            val loud = got.drop(400).dropLast(400).maxOf { abs(it) }
            assertTrue(20 * log10(loud / 0.5) < -85, "$hz Hz de $from a $to dejó ${(20 * log10(loud / 0.5)).roundToInt()} dB")
        }
    }

    @Test fun eachChannelOnItsOwn() {
        val left = tone(1000.0, 44100, 10_000)
        val right = tone(3000.0, 44100, 10_000, 0.2)
        val both = convert(FloatArray(20_000) { if (it % 2 == 0) left[it / 2] else right[it / 2] }, 44100, 48000, 2)
        assertEquals(convert(left, 44100, 48000).toList(), both.filterIndexed { i, _ -> i % 2 == 0 })
        assertEquals(convert(right, 44100, 48000).toList(), both.filterIndexed { i, _ -> i % 2 == 1 })
    }

    @Test fun nothingInNothingOut() {
        assertEquals(0, convert(FloatArray(0), 44100, 48000).size)
        assertEquals(1, convert(floatArrayOf(0.5f), 48000, 44100).size)
    }
}
