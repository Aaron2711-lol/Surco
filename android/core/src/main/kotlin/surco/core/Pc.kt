package surco.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.DateTimeException
import java.time.Instant

/**
 * Una canción de la computadora. plays: cuántas veces la contó Surco; heard: las que enseña allá, que pueden ser más porque también sabe qué se oyó en
 * otras apps; last: cuándo fue la última, en segundos. starred: desde cuándo existe la lista de favoritos, si está en ella.
 */
class FarSong(
    val id: String, val title: String, val artist: String, val album: String, val albumArtist: String, val seconds: Int, val plays: Int, val heard: Int, val last: Long,
    val starred: String?,
)

/** Una canción que se oyó, y cuándo empezó, en segundos. */
data class Heard(val song: String, val at: Long)

/** Una lista de la computadora: los identificadores de sus canciones. made: cuándo la hicieron. */
class FarList(val id: String, val made: String, val name: String, val songs: List<String>)

/** Una lista o un disco de la computadora, sin abrirlo: cuántas canciones tiene y cuánto dura. auto: se arma sola, con lo más escuchado. */
class FarPack(val id: String, val disc: Boolean, val title: String, val artist: String, val songs: Int, val seconds: Int, val auto: Boolean = false)

/** Surco en la computadora, por su «Servidor para otras apps»: la API de Subsonic. app: con qué nombre sale allá. */
class Pc(private val url: String, private val key: String, private val web: Web = Http, private val app: String = "Surco Android") {
    private fun <T> send(method: String, what: Array<out Pair<String, String>>, how: (String, ByteArray, Map<String, String>) -> T): T {
        val salt = ByteArray(8).also(SecureRandom()::nextBytes).hex()
        val token = MessageDigest.getInstance("MD5").digest((key + salt).toByteArray()).hex()
        val form = listOf("u" to "surco", "t" to token, "s" to salt, "v" to "1.16.1", "c" to app, "f" to "json") + what
        try {
            return how("$url/rest/$method", form.joinToString("&") { (k, v) -> k + "=" + URLEncoder.encode(v, "UTF-8") }.toByteArray(),
                mapOf("Content-Type" to "application/x-www-form-urlencoded"))
        } catch (e: IOException) {
            throw Away(nobody(), e is SocketTimeoutException)
        }
    }

    private fun call(method: String, vararg what: Pair<String, String>) = read(send(method, what, web::ask))

    /** Baja un archivo: completo o nada. */
    private fun save(to: File, keep: () -> Boolean, method: String, vararg what: Pair<String, String>) {
        val r = send(method, what) { url, body, headers -> web.fetch(url, body, headers, to, keep) }
        if (r.code != 200 || r.text.isNotEmpty()) read(r)
    }

    private fun read(r: Reply): JSONObject {
        val o = try {
            JSONObject(r.text).getJSONObject("subsonic-response")
        } catch (_: JSONException) {
            JSONObject()
        }
        if (o.optString("type") != "surco") throw Trouble(stranger())
        val e = o.optJSONObject("error") ?: return o
        if (e.optInt("code") == 70) throw Gone(e.optString("message"))
        if (r.code == 200 && e.optInt("code") in 40..44) throw Barred(tr("La contraseña no es la que dice tu computadora."))
        throw Trouble(e.optString("message"))
    }

    private fun JSONArray?.objects() = if (this == null) emptyList() else List(length()) { getJSONObject(it) }

    /** ¿Está ahí, y es la contraseña? */
    fun ping() {
        call("ping")
    }

    /** Toda su biblioteca. */
    fun songs(): List<FarSong> {
        val artists = all("album") { it.getString("id") to it.optString("artist") }.toMap()
        return all("song") {
            val heard = it.optInt("playCount")
            FarSong(it.getString("id"), it.optString("title"), it.optString("artist"), it.optString("album"), artists[it.optString("albumId")] ?: "", it.optInt("duration"),
                it.optInt("ownCount", heard), heard, seconds(it.optString("played")), it.optString("starred").ifEmpty { null })
        }
    }

    private fun seconds(date: String) = try {
        Instant.parse(date).epochSecond
    } catch (_: DateTimeException) { // no se ha oído
        0
    }

    // ---------- lo que un reloj se puede llevar

    fun packs() = call("getPlaylists").getJSONObject("playlists").optJSONArray("playlist").objects().map { it.pack(false) }

    /** order: como los llama Subsonic: newest, frequent, alphabeticalByArtist… De cien en cien; skip: los que ya se vieron. */
    fun discs(order: String, skip: Int = 0) =
        call("getAlbumList2", "type" to order, "size" to "100", "offset" to "$skip").getJSONObject("albumList2").optJSONArray("album").objects().map { it.pack(true) }

    /** Discos que digan eso en el título o en el artista. */
    fun search(text: String) = call("search3", "query" to text, "artistCount" to "0", "songCount" to "0", "albumCount" to "50")
        .getJSONObject("searchResult3").optJSONArray("album").objects().map { it.pack(true) }

    private fun JSONObject.pack(disc: Boolean) = FarPack(getString("id"), disc, getString("name"), optString("artist"), optInt("songCount"), optInt("duration"), optBoolean("readonly"))

    /** Una lista o un disco con sus canciones, o nada si allá ya no está. */
    fun open(id: String, disc: Boolean): Pack? {
        val o = try {
            call(if (disc) "getAlbum" else "getPlaylist", "id" to id).getJSONObject(if (disc) "album" else "playlist")
        } catch (_: Gone) {
            return null
        }
        val songs = o.optJSONArray(if (disc) "song" else "entry").objects().filter { FILE.matches(it.getString("id")) }.map {
            // lo que ya viene comprimido se copia igual: volver a comprimirlo solo le quita calidad
            val light = it.optString("suffix") in LIGHT && it.optInt("bitRate") in 1..200
            Tune(it.getString("id"), it.optString("title"), it.optString("artist"), it.optString("coverArt").takeIf(FILE::matches) ?: "", it.optInt("duration"), light)
        }
        return Pack(o.getString("id"), disc, o.getString("name"), o.optString("artist"), songs)
    }

    /** Una canción, en Opus si la computadora puede convertirla. */
    fun song(t: Tune, to: File, keep: () -> Boolean) = save(to, keep, "stream", "id" to t.id, "format" to if (t.light) "raw" else "opus", "maxBitRate" to "160")

    fun cover(disc: String, to: File, keep: () -> Boolean) = save(to, keep, "getCoverArt", "id" to disc, "size" to "512")

    /** Buscar nada los da todos, de mil en mil. */
    private fun <T> all(kind: String, read: (JSONObject) -> T): List<T> {
        val out = ArrayList<T>()
        do {
            val many = listOf("artist", "album", "song").map { "${it}Count" to if (it == kind) "$PAGE" else "0" }.toTypedArray()
            val page = call("search3", "query" to "", "${kind}Offset" to "${out.size}", *many).getJSONObject("searchResult3").optJSONArray(kind).objects()
            page.mapTo(out, read)
        } while (page.size == PAGE)
        return out
    }

    /** Las que hizo el usuario: la que se arma sola no se puede cambiar, y cada lado hace la suya. */
    fun lists() = call("getPlaylists").getJSONObject("playlists").optJSONArray("playlist").objects().filter { !it.optBoolean("readonly") }
        .map { list(call("getPlaylist", "id" to it.getString("id"))) }

    private fun list(o: JSONObject) = o.getJSONObject("playlist").let { p ->
        FarList(p.getString("id"), p.optString("created"), p.getString("name"), p.optJSONArray("entry").objects().map { it.getString("id") })
    }

    private fun ids(name: String, songs: List<String>) = songs.map { name to it }.toTypedArray()

    fun create(name: String, songs: List<String>) = write(songs, "name" to name)

    /** Cambia lo que tiene una lista y, si se dice, su nombre. */
    fun change(id: String, name: String?, songs: List<String>) = write(songs, "playlistId" to id, *listOfNotNull(name?.let { "name" to it }).toTypedArray())

    /** Surco acepta hasta 5000 canciones por petición: las demás se agregan después. */
    private fun write(songs: List<String>, vararg which: Pair<String, String>): FarList {
        val made = list(call("createPlaylist", *which, *ids("songId", songs.take(MANY))))
        val more = songs.drop(MANY)
        for (some in more.chunked(MANY)) call("updatePlaylist", "playlistId" to made.id, *ids("songIdToAdd", some))
        return if (more.isEmpty()) made else list(call("getPlaylist", "id" to made.id))
    }

    fun delete(id: String) {
        call("deletePlaylist", "id" to id)
    }

    fun star(songs: List<String>) {
        call("star", *ids("id", songs))
    }

    /** Cuenta una reproducción por cada una; pueden venir repetidas. */
    fun played(songs: List<Heard>) {
        for (some in songs.chunked(100)) call("scrobble", *ids("id", some.map { it.song }), *ids("time", some.map { "${it.at * 1000}" }))
    }

    private companion object {
        const val PAGE = 1000
        const val MANY = 5000
        val FILE = Regex("[A-Za-z0-9_-]{1,64}") // con estos se nombran archivos: nada de rutas
        val LIGHT = setOf("mp3", "m4a", "ogg", "opus", "aac")
    }
}

internal fun nobody() = tr("No encontré tu computadora. ¿Está encendida, con Surco abierto y en la misma red?")
internal fun stranger() = tr("En esa dirección no contestó Surco.")
internal fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
