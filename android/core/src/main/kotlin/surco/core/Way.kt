package surco.core

import org.json.JSONObject

/* Por dónde sale el sonido: lo que la página dibuja en «Recorrido del sonido». */

/** Con qué comprime el Bluetooth lo que manda. */
data class Codec(val name: String, val rate: Int?, val bits: Int?)

/**
 * Lo que Android dice del códec en uso. Se lee de su texto, que trae el nombre que le puso el fabricante: el SSC de Samsung no está en la
 * lista de Android, y sus 24 bits tampoco. null: no se entiende, o Android no sabe cuál es.
 */
fun codecOf(config: String?): Codec? {
    fun part(name: String) = Regex("\\b$name:\\s*([^,}]+)").find(config ?: "")?.groupValues?.get(1)?.trim()
    // «0x8(96000)». Antes de escoger uno pueden venir varios, «0x3(44100|48000)»: entonces todavía no se sabe
    fun only(name: String) = Regex("\\(([^)]*)\\)").find(part(name) ?: "")?.groupValues?.get(1)
    val name = part("codecName")?.takeIf { it.isNotEmpty() && !it.startsWith("UNKNOWN", true) && !it.startsWith("INVALID", true) } ?: return null
    val deep = only("mBitsPerSample")
    return Codec(name, only("mSampleRate")?.toIntOrNull(), if (deep == "8_24") 24 else deep?.toIntOrNull())
}

/** Lo que se le cuenta a la página. rate: a cómo junta Android los sonidos para esa salida. ask: el códec se sabría si el usuario vincula sus audífonos. */
fun wayState(name: String?, kind: String, rate: Int?, codec: Codec?, ask: Boolean): JSONObject =
    JSONObject().put("ev", "camino").put("sys", "Android").put("name", name).put("kind", kind).put("hz", codec?.rate ?: rate)
        .put("codec", codec?.name).put("codecHz", codec?.rate).put("codecBits", codec?.bits).put("ask", ask)
