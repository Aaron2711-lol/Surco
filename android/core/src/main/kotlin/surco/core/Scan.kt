package surco.core

import java.io.IOException
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/** Un archivo de música que está en el teléfono ahora. */
data class Found(val path: String, val mtime: Long, val size: Long, val media: Long)

/** La memoria del teléfono. */
interface Files {
    /** ¿El usuario ya dio permiso de leer su música? */
    val allowed: Boolean
    fun list(): List<Found>
    /** Las listas .m3u8 que hay junto a la música. */
    fun lists(): List<Found>
    fun open(path: String): FileInput
    /** ¿Esta ruta vive en una memoria que ahora no está puesta? Lo que ya se sabía de ella se conserva. */
    fun away(path: String): Boolean
    /** Las carpetas donde vive la música. */
    val roots: List<String>
    /** Carpetas que no tienen un nombre que diga algo, como la raíz de la memoria. */
    val nameless: Set<String> get() = emptySet()
}

/** Cómo va el escaneo. version cambia cuando cambia la biblioteca. */
data class Status(
    val scanning: Boolean = false, val phase: String = "", val done: Int = 0, val total: Int = 0, val found: Int = 0, val version: Int = 0, val error: String = "",
)

/** La biblioteca armada, lista para buscar en ella. */
class Shelf(val discs: List<Disc>) {
    val byId = discs.associateBy { it.id }
    val tracks = discs.flatMap { it.tracks }.associateBy { it.id }
    val byKey = HashMap<String, Track>().apply { for (t in tracks.values) putIfAbsent(t.pk, t) }
    internal val finder by lazy { Finder(discs) }
    private val gains by lazy { tracks.values.mapNotNull { it.song.loudness.gain }.sorted() }

    /** Cuántas pistas traen su volumen medido, y cuántos decibeles hay que mover a la mayoría. */
    val measured get() = gains.size
    val usual get() = gains.getOrElse(gains.size / 2) { 0.0 }
}

/** La biblioteca y el escaneo que la pone al día. changed avisa que empezó o terminó uno, desde el hilo que escanea. */
class Library(private val store: Store, private val files: Files, private val changed: () -> Unit = {}) {
    @Volatile var status = Status(version = if (store.isEmpty()) 0 else 1)
        private set
    val allowed get() = files.allowed

    private var shelf: Shelf? = null
    private var lists: List<Playlist>? = null
    private var sources = emptyList<Found>() // los archivos de donde salieron
    private var busy = false
    private var again = false
    @Volatile private var stale = false
    private val turn = Any()

    /** Lo cambian el escaneo y el hilo principal: sin turnos, uno podría borrar lo que acaba de anotar el otro. */
    private fun say(new: Status.() -> Status) = synchronized(turn) { status = status.new() }

    @Synchronized fun shelf() = shelf ?: build().also { shelf = it }

    private fun build() = Shelf(assemble(store.songs(), files.roots, files.nameless))

    fun json(): String {
        val version = status.version
        return libraryJson(version, shelf().discs, store.plays(), store.colors())
    }

    /** Las listas .m3u8 del teléfono. No se guardan: son lo que diga cada archivo. */
    @Synchronized fun lists() = lists ?: run {
        sources = files.lists()
        sources.mapNotNull(::list).distinctBy { it.name to it.items }.also { lists = it } // un respaldo no cuenta como otra
    }

    private fun list(f: Found): Playlist? {
        if (f.size > BIGGEST_LIST) return null
        val m = try {
            files.open(f.path).use { shelf().finder.match(decodeText(it.read(0, BIGGEST_LIST)), f.path.substringBeforeLast('/')) }
        } catch (_: IOException) {
            return null
        }
        if (m.keys.isEmpty()) return null // es de otra música
        return Playlist(-hid(f.path, 12).toLong(16), m.title.ifEmpty { stem(f.path) }, f.mtime.toDouble(), m.keys.distinct(), false, f.path.substringAfterLast('/'), m.missing.size)
    }

    fun lyrics(t: Track) = findLyrics(java.io.File(t.song.path))

    fun rescan() = thread(name = "escaneo") { scan() }

    /** Cambió el idioma, y con él los nombres que Surco inventa: hay que armarla otra vez, aunque la música sea la misma. */
    fun relabel(): Thread {
        stale = true
        return rescan()
    }

    /** Cambiaron las listas o las reproducciones, pero no la música: la página y el coche deben volver a preguntar. */
    fun touch() {
        say { copy(version = version + 1) }
        changed()
    }

    /** Un escaneo a la vez. Si piden otro mientras tanto, se repite al terminar: algo pudo cambiar a la mitad. */
    fun scan() {
        synchronized(this) {
            again = busy
            if (busy) return
            busy = true
        }
        while (true) {
            pass()
            synchronized(this) {
                busy = again
                if (!again) return
                again = false
            }
        }
    }

    private fun pass() {
        if (!files.allowed) return
        say { Status(scanning = true, phase = tr("Buscando archivos"), version = version) }
        changed()
        var error = ""
        var news = false
        try {
            val found = files.list()
            val known = store.known()
            val todo = found.filter { known[it.path] != Stamp(it.mtime, it.size, it.media) }
            val present = found.mapTo(HashSet()) { it.path }
            val gone = known.keys.filter { it !in present && !files.away(it) }
            say { copy(phase = tr("Leyendo etiquetas"), found = found.size, total = todo.size) }
            val sheets = files.lists()
            val music = todo.isNotEmpty() || gone.isNotEmpty() || stale
            stale = false
            news = music || synchronized(this) { lists != null && sources != sheets }
            val pool = Executors.newFixedThreadPool(READERS)
            try {
                for (some in todo.chunked(100)) {
                    store.save(pool.invokeAll(some.map { Callable { read(it) } }).map { it.get() })
                    say { copy(done = done + some.size) }
                }
            } finally {
                pool.shutdownNow()
            }
            if (gone.isNotEmpty()) store.forget(gone)
            val fresh = if (music) build() else null // mientras se arma, los demás siguen con la de antes
            if (news) synchronized(this) {
                if (fresh != null) shelf = fresh
                lists = null
            }
        } catch (e: Exception) {
            error = e.message ?: e.toString()
            synchronized(this) { // lo que sí se alcanzó a guardar se verá al armarla de nuevo
                shelf = null
                lists = null
            }
        }
        say { copy(scanning = false, phase = "", version = if (news || version == 0) version + 1 else version, error = error) }
        changed()
    }

    /** Un archivo que no se puede abrir de todos modos aparece, con lo que digan sus carpetas. */
    private fun read(f: Found) = song(f, try {
        files.open(f.path).use { readTags(it, f.path.substringAfterLast('.').lowercase()) }
    } catch (_: IOException) {
        Tags()
    })

    private companion object {
        const val READERS = 4
    }
}
