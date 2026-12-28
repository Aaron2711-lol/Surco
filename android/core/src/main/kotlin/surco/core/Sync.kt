package surco.core

import kotlin.math.abs

/** Qué canción de la computadora es cuál de aquí. */
class Pairs(shelf: Shelf, songs: List<FarSong>) {
    /** La clave que tiene aquí cada canción de allá, aunque el teléfono no la tenga. */
    val key = HashMap<String, String>()

    /** Y al revés: el identificador de allá de cada clave. */
    val far = HashMap<String, String>()

    init {
        fun pair(s: FarSong, pk: String) {
            key[s.id] = pk
            far.putIfAbsent(pk, s.id)
        }
        fun own(s: FarSong) = "${s.albumArtist}|${s.album}|${s.title}".lowercase()
        val rest = songs.filter { s -> (shelf.tracks[s.id]?.pk ?: own(s).takeIf { it in shelf.byKey })?.let { pair(s, it) } == null }
        // Las que tienen otras etiquetas: mismo artista, mismo título y casi la misma duración. Una con una.
        val free = shelf.tracks.values.filter { it.pk !in far }.groupByTo(HashMap()) { nkey(it.artist.ifEmpty { it.home.artist }) to nkey(it.title) }
        for (s in rest) {
            val alike = free[nkey(s.artist) to nkey(s.title)]
            val t = alike?.firstOrNull { abs(it.song.duration - s.seconds) <= 3 }
            if (t != null) alike.removeAll { it.pk == t.pk }
            pair(s, t?.pk ?: own(s))
        }
    }
}

/** Deja iguales las listas, los favoritos y las reproducciones del teléfono y de la computadora. La música no se copia. */
class Sync(private val store: Store, private val shelf: () -> Shelf) {
    /** ¿Cambió algo en el teléfono la última vez? Aunque se haya cortado a la mitad. */
    @Volatile var news = false
        private set

    fun run(pc: Pc) {
        news = false
        val songs = pc.songs()
        val round = Round(pc, shelf(), songs)
        val known = store.shared().filter { (k, n) -> n > 0 && k in round.counts }
        // Las reproducciones nunca bajan. Si allá hay menos que la última vez, esa computadora empezó de nuevo, o es otra
        val same = known.isNotEmpty() && known.all { (k, n) -> round.counts.getValue(k) >= n }
        round.plays()
        round.lists(same)
    }

    /** Una pasada, con lo que hay ahora en los dos lados. */
    private inner class Round(private val pc: Pc, private val shelf: Shelf, songs: List<FarSong>) {
        private val pairs = Pairs(shelf, songs)
        private val starred = songs.filter { it.starred != null }
        /** Las reproducciones de cada canción en la computadora. */
        val counts = songs.associate { pairs.key.getValue(it.id) to it.plays }
        private val heard = songs.filter { it.heard > 0 }.map { Times(pairs.key.getValue(it.id), it.heard, it.last.toDouble()) }.filter { it.key in shelf.byKey }

        /**
         * Cada lado suma lo que se oyó en el otro. Aquí se apunta antes de mandarlo: si se corta y no se sabe si llegó, la próxima vez se ve en
         * la cuenta de allá, y se manda solo lo que falte. Lo que la computadora sabe de otras apps se enseña, pero no se suma: allá también llega lo
         * que suena en Surco.
         */
        fun plays() {
            val before = store.most()
            val last = before.associate { it.key to it.last.toLong() }
            val here = store.plays()
            val known = store.shared()
            val send = ArrayList<Heard>()
            val all = ArrayList<Shared>()
            for ((k, there) in counts) {
                val mine = here[k] ?: 0
                val was = known[k] ?: 0
                if (k !in shelf.byKey && mine == was) continue // ni está en el teléfono ni se ha oído en él
                val total = if (there < was) maxOf(mine, there) else there + maxOf(0, mine - was)
                repeat(total - there) { send += Heard(pairs.far.getValue(k), last[k] ?: 0) }
                if (total != mine || total != was) all += Shared(k, total - mine, total)
            }
            store.share(all)
            store.hear(heard)
            if (store.most().map { it.key to it.n } != before.map { it.key to it.n }) news = true
            pc.played(send)
        }

        /** same: seguro es la misma computadora de la última vez. */
        fun lists(same: Boolean) {
            val far = pc.lists().associateByTo(LinkedHashMap()) { it.id to it.made }
            val near = store.playlists().associateByTo(LinkedHashMap()) { it.id }
            val twins = store.twins()
            // Si faltan todas a la vez, quizá nadie las borró
            val sure = same || twins.any { (it.far to it.made) in far }
            for (t in twins) {
                if (!sure) store.part(t.list) else compare(near, far, t)
            }
            val star = favorites(far.values)
            for (here in near.values) {
                val there = if (here.favorites) star else far.values.firstOrNull { it !== star && nkey(it.name) == nkey(here.name) }
                if (there != null) {
                    far.remove(there.id to there.made)
                    join(here, there, null)
                } else if (ids(here.items).isNotEmpty()) send(here, far)
            }
            for (there in far.values) if (items(there).any { it in shelf.byKey }) take(there, there === star)
        }

        private fun items(l: FarList) = l.songs.mapNotNull(pairs.key::get).distinct()
        private fun ids(items: List<String>) = items.mapNotNull(pairs.far::get)

        /** Subsonic no dice cuál es la de favoritos, pero sus canciones traen la fecha en que se hizo. */
        private fun favorites(all: Collection<FarList>): FarList? {
            val keys = starred.map { pairs.key[it.id] }.toSet()
            return all.firstOrNull { starred.isNotEmpty() && it.made == starred[0].starred && items(it).toSet() == keys }
        }

        /** Dos que ya eran pareja. Las que no se resuelvan aquí se quedan en near o en far, como si fueran nuevas. */
        private fun compare(near: MutableMap<Long, Playlist>, far: MutableMap<Pair<String, String>, FarList>, t: Twin) {
            val here = near[t.list]
            val there = far[t.far to t.made]
            when {
                here != null && there != null -> join(here, there, t)
                here != null && here.items == t.items && here.name == t.name -> settle(here, null) // la borraron en la computadora
                there != null && items(there) == t.farItems && there.name == t.farName -> { // la borraron en el teléfono
                    pc.delete(there.id)
                    store.part(t.list)
                }
                else -> return store.part(t.list) // la borraron en un lado y la cambiaron en el otro: se queda
            }
            near -= t.list
            far -= t.far to t.made
        }

        private fun settle(was: Playlist?, t: Twin?) {
            if (store.settle(was, t) && (t == null || t.items != was?.items || t.name != was.name)) news = true
        }

        /** Está en los dos lados. t: cómo quedó la última vez, si ya eran pareja. */
        private fun join(here: Playlist, there: FarList, t: Twin?) {
            val theirs = items(there)
            val all = merge(here.items, t?.items.orEmpty(), theirs, t?.farItems.orEmpty()) { it in pairs.far }
            // El nombre, el de quien lo cambió
            val name = if (t != null && here.name == t.name && there.name != t.farName) there.name else here.name
            val farName = if (t != null && here.name != t.name) here.name else there.name
            val now = if (theirs == all.filter { it in pairs.far } && there.name == farName) there else pc.change(there.id, farName.takeIf { it != there.name }, ids(all))
            settle(here, Twin(here.id, now.id, now.made, name, now.name, all, items(now)))
        }

        /** Solo está en el teléfono. */
        private fun send(here: Playlist, before: Map<Pair<String, String>, FarList>) {
            val made = if (!here.favorites) pc.create(here.name, ids(here.items)) else {
                pc.star(ids(here.items))
                pc.lists().firstOrNull { l -> items(l).toSet() == here.items.filter { it in pairs.far }.toSet() && before[l.id to l.made]?.songs.isNullOrEmpty() } ?: return
            }
            settle(here, Twin(here.id, made.id, made.made, here.name, made.name, here.items, items(made)))
        }

        /** Solo está en la computadora. */
        private fun take(there: FarList, star: Boolean) {
            val here = if (star) store.star(items(there), true) else null
            settle(here, Twin(0, there.id, there.made, here?.name ?: there.name, there.name, items(there), items(there)))
            news = true
        }
    }
}
