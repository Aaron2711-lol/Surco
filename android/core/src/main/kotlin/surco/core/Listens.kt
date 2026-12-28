package surco.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import kotlin.math.roundToInt

/**
 * Cuándo una canción ya cuenta como escuchada: a la mitad o a los 4 minutos, lo que pase primero. Así lo pide ListenBrainz. Cuenta los segundos
 * que de verdad sonaron: adelantarla no es oírla. length: cuánto dura una canción, 0 si no se sabe; now: la hora, en segundos.
 */
class Ear(private val length: (String) -> Double?, private val now: () -> Double, private val began: (String) -> Unit, private val done: (String, Long) -> Unit) {
    private var seconds = 0
    private var start = 0L
    private var told = false

    /** Va a sonar otra, o la misma desde el principio. */
    fun fresh() {
        seconds = 0
        told = false
    }

    /** Sonó un segundo más. */
    fun second(id: String) {
        if (seconds++ == 0) {
            start = now().toLong() - 1
            began(id)
        }
        val long = length(id) ?: return
        if (told || seconds < if (long > 0) minOf(LONGEST, long / 2) else LONGEST) return
        told = true
        done(id, start)
    }

    private companion object {
        const val LONGEST = 240.0
    }
}

/** Una canción escuchada que falta mandar. */
class Kept(val id: Long, val body: String)

/**
 * El complemento de ListenBrainz: apunta lo que se escucha en la cuenta del usuario. Sin internet se guarda y se manda después. rest espera unos
 * segundos; go corre algo fuera del hilo que lo pide; tell avisa que esto cambió.
 */
class Listens(
    private val secrets: Secrets, private val store: Store, private val version: String, private val web: Web = Http,
    private val now: () -> Double = { System.currentTimeMillis() / 1000.0 }, private val rest: (Double) -> Unit = { Thread.sleep((it * 1000).toLong()) },
    private val go: (() -> Unit) -> Unit, private val tell: () -> Unit,
) {
    @Volatile private var busy = false
    @Volatile private var error = ""
    @Volatile private var latest: Track? = null
    private var free = 0.0 // desde cuándo se puede pedir otra cosa

    fun json(): JSONObject = secrets[NAME].let { m ->
        JSONObject().put("enabled", m.optBoolean("enabled")).put("user", m.optString("user")).put("waiting", store.waiting()).put("busy", busy).put("error", error)
    }

    /** Lo que se cambió en la página: enabled, o el token de la cuenta. url: otro servidor que hable igual; la página no lo pregunta. */
    fun set(body: JSONObject): JSONObject {
        if (body.has("enabled")) secrets.edit(NAME) { put("enabled", body.optBoolean("enabled")) }
        error = ""
        if (body.has("token")) {
            val token = body.optString("token").strip()
            if (token.isEmpty()) throw Refused(tr("Falta el token."))
            if (!VISIBLE.matches(token)) throw Refused(tr("Ese token no está bien copiado."))
            busy = true
            go { connect(token, body.optString("url").trimEnd('/').ifEmpty { HOME }) }
        } else wake()
        return json()
    }

    private fun on() = secrets[NAME].takeIf { it.optBoolean("enabled") && it.optString("user").isNotEmpty() }

    private fun connect(token: String, url: String) {
        error = attempt {
            val r = ask("validate-token", url, token, null)
            val who = try {
                JSONObject(r.text)
            } catch (_: JSONException) {
                throw Trouble(tr("ListenBrainz contestó con un error ({0}).", r.code))
            }
            if (!who.optBoolean("valid")) throw Trouble(stale())
            secrets.edit(NAME) { put("enabled", true).put("token", token).put("url", url).put("user", who.optString("user_name")) }
            flush()
        }
        busy = false
        tell()
    }

    /** Empezó a sonar. */
    fun began(t: Track) {
        latest = t
        if (on() == null) return
        val about = about(t) ?: return
        go {
            val m = on()
            if (m != null && latest === t) attempt { submit(m, "playing_now", listOf(JSONObject().put("track_metadata", about))) } // si no se pudo, ya no importa
        }
    }

    /** Ya cuenta como escuchada. at: cuándo empezó. */
    fun heard(t: Track, at: Long) {
        if (on() == null) return
        store.listen(JSONObject().put("listened_at", at).put("track_metadata", about(t) ?: return).toString())
        wake()
    }

    /** Manda lo que esté esperando. */
    fun wake() {
        if (on() == null || store.waiting() == 0) return
        go {
            error = attempt(::flush)
            tell()
        }
    }

    /** Lo que dicen sus etiquetas. Sin artista no la aceptan, y uno sacado del nombre de una carpeta podría ser «Music». */
    private fun about(t: Track): JSONObject? {
        val artist = t.artist.ifEmpty { t.song.albumartist } ?: return null
        val info = JSONObject().put("media_player", "Surco").put("media_player_version", version).put("submission_client", "Surco").put("submission_client_version", version)
        val long = (t.song.duration * 1000).roundToInt()
        if (long in 1..LONGEST) info.put("duration_ms", long)
        if (t.track > 0) info.put("tracknumber", "${t.track}")
        val m = JSONObject().put("artist_name", artist.cut(NAMES)).put("track_name", t.title.cut(NAMES)).put("additional_info", info)
        if (t.song.album != null) m.put("release_name", t.home.title.cut(NAMES))
        return m
    }

    /** Hasta 100 por petición, las más viejas primero. Si no aceptan un grupo se parte a la mitad, hasta dar con la que está mal. */
    private fun flush() {
        var many = MANY
        while (true) {
            val some = store.listens(many)
            if (some.isEmpty()) return
            val r = submit(on() ?: return, if (some.size == 1) "single" else "import", some.map { JSONObject(it.body) })
            if (r.code == 400 && some.size > 1) many = some.size / 2
            else {
                store.sent(some)
                if (r.code == 400) many = MANY
            }
        }
    }

    private fun submit(m: JSONObject, type: String, listens: List<JSONObject>): Reply {
        val body = JSONObject().put("listen_type", type).put("payload", JSONArray(listens)).toString().toByteArray()
        var r = ask("submit-listens", m.getString("url"), m.getString("token"), body)
        for (again in 1..2) if (r.code == 429) r = ask("submit-listens", m.getString("url"), m.getString("token"), body)
        if (r.code == 401) {
            secrets.edit(NAME) { put("user", "") }
            throw Trouble(stale())
        }
        if (r.code != 200 && r.code != 400) throw Trouble(tr("ListenBrainz contestó con un error ({0}).", r.code))
        return r
    }

    /** Piden no hacerles más de una petición por segundo, y dicen en la respuesta cuándo hay que esperar más. */
    private fun ask(method: String, url: String, token: String, body: ByteArray?): Reply {
        val wait = free - now()
        if (wait > 0) rest(minOf(wait, 30.0))
        val headers = mapOf("Authorization" to "Token $token", "Content-Type" to "application/json", "User-Agent" to "Surco/$version ( $CONTACT )")
        try {
            val r = web.ask("$url/1/$method", body, headers)
            val reset = r.header("X-RateLimit-Reset-In")?.toDoubleOrNull()
            free = now() + if (reset != null && (r.code == 429 || r.header("X-RateLimit-Remaining") == "0")) reset + 0.1 else 1.0
            return r
        } catch (_: IOException) {
            throw Trouble(tr("No pude conectarme a ListenBrainz."))
        }
    }

    /** Lo que salió mal, o nada. */
    private fun attempt(what: () -> Unit) = try {
        what()
        ""
    } catch (e: Exception) {
        e.message ?: e.toString()
    }

    private companion object {
        const val NAME = "listenbrainz"
        const val HOME = "https://api.listenbrainz.org"
        const val CONTACT = "https://github.com/Aaron2711-lol/Surco"
        const val MANY = 100
        const val NAMES = 500
        const val LONGEST = 2_073_600_000
        val VISIBLE = Regex("[!-~]{1,200}")
        fun stale() = tr("ListenBrainz no reconoce tu token. Cópialo otra vez.")
    }
}
