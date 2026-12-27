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

    fun stop() {
        stopped = true
    }

    /** Devuelve lo que salió mal, o nada. */
    fun run(): String {
        try {
            crate.sweep()
            refresh()
            for (d in crate.bare()) if (!stopped) patiently {
                try {
                    pc.cover(d, crate.cover(d)) { !stopped }
                } catch (_: Gone) {
                }
            }
            tell()
        } catch (e: Exception) { // también si el reloj está lleno
            return if (stopped) "" else said(e)
        }
        List(2) { thread { work() } }.forEach { it.join() } // la computadora convierte de dos en dos
        crate.sweep()
        return if (stopped) "" else wrong ?: if (bad.isEmpty()) "" else many(bad.size, "1 canción no se pudo bajar.", "{0} canciones no se pudieron bajar.")
    }

    private fun refresh() {
        val heard = crate.heard()
        if (heard.isNotEmpty()) {
            pc.played(heard)
            crate.sent(heard.size)
        }
        for (was in crate.packs) {
            if (stopped) return
            // si allá la borraron, el reloj se la queda; y vacía puede ser que su carpeta de música esté desconectada
            val now = pc.open(was.id, was.disc)?.takeIf { it.songs.isNotEmpty() } ?: continue
            if (crate.packs.any { it.key == was.key }) crate.put(now)
        }
    }

    private fun work() {
        while (true) {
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

    /** Si se corta insiste, cada vez con más calma. */
    private fun patiently(what: () -> Unit) {
        for (wait in listOf(1_000L, 4_000L, 15_000L)) try {
            return what()
        } catch (e: Away) {
            if (stopped) throw e
            rest(wait)
        }
        what()
    }

    private fun said(e: Exception) = e.message ?: e.toString()
}
