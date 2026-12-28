package surco.core

import org.json.JSONArray
import org.json.JSONException

/**
 * Lo último que se puso a sonar completo, discos y listas: la repisa de la pantalla de inicio. Cada uno se queda en su lugar aunque se vuelva a
 * poner, para encontrarlo siempre ahí; lo nuevo entra por la izquierda, y sale lo que lleva más tiempo sin ponerse.
 */
class Recent(private val store: Store) {
    /** turn: entre más grande, más reciente. */
    private class Put(val id: String, val turn: Int)

    private var all = try {
        JSONArray(store.kept(KEY) ?: "[]").let { a -> List(a.length()) { i -> a.getJSONArray(i).let { Put(it.getString(0), it.getInt(1)) } } }
    } catch (_: JSONException) {
        emptyList()
    }

    @Synchronized fun put(id: String) {
        val new = Put(id, (all.maxOfOrNull { it.turn } ?: 0) + 1)
        keep(if (all.any { it.id == id }) all.map { if (it.id == id) new else it } else listOf(new) + all)
    }

    /**
     * Los n que se ven, de izquierda a derecha. exists: si todavía está en la biblioteca. more: con qué completar si no alcanzan, de lo más a lo menos
     * reciente; se quedan apuntados, para que la repisa no cambie con cada canción que se oye.
     */
    @Synchronized fun shelf(n: Int, exists: (String) -> Boolean, more: () -> Sequence<String>): List<String> {
        val short = n - all.count { exists(it.id) }
        if (short > 0) {
            val known = all.map { it.id }.toSet()
            val last = all.minOfOrNull { it.turn } ?: 1
            val new = more().filter { it !in known }.take(short).mapIndexed { i, id -> Put(id, last - 1 - i) }.toList()
            if (new.isNotEmpty()) keep(all + new)
        }
        return latest(all.filter { exists(it.id) }, n).map { it.id }
    }

    private fun latest(some: List<Put>, n: Int) = some.sortedByDescending { it.turn }.take(n).toSet().let { top -> some.filter { it in top } }

    private fun keep(new: List<Put>) {
        all = latest(new, MOST)
        store.keep(KEY, JSONArray(all.map { JSONArray(listOf(it.id, it.turn)) }).toString())
    }

    internal companion object {
        const val KEY = "recientes"
        const val MOST = 40 // el doble de los que caben en el widget más ancho: algunos pueden ya no estar
    }
}

/** Con qué completar la repisa: los discos que se oyeron al último y luego los más nuevos. heard: claves de pistas, de la más a la menos reciente. */
fun Shelf.before(heard: List<String>): Sequence<String> = sequence {
    yieldAll(heard.mapNotNull(byKey::get).map { it.home })
    yieldAll(discs.sortedByDescending { d -> d.tracks.maxOf { it.song.mtime } })
}.distinct().map { "disco:${it.id}" }
