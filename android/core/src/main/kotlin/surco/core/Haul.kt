package surco.core

import kotlin.concurrent.thread

/**
 * Una vuelta por la computadora: le cuenta qué se escuchó, pone al día las listas y baja lo que falte. room: los bytes que hay que dejar libres;
 * rest: espera unos milisegundos; tell: ya hay algo nuevo que enseñar.
 */
class Haul(private val crate: Crate, private val pc: Pc, private val room: Long = 300L shl 20, private val rest: (Long) -> Unit = Thread::sleep, private val tell: () -> Unit = {}) {
    @Volatile private var stopped = false
    private var wrong: String? = null
    private val busy = HashSet<String>()
    private val bad = HashSet<String>()
    private val asked = HashSet<String>()

    fun stop() {
        stopped = true
    }

    /** Devuelve lo que salió mal, o nada. */
    fun run(): String {
        try {
            crate.sweep()
            for (some in crate.heard().chunked(100)) { // así, si se corta, lo que ya se contó no se cuenta otra vez
                pc.played(some)
                crate.sent(some.size)
            }
            refresh(crate.packs)
        } catch (e: Exception) { // también si el reloj está lleno
            return if (stopped) "" else said(e)
        }
        List(2) { thread { work() } }.forEach { it.join() } // la computadora convierte de dos en dos
        crate.sweep()
        return if (stopped) "" else wrong ?: if (bad.isEmpty()) "" else many(bad.size, "1 canción no se pudo bajar.", "{0} canciones no se pudieron bajar.")
    }

    /** Pone al día estas listas y discos, y baja las portadas que falten. */
    private fun refresh(packs: List<Pack>) {
        for (was in packs) {
            if (stopped) return
            asked += was.key
            val now = patiently { pc.open(was.id, was.disc) }
            // si allá la borraron, el reloj se la queda, a menos que no haya llegado; y vacía puede ser que su carpeta de música esté desconectada
            if (now == null && was.songs.isEmpty()) crate.drop(was.key)
            else if (now != null && now.songs.isNotEmpty() && crate.packs.any { it.key == was.key }) crate.put(now)
        }
        for (d in crate.bare()) if (!stopped) patiently {
            try {
                pc.cover(d, crate.cover(d)) { !stopped }
            } catch (_: Gone) {
            }
        }
        tell()
    }

    /** Lo que agregaron mientras tanto: el reloj solo apunta cómo se llama. */
    @Synchronized private fun newcomers() = crate.packs.filter { it.songs.isEmpty() && it.key !in asked }.let { if (it.isNotEmpty()) refresh(it) }

    private fun work() {
        while (true) {
            try {
                newcomers()
            } catch (e: Exception) {
                synchronized(this) { wrong = wrong ?: said(e) }
            }
            val t = next() ?: return
            try {
                patiently {
                    if (crate.room < room) throw Trouble(tr("El reloj está casi lleno. Quita algo para que quepa lo demás."))
                    pc.song(t, crate.file(t.id)) { !stopped }
                }
                crate.arrived(t.id)
                tell()
            } catch (_: Gone) {
                synchronized(this) { bad += t.id }
            } catch (e: Exception) {
                synchronized(this) { wrong = wrong ?: said(e) }
            } finally {
                synchronized(this) { busy -= t.id }
            }
        }
    }

    @Synchronized private fun next() = if (stopped || wrong != null) null else crate.missing().find { it.id !in busy && it.id !in bad }?.also { busy += it.id }

    /**
     * Si se corta insiste, cada vez con más calma. Si la computadora está pero se tarda, la espera: convertir una canción pesada que tiene en la
     * nube puede llevarle muchos minutos.
     */
    private fun <T> patiently(what: () -> T): T {
        val waits = mutableListOf(1_000L, 4_000L, 15_000L)
        var minutes = 0
        while (true) try {
            return what()
        } catch (e: Away) {
            if (stopped) throw e
            if (!e.busy || ++minutes > LONGEST) rest(waits.removeFirstOrNull() ?: throw e)
        }
    }

    private fun said(e: Exception) = e.message ?: e.toString()

    private companion object {
        const val LONGEST = 40 // más de lo que la computadora le da a una canción
    }
}
