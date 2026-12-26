package surco.core

import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

/** «Bit-perfect»: al DAC le llegan las mismas muestras que hay en el archivo. */
class ExactTest {
    private val dac = listOf(16, 24, 32).flatMap { b -> listOf(44100, 48000, 96000).map { Shape(b, it, 2) } }

    @Test fun picksTheSmallestShapeWhereTheFileFits() {
        assertEquals(Shape(16, 44100, 2), exactShape(dac, Shape(16, 44100, 2)))
        assertEquals(Shape(24, 96000, 2), exactShape(dac, Shape(24, 96000, 2)))
        assertEquals(Shape(24, 48000, 2), exactShape(dac, Shape(20, 48000, 2)))
        assertEquals(Shape(32, 44100, 2), exactShape(dac.filter { it.bits == 32 }, Shape(16, 44100, 2)))
    }

    @Test fun monoGoesToBothSides() {
        assertEquals(Shape(16, 44100, 2), exactShape(dac, Shape(16, 44100, 1)))
        assertEquals(Shape(16, 44100, 1), exactShape(dac + Shape(16, 44100, 1), Shape(16, 44100, 1)))
        assertEquals(listOf(5, 5, -7, -7), sent(shorts(5, -7), false, 16, 2))
        assertEquals(listOf(5 shl 8, 5 shl 8, -7 shl 8, -7 shl 8), sent(shorts(5, -7), false, 24, 2))
    }

    @Test fun neverChangesTheRateOrDropsBitsOrChannels() {
        assertNull(exactShape(dac, Shape(24, 192000, 2)))
        assertNull(exactShape(dac.filter { it.bits == 16 }, Shape(24, 96000, 2)))
        assertNull(exactShape(dac, Shape(16, 44100, 6)))
        assertNull(exactShape(listOf(Shape(16, 44100, 1)), Shape(16, 44100, 2)))
        assertNull(exactShape(emptyList(), Shape(16, 44100, 2)))
    }

    private fun buffer(n: Int) = ByteBuffer.allocateDirect(n).order(ByteOrder.nativeOrder())
    private fun floats(vararg x: Float) = buffer(x.size * 4).apply { x.forEach(::putFloat); flip() }
    private fun shorts(vararg x: Int) = buffer(x.size * 2).apply { x.forEach { putShort(it.toShort()) }; flip() }

    /** Lo que recibe el DAC, muestra por muestra. */
    private fun sent(from: ByteBuffer, float: Boolean, bits: Int, copies: Int = 1): List<Int> {
        val to = buffer(from.remaining() * 2 * copies + 8)
        val at = from.position()
        pack(from, float, bits, copies, to)
        to.flip()
        assertEquals(at, from.position(), "no debe mover el original")
        return List(to.remaining() / (bits / 8)) {
            when (bits) {
                16 -> to.getShort().toInt()
                24 -> (to.get().toInt() and 255) or (to.get().toInt() and 255 shl 8) or (to.get().toInt() shl 16)
                else -> to.getInt()
            }
        }
    }

    @Test fun every24BitSampleArrivesIntact() {
        // El decodificador entrega cada muestra como n / 2^23, y un decimal de 32 bits la guarda completa
        for (start in -(1 shl 23) until (1 shl 23) step (1 shl 18)) {
            val want = (start until start + (1 shl 18)).toList()
            val from = floats(*FloatArray(want.size) { want[it] / 8388608f })
            assertEquals(want, sent(from, true, 24))
            assertEquals(want.map { it shl 8 }, sent(from, true, 32))
        }
    }

    @Test fun every16BitSampleArrivesIntact() {
        val want = (-32768..32767).toList()
        val from = floats(*FloatArray(want.size) { want[it] / 32768f })
        val whole = shorts(*want.toIntArray())
        for (x in listOf(sent(from, true, 16), sent(whole, false, 16))) assertEquals(want, x)
        for (x in listOf(sent(from, true, 24), sent(whole, false, 24))) assertEquals(want.map { it shl 8 }, x)
        for (x in listOf(sent(from, true, 32), sent(whole, false, 32))) assertEquals(want.map { it shl 16 }, x)
    }

    @Test fun tellsThePageWhatTheDacGets() {
        fun says(on: Boolean, dac: String?, offers: List<Shape>, file: Shape? = null, state: String = "si") =
            usbState(on, dac, offers, file, state).run { listOf(getString("ev"), get("on"), opt("dac"), getString("estado"), opt("bits"), opt("hz")) }
        val hi = Shape(24, 96000, 2)
        assertEquals(listOf("salida", true, JSONObject.NULL, "sin", null, null), says(true, null, emptyList(), hi))
        assertEquals(listOf("salida", true, "KA3", "no", null, null), says(true, "KA3", emptyList(), hi, "pista"))
        assertEquals(listOf("salida", false, "KA3", "lista", 32, 96000), says(false, "KA3", dac, hi, "si"))
        assertEquals(listOf("salida", true, "KA3", "lista", 24, 192000), says(true, "KA3", dac + Shape(24, 192000, 2)))
        assertEquals(listOf("salida", true, "KA3", "si", 24, 96000), says(true, "KA3", dac, hi, "si"))
        assertEquals(listOf("salida", true, "KA3", "fallo", 24, 96000), says(true, "KA3", dac, hi, "fallo"))
    }

    @Test fun tooLoudSamplesStopAtTheTop() {
        // Un MP3 muy fuerte se pasa de 1. Si diera la vuelta, sonaría un trueno
        val from = floats(1f, 1.7f, -1f, -3f, Float.POSITIVE_INFINITY, Float.NaN)
        assertEquals(listOf(8388607, 8388607, -8388608, -8388608, 8388607, 0), sent(from, true, 24))
        assertEquals(listOf(32767, 32767, -32768, -32768, 32767, 0), sent(from, true, 16))
        assertEquals(listOf(Int.MAX_VALUE, Int.MAX_VALUE, Int.MIN_VALUE, Int.MIN_VALUE, Int.MAX_VALUE, 0), sent(from, true, 32))
    }
}
