package surco.core

import org.json.JSONObject
import java.text.Collator
import java.text.Normalizer
import java.util.Locale
import kotlin.random.Random

/**
 * Un renglón de los que enseña el coche. opens: tiene más adentro; plays: se puede tocar. cover: el disco que presta su portada. pictures: lo que
 * tiene adentro son discos, y se escogen mejor viéndolos.
 */
data class Choice(
    val id: String, val title: String, val sub: String = "", val opens: Boolean = false, val plays: Boolean = false, val cover: Disc? = null,
    val pictures: Boolean = false, val group: String = "",
)

/** Qué poner a sonar: la cola, desde cuál, y de dónde salió, dicho igual que la página. */
class Order(val ids: List<String>, val i: Int, val ctx: JSONObject)

/** Un lomo de la pantalla de inicio: un disco, o la caja de una lista con algunos de los discos que trae. songs: cuántas canciones son. */
data class Spine(val id: String, val title: String, val artist: String, val discs: List<Disc>, val songs: Int) {
    val list get() = id.startsWith("lista:")

    /** Qué tan grueso es, al lado de los demás. Lo que dura más es más grueso, como en el estante. */
    val width get() = if (songs < 7) 5 else if (songs < 15) 6 else 7
}

/** Lo que alguien pidió hablando: lo que se oyó y, si Android ya lo entendió, qué es cada cosa. */
data class Wish(
    val text: String = "", val artist: String? = null, val album: String? = null, val title: String? = null, val genre: String? = null, val playlist: String? = null,
)

private enum class Kind { ARTIST, LIST, DISC, SONG, GENRE }

private class Artist(val key: String, val name: String) {
    val discs = ArrayList<Disc>()
    val loose = ArrayList<Track>() // lo que tiene en discos de otros
    val songs get() = discs.flatMap { it.tracks } + loose
}

private val MARKS = Regex("\\p{Mn}+")
private val BETWEEN = Regex("[^\\p{L}\\p{N}]+")

/** Las palabras de un texto como se comparan al buscar: sin acentos, y da igual «y», «and» o «&». */
private fun words(s: String) = Normalizer.normalize(nkey(s), Normalizer.Form.NFD).replace(MARKS, "").split(BETWEEN).filter { it.isNotEmpty() && it != "y" && it != "and" }

/** Algo que se puede buscar por su nombre. more: de quién es. */
private class Named<T>(val it: T, name: String, more: String = "") {
    private val name = words(name)
    private val all = this.name + words(more)
    val short = this.name.joinToString("") // «AC/DC» también es «acdc»

    /** ¿Trae todas esas palabras, o su principio? Al menos una tiene que ser del nombre: buscar a alguien no es buscar cada una de sus canciones. */
    fun has(want: List<String>) = want.all { w -> all.any { it.startsWith(w) } } && want.any { w -> name.any { it.startsWith(w) } }
}

/** Lo que se calcula una sola vez por biblioteca. */
private class Index(val shelf: Shelf) {
    val artists = LinkedHashMap<String, Artist>()
    val genres = shelf.discs.groupBy { nkey(it.genre) }

    init {
        fun of(name: String) = artists.getOrPut(nkey(name)) { Artist(nkey(name), name) }
        for (d in shelf.discs) of(d.artist).discs += d
        for (a in artists.values) a.discs.sortWith(compareBy<Disc> { it.year.ifEmpty { "9999" } }.thenBy(Collator.getInstance(ES)) { it.title })
        // Quien solo sale de invitado en el disco de alguien más no es otro artista de la lista
        for ((various, discs) in shelf.discs.groupBy { nkey(it.artist) in VARIOUS }.toSortedMap(reverseOrder())) for (d in discs) for (t in d.tracks)
            if (t.artist.isNotEmpty() && nkey(t.artist) != nkey(d.artist) && (various || nkey(t.artist) in artists)) of(t.artist).loose += t
    }

    val byArtist by lazy { artists.values.map { Named(it, it.name) } }
    val byDisc by lazy { shelf.discs.map { Named(it, it.title, it.artist) } }
    val bySong by lazy { shelf.tracks.values.map { Named(it, it.title, "${it.artist} ${it.home.artist}") } }
    val byGenre by lazy { genres.entries.map { Named(it.key, it.value[0].genre) } }

    private companion object {
        val VARIOUS = setOf("varios artistas", "various artists", "varios", "various", "va", "v.a.")
    }
}

internal val ES = Locale.forLanguageTag("es")

/**
 * La biblioteca como la enseña el coche: pestañas y renglones. También busca, y entiende lo que se pide hablando.
 * Los renglones se llaman «disco:ID», «lista:ID», «artista:CLAVE» o «genero:CLAVE»; «>PISTA:DE» es una pista dentro de otro, «~:DE» todo lo suyo
 * en aleatorio, y «+N:DE» lo que va después de los primeros N, cuando no caben.
 */
class Rack(private val shelf: () -> Shelf, private val lists: () -> List<Playlist>, private val chance: Random = Random) {
    @Volatile private var index: Index? = null
    private fun index() = shelf().let { s -> index?.takeIf { it.shelf === s } ?: Index(s).also { index = it } }

    // ---------- los renglones
    /** Lo que hay dentro de un renglón; null si ya no existe. */
    fun rows(id: String): List<Choice>? {
        if (id == ROOT) return if (index().shelf.tracks.isEmpty()) listOf(nothing()) else tabs().map { if (it.id == "discos") it.copy(pictures = index().shelf.discs.size <= MOST) else it }
        val from = id.substringAfter(':', "")
        if (id.startsWith("+")) return id.substring(1).substringBefore(':').toIntOrNull()?.let { inside(from)?.drop(maxOf(0, it))?.take(MOST) }
        val all = inside(id) ?: return null
        val head = listOfNotNull(mix(id))
        return when {
            head.size + all.size <= MOST -> head + all
            id == "discos" || id == "artistas" -> all.groupBy { letter(it.title) }.toSortedMap(compareBy({ it == "#" }, { it }))
                .map { (letter, some) -> Choice("$id:$letter", letter, if (id == "discos") discs(some.size) else many(some.size, "1 artista", "{0} artistas"), opens = true, pictures = id == "discos") }
            else -> head + all.indices.step(MOST).map {
                val some = all.subList(it, minOf(it + MOST, all.size))
                Choice("+$it:$id", tr("{0} a {1}", it + 1, it + some.size), tr("De «{0}» a «{1}»", some.first().title, some.last().title), opens = true, pictures = some[0].id.startsWith("disco:"))
            }
        }
    }

    private fun inside(id: String): List<Choice>? {
        val x = index()
        val key = id.substringAfter(':', "")
        fun of(all: List<Choice>) = if (':' in id) all.filter { letter(it.title) == key }.ifEmpty { null } else all
        return when (id.substringBefore(':')) {
            NOTHING -> listOf(Choice("abrir", tr("Abre Surco en tu teléfono para buscarla")))
            "listas" -> lists().filter { tracks(it).isNotEmpty() }.map(::row)
            "discos" -> of(sorted(x.shelf.discs.map(::row)))
            "artistas" -> of(sorted(x.artists.values.map(::row)))
            "generos" -> sorted(x.genres.keys.map(::genre)).sortedBy { it.title == shown("Sin clasificar") }
            "artista" -> x.artists[key]?.let { a ->
                a.discs.singleOrNull()?.takeIf { a.loose.isEmpty() }?.let { inside("disco:${it.id}") } ?: (a.discs.map(::row) + a.loose.map { row(it, id) })
            }
            "genero" -> x.genres[key]?.let { discs -> sorted(discs.map(::row)) }
            "disco", "lista" -> songs(id)?.map { row(it, id) }
            else -> null
        }
    }

    /** El renglón de arriba: todo eso, revuelto. */
    private fun mix(id: String) = when (id.substringBefore(':')) {
        "listas" -> Choice("~:todo", tr("Todo en aleatorio"), songs(index().shelf.tracks.size), plays = true)
        "lista", "artista", "genero" -> Choice("~:$id", tr("Aleatorio"), plays = true)
        else -> null
    }

    /** Un renglón por su nombre. */
    fun item(id: String): Choice? {
        val key = id.substringAfter(':', "")
        val x = index()
        return when (id.substringBefore(':')) {
            ROOT -> Choice(ROOT, "Surco", opens = true)
            "disco" -> x.shelf.byId[key]?.let(::row)
            "lista" -> list(key)?.let(::row)
            "artista" -> x.artists[key]?.let(::row)
            "genero" -> if (key in x.genres) genre(key) else null
            "~" -> mix(if (key == "todo") "listas" else key)?.takeIf { songs(key) != null }
            else -> if (id.startsWith(">")) songs(key)?.find { id.startsWith(">${it.id}:") }?.let { row(it, key) } else (tabs() + nothing()).find { it.id == id }
        }
    }

    private fun row(d: Disc) = Choice("disco:${d.id}", d.title, d.artist, opens = true, cover = d)
    private fun row(p: Playlist) = tracks(p).let { Choice("lista:${p.id}", p.name, songs(it.size), opens = true, cover = it.firstOrNull()?.home) }
    private fun row(a: Artist) = a.songs.let { Choice("artista:${a.key}", a.name, songs(it.size), opens = true, cover = it[0].home, pictures = true) }
    private fun genre(key: String) = index().genres[key]!!.let { Choice("genero:$key", it[0].genre, discs(it.size), opens = true, cover = it[0], pictures = true) }

    private fun row(t: Track, from: String): Choice {
        val known = from.startsWith("disco:") && (t.artist.isEmpty() || nkey(t.artist) == nkey(t.home.artist)) // en su propio disco no hace falta decir de quién es
        return Choice(">${t.id}:$from", t.title, if (known) "" else t.artist.ifEmpty { t.home.artist }, plays = true, cover = t.home)
    }

    private fun sorted(rows: List<Choice>) = rows.sortedWith(compareBy(Collator.getInstance(ES)) { it.title })
    private fun songs(n: Int) = many(n, "1 canción", "{0} canciones")
    private fun discs(n: Int) = many(n, "1 disco", "{0} discos")
    private fun nothing() = Choice(NOTHING, tr("No hay música"), opens = true)
    private fun tabs() = listOf(tr("Listas"), tr("Discos"), tr("Artistas"), tr("Géneros")).zip(TABS) { name, id -> Choice(id, name, opens = true) }

    /** La letra bajo la que va un título, sin contar el artículo: igual que en el estante. */
    private fun letter(s: String) =
        Normalizer.normalize(s, Normalizer.Form.NFD).replace(MARKS, "").replace(ARTICLE, "").take(1).uppercase(Locale.ROOT).takeIf { it.isNotEmpty() && it[0] in 'A'..'Z' } ?: "#"

    // ---------- lo que suena
    private fun list(key: String) = lists().find { "${it.id}" == key }
    private fun tracks(p: Playlist) = p.items.mapNotNull(index().shelf.byKey::get)

    private fun songs(id: String): List<Track>? {
        val x = index()
        val key = id.substringAfter(':', "")
        return when (id.substringBefore(':')) {
            "todo" -> x.shelf.tracks.values.toList()
            "disco" -> x.shelf.byId[key]?.tracks
            "lista" -> list(key)?.let(::tracks)
            "artista" -> x.artists[key]?.songs
            "genero" -> x.genres[key]?.flatMap { it.tracks }
            else -> null
        }?.ifEmpty { null }
    }

    /** Un disco o una lista, para la repisa; null si ya no existe o no tiene nada que tocar. */
    fun spine(id: String): Spine? {
        val key = id.substringAfter(':', "")
        return when (id.substringBefore(':')) {
            "disco" -> index().shelf.byId[key]?.let { Spine(id, it.title, it.artist, listOf(it), it.tracks.size) }
            "lista" -> list(key)?.let { p -> tracks(p).ifEmpty { null }?.let { all -> Spine(id, p.name, "", all.map { it.home }.distinct().take(BOX), all.size) } }
            else -> null
        }
    }

    /** Lo que hay que poner a sonar al tocar un renglón, o un disco o una lista completos. */
    fun order(id: String): Order? {
        if (id.startsWith("disco:") || id.startsWith("lista:")) return whole(id)
        val from = id.substringAfter(':', "")
        val all = songs(from) ?: return null
        if (id.startsWith("~:")) return Order(all.shuffled(chance).take(LONGEST).map { it.id }, 0, ctx(from))
        val i = all.indexOfFirst { id.startsWith(">${it.id}:") }
        return if (i < 0) null else Order(all.map { it.id }, i, ctx(from))
    }

    private fun ctx(id: String) = JSONObject().apply {
        val key = id.substringAfter(':', "")
        if (id.startsWith("disco:")) put("album", key)
        if (id.startsWith("lista:")) put("list", key.toLong())
    }

    // ---------- buscar
    /** Lo que coincide con un texto, por grupos. */
    fun find(text: String): List<Choice> {
        val want = words(text)
        if (want.isEmpty()) return emptyList()
        fun <T> some(group: String, all: List<Named<T>>, row: (T) -> Choice) = all.filter { it.has(want) }.sortedBy { it.short.length }.take(FOUND)
            .map { row(it.it).copy(group = group) }
        val x = index()
        return some(tr("Listas"), byList(), ::row) + some(tr("Artistas"), x.byArtist, ::row) + some(tr("Discos"), x.byDisc, ::row) + some(tr("Canciones"), x.bySong) {
            row(it, "disco:${it.home.id}").copy(sub = it.artist.ifEmpty { it.home.artist })
        }
    }

    private fun byList() = lists().filter { tracks(it).isNotEmpty() }.map { Named(it, it.name) }

    /** Lo que alguien pidió hablando; null si no está. */
    fun speak(w: Wish): Order? = understood(w) ?: heard(words(w.text))

    /** Con lo que Android ya separó. */
    private fun understood(w: Wish): Order? {
        val by = w.artist?.let { artist(words(it)) ?: return null }
        return when {
            w.title != null -> closest(words(w.title), Kind.SONG, by)
            w.album != null -> closest(words(w.album), Kind.DISC, by)
            by != null -> order("~:artista:${by.key}")
            w.genre != null -> closest(words(w.genre), Kind.GENRE)
            w.playlist != null -> closest(words(w.playlist), Kind.LIST)
            else -> null
        }
    }

    /** Con las palabras tal como se oyeron: «pon la canción Dos de Los Faros». */
    private fun heard(text: List<String>): Order? {
        val said = text.dropWhile { it in VERBS }
        if (said.isEmpty()) return order("~:todo")
        for (whole in listOf(text, said)) named(whole, null, null, true)?.let { return it } // hay discos que se llaman «Canción de cuna»
        val k = said.indexOfFirst { it !in SMALL }
        var only: Kind? = null
        var rest = said.dropWhile { it == "a" }
        if (k >= 0 && said[k] in KINDS) {
            only = KINDS[said[k]]
            rest = said.drop(k + 1)
            if (rest.take(2) == listOf("de", "reproduccion")) rest = rest.drop(2)
            if (only == null && rest.isEmpty()) return order("~:todo") // «pon música»
            if (rest.firstOrNull() in OF) {
                rest = rest.drop(1)
                only = null
            }
        }
        for (i in rest.lastIndex - 1 downTo 1) if (rest[i] in OF) artist(rest.drop(i + 1))?.let { by -> closest(rest.take(i), only, by)?.let { return it } }
        closest(rest, only)?.let { return it }
        val bare = rest.dropWhile { it in SMALL } // «some rock»
        return closest(bare, only) ?: if (bare.size > 1 && bare.last() in KINDS) closest(bare.dropLast(1), KINDS[bare.last()]) else null // «my night drive playlist»
    }

    private fun artist(want: List<String>) = index().byArtist.let { all -> all.find { it.short == want.joinToString("") } ?: all.near(want) }?.it
    private fun <T> List<Named<T>>.near(want: List<String>) = filter { want.isNotEmpty() && it.has(want) }.minByOrNull { it.short.length }

    /** Lo que se llame igual; si no hay, lo que más se parezca. only: qué tiene que ser. by: de quién. */
    private fun closest(want: List<String>, only: Kind?, by: Artist? = null) = named(want, only, by, true) ?: named(want, only, by, false)

    private fun named(want: List<String>, only: Kind?, by: Artist?, same: Boolean): Order? {
        val x = index()
        fun <T> pick(kind: Kind, all: () -> List<Named<T>>): T? =
            if (only != null && only != kind || by != null && kind != Kind.DISC && kind != Kind.SONG) null
            else (if (same) all().find { it.short.isNotEmpty() && it.short == want.joinToString("") } else all().near(want))?.it
        pick(Kind.ARTIST) { x.byArtist }?.let { return order("~:artista:${it.key}") }
        pick(Kind.LIST, ::byList)?.let { return whole("lista:${it.id}") }
        pick(Kind.DISC) { if (by == null) x.byDisc else x.byDisc.filter { it.it in by.discs } }?.let { return whole("disco:${it.id}") }
        pick(Kind.SONG) { if (by == null) x.bySong else by.songs.toSet().let { own -> x.bySong.filter { it.it in own } } }?.let { return order(">${it.id}:disco:${it.home.id}") }
        return pick(Kind.GENRE) { x.byGenre }?.let { order("~:genero:$it") }
    }

    private fun whole(id: String) = songs(id)?.let { all -> Order(all.map { it.id }, 0, ctx(id)) }

    companion object {
        const val ROOT = "surco"
        const val MOST = 200 // los renglones que el coche enseña de una vez: Media3 corta sin avisar lo que pase de 256 KB
        const val LONGEST = 500 // para más de un día de música
        private const val FOUND = 20
        private const val BOX = 6 // los discos que se asoman de una caja
        private val TABS = listOf("listas", "discos", "artistas", "generos")
        val PAGES = listOf(ROOT) + TABS // lo que ya no es cierto cuando cambia la biblioteca
        private const val NOTHING = "nada"
        private val ARTICLE = Regex("^(the|el|la|los|las)\\s+", RegexOption.IGNORE_CASE)

        // La voz, en los dos idiomas esté como esté el teléfono: el asistente tiene el suyo
        private val VERBS = setOf("pon", "ponme", "toca", "tocame", "reproduce", "reproducir", "quiero", "escuchar", "oir", "play", "i", "want", "to", "listen", "hear", "start")
        private val SMALL = setOf("a", "el", "la", "los", "las", "un", "una", "mi", "mis", "the", "an", "my", "some")
        private val OF = setOf("de", "del", "by", "from", "of")
        private val KINDS = mapOf(
            "artista" to Kind.ARTIST, "grupo" to Kind.ARTIST, "banda" to Kind.ARTIST, "cantante" to Kind.ARTIST, "lista" to Kind.LIST, "playlist" to Kind.LIST,
            "disco" to Kind.DISC, "album" to Kind.DISC, "cancion" to Kind.SONG, "rola" to Kind.SONG, "tema" to Kind.SONG, "pista" to Kind.SONG, "genero" to Kind.GENRE,
            "musica" to null, "canciones" to null, "rolas" to null, "temas" to null, "discos" to null, "algo" to null,
            "artist" to Kind.ARTIST, "band" to Kind.ARTIST, "group" to Kind.ARTIST, "singer" to Kind.ARTIST, "list" to Kind.LIST, "record" to Kind.DISC,
            "song" to Kind.SONG, "track" to Kind.SONG, "genre" to Kind.GENRE,
            "music" to null, "songs" to null, "tracks" to null, "albums" to null, "records" to null, "something" to null, "anything" to null,
        )
    }
}
