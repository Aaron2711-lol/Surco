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
    /** ¿Hay una imagen en la carpeta de esta pista? */
    fun pictured(s: Song): Boolean
    /** ¿Esta ruta vive en una memoria que ahora no está puesta? Lo que ya se sabía de ella se conserva. */
    fun away(path: String): Boolean
    /** Las memorias que están puestas: dónde empieza cada una y cómo la llama Android. */
    val volumes: Map<String, String>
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

    @Volatile private var folders = Folders.read(store.kept(FOLDERS))
    @Volatile private var dirs: Map<String, Int>? = null // cuántas canciones hay directo en cada carpeta, cuenten o no
    private var shelf: Shelf? = null
    private var lists: List<Playlist>? = null
    private var sources = emptyList<Found>() // los archivos de donde salieron
    private var busy = false
    private var again = false
    @Volatile private var stale = false
    @Volatile private var anew = false
    private val turn = Any()

    /** Lo cambian el escaneo y el hilo principal: sin turnos, uno podría borrar lo que acaba de anotar el otro. */
    private fun say(new: Status.() -> Status) = synchronized(turn) { status = status.new() }

    @Synchronized fun shelf() = shelf ?: build().also { shelf = it }

    private fun build() = Shelf(assemble(store.songs().filter { counts(it.path) }, files.roots, files.nameless, store.faces().filterValues { it }.keys))

    private fun keys(s: Shelf) = s.tracks.values.associate { it.song.path to it.pk }

    // ---------- qué carpetas cuentan
    private fun counts(path: String) = folders.on(parent(path))
    private fun sheets() = files.lists().filter { counts(it.path) }
    private fun tally(found: List<Found>) = found.groupingBy { parent(it.path) }.eachCount().also { dirs = it }

    /** Las carpetas con música que hay dentro de una, un nivel a la vez; con "", las primeras. */
    fun folders(top: String) = folders.inside(top, dirs ?: tally(files.list()), files.volumes)

    /** Cuántas canciones hay en las carpetas apagadas. */
    val off get() = dirs?.entries?.sumOf { (dir, n) -> if (folders.on(dir)) 0 else n } ?: 0

    /** Que una carpeta cuente o no, con todo lo que tiene adentro. Ni los archivos ni lo que ya se sabía de ellos se borran. */
    fun choose(dir: String, on: Boolean): Thread {
        if (files.volumes.keys.none { "$dir/".startsWith("$it/") }) throw Refused(tr("No existe la carpeta: {0}", dir))
        synchronized(turn) {
            folders = folders.set(dir, on)
            store.keep(FOLDERS, folders.json())
        }
        return relabel()
    }

    fun json(): String {
        val version = status.version
        return libraryJson(version, shelf().discs, store.most().associate { it.key to it.n }, store.colors())
    }

    /** Las listas .m3u8 del teléfono. No se guardan: son lo que diga cada archivo. */
    @Synchronized fun lists(): List<Playlist> = lists ?: run {
        sources = try {
            sheets()
        } catch (_: Exception) { // Android no contestó: por ahora ninguna, y en cuanto conteste hay que avisar
            stale = true
            return emptyList()
        }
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

    /** anew: lo pidió el usuario, y hay que volver a buscar también las portadas que no estaban. */
    fun rescan(anew: Boolean = false) = thread(name = "escaneo") {
        if (anew) this.anew = true
        scan()
    }

    /** Hay que armarla otra vez aunque la música sea la misma: cambió el idioma, y con él los nombres que Surco inventa, o qué carpetas cuentan. */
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
            look()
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
            val all = files.list()
            tally(all)
            val found = all.filter { counts(it.path) }
            val known = store.known()
            val todo = found.filter { known[it.path] != Stamp(it.mtime, it.size, it.media) }
            val present = all.mapTo(HashSet()) { it.path }
            val gone = known.keys.filter { it !in present && !files.away(it) }
            say { copy(phase = tr("Leyendo etiquetas"), found = found.size, total = todo.size) }
            val sheets = sheets()
            val music = todo.isNotEmpty() || gone.isNotEmpty() || stale
            stale = false
            news = music || synchronized(this) { lists != null && sources != sheets }
            val was = if (todo.any { it.path in known }) keys(shelf()) else emptyMap()
            val pool = Executors.newFixedThreadPool(READERS)
            try {
                for (some in todo.chunked(100)) {
                    store.save(pool.invokeAll(some.map { Callable { read(it) } }).map { it.get() })
                    say { copy(done = done + some.size) }
                }
            } finally {
                pool.shutdownNow()
            }
            if (gone.isNotEmpty()) store.forget(gone, gone.mapTo(HashSet(), ::parent) - (known.keys - gone.toSet()).mapTo(HashSet(), ::parent))
            val fresh = if (music) build() else null // mientras se arma, los demás siguen con la de antes
            if (fresh != null && was.isNotEmpty()) {
                val now = keys(fresh)
                store.follow(was.entries.filter { (p, k) -> p in now && k !in fresh.byKey }.associate { (p, k) -> k to now.getValue(p) })
            }
            if (news) synchronized(this) {
                if (fresh != null) shelf = fresh
                lists = null
            }
        } catch (e: Exception) {
            error = e.message ?: e.toString()
            if (news) synchronized(this) { // lo que sí se alcanzó a guardar se verá al armarla de nuevo
                shelf = null
                lists = null
            }
        }
        say { copy(scanning = false, phase = "", version = if (news || version == 0) version + 1 else version, error = error) }
        changed()
    }

    /**
     * Le pregunta a Android si hay una imagen en las carpetas de los discos sin portada. Es lento, y por eso va cuando la biblioteca ya se ve:
     * lo que encuentra se enseña por partes, y si piden otro escaneo lo que falta queda para después.
     */
    private fun look() {
        if (!files.allowed || status.error.isNotEmpty()) return
        val all = anew
        anew = false
        try {
            val faces = store.faces()
            val bare = shelf().discs.filter { d -> d.tracks.none { it.song.picLen > 0 } }.flatMap { it.tracks }.distinctBy { parent(it.song.path) }
            for (some in bare.map { it.song }.filter { all || parent(it.path) !in faces }.chunked(LOOKS)) {
                var news = false
                var late = false
                for (s in some) {
                    late = synchronized(this) { again }
                    if (late) break
                    val dir = parent(s.path)
                    val found = files.pictured(s)
                    store.face(dir, found)
                    if (found != (faces[dir] == true)) news = true
                }
                if (news) {
                    val fresh = build()
                    synchronized(this) { shelf = fresh }
                    touch()
                }
                if (late) {
                    if (all) anew = true
                    return
                }
            }
        } catch (_: Exception) { // Android no contestó: se pregunta en el siguiente escaneo
        }
    }

    /** Un archivo que no se puede abrir de todos modos aparece, con lo que digan sus carpetas. */
    private fun read(f: Found) = song(f, try {
        files.open(f.path).use { readTags(it, f.path.substringAfterLast('.').lowercase()) }
    } catch (_: IOException) {
        Tags()
    })

    private companion object {
        const val READERS = 4
        const val LOOKS = 50
        const val FOLDERS = "carpetas"
    }
}
