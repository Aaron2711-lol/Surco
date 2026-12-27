package surco.core

import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/** Contraseñas y tokens. Van en su propio archivo, que no debe entrar en las copias de seguridad del teléfono. */
class Secrets(private val file: File) {
    private val all = try {
        JSONObject(file.readText())
    } catch (_: IOException) {
        JSONObject()
    } catch (_: JSONException) {
        JSONObject()
    }

    /** Una copia de lo guardado con ese nombre. */
    @Synchronized operator fun get(name: String) = JSONObject((all.optJSONObject(name) ?: JSONObject()).toString())

    /** Cambia algo de lo guardado con ese nombre. */
    @Synchronized fun edit(name: String, how: JSONObject.() -> Unit) {
        all.put(name, get(name).apply(how))
        file.rewrite(all.toString())
    }
}

/** Cambia lo que dice un archivo: todo o nada, aunque se apague a la mitad. */
internal fun File.rewrite(text: String) {
    val new = File("$path.nuevo")
    val done = try {
        FileOutputStream(new).use {
            it.write(text.toByteArray())
            it.fd.sync()
        }
        new.renameTo(this)
    } catch (_: IOException) { // no hay espacio
        false
    }
    if (!done) throw IOException(tr("No pude guardar el archivo."))
}

/**
 * El complemento «Sincronizar con tu computadora»: con cuál, cómo va y cuándo fue la última vez. go corre algo fuera del hilo que lo pide;
 * tell avisa que esto cambió, y si también cambiaron las listas o las reproducciones.
 */
class Partner(
    private val secrets: Secrets, private val sync: Sync, private val web: Web = Http, private val now: () -> Double = { System.currentTimeMillis() / 1000.0 },
    private val go: (() -> Unit) -> Unit, private val tell: (Boolean) -> Unit,
) {
    @Volatile private var busy = false
    @Volatile private var error = ""
    @Volatile private var tried = Double.NEGATIVE_INFINITY

    fun json(): JSONObject = secrets[NAME].let { m ->
        JSONObject().put("enabled", m.optBoolean("enabled")).put("url", m.optString("url")).put("last", m.optDouble("last", 0.0)).put("busy", busy).put("error", error)
    }

    /** Lo que se cambió en la página: enabled, o la dirección y la contraseña (url, key). */
    fun set(body: JSONObject): JSONObject {
        secrets.edit(NAME) {
            if (body.has("enabled")) put("enabled", body.optBoolean("enabled"))
            if (body.has("url")) {
                val (url, inside) = readAddress(body.optString("url"))
                val known = optString("key").takeIf { optString("url") == url }
                val key = listOf(body.optString("key").strip(), inside, known).firstOrNull { !it.isNullOrEmpty() } ?: throw Refused(tr("Falta la contraseña."))
                put("url", url).put("key", key).put("last", 0).put("enabled", true)
            }
        }
        error = ""
        start()
        return json()
    }

    /** La app se abrió. */
    fun wake() {
        if (now() - tried > PATIENCE) start()
    }

    /** Sincroniza ya, si hay con quién y no lo está haciendo. */
    fun start() {
        val m = secrets[NAME]
        if (!m.optBoolean("enabled") || !m.has("url")) return
        synchronized(this) {
            if (busy) return
            busy = true
        }
        tried = now()
        tell(false)
        go { round(m.getString("url"), m.getString("key")) }
    }

    private fun round(url: String, key: String) {
        error = try {
            sync.run(Pc(url, key, web))
            ""
        } catch (e: Exception) { // también si el teléfono está lleno
            e.message ?: e.toString()
        }
        var same = false
        try {
            secrets.edit(NAME) {
                same = optString("url") == url && optString("key") == key
                if (same && error.isEmpty()) put("last", now())
            }
        } catch (e: IOException) { // si nadie la atrapa, Android cierra la app
            error = e.message!!
        }
        busy = false
        tell(sync.news)
        if (!same) start() // escogieron otra mientras tanto
    }

    private companion object {
        const val NAME = "pc"
        const val PATIENCE = 600
    }
}
