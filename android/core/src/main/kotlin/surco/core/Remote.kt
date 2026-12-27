package surco.core

import org.json.JSONArray
import org.json.JSONObject

/** El reproductor de verdad. Los tiempos van en segundos y las posiciones, en la cola que mandó la página. */
interface Engine {
    val index: Int
    val playing: Boolean
    val position: Double
    val duration: Double

    /** Cambia la cola y suena desde el principio de la pista i. */
    fun open(ids: List<String>, i: Int)

    /** Alguien más le va a poner esta cola al reproductor, desde la pista i: hay que recordarla igual. */
    fun expect(ids: List<String>, i: Int)

    /** Cambia lo que va antes y después sin interrumpir la pista que suena, que en la cola nueva es la i. */
    fun swap(ids: List<String>, i: Int)
    fun play()
    fun pause()
    fun seek(t: Double)

    /** El volumen de la app, de 0 a 1; el del teléfono es aparte. */
    fun level(x: Double)

    /** Que se pause sola al terminar la pista que suena. */
    fun stopAtEnd(on: Boolean)
}

/** Dónde se quedó la música. */
data class Saved(val ids: List<String>, val i: Int, val t: Double)

/**
 * La conversación con la página: el contrato está en android/README.md. key da la clave de una pista, para contarla; now y wake son para Sleep;
 * ear quiere saber qué se oye.
 * Todo se llama desde el mismo hilo.
 */
class Remote(
    private val engine: Engine, private val store: Store, private val key: (String) -> String?, now: () -> Double = { 0.0 }, wake: (Double) -> Unit = {},
    private val ear: Ear? = null, private val send: (String) -> Unit,
) {
    val sleep = Sleep(engine, now, wake) { tell() }
    private var v = 0
    private var listening = false
    private var counted = false
    private var news = false // ¿la cola cambió y la página no lo sabe?
    private var queue: JSONObject? = store.kept(QUEUE)?.let(::JSONObject)
    private var ids = queue?.let(::idsOf) ?: emptyList()

    /** El disco que se puso a sonar completo; null si es una lista u otra cosa. También lo pregunta el hilo que reproduce. */
    @Volatile var album = queue?.let(::albumOf)
        private set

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
            "dormir" -> sleep.set(m)
            "ir" -> m.optDouble("t").let { if (it.isFinite()) engine.seek(maxOf(0.0, it)) }
        }
        tell(op == "hola")
    }

    private fun albumOf(m: JSONObject) = m.optJSONObject("ctx")?.optString("album")?.ifEmpty { null }
    private fun idsOf(m: JSONObject) = m.optJSONArray("ids")?.let { a -> List(a.length()) { a.optString(it) } } ?: emptyList()

    private fun take(m: JSONObject, open: Boolean) {
        val new = idsOf(m)
        val i = m.optInt("i", -1)
        if (i !in new.indices) return
        val now = ids.getOrNull(engine.index)
        remember(m, new)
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

    private fun remember(m: JSONObject, new: List<String>) {
        queue = m
        ids = new
        album = albumOf(m)
        store.keep(QUEUE, m.toString())
    }

    private fun start(i: Int) {
        counted = false
        ear?.fresh()
        engine.open(ids, i)
    }

    /** Escogieron música en otro lado: en el coche, o con la voz. Al reproductor se la da quien la pidió, y entonces se entera la página. */
    fun adopt(o: Order) {
        remember(JSONObject().put("ids", JSONArray(o.ids)).put("i", o.i).put("luego", 0).put("ctx", o.ctx), o.ids)
        news = true
        engine.expect(o.ids, o.i)
    }

    /** Le cuenta a la página cómo está todo. */
    fun tell(withQueue: Boolean = false) {
        if (!listening) return
        val m = JSONObject().put("ev", "estado").put("v", v).put("i", engine.index).put("suena", engine.playing).put("t", engine.position).put("d", engine.duration)
            .put("duerme", sleep.left)
        if (withQueue && queue != null) m.put("cola", queue)
        send(m.toString())
    }

    /** El reproductor se pausó solo al terminar la pista. */
    fun slept() {
        sleep.stop()
        tell()
    }

    /** El reproductor cambió de pista. */
    fun moved() {
        counted = false
        ear?.fresh()
        tell(news)
        news = false
    }

    /** Se llama cada segundo mientras suena, y al terminar una pista. Cuenta a los 30 segundos o al final. */
    fun heard(i: Int, t: Double, ended: Boolean = false) {
        val id = ids.getOrNull(i) ?: return
        ear?.second(id)
        if (counted || !ended && t < 30) return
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
        val ORDERS = setOf("hola", "abrir", "cola", "play", "pausa", "ir", "dormir")
        const val QUEUE = "cola"
        const val PLACE = "lugar"
    }
}
