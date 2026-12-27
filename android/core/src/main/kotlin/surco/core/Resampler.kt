package surco.core

import kotlin.math.PI
import kotlin.math.ceil
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Pasa la música de una frecuencia a otra sin que se note. Cada muestra nueva se calcula con las que rodean ese instante, y el filtro (un seno
 * cardinal con ventana de Kaiser) quita de paso lo que en la frecuencia nueva no cabe y sonaría como ruido.
 */
class Resampler(from: Int, to: Int, private val channels: Int) {
    // Por cada down cuadros que entran salen up
    private val up = to / gcd(from, to)
    private val down = from / gcd(from, to)
    private val half = ceil(REACH * maxOf(1.0, from.toDouble() / to)).toInt()
    private val taps = 2 * half
    private val filter = FloatArray(up * taps)

    private val held = FloatArray((taps + BLOCK) * channels) // los cuadros que todavía hacen falta
    private var have = 0
    private var at = 0 // el primero de los que rodean al siguiente que va a salir
    private var phase = 0 // y cuánto más allá cae, en partes de up
    private val made = FloatArray(BLOCK * channels)

    init {
        val cut = minOf(1.0, to.toDouble() / from)
        val row = DoubleArray(taps)
        for (p in 0 until up) {
            for (k in 0 until taps) {
                val t = k - half + 1 - p.toDouble() / up
                val x = PI * cut * t
                row[k] = (if (t == 0.0) 1.0 else sin(x) / x) * bessel(SHARP * sqrt(maxOf(0.0, 1 - (t / half) * (t / half))))
            }
            val sum = row.sum()
            for (k in 0 until taps) filter[p * taps + k] = (row[k] / sum).toFloat()
        }
        reset()
    }

    private fun reset() {
        held.fill(0f)
        have = half - 1 // antes del principio hay silencio
        at = 0
        phase = 0
    }

    /** Convierte los primeros n cuadros de x y entrega lo que va saliendo. x null: ya no hay más; entrega el final y queda como nuevo. */
    fun convert(x: FloatArray?, n: Int, out: (FloatArray, Int) -> Unit) {
        val all = if (x == null) half else n
        var done = 0
        while (done < all) {
            val some = minOf(all - done, held.size / channels - have)
            if (x == null) held.fill(0f, have * channels, (have + some) * channels)
            else x.copyInto(held, have * channels, done * channels, (done + some) * channels)
            done += some
            have += some
            calculate(out)
        }
        if (x == null) reset()
    }

    private fun calculate(out: (FloatArray, Int) -> Unit) {
        var n = 0
        while (at + taps <= have) {
            for (c in 0 until channels) {
                var sum = 0f
                var i = at * channels + c
                val row = phase * taps
                for (k in row until row + taps) {
                    sum += filter[k] * held[i]
                    i += channels
                }
                made[n * channels + c] = sum
            }
            phase += down
            at += phase / up
            phase %= up
            if (++n == BLOCK) {
                out(made, n)
                n = 0
            }
        }
        if (n > 0) out(made, n)
        held.copyInto(held, 0, at * channels, have * channels)
        have -= at
        at = 0
    }

    private companion object {
        const val BLOCK = 1024
        const val REACH = 32 // cuántos cuadros se miran a cada lado
        const val SHARP = 9.6 // lo que no debe pasar queda 96 decibeles abajo

        tailrec fun gcd(a: Int, b: Int): Int = if (b == 0) a else gcd(b, a % b)

        /** La función de Bessel de la ventana de Kaiser. */
        fun bessel(x: Double): Double {
            var sum = 1.0
            var term = 1.0
            var k = 1
            while (term > sum * 1e-12) {
                term *= (x / 2 / k) * (x / 2 / k)
                sum += term
                k++
            }
            return sum
        }
    }
}
