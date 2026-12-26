package surco.core

import org.json.JSONObject
import java.nio.ByteBuffer

/* Salida exacta («bit-perfect»): al DAC le llegan las mismas muestras del archivo, sin que Android las mezcle ni las convierta. */

/** Una forma en que el DAC recibe el audio: enteros de 16, 24 (en 3 bytes) o 32 bits, cuántas veces por segundo y de cuántos canales. */
data class Shape(val bits: Int, val rate: Int, val channels: Int)

/** La más chica en la que el archivo cabe entero. null: este DAC no lo puede recibir tal cual. */
fun exactShape(offers: Collection<Shape>, file: Shape): Shape? =
    offers.filter { it.rate == file.rate && it.bits >= file.bits && (it.channels == file.channels || file.channels == 1 && it.channels == 2) }
        .minWithOrNull(compareBy({ it.channels }, { it.bits }))

/**
 * Convierte lo que queda en from, sin moverlo, y lo agrega en to. float: son decimales de -1 a 1; si no, enteros de 16 bits.
 * Multiplicar por una potencia de 2 y rellenar con ceros no cambia ninguna muestra. copies: cuántas veces va cada una.
 */
fun pack(from: ByteBuffer, float: Boolean, bits: Int, copies: Int, to: ByteBuffer) {
    val step = if (float) 4 else 2
    val scale = if (bits == 32) 2147483648f else (1 shl bits - 1).toFloat()
    val top = Int.MAX_VALUE shr 32 - bits
    for (at in from.position()..from.limit() - step step step) {
        // Math.round se detiene en los extremos de Int, y de un NaN hace silencio
        val x = if (float) Math.round(from.getFloat(at) * scale).coerceIn(-top - 1, top) else from.getShort(at).toInt() shl bits - 16
        repeat(copies) {
            when (bits) {
                16 -> to.putShort(x.toShort())
                24 -> to.put(x.toByte()).put((x shr 8).toByte()).put((x shr 16).toByte())
                else -> to.putInt(x)
            }
        }
    }
}

/** Lo que se le cuenta a la página. offers: lo que el teléfono permite con este DAC. file y state: la pista abierta y qué pasó con ella. */
fun usbState(on: Boolean, dac: String?, offers: Collection<Shape>, file: Shape?, state: String): JSONObject {
    val m = JSONObject().put("ev", "salida").put("on", on).put("dac", dac ?: JSONObject.NULL)
    val (what, shape) = when {
        dac == null -> "sin" to null
        offers.isEmpty() -> "no" to null
        on && file != null -> state to file
        else -> "lista" to offers.maxWith(compareBy({ it.rate }, { it.bits }))
    }
    return m.put("estado", what).put("bits", shape?.bits).put("hz", shape?.rate)
}
