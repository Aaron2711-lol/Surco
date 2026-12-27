package surco.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom

/** Una canción de la computadora. starred: desde cuándo existe la lista de favoritos, si está en ella. */
class FarSong(val id: String, val title: String, val artist: String, val album: String, val albumArtist: String, val seconds: Int, val plays: Int, val starred: String?)

/** Una lista de la computadora: los identificadores de sus canciones. made: cuándo la hicieron. */
class FarList(val id: String, val made: String, val name: String, val songs: List<String>)

/** Surco en la computadora, por su «Servidor para otras apps»: la API de Subsonic. */
class Pc(private val url: String, private val key: String, private val web: Web = Http) {
    private fun call(method: String, vararg what: Pair<String, String>): JSONObject {
        val salt = ByteArray(8).also(SecureRandom()::nextBytes).hex()
        val token = MessageDigest.getInstance("MD5").digest((key + salt).toByteArray()).hex()
        val form = listOf("u" to "surco", "t" to token, "s" to salt, "v" to "1.16.1", "c" to "Surco Android", "f" to "json") + what
        val r = try {
            web.ask("$url/rest/$method", form.joinToString("&") { (k, v) -> k + "=" + URLEncoder.encode(v, "UTF-8") }.toByteArray(),
                mapOf("Content-Type" to "application/x-www-form-urlencoded"))
        } catch (_: IOException) {
            throw Trouble(tr("No encontré tu computadora. ¿Está encendida, con Surco abierto y en la misma red?"))
        }
        val o = try {
            JSONObject(r.text).getJSONObject("subsonic-response")
        } catch (_: JSONException) {
            JSONObject()
        }
        if (o.optString("type") != "surco") throw Trouble(tr("En esa dirección no contestó Surco."))
        val e = o.optJSONObject("error") ?: return o
        throw Trouble(if (r.code == 200 && e.optInt("code") in 40..44) tr("La contraseña no es la que dice tu computadora.") else e.optString("message"))
    }

    private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
    private fun JSONArray?.objects() = if (this == null) emptyList() else List(length()) { getJSONObject(it) }

    /** Toda su biblioteca. */
    fun songs(): List<FarSong> {
        val artists = all("album") { it.getString("id") to it.optString("artist") }.toMap()
        return all("song") {
            FarSong(it.getString("id"), it.optString("title"), it.optString("artist"), it.optString("album"), artists[it.optString("albumId")] ?: "", it.optInt("duration"),
                it.optInt("playCount"), it.optString("starred").ifEmpty { null })
        }
    }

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

    fun lists() = call("getPlaylists").getJSONObject("playlists").optJSONArray("playlist").objects().map { list(call("getPlaylist", "id" to it.getString("id"))) }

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
    fun played(songs: List<String>) {
        for (some in songs.chunked(100)) call("scrobble", *ids("id", some))
    }

    private companion object {
        const val PAGE = 1000
        const val MANY = 5000
    }
}
