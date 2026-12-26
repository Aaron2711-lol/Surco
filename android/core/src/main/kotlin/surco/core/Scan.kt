package surco.core

import java.util.concurrent.Callable
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/** Un archivo de música que está en el teléfono ahora. */
class Found(val path: String, val mtime: Long, val size: Long, val media: Long)

/** La memoria del teléfono. */
interface Files {
    /** ¿El usuario ya dio permiso de leer su música? */
    val allowed: Boolean
    fun list(): List<Found>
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
}

/** La biblioteca y el escaneo que la pone al día. changed avisa que empezó o terminó uno, desde el hilo que escanea. */
class Library(private val store: Store, private val files: Files, private val changed: () -> Unit = {}) {
    @Volatile var status = Status(version = if (store.isEmpty()) 0 else 1)
        private set
    val allowed get() = files.allowed

    private var shelf: Shelf? = null
    private var busy = false
    private var again = false

    @Synchronized fun shelf() = shelf ?: build().also { shelf = it }

    private fun build() = Shelf(assemble(store.songs(), files.roots, files.nameless))

    fun json(): String {
        val version = status.version
        return libraryJson(version, shelf().discs, store.plays(), store.colors())
    }

    fun lyrics(t: Track) = findLyrics(java.io.File(t.song.path))

    fun rescan() {
        thread(name = "escaneo") { scan() }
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
        status = Status(scanning = true, phase = "Buscando archivos", version = status.version)
        changed()
        var error = ""
        var news = false
        try {
            val found = files.list()
            val known = store.known()
            val todo = found.filter { known[it.path] != Stamp(it.mtime, it.size, it.media) }
            val present = found.mapTo(HashSet()) { it.path }
            val gone = known.keys.filter { it !in present && !files.away(it) }
            status = status.copy(phase = "Leyendo etiquetas", found = found.size, total = todo.size)
            news = todo.isNotEmpty() || gone.isNotEmpty()
            val pool = Executors.newFixedThreadPool(READERS)
            try {
                for (some in todo.chunked(100)) {
                    store.save(pool.invokeAll(some.map { Callable { read(it) } }).map { it.get() })
                    status = status.copy(done = status.done + some.size)
                }
            } finally {
                pool.shutdownNow()
            }
            if (gone.isNotEmpty()) store.forget(gone)
            if (news) build().let { synchronized(this) { shelf = it } } // mientras se arma, los demás siguen con la de antes
        } catch (e: Exception) {
            error = e.message ?: e.toString()
            synchronized(this) { shelf = null } // lo que sí se alcanzó a guardar se verá al armarla de nuevo
        }
        status = status.copy(scanning = false, phase = "", version = if (news || status.version == 0) status.version + 1 else status.version, error = error)
        changed()
    }

    /** Un archivo que no se puede abrir de todos modos aparece, con lo que digan sus carpetas. */
    private fun read(f: Found) = song(f, try {
        files.open(f.path).use { readTags(it, f.path.substringAfterLast('.').lowercase()) }
    } catch (_: java.io.IOException) {
        Tags()
    })

    private companion object {
        const val READERS = 4
    }
}
