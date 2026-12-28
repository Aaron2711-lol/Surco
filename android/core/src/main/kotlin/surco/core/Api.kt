package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.InputStream
import kotlin.math.round

private val LIST_ACTION = Regex("^/api/playlists/([0-9]{1,18})/(rename|delete|add|remove|move)$")
private val COLOR = Regex("^#[0-9a-fA-F]{6}$")
private const val TOP = 30

/** Todo lo que trae, o null si son más de max bytes. */
internal fun InputStream.atMost(max: Int): ByteArray? {
    val all = ByteArrayOutputStream()
    val some = ByteArray(1 shl 16)
    while (all.size() <= max) {
        val n = read(some)
        if (n < 0) return all.toByteArray()
        all.write(some, 0, n)
    }
    return null
}

/** Contesta a la página con las mismas rutas y el mismo JSON que surco.py. null: esa ruta no existe. */
class Api(private val library: Library, private val store: Store, private val version: String, private val partner: Partner? = null,
    private val listens: Listens? = null) {
    fun get(path: String): String? = when (path) {
        "/api/library" -> library.json()
        "/api/status" -> status().toString()
        "/api/playlists" -> JSONArray(playlists().map { it.json() }).toString()
        "/api/ping" -> JSONObject().put("app", "surco").put("version", version).toString()
        // Complementos que el celular todavía no tiene: la página los ve apagados.
        "/api/update" -> off().put("auto", false).put("state", "idle").put("version", version).toString()
        "/api/releases" -> off().put("artists", JSONArray()).put("items", JSONArray()).put("matched", JSONObject()).toString()
        "/api/lyricsnet" -> off().put("embed", true).put("job", false).toString()
        "/api/meta" -> off().put("history", JSONArray()).put("job", false).toString()
        "/api/subsonic" -> off().toString()
        "/api/sync" -> partner?.json()?.toString()
        "/api/listenbrainz" -> listens?.json()?.toString()
        else -> when {
            path.startsWith("/api/lyrics/") -> lyrics(path.substring(12)).toString()
            "$path/".startsWith("/api/folders/") -> library.folders(path.substring(12)).toString()
            else -> null
        }
    }

    /**
     * Primero la que se arma sola; luego las propias y las que están en archivos del teléfono. Si se llaman igual se ve la propia: es una copia para
     * editarla, o ya se exportó.
     */
    fun playlists(): List<Playlist> {
        val own = store.playlists()
        return listOfNotNull(top()) + own + library.lists().filter { l -> own.none { it.name.equals(l.name, ignoreCase = true) } }
    }

    /** «Más escuchadas»: se arma sola con lo que está en el teléfono, y no se guarda. Ninguna si todavía no se ha oído nada. */
    private fun top(): Playlist? {
        val some = store.most().filter { it.key in library.shelf().byKey }.take(TOP)
        return if (some.isEmpty()) null else Playlist(0, tr("Más escuchadas"), some.maxOf { it.last }, some.map { it.key }, false, auto = true)
    }

    private fun off() = JSONObject().put("enabled", false)

    private fun status() = library.status.let { s ->
        JSONObject().put("scanning", s.scanning).put("phase", s.phase).put("done", s.done).put("total", s.total).put("found", s.found)
            .put("version", s.version).put("error", s.error).put("dirs", JSONArray()).put("ffmpeg", true).put("m3u_dir", "").put("permiso", library.allowed)
            .put("apagadas", library.off)
    }

    private fun lyrics(id: String) =
        library.shelf().tracks[id]?.let { library.lyrics(it).json() } ?: JSONObject().put("error", tr("No encontré esa pista."))

    fun post(path: String, body: JSONObject): JSONObject? = try {
        when (path) {
            "/api/rescan" -> ok().also { library.rescan(anew = true) }
            "/api/play" -> ok().also {
                val at = body.optDouble("at")
                (body.opt("pk") as? String)?.cut(600)?.ifEmpty { null }?.let { if (at.isFinite()) store.played(it, at) else store.played(it) }
            }
            "/api/colors" -> ok().also {
                val c = body.optJSONObject("colors") ?: JSONObject()
                store.paint(c.keys().asSequence().map { it to c.optString(it) }.filter { COLOR.matches(it.second) }.toMap())
            }
            "/api/playlists" -> listed(store.create(name(body), if (body.has("keys")) keys(body) else emptyList()))
            "/api/folders" -> ok().also { library.choose(body.optString("path"), body.optBoolean("on", true)) }
            "/api/sync/config" -> partner?.set(body)
            "/api/sync/now" -> partner?.run { start(); json() }
            "/api/listenbrainz/config" -> listens?.set(body)
            "/api/playlists/star" -> listed(store.star(keys(body), body.optBoolean("on", true)))
            else -> LIST_ACTION.find(path)?.let { m -> change(m.groupValues[1].toLong(), m.groupValues[2], body) }
        }
    } catch (e: Refused) {
        JSONObject().put("error", e.message)
    }

    private fun change(id: Long, action: String, body: JSONObject): JSONObject {
        if (action == "delete") return ok().also { store.delete(id) }
        val added = when (action) {
            "rename" -> null.also { store.rename(id, name(body)) }
            "add" -> store.playlist(id).let { store.add(id, keys(body)) }
            "remove" -> null.also { store.remove(id, body.optJSONArray("positions")?.let { a -> List(a.length()) { position(a.opt(it)) } } ?: position(null).let(::listOf)) }
            else -> null.also { store.move(id, position(body.opt("from")), position(body.opt("to"))) }
        }
        return listed(store.playlist(id)).apply { if (added != null) put("added", added) }
    }

    private fun ok() = JSONObject().put("ok", true)
    private fun listed(p: Playlist?) = JSONObject().put("playlist", p?.json() ?: JSONObject.NULL)
    private fun name(body: JSONObject) = if (body.isNull("name")) "" else body.get("name").toString()
    private fun position(x: Any?) = x as? Int ?: throw Refused(tr("Posiciones no válidas."))

    private fun keys(body: JSONObject): List<String> {
        val a = body.optJSONArray("keys") ?: throw Refused(tr("Faltan las pistas."))
        return (0 until minOf(a.length(), 5000)).mapNotNull { a.opt(it) as? String }.filter { it.isNotBlank() }.map { it.cut(600) }
    }

    /** Importa una lista .m3u8. base: la carpeta donde estaba, si se sabe. */
    fun import(name: String, from: InputStream, base: String = ""): JSONObject {
        fun no(why: String) = JSONObject().put("error", why)
        if (name.substringAfterLast('.').lowercase() !in setOf("m3u", "m3u8")) return no(tr("Solo puedo importar archivos .m3u o .m3u8."))
        val bytes = from.atMost(BIGGEST_LIST) ?: return no(tr("El archivo es demasiado grande para ser una lista."))
        val m = library.shelf().finder.match(decodeText(bytes), base)
        return listed(store.create(m.title.ifEmpty { stem(name) }, m.keys)).put("matched", m.keys.size)
            .put("total", m.keys.size + m.missing.size).put("missing", JSONArray(m.missing.take(100)))
    }

    /** El nombre y el contenido del .m3u8 de una lista. */
    fun export(id: Long): Pair<String, String> {
        val list = store.playlist(id)
        val rows = list.items.flatMap { k ->
            val t = library.shelf().byKey[k] ?: return@flatMap listOf("# No está en la biblioteca: $k")
            val seconds = round(t.song.duration).toInt().let { if (it == 0) -1 else it }
            listOf("#EXTINF:$seconds,${t.artist.ifEmpty { t.home.artist }} - ${t.title}", t.song.path)
        }
        return "${safeName(list.name)}.m3u8" to (listOf("#EXTM3U", "#PLAYLIST:${list.name}") + rows).joinToString("\n", postfix = "\n")
    }
}
