package surco.core

import org.json.JSONObject
import java.text.Normalizer
import java.util.Locale
import kotlin.math.round

private val LOSSLESS = setOf("FLAC", "ALAC", "WAV")
private val CD_FOLDER = Regex("^(?:cd|disc|disk|disco)\\s*0*([0-9]+)$", RegexOption.IGNORE_CASE)
private val NUMBER = Regex("^([0-9]{1,3})[\\s.\\-_]+")
private val ARTIST_ALBUM = Regex("^(.+?)\\s+-\\s+(.+?)(?:\\s*[(\\[]([0-9]{4})[)\\]])?$")
private val YEAR_AT_END = Regex("\\s*[(\\[][0-9]{4}[)\\]]$")

/** Un archivo de música y lo que dicen sus etiquetas: un renglón de la tabla «tracks». media: su número en MediaStore. */
data class Song(
    val path: String, val mtime: Long, val size: Long, val media: Long, val title: String?, val artist: String?, val albumartist: String?,
    val album: String?, val genre: String?, val year: String?, val track: Int, val disc: Int, val duration: Double, val codec: String?,
    val sr: Int, val bits: Int, val ch: Int, val picOff: Long, val picLen: Int, val picMime: String?, val loudness: Loudness,
)

fun song(f: Found, o: Tags) = Song(
    f.path, f.mtime, f.size, f.media, o[Field.TITLE], o[Field.ARTIST], o[Field.ALBUMARTIST], o[Field.ALBUM], o[Field.GENRE], o[Field.YEAR],
    o[Field.TRACK]?.toInt() ?: 0, o[Field.DISC]?.toInt() ?: 0, o.duration, o.codec, o.sr, o.bits, o.ch,
    o.picture?.off ?: 0, o.picture?.len ?: 0, o.picture?.mime, o.loudness,
)

class Track(val id: String, val pk: String, val title: String, val artist: String, val track: Int, val disc: Int, val song: Song) {
    lateinit var home: Disc internal set
}

/** cover: la primera pista que trae la portada adentro; si ninguna la trae (picLen = 0), una que está en la carpeta donde Android encontró una imagen. */
class Disc(val id: String, val title: String, val artist: String, val genre: String, val year: String, val cover: Song?, val tracks: List<Track>) {
    init {
        for (t in tracks) t.home = this
    }
}

/** ¿Va next justo después en el mismo disco? Esas se oyen como las hicieron. */
infix fun Track.leadsTo(next: Track) = home === next.home && home.tracks.indexOf(next) == home.tracks.indexOf(this) + 1

/** Una pista con lo que le faltaba deducido de los nombres de sus carpetas. */
private class Placed(val song: Song, val title: String, val track: Int, val disc: Int, val year: String?, val album: String, val guess: String?, val dir: String)

internal fun parent(path: String) = path.substringBeforeLast('/', "")
private fun name(path: String) = path.substringAfterLast('/')

private fun place(s: Song, nameless: Set<String>): Placed {
    fun label(dir: String) = if (nameless.any { it == dir || it.startsWith("$dir/") }) "" else name(dir)
    var dir = parent(s.path)
    var disc = s.disc
    CD_FOLDER.find(name(dir))?.let { m ->
        if (disc == 0) disc = m.groupValues[1].toIntOrNull() ?: 0
        dir = parent(dir)
    }
    val base = stem(s.path)
    val number = NUMBER.find(base)
    var title = s.title
    if (title == null) {
        title = base.substring(number?.value?.length ?: 0)
        if (s.artist == null) title = title.substringAfterLast(" - ")
        title = title.strip().ifEmpty { base }
    }
    var album = s.album
    var year = s.year
    var guess: String? = null
    if (album == null) {
        val m = ARTIST_ALBUM.find(label(dir))
        if (m != null) {
            guess = m.groupValues[1]
            album = m.groupValues[2]
            year = year ?: m.groupValues[3].ifEmpty { null }
        } else album = label(dir).replace(YEAR_AT_END, "").ifEmpty { "Sin título" }
    }
    if (s.artist == null && guess == null) guess = label(parent(dir))
    val track = if (s.track > 0) s.track else number?.groupValues?.get(1)?.toInt() ?: 0
    return Placed(s, title, track, disc, year, album, guess, dir)
}

/** El valor que más se repite; si empatan, el primero. */
private fun most(values: List<String?>): String {
    val n = LinkedHashMap<String, Int>()
    for (v in values) if (!v.isNullOrEmpty()) n.merge(v, 1, Int::plus)
    return n.entries.maxByOrNull { it.value }?.key ?: ""
}

/**
 * Un identificador por entrada (clave, desempates), sin repetirse. Sale de la clave; si varias tienen la misma, la primera
 * según sus desempates se queda con el limpio y las demás agregan los suyos hasta no chocar.
 */
private fun uniqueIds(entries: List<Pair<String, List<String>>>, n: Int): List<String> {
    val out = arrayOfNulls<String>(entries.size)
    val used = HashSet<String>()
    val rest = ArrayList<Int>()
    val order = Comparator<Int> { a, b -> entries[a].second.zip(entries[b].second).firstNotNullOfOrNull { (x, y) -> x.compareTo(y).takeIf { it != 0 } } ?: 0 }
    for ((key, group) in entries.indices.groupByTo(sortedMapOf()) { entries[it].first }) {
        val sorted = group.sortedWith(order)
        val id = hid(key, n)
        if (used.add(id)) out[sorted[0]] = id else rest += sorted[0]
        rest += sorted.drop(1)
    }
    for (i in rest) {
        var key = entries[i].first
        var id: String? = null
        for (extra in entries[i].second) {
            key += "|$extra"
            id = hid(key, n)
            if (id !in used) break
        }
        var c = 2
        while (id == null || id in used) id = hid("$key|${c++}", n)
        out[i] = id
        used += id
    }
    return out.map { it!! }
}

private fun idKey(vararg parts: String) = parts.joinToString("|") { nkey(it) }

/** La ruta dentro de la carpeta de la biblioteca: no cambia si la carpeta entera se muda. */
private fun relative(path: String, roots: List<String>): String {
    val root = roots.map { it.trimEnd('/') }.filter { path.startsWith("$it/") }.maxByOrNull { it.length }
    return Normalizer.normalize(if (root == null) path else path.substring(root.length + 1), Normalizer.Form.NFC)
}

/**
 * Arma los discos igual que assemble() de surco.py: con los mismos identificadores y las mismas claves.
 * nameless: carpetas cuyo nombre no dice nada (la raíz de la memoria se llama «0»), y no deben dar nombre a un disco.
 * pictured: carpetas donde hay una imagen que sirve de portada.
 */
fun assemble(songs: List<Song>, roots: List<String>, nameless: Set<String> = emptySet(), pictured: Set<String> = emptySet()): List<Disc> {
    class Group(val title: String, val artist: String, val tracks: List<Placed>)
    val groups = songs.map { place(it, nameless) }.groupBy { "${it.dir}|${it.album}".lowercase(Locale.ROOT) }.values.map { g ->
        val t = g.sortedWith(compareBy({ if (it.disc > 0) it.disc else 1 }, { if (it.track > 0) it.track else 999 }, { it.song.path }))
        val artists = t.mapNotNull { it.song.artist }
        val artist = most(t.map { it.song.albumartist }).ifEmpty {
            if (artists.toSet().size > 2 && t.size > 3) "Varios artistas"
            else most(artists).ifEmpty { most(t.map { it.guess }).ifEmpty { "Artista desconocido" } }
        }
        Group(g[0].album, artist, t)
    }
    val discIds = uniqueIds(groups.map { g -> g.tracks[0].dir.let { idKey(g.artist, g.title) to listOf(relative(it, roots), it) } }, 12)
    val trackIds = uniqueIds(groups.flatMap { g ->
        val disc = idKey(g.artist, g.title)
        g.tracks.map { t ->
            "$disc|${if (t.disc > 0) t.disc else 1}|${if (t.track > 0) "${t.track}" else ""}|${nkey(t.title)}" to listOf(relative(t.song.path, roots), t.song.path)
        }
    }, 16).iterator()
    return groups.zip(discIds) { g, id ->
        val tracks = g.tracks.map { t ->
            val pk = "${g.artist}|${g.title}|${t.title}".lowercase(Locale.ROOT)
            Track(trackIds.next(), pk, t.title, t.song.artist ?: "", t.track, t.disc, t.song)
        }
        Disc(id, shown(g.title), shown(g.artist), most(g.tracks.map { it.song.genre }).ifEmpty { tr("Sin clasificar") }, most(g.tracks.map { it.year }),
            (g.tracks.firstOrNull { it.song.picLen > 0 } ?: g.tracks.firstOrNull { parent(it.song.path) in pictured })?.song, tracks)
    }
}

/** Lo que contesta /api/library. Se escribe directo a texto: una biblioteca grande son miles de pistas. */
fun libraryJson(version: Int, discs: List<Disc>, plays: Map<String, Int>, colors: Map<String, String>): String = buildString {
    fun text(s: String?) = append(if (s == null) "null" else JSONObject.quote(s))
    append("{\"version\":").append(version).append(",\"albums\":[")
    discs.forEachIndexed { i, d ->
        append(if (i > 0) ",{\"id\":\"" else "{\"id\":\"").append(d.id).append("\",\"title\":"); text(d.title)
        append(",\"artist\":"); text(d.artist)
        append(",\"genre\":"); text(d.genre)
        append(",\"year\":"); text(d.year)
        append(",\"cover\":").append(d.cover != null).append(",\"color\":"); text(colors[d.id])
        append(",\"tracks\":[")
        d.tracks.forEachIndexed { k, t ->
            val s = t.song
            val kbps = if (s.duration > 0 && s.codec !in LOSSLESS) round((s.size - s.picLen) * 8 / s.duration / 1000).toInt() else 0
            append(if (k > 0) ",{\"id\":\"" else "{\"id\":\"").append(t.id).append("\",\"title\":"); text(t.title)
            append(",\"artist\":"); text(t.artist)
            append(",\"track\":").append(t.track).append(",\"disc\":").append(t.disc)
            append(",\"duration\":").append(round(s.duration * 100) / 100).append(",\"codec\":"); text(s.codec ?: "")
            append(",\"sr\":").append(s.sr).append(",\"bits\":").append(s.bits).append(",\"kbps\":").append(kbps).append(",\"pk\":"); text(t.pk)
            append(",\"plays\":").append(plays[t.pk] ?: 0).append('}')
        }
        append("]}")
    }
    append("]}")
}
