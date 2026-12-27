/*
 * Adaptado a Kotlin del decodificador de referencia de Apple, https://github.com/macosforge/alac
 *
 * Copyright (c) 2011 Apple Inc. All rights reserved.
 *
 * Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the specific language governing permissions
 * and limitations under the License.
 *
 * Cambios: es Kotlin en vez de C y C++; uno y dos canales, y todas las cantidades de bits, pasan por el mismo código; revisa que nada se salga
 * del paquete; un paquete dañado se vuelve silencio, y los canales salen en el orden de siempre. Este archivo conserva esa licencia; el resto
 * de Surco es MIT.
 */
package surco.core

import java.io.IOException
import java.nio.ByteBuffer
import kotlin.math.abs

/** Decodifica ALAC, el formato sin pérdida de Apple: Android no trae con qué. Se le dan los paquetes del archivo, uno por uno. */
class Alac private constructor(private val frames: Int, val bits: Int, val channels: Int, val rate: Int, private val pace: Int, private val start: Int, private val most: Int) {
    /** Lo que ocupa cada muestra de out. Las de 20 bits van en 3 bytes, hacia arriba. */
    val bytes = (bits + 7) / 8

    /** Lo que decía el último paquete, sin comprimir: el primer byte de cada muestra es el que menos vale. */
    val out = ByteArray(frames * channels * bytes)

    /** Un canal mientras se arma. order: cuántas muestras anteriores se usan para adivinar la que sigue; weights: cuánto cuenta cada una. */
    private class Voice(frames: Int) {
        val pcm = IntArray(frames)
        val weights = ShortArray(32)
        var order = 0
        var scale = 0
        var pace = 0
        var twice = false
    }

    private class Damaged : IOException()

    private val voices = Array(2) { Voice(frames) }
    private val rest = IntArray(frames) // lo que faltó para atinarle a cada muestra
    private val places = PLACES[channels] ?: IntArray(channels) { it }
    private var data = ByteArray(0)
    private var at = 0 // en bits
    private var end = 0
    private var bad = 0 // paquetes dañados que van seguidos

    /** Deja en out lo que dice un paquete, y contesta cuántos bytes son. Si está dañado es silencio; si ya van muchos, el archivo no sirve. */
    fun decode(from: ByteArray, offset: Int, size: Int): Int {
        if (data.size < size + SPARE) data = ByteArray(size + SPARE)
        from.copyInto(data, 0, offset, offset + size)
        data.fill(0, size, size + SPARE)
        at = 0
        end = size * 8
        return try {
            packet().also { bad = 0 } * channels * bytes
        } catch (e: Damaged) {
            if (++bad > PATIENCE) throw e
            out.fill(0)
            out.size
        }
    }

    // ---------- los bits del paquete
    private fun need(ok: Boolean) {
        if (!ok) throw Damaged()
    }

    /** Los 32 bits que siguen, sin pasarlos. */
    private fun peek(): Int {
        val i = at ushr 3
        val word = (data[i].toInt() shl 24) or (data[i + 1].toInt() and 255 shl 16) or (data[i + 2].toInt() and 255 shl 8) or (data[i + 3].toInt() and 255)
        val s = at and 7
        return if (s == 0) word else (word shl s) or (data[i + 4].toInt() and 255 ushr 8 - s)
    }

    private fun skip(n: Int) {
        need(n in 0..end - at)
        at += n
    }

    /** Un número de 1 a 32 bits. */
    private fun read(n: Int): Int {
        need(n <= end - at)
        return (peek() ushr 32 - n).also { at += n }
    }

    private fun signed(n: Int): Int {
        need(n <= end - at)
        return (peek() shr 32 - n).also { at += n }
    }

    // ---------- un paquete
    /** Cuántos cuadros trae. */
    private fun packet(): Int {
        var n = 0
        var done = 0 // canales
        while (done < channels) {
            when (read(3)) {
                0, 3 -> n = element(n, done++, 1) // un canal; el 3 es el de los graves
                1 -> {
                    need(done + 2 <= channels)
                    n = element(n, done, 2)
                    done += 2
                }
                4 -> { // datos de otra cosa
                    read(4)
                    val align = read(1) == 1
                    val size = read(8).let { if (it == 255) it + read(8) else it }
                    if (align) skip(-at and 7)
                    skip(size * 8)
                }
                6 -> skip(read(4).let { if (it == 15) it + read(8) - 1 else it } * 8) // relleno
                7 -> break
                else -> need(false)
            }
        }
        need(n > 0)
        if (done < channels) voices[0].pcm.fill(0)
        while (done < channels) write(voices[0].pcm, n, done++) // los que faltaron, callados
        return n
    }

    /** Un canal, o dos que van juntos, que son el número first y el que le sigue. before: los cuadros que traían los otros del mismo paquete. */
    private fun element(before: Int, first: Int, count: Int): Int {
        read(4) // cuál es
        need(read(12) == 0)
        val short = read(1) == 1
        val low = read(2) * 8 // cuántos bits de cada muestra van aparte, sin comprimir
        val plain = read(1) == 1
        val n = if (short) read(32) else frames
        need(n in 1..frames && (before == 0 || n == before) && low < 24)
        if (plain) {
            for (i in 0 until n) for (v in 0 until count) voices[v].pcm[i] = signed(bits)
        } else {
            val shift = read(8)
            val mix = read(8).toByte().toInt()
            for (v in 0 until count) voices[v].setup()
            val apart = at
            skip(low * count * n)
            val width = bits - low + count - 1 // la diferencia entre dos canales necesita un bit más
            need(width in 1..32)
            for (v in 0 until count) voices[v].restore(n, width)
            if (count == 2 && mix != 0) separate(voices[0].pcm, voices[1].pcm, n, shift, mix)
            if (low > 0) {
                val after = at
                at = apart
                for (i in 0 until n) for (v in 0 until count) voices[v].pcm[i] = (voices[v].pcm[i] shl low) or read(low)
                at = after
            }
        }
        for (v in 0 until count) write(voices[v].pcm, n, first + v)
        return n
    }

    /** Al comprimir se guardó la diferencia entre los dos canales y algo cercano a su promedio. */
    private fun separate(a: IntArray, b: IntArray, n: Int, shift: Int, mix: Int) {
        for (i in 0 until n) {
            val left = a[i] + b[i] - (mix * b[i] shr shift)
            a[i] = left
            b[i] = left - b[i]
        }
    }

    /** Cómo se adivinó este canal. */
    private fun Voice.setup() {
        twice = read(4) != 0
        scale = read(4)
        pace = this@Alac.pace * read(3) / 4
        order = read(5)
        for (i in 0 until order) weights[i] = read(16).toShort()
    }

    private fun Voice.restore(n: Int, width: Int) {
        misses(n, pace, width)
        if (twice) predict(rest, rest, n, 31, weights, 0, width)
        predict(rest, pcm, n, order, weights, scale, width)
    }

    /** Llena rest. Son números en código de Golomb, que se ajusta solo a lo grandes que vienen siendo. */
    private fun misses(n: Int, pace: Int, width: Int) {
        var mean = start
        var zeros = 0 // después de una fila de ceros el que sigue no puede ser cero, y se guarda uno menos
        var i = 0
        while (i < n) {
            need(at < end)
            val v = golomb(minOf(31 - ((mean ushr 9) + 3).countLeadingZeroBits(), most), -1, width)
            val x = v + zeros
            rest[i++] = (x ushr 1) xor -(x and 1)
            mean = if (v ushr 16 != 0) 0xffff else pace * x + mean - (pace * mean ushr 9)
            zeros = 0
            if (mean ushr 7 == 0 && i < n) {
                val run = golomb(mean.countLeadingZeroBits() - 24 + (mean + 16 ushr 6), (1 shl most) - 1, 16)
                need(run in 0..n - i)
                rest.fill(0, i, i + run)
                i += run
                mean = 0
                if (run < 65535) zeros = 1
            }
        }
        need(at <= end)
    }

    /** Tantos unos seguidos por m, más k bits. Con nueve unos, lo que sigue es el número tal cual, en wide bits. */
    private fun golomb(k: Int, mask: Int, wide: Int): Int {
        val word = peek()
        val ones = word.inv().countLeadingZeroBits()
        if (ones >= 9) {
            at += 9
            return (peek() ushr 32 - wide).also { at += wide }
        }
        val m = ones * ((1 shl k) - 1 and mask)
        at += ones + k // con k bits menos uno: el último solo está si hace falta
        if (k == 1) return m
        val v = word shl ones + 1 ushr 32 - k
        if (v < 2) return m
        at++
        return m + v - 1
    }

    /** Rehace un canal: adivina cada muestra con las order anteriores, le suma lo que faltó, y corrige los pesos según para qué lado falló. */
    private fun predict(from: IntArray, to: IntArray, n: Int, order: Int, weights: ShortArray, scale: Int, width: Int) {
        val fold = 32 - width
        to[0] = from[0]
        if (order == 0) {
            from.copyInto(to, 1, 1, n)
            return
        }
        for (i in 1 until if (order == 31) n else minOf(order + 1, n)) to[i] = to[i - 1] + from[i] shl fold shr fold
        if (order == 31) return
        val half = 1 shl scale shr 1
        for (i in order + 1 until n) {
            val base = to[i - order - 1]
            var sum = half
            for (k in 0 until order) sum += weights[k] * (to[i - 1 - k] - base)
            var miss = from[i]
            to[i] = miss + base + (sum shr scale) shl fold shr fold
            if (miss == 0) continue
            val side = if (miss > 0) 1 else -1
            var k = order
            while (k > 0 && miss * side > 0) {
                val d = base - to[i - k]
                weights[k - 1] = (weights[k - 1] - side * Integer.signum(d)).toShort()
                miss -= (order - k + 1) * (side * abs(d) shr scale)
                k--
            }
        }
    }

    /** Pone un canal en su lugar de out. */
    private fun write(pcm: IntArray, n: Int, channel: Int) {
        val step = channels * bytes
        var p = places[channel] * bytes
        val up = if (bits == 20) 4 else 0
        for (i in 0 until n) {
            var v = pcm[i] shl up
            for (b in p until p + bytes) {
                out[b] = v.toByte()
                v = v shr 8
            }
            p += step
        }
    }

    companion object {
        /** cookie: la configuración, como viene en el archivo. null: no es algo que se sepa leer. */
        fun open(cookie: ByteArray): Alac? {
            if (cookie.size < 24) return null
            val b = ByteBuffer.wrap(cookie)
            fun byte(i: Int) = cookie[i].toInt() and 255
            val good = b.getInt(0) in 1..MOST_FRAMES && byte(4) == 0 && byte(5) in setOf(16, 20, 24, 32) && byte(8) in 1..30 && byte(9) in 1..8 && b.getInt(20) > 0
            return if (good) Alac(b.getInt(0), byte(5), byte(9), b.getInt(20), byte(6), byte(7), byte(8)) else null
        }

        private const val MOST_FRAMES = 1 shl 16 // casi todos usan 4096
        private const val PATIENCE = 10 // cerca de un segundo
        private const val SPARE = 16 // cuánto se puede leer de más antes de darse cuenta

        /** ALAC guarda primero el canal del centro: en qué lugar va cada uno en el orden de siempre, que es izquierdo, derecho, centro, graves… */
        private val PLACES = mapOf(3 to intArrayOf(2, 0, 1), 4 to intArrayOf(2, 0, 1, 3), 5 to intArrayOf(2, 0, 1, 3, 4), 6 to intArrayOf(2, 0, 1, 4, 5, 3),
            7 to intArrayOf(2, 0, 1, 4, 5, 6, 3), 8 to intArrayOf(2, 6, 7, 0, 1, 4, 5, 3))
    }
}
