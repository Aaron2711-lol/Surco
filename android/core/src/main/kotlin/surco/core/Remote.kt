package surco.core

import org.json.JSONObject

/** El reproductor de verdad. Los tiempos van en segundos y las posiciones, en la cola que mandó la página. */
interface Engine {
    val index: Int
    val playing: Boolean
    val position: Double
    val duration: Double

    /** Cambia la cola y suena desde el principio de la pista i. */
    fun open(ids: List<String>, i: Int)

    /** Cambia lo que va antes y después sin interrumpir la pista que suena, que en la cola nueva es la i. */
    fun swap(ids: List<String>, i: Int)
    fun play()
    fun pause()
    fun seek(t: Double)
}

/** Dónde se quedó la música. */
data class Saved(val ids: List<String>, val i: Int, val t: Double)

/**
 * La conversación con la página: el contrato está en android/README.md. key da la clave de una pista, para contarla.
 * Todo se llama desde el mismo hilo.
 */
class Remote(private val engine: Engine, private val store: Store, private val key: (String) -> String?, private val send: (String) -> Unit) {
    private var v = 0
    private var listening = false
    private var counted = false
    private var queue: JSONObject? = store.kept(QUEUE)?.let(::JSONObject)
    private var ids = queue?.let(::idsOf) ?: emptyList()

    /** Una orden de la página. Lo que no se entiende se ignora: puede ser de otra versión. */
    fun receive(m: JSONObject) {
        val op = m.optString("op")
        if (op !in ORDERS) return
        v = m.optInt("v", v)
        when (op) {
            "hola" -> listening = true
            "abrir", "cola" -> take(m, op == "abrir")
            "play" -> engine.play()
            "pausa" -> engine.pause()
            "ir" -> m.optDouble("t").let { if (it.isFinite()) engine.seek(maxOf(0.0, it)) }
        }
        tell(op == "hola")
    }

    private fun idsOf(m: JSONObject) = m.optJSONArray("ids")?.let { a -> List(a.length()) { a.optString(it) } } ?: emptyList()

    private fun take(m: JSONObject, open: Boolean) {
        val new = idsOf(m)
        val i = m.optInt("i", -1)
        if (i !in new.indices) return
        val now = ids.getOrNull(engine.index)
        queue = m
        ids = new
        store.keep(QUEUE, m.toString())
        // Si la pista terminó mientras venía el mensaje, la página cree que suena i y ya va la siguiente: manda la cola nueva.
        when {
            open -> start(i)
            now == new[i] -> engine.swap(ids, i)
            i == new.lastIndex -> {
                start(i)
                engine.pause()
            }
            now == new[i + 1] -> engine.swap(ids, i + 1)
            else -> start(i + 1)
        }
    }

    private fun start(i: Int) {
        counted = false
        engine.open(ids, i)
    }

    /** Le cuenta a la página cómo está todo. */
    fun tell(withQueue: Boolean = false) {
        if (!listening) return
        val m = JSONObject().put("ev", "estado").put("v", v).put("i", engine.index).put("suena", engine.playing).put("t", engine.position).put("d", engine.duration)
        if (withQueue && queue != null) m.put("cola", queue)
        send(m.toString())
    }

    /** El reproductor cambió de pista. */
    fun moved() {
        counted = false
        tell()
    }

    /** Se llama cada segundo mientras suena, y al terminar una pista. Cuenta a los 30 segundos o al final. */
    fun heard(i: Int, t: Double, ended: Boolean = false) {
        if (counted || !ended && t < 30) return
        val id = ids.getOrNull(i) ?: return
        counted = true
        store.played(key(id) ?: return)
        say("contada", id)
    }

    /** No se pudo reproducir la pista i. */
    fun failed(i: Int) {
        ids.getOrNull(i)?.let { say("falla", it) }
    }

    fun say(event: String, id: String? = null) {
        if (listening) send(JSONObject().put("ev", event).put("id", id).toString())
    }

    /** Apunta dónde va la música, por si Android cierra la app. */
    fun mark() = store.keep(PLACE, JSONObject().put("i", engine.index).put("t", engine.position).toString())

    fun saved(): Saved? {
        if (ids.isEmpty()) return null
        val place = store.kept(PLACE)?.let(::JSONObject) ?: JSONObject()
        val i = place.optInt("i", queue!!.optInt("i"))
        return Saved(ids, i.takeIf { it in ids.indices } ?: 0, place.optDouble("t", 0.0))
    }

    private companion object {
        val ORDERS = setOf("hola", "abrir", "cola", "play", "pausa", "ir")
        const val QUEUE = "cola"
        const val PLACE = "lugar"
    }
}
