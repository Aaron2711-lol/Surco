package surco.core

import java.nio.ByteBuffer
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sign
import kotlin.math.sin
import kotlin.math.tanh

/**
 * Cómo vienen las muestras de una pista y qué se les hace. bits y float: el tipo de cada una. skip y drop: cuadros de relleno que el codificador
 * puso al principio y al final. level: por cuánto se multiplica. length: cuántos cuadros dice durar la pista, y left, cuántos le quedan desde
 * donde entra. blend: se mezcla con el final de la anterior. Un cuadro son las muestras de todos los canales en un instante.
 */
class Reel(
    val rate: Int, val channels: Int, val bits: Int, val float: Boolean, val skip: Int = 0, val drop: Int = 0, val level: Float = 1f,
    val length: Long = 0, val left: Long = length, val blend: Boolean = false,
)

/**
 * Arma lo que se va a oír: recibe las pistas una tras otra y las entrega con su volumen, en decimales y sin hueco entre ellas, o mezclando los
 * últimos fade cuadros de una con los primeros de la siguiente. room: cuántos cuadros puede tener guardados, más que fade.
 */
class Mixer(val rate: Int, val channels: Int, private val room: Int, val fade: Int = 0) {
    private val size = room + SPARE
    private val ring = FloatArray(size * channels)
    private val block = FloatArray(BLOCK * channels)
    private var reel: Reel? = null
    private var resampler: Resampler? = null
    private var skip = 0
    private var drop = 0

    // Se cuentan en cuadros de la salida, desde el principio de todo
    private var head = 0L // el que sigue por salir
    private var pen = 0L // dónde va el que sigue por entrar
    private var end = 0L // hasta dónde hay; pasa de pen mientras se mezcla con el final de la anterior
    private var seam = 0L // dónde empezó esa mezcla
    private var wall = 0L // hasta aquí se puede oír sin esperar a la siguiente pista
    private var tail = 0L // y después de ahí, cuántos se guardan para mezclarlos con ella

    /** Cuántos han salido, cuántos pueden salir ya, y cuántos se guardan para mezclarlos con la pista que viene. */
    val taken get() = head
    val ready: Long get() {
        val sure = pen - drop
        return maxOf(0, (if (tail == 0L) sure else minOf(sure, maxOf(wall, sure - tail))) - head)
    }
    val held get() = maxOf(0, pen - drop - head) - ready

    fun clear() {
        reel = null
        resampler = null
        drop = 0
        tail = 0
        head = 0
        pen = 0
        end = 0
    }

    /** Lo que venga es de otra pista. Devuelve en qué cuadro empieza a oírse. */
    fun start(r: Reel): Long {
        val waiting = tail
        val on = !r.blend && r.skip == 0 && drop == 0 && r.rate == reel?.rate // sigue como si fuera la misma: no se nota ni al cambiar de frecuencia
        if (on) end = pen else finish()
        val length = r.length * rate / r.rate
        val left = r.left * rate / r.rate
        val n = if (r.blend) minOf(waiting, length / 2, end - head) else 0
        pen = end - n
        seam = pen
        tail = minOf(fade.toLong(), length / 2, left / 2)
        wall = pen + left - tail
        skip = r.skip
        drop = minOf(r.drop.toLong() * rate / r.rate, (room - fade) / 2L).toInt() // lo dice el archivo, y puede mentir
        if (!on) resampler = if (r.rate == rate) null else Resampler(r.rate, rate, channels)
        reel = r
        return pen
    }

    /** La pista ya no trae más: lo último era relleno. */
    fun finish() {
        resampler?.convert(null, 0, ::write)
        resampler = null
        pen = maxOf(head, pen - drop)
        end = pen
        drop = 0
        tail = 0
        reel = null
    }

    /** La que sigue no llega a tiempo: que salga lo guardado. */
    fun hurry() {
        tail = 0
    }

    /** Toma de from lo que quepa. */
    fun put(from: ByteBuffer) {
        val r = reel ?: return
        val size = r.channels * r.bits / 8
        if (skip > 0) {
            val n = minOf(skip, from.remaining() / size)
            from.position(from.position() + n * size)
            skip -= n
        }
        while (true) {
            var free = head + room - pen
            if (resampler != null) free = free * r.rate / rate - 1
            val n = minOf(free, BLOCK.toLong(), from.remaining().toLong() / size).toInt()
            if (n <= 0) break
            unpack(from, r, n)
            resampler?.convert(block, n, ::write) ?: write(block, n)
        }
        if (from.remaining() < size) from.position(from.limit()) // un cuadro a medias no sirve
    }

    /** Agrega a into lo que ya se puede oír y le quepa. Cuántos cuadros fueron. */
    fun take(into: ByteBuffer): Int {
        val n = minOf(ready, into.remaining() / 4L / channels).toInt()
        if (n <= 0) return 0
        var at = (head % size).toInt() * channels
        repeat(n * channels) {
            into.putFloat(ring[at++])
            if (at == ring.size) at = 0
        }
        head += n
        return n
    }

    /** Los siguientes n cuadros de from, con su volumen y en los canales de la salida. */
    private fun unpack(from: ByteBuffer, r: Reel, n: Int) {
        val copies = if (r.channels == channels) 1 else channels
        var i = 0
        repeat(n * r.channels) {
            val x = r.level * when {
                r.float -> from.getFloat()
                r.bits == 16 -> from.getShort() / 32768f
                r.bits == 24 -> ((from.get().toInt() and 255) or (from.get().toInt() and 255 shl 8) or (from.get().toInt() shl 16)) / 8388608f
                r.bits == 32 -> from.getInt() / 2147483648f
                else -> ((from.get().toInt() and 255) - 128) / 128f
            }
            repeat(copies) { block[i++] = x }
        }
    }

    private fun write(x: FloatArray, n: Int) {
        var at = (pen % size).toInt() * channels
        var i = 0
        repeat(n) {
            if (pen < end) { // una baja y la otra sube, de forma que juntas suenan siempre igual de fuerte
                val turn = (pen - seam + 0.5) / (end - seam) * PI / 2
                val down = cos(turn).toFloat()
                val up = sin(turn).toFloat()
                repeat(channels) {
                    ring[at] = soften(ring[at] * down + x[i++] * up)
                    at++
                }
            } else {
                repeat(channels) { ring[at++] = x[i++] }
                end++
            }
            if (at == ring.size) at = 0
            pen++
        }
    }

    /** Dos canciones fuertes juntas pasan de lo máximo: en vez de cortarlas en seco, lo más alto se aplana de a poco. */
    private fun soften(x: Float) = if (abs(x) <= KNEE) x else sign(x) * (KNEE + (1 - KNEE) * tanh((abs(x) - KNEE) / (1 - KNEE)))

    private companion object {
        const val BLOCK = 1024
        const val SPARE = 1024 // para lo último que suelta el Resampler
        const val KNEE = 0.8f
    }
}

/**
 * La salida lleva la cuenta de corrido, y cada pista empieza en su propio tiempo. Aquí se apunta qué tiempo le toca a cada momento de la salida.
 * Todo en microsegundos.
 */
class Marks {
    private val list = ArrayDeque<LongArray>()

    fun clear() = list.clear()

    /** En el momento at de la salida se empieza a oír lo que para el reproductor va en time. */
    fun put(at: Long, time: Long) {
        list += longArrayOf(at, time)
    }

    /** Qué tiempo es para el reproductor lo que se oye en el momento at. Solo avanza: lo que ya pasó se olvida. */
    fun real(at: Long): Long {
        while (list.size > 1 && list[1][0] <= at) list.removeFirst()
        return list.first().let { at - it[0] + it[1] }
    }
}
