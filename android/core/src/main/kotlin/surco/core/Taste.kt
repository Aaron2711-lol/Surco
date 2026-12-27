package surco.core

import org.json.JSONObject

/**
 * Cómo quiere el usuario el sonido: tal cual está en el archivo (exact), o arreglado, con el volumen parejo (even) y mezclando blend segundos
 * de una canción con la siguiente. Es una cosa o la otra: encender una apaga la contraria.
 */
class Taste(private val store: Store) {
    // Se leen también desde el hilo que reproduce
    @Volatile var exact = store.kept(EXACT) == "1"
        private set
    @Volatile var even = store.kept(EVEN) == "1"
        private set
    @Volatile var blend = store.kept(BLEND)?.toIntOrNull() ?: 0
        private set

    /** ¿Hay que hacerle algo al sonido? */
    val touched get() = even || blend > 0

    /** Lo que diga la página. Lo que no trae se queda como estaba. */
    fun receive(m: JSONObject) {
        (m.opt("exacta") as? Boolean)?.let { exact = it }
        (m.opt("parejo") as? Boolean)?.let { even = it }
        (m.opt("mezcla") as? Number)?.let { blend = it.toInt().coerceIn(0, LONGEST) }
        if (m.optBoolean("exacta")) {
            even = false
            blend = 0
        } else if (m.optBoolean("parejo") || m.optInt("mezcla") > 0) exact = false
        store.keep(EXACT, if (exact) "1" else "")
        store.keep(EVEN, if (even) "1" else "")
        store.keep(BLEND, "$blend")
    }

    /** Lo que se le cuenta a la página. El volumen solo se empareja en las pistas que ya lo traen medido: medidas. */
    fun json(shelf: Shelf): JSONObject = JSONObject().put("ev", "sonido").put("parejo", even).put("mezcla", blend)
        .put("medidas", shelf.measured).put("pistas", shelf.tracks.size)

    private companion object {
        const val EXACT = "exacta"
        const val EVEN = "parejo"
        const val BLEND = "mezcla"
        const val LONGEST = 12
    }
}
