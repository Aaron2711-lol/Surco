package surco.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import kotlin.math.roundToInt

/** Una canción que va en el reloj. disc: de cuál es la portada, si tiene. light: ya viene comprimida y se copia igual. */
class Tune(val id: String, val title: String, val artist: String, val disc: String, val seconds: Int, val light: Boolean)

/** Una lista o un disco que va en el reloj, con sus canciones en orden. */
class Pack(val id: String, val disc: Boolean, val title: String, val artist: String, val songs: List<Tune>) {
    /** Los números de las listas y los de los discos no se conocen entre sí. */
    val key get() = (if (disc) "disco:" else "lista:") + id
}

/**
 * La caja de discos que lleva el reloj: sus listas y discos, qué canciones ya están y cuáles se han escuchado. Una canción ya está si existe su
 * archivo; se baja con otro nombre, así que nunca hay una a medias.
 */
class Crate(private val dir: File) {
    private val file = File(dir, "caja.json")
    private val music = File(dir, "musica").apply { mkdirs() }
    private val covers = File(dir, "portadas").apply { mkdirs() }
    private val here = HashMap<String, Long>() // canción → lo que pesa
    private var colors = mapOf<String, Int>()
    private var played = listOf<Heard>()
    private var written = "" // lo último que se guardó

    /** Lo último que se agregó, arriba. */
    @Volatile var packs: List<Pack> = emptyList()
        private set(p) {
            if (p !== field) tunes = p.flatMap { it.songs }.associateBy { it.id }
            field = p
        }

    /** Las canciones de todos, en el orden en que se ven. */
    @Volatile var tunes: Map<String, Tune> = emptyMap()
        private set

    /** Cuántos bytes de música lleva. */
    val size: Long @Synchronized get() = here.values.sum()

    init {
        try {
            read(JSONObject(file.readText()))
        } catch (_: IOException) { // todavía no hay nada
        } catch (_: JSONException) {
        }
        music.listFiles().orEmpty().filter { !it.name.endsWith(PART) }.forEach { here[it.name] = it.length() }
    }

    private fun read(o: JSONObject) {
        val songs = o.getJSONObject("songs").let { all ->
            all.keys().asSequence().associateWith { id -> all.getJSONArray(id).run { Tune(id, getString(0), getString(1), getString(2), getInt(3), getBoolean(4)) } }
        }
        val was = o.getJSONArray("packs").let { a -> List(a.length()) { a.getJSONObject(it) } }.map { p ->
            Pack(p.getString("id"), p.getBoolean("disc"), p.getString("title"), p.getString("artist"), p.getJSONArray("songs").strings().mapNotNull(songs::get))
        }
        colors = o.getJSONObject("colors").run { keys().asSequence().associateWith(::getInt) }
        played = o.getJSONArray("heard").let { a -> List(a.length()) { i -> a.getJSONArray(i).run { Heard(getString(0), getLong(1)) } } }
        packs = was
    }

    private fun JSONArray.strings() = List(length(), ::getString)

    private fun save(packs: List<Pack> = this.packs, colors: Map<String, Int> = this.colors, played: List<Heard> = this.played) {
        val o = JSONObject().put("colors", JSONObject(colors)).put("heard", JSONArray(played.map { JSONArray(listOf(it.song, it.at)) }))
        o.put("songs", JSONObject().also { all -> packs.forEach { p -> p.songs.forEach { all.put(it.id, JSONArray(listOf(it.title, it.artist, it.disc, it.seconds, it.light))) } } })
        o.put("packs", JSONArray(packs.map { p ->
            JSONObject().put("id", p.id).put("disc", p.disc).put("title", p.title).put("artist", p.artist).put("songs", JSONArray(p.songs.map { it.id }))
        }))
        val text = o.toString()
        if (text != written) file.rewrite(text)
        written = text
        this.packs = packs
        this.colors = colors
        this.played = played
    }

    /** Agrega una lista o un disco, o pone al día el que ya estaba. */
    @Synchronized fun put(p: Pack) {
        save(if (packs.any { it.key == p.key }) packs.map { if (it.key == p.key) p else it } else listOf(p) + packs)
        clean(false)
    }

    /** Lo quita, con las canciones que nadie más usa. */
    @Synchronized fun drop(key: String) {
        save(packs.filter { it.key != key })
        clean(false)
    }

    /** Borra los pedazos que hayan quedado de otra vez. Solo cuando no se está bajando nada. */
    @Synchronized fun sweep() = clean(true)

    private fun clean(parts: Boolean) {
        fun tidy(where: File, used: Set<String>) = where.listFiles().orEmpty().forEach { if (it.name.removeSuffix(PART) !in used || parts && it.name.endsWith(PART)) it.delete() }
        tidy(music, tunes.keys)
        tidy(covers, tunes.values.mapTo(HashSet()) { it.disc })
        here.keys.retainAll(tunes.keys)
    }

    fun file(song: String) = File(music, song)
    @Synchronized fun has(song: String) = song in here

    /** Se terminó de bajar. Si mientras tanto la quitaron, sobra. */
    @Synchronized fun arrived(song: String) {
        if (song in tunes) here[song] = file(song).length() else file(song).delete()
    }

    @Synchronized fun missing() = tunes.values.filter { it.id !in here }

    fun cover(disc: String) = File(covers, disc)

    /** Los discos a los que les falta su portada. */
    @Synchronized fun bare() = tunes.values.map { it.disc }.distinct().filter { it.isNotEmpty() && !cover(it).exists() }

    /** El color de la portada de un disco, si ya se sabe. */
    @Synchronized fun color(disc: String) = colors[disc]
    @Synchronized fun paint(new: Map<String, Int>) = save(colors = colors.filterKeys { cover(it).exists() } + new)

    /** Las portadas que ya llegaron y a las que falta sacarles el color. */
    @Synchronized fun plain() = covers.list().orEmpty().filter { !it.endsWith(PART) && it !in colors }.sorted()

    /** Lo escuchado que la computadora todavía no sabe. */
    @Synchronized fun heard() = played
    @Synchronized fun heard(song: String, at: Long) = save(played = (played + Heard(song, at)).takeLast(5000))
    @Synchronized fun sent(n: Int) = save(played = played.drop(n))

    /** Cuánto cabe todavía. */
    val room get() = dir.usableSpace
}

/** El color que más se nota en una portada: el mismo que escoge la página para el lomo. pixels: unos cuantos, de toda la imagen. */
fun dominant(pixels: IntArray): Int {
    class Heap(var r: Int = 0, var g: Int = 0, var b: Int = 0, var n: Int = 0)
    val heaps = LinkedHashMap<Int, Heap>() // los parecidos, juntos
    for (p in pixels) {
        val r = p shr 16 and 255
        val g = p shr 8 and 255
        val b = p and 255
        heaps.getOrPut((r shr 5 shl 6) or (g shr 5 shl 3) or (b shr 5)) { Heap() }.also { it.r += r; it.g += g; it.b += b; it.n++ }
    }
    val best = heaps.values.maxByOrNull { h ->
        val c = listOf(h.r, h.g, h.b).map { it.toDouble() / h.n }
        val light = (c.max() + c.min()) / 510
        val vivid = if (c.max() > 0) (c.max() - c.min()) / c.max() else 0.0
        h.n * (.35 + vivid) * if (light < .1 || light > .93) .35 else 1.0
    } ?: return 0xFF808080.toInt()
    return listOf(best.r, best.g, best.b).fold(255) { v, x -> v shl 8 or (x.toDouble() / best.n).roundToInt() }
}
