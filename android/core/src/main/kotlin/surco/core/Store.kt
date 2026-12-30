package surco.core

import org.json.JSONArray
import org.json.JSONObject

/** Un renglón del resultado de una consulta. Las columnas se cuentan desde 0. */
interface Row {
    fun text(i: Int): String?
    fun long(i: Int): Long
    fun real(i: Int): Double
}

private fun Row.realOrNull(i: Int) = if (text(i) == null) null else real(i)

/** Lo que Surco necesita de SQLite. En la app es el de Android; en las pruebas, sqlite-jdbc. */
interface Sql {
    fun run(sql: String, vararg args: Any?)
    fun insert(sql: String, vararg args: Any?): Long
    fun <T> query(sql: String, vararg args: Any?, row: (Row) -> T): List<T>

    /** Todo o nada. Se puede llamar dentro de otra: entonces cuenta la de afuera. */
    fun <T> atomic(body: () -> T): T
}

/** Algo que se pidió mal. El mensaje es para el usuario. */
class Refused(message: String) : Exception(message)

/**
 * Las pistas van por su clave (artista|disco|título): una lista sobrevive a mover o renombrar los archivos.
 * file: el .m3u8 del teléfono del que sale, si no es de la base. missing: cuántas de sus pistas no están en el teléfono. auto: se arma sola.
 */
class Playlist(val id: Long, val name: String, val created: Double, val items: List<String>, val favorites: Boolean, val file: String? = null, val missing: Int = 0, val auto: Boolean = false) {
    fun json(): JSONObject = JSONObject().put("id", id).put("name", name).put("created", created).put("items", JSONArray(items))
        .apply { if (favorites) put("fav", true) }.apply { if (file != null) put("archivo", file).put("faltan", missing) }.apply { if (auto) put("auto", true) }
}

/** Una lista del teléfono y su pareja en la computadora (far, hecha en made), como quedaron la última vez. Las canciones, por su clave de aquí. */
class Twin(val list: Long, val far: String, val made: String, val name: String, val farName: String, val items: List<String>, val farItems: List<String>)

/** Las reproducciones de una canción: cuántas faltaban aquí y cuántas son en total. */
class Shared(val key: String, val more: Int, val total: Int)

/** Cuántas veces se ha oído una canción, y cuándo fue la última, en segundos; 0 si no se sabe. */
data class Times(val key: String, val n: Int, val last: Double)

/** Lo que cambia cuando cambia un archivo. */
data class Stamp(val mtime: Long, val size: Long, val media: Long)

/** Todo lo que Surco recuerda: la biblioteca, las reproducciones, los colores y las listas. */
class Store(private val sql: Sql, private val now: () -> Double = { System.currentTimeMillis() / 1000.0 }) {
    init {
        TABLES.forEach { sql.run(it) }
        val new = LOUDNESS - sql.query("PRAGMA table_info(tracks)") { it.text(1)!! }.toSet()
        if (new.isNotEmpty()) sql.atomic { // la base es de una versión anterior: el siguiente escaneo volverá a leer los archivos
            for (c in new) sql.run("ALTER TABLE tracks ADD COLUMN $c REAL")
            sql.run("UPDATE tracks SET mtime=0")
        }
    }

    // ---------- pistas
    fun isEmpty() = sql.query("SELECT 1 FROM tracks LIMIT 1") { it.long(0) }.isEmpty()

    fun known() = sql.query("SELECT path,mtime,size,media FROM tracks") { it.text(0)!! to Stamp(it.long(1), it.long(2), it.long(3)) }.toMap()

    fun songs() = sql.query("SELECT * FROM tracks ORDER BY path") { r ->
        Song(r.text(0)!!, r.long(1), r.long(2), r.long(3), r.text(4), r.text(5), r.text(6), r.text(7), r.text(8), r.text(9), r.long(10).toInt(),
            r.long(11).toInt(), r.real(12), r.text(13), r.long(14).toInt(), r.long(15).toInt(), r.long(16).toInt(), r.long(17), r.long(18).toInt(), r.text(19),
            Loudness(r.realOrNull(20), r.realOrNull(21), r.realOrNull(22), r.realOrNull(23)))
    }

    fun save(songs: List<Song>) = sql.atomic {
        for (s in songs) sql.run("INSERT OR REPLACE INTO tracks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", s.path, s.mtime, s.size, s.media,
            s.title, s.artist, s.albumartist, s.album, s.genre, s.year, s.track, s.disc, s.duration, s.codec, s.sr, s.bits, s.ch, s.picOff, s.picLen, s.picMime,
            s.loudness.gain, s.loudness.peak, s.loudness.albumGain, s.loudness.albumPeak)
    }

    /** dirs: las carpetas que se quedaron sin ninguna. */
    fun forget(paths: List<String>, dirs: Set<String> = emptySet()) = sql.atomic {
        for (p in paths) sql.run("DELETE FROM tracks WHERE path=?", p)
        for (d in dirs) sql.run("DELETE FROM faces WHERE dir=?", d)
    }

    /** En qué carpetas Android encontró una imagen y en cuáles no. Las que no, se olvidan en una semana: la pudieron poner después. */
    fun faces() = sql.query("SELECT dir,found FROM faces WHERE found=1 OR time>?", now() - 7 * 86400) { it.text(0)!! to (it.long(1) == 1L) }.toMap()

    fun face(dir: String, found: Boolean) = note("INSERT OR REPLACE INTO faces VALUES(?,?,?)", dir, if (found) 1 else 0, now())

    // ---------- reproducciones, colores y otros recuerdos
    /** Las que contó Surco: son las que se igualan con la computadora. */
    fun plays() = sql.query("SELECT key,n FROM plays") { it.text(0)!! to it.long(1).toInt() }.toMap()

    /** Apunta algo mientras suena la música. Si el teléfono está lleno no se puede, y no por eso debe callarse. */
    private fun note(sql: String, vararg args: Any?) {
        try {
            this.sql.run(sql, *args)
        } catch (_: RuntimeException) { // en Android son así todas las fallas de SQLite
        }
    }

    /** at: cuándo empezó, en segundos. */
    fun played(key: String, at: Double = now()) = note("INSERT INTO plays VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET n=n+1,last=MAX(last,excluded.last)", key, at)

    /** Las que se enseñan, de la canción más oída a la menos: lo que contó Surco o lo que dice la computadora, lo que sea más. */
    fun most() = sql.query("SELECT key,MAX(n),MAX(last) FROM (SELECT key,n,last FROM plays UNION ALL SELECT key,n,last FROM heard) GROUP BY key ORDER BY 2 DESC,3 DESC") {
        Times(it.text(0)!!, it.long(1).toInt(), it.real(2))
    }

    /** Lo que enseña la computadora, que también sabe qué se oyó en otras apps. */
    fun hear(all: List<Times>) = sql.atomic {
        sql.run("DELETE FROM heard")
        for (t in all) sql.run("INSERT OR REPLACE INTO heard VALUES(?,?,?)", t.key, t.n, t.last)
    }

    /** Las últimas n canciones que se oyeron en este dispositivo, de la más a la menos reciente. */
    fun lately(n: Int) = sql.query("SELECT key FROM plays WHERE last>0 ORDER BY last DESC LIMIT ?", n) { it.text(0)!! }

    fun colors() = sql.query("SELECT album,color FROM colors") { it.text(0)!! to it.text(1)!! }.toMap()

    fun paint(colors: Map<String, String>) = sql.atomic { for ((disc, c) in colors) sql.run("INSERT OR REPLACE INTO colors VALUES(?,?)", disc, c) }

    fun keep(key: String, value: String) = note("INSERT OR REPLACE INTO saved VALUES(?,?)", key, value)

    fun kept(key: String) = sql.query("SELECT value FROM saved WHERE key=?", key) { it.text(0) }.firstOrNull()

    // ---------- listas
    /** La lista de favoritos es una lista normal, señalada en «stars». */
    private fun favorites() = sql.query("SELECT p.id FROM stars s JOIN playlists p ON p.id=CAST(s.key AS INTEGER) WHERE s.kind='list'") { it.long(0) }.firstOrNull()

    fun playlist(id: Long): Playlist {
        val (name, created) = sql.query("SELECT name,created FROM playlists WHERE id=?", id) { it.text(0)!! to it.real(1) }.firstOrNull()
            ?: throw Refused(tr("Esa lista ya no existe."))
        val items = sql.query("SELECT track_key FROM playlist_items WHERE playlist_id=? ORDER BY pos", id) { it.text(0)!! }
        return Playlist(id, name, created, items, id == favorites())
    }

    fun playlists() = sql.query("SELECT id FROM playlists ORDER BY created, id") { it.long(0) }.map(::playlist)

    private fun fill(id: Long, keys: List<String>) {
        sql.run("DELETE FROM playlist_items WHERE playlist_id=?", id)
        keys.forEachIndexed { i, k -> sql.run("INSERT INTO playlist_items VALUES(?,?,?)", id, i, k) }
    }

    fun create(name: String, keys: List<String>) = sql.atomic {
        val id = sql.insert("INSERT INTO playlists(name,created) VALUES(?,?)", name.replace(Regex("\\s+"), " ").strip().cut(120).ifEmpty { tr("Lista sin nombre") }, now())
        fill(id, keys.distinct())
        playlist(id)
    }

    fun rename(id: Long, name: String) = change(id) {
        sql.run("UPDATE playlists SET name=? WHERE id=?", name.replace(Regex("\\s+"), " ").strip().cut(120).ifEmpty { tr("Lista sin nombre") }, id)
    }

    fun delete(id: Long) = change(id) {
        sql.run("DELETE FROM playlist_items WHERE playlist_id=?", id)
        sql.run("DELETE FROM playlists WHERE id=?", id)
    }

    /** Cuántas se agregaron: las que ya estaban no se repiten. */
    fun add(id: Long, keys: List<String>) = change(id) { list ->
        val new = keys.distinct() - list.items.toSet()
        fill(id, list.items + new)
        new.size
    }

    fun remove(id: Long, positions: List<Int>) = change(id) { list ->
        if (positions.any { it !in list.items.indices }) throw Refused(tr("Posiciones no válidas."))
        fill(id, list.items.filterIndexed { i, _ -> i !in positions })
    }

    fun move(id: Long, from: Int, to: Int) = change(id) { list ->
        if (from !in list.items.indices || to !in list.items.indices) throw Refused(tr("Posiciones no válidas."))
        fill(id, list.items.toMutableList().apply { add(to, removeAt(from)) })
    }

    private fun <T> change(id: Long, body: (Playlist) -> T) = sql.atomic { body(playlist(id)) }

    /** Agrega o quita de favoritos. La lista se crea con la primera canción. */
    fun star(keys: List<String>, on: Boolean): Playlist? = sql.atomic {
        val id = favorites() ?: if (!on) null else create(tr("Favoritos"), emptyList()).id.also {
            sql.run("DELETE FROM stars WHERE kind='list'")
            sql.run("INSERT INTO stars VALUES('list',?,?)", "$it", now())
        }
        id?.let {
            val have = playlist(id).items
            fill(id, if (on) (have + keys).distinct() else have - keys.toSet())
            playlist(id)
        }
    }

    /** A unas canciones les cambiaron las etiquetas, y con ellas su clave: sus listas y sus reproducciones se van con ellas. moved: {antes: ahora}. */
    fun follow(moved: Map<String, String>) = sql.atomic {
        for ((old, new) in moved) {
            for (t in listOf("plays", "heard")) {
                sql.run("INSERT INTO $t SELECT ?,n,last FROM $t WHERE key=? ON CONFLICT(key) DO UPDATE SET n=n+excluded.n,last=MAX(last,excluded.last)", new, old)
                sql.run("DELETE FROM $t WHERE key=?", old)
            }
            sql.run("INSERT INTO shared SELECT ?,n FROM shared WHERE key=? ON CONFLICT(key) DO UPDATE SET n=n+excluded.n", new, old)
            sql.run("DELETE FROM shared WHERE key=?", old)
        }
        fun List<String>.now() = map { moved[it] ?: it }.distinct()
        for (l in playlists()) if (l.items.now() != l.items) fill(l.id, l.items.now())
        for (t in twins()) sql.run("UPDATE twins SET items=?,far_items=? WHERE list=?", "${JSONArray(t.items.now())}", "${JSONArray(t.farItems.now())}", t.list)
    }

    // ---------- lo que comparte con la computadora
    /** Las listas que están en los dos lados, y cómo quedó cada una la última vez. */
    fun twins() = sql.query("SELECT list,far,made,name,far_name,items,far_items FROM twins") { r ->
        fun list(i: Int) = JSONArray(r.text(i)!!).let { a -> List(a.length()) { a.getString(it) } }
        Twin(r.long(0), r.text(1)!!, r.text(2)!!, r.text(3)!!, r.text(4)!!, list(5), list(6))
    }

    fun part(list: Long) = sql.run("DELETE FROM twins WHERE list=?", list)

    /**
     * Deja la lista como t, la crea si t.list es 0 y la borra si t es null; y recuerda con cuál hace pareja. was: como estaba al empezar.
     * Si mientras tanto el usuario la cambió no se toca, y contesta que no: la próxima vez se verá qué cambió.
     */
    fun settle(was: Playlist?, t: Twin?): Boolean = sql.atomic {
        if (was != null) {
            val now = playlists().firstOrNull { it.id == was.id }
            if (now?.items != was.items || now.name != was.name) return@atomic false
        }
        if (was != null && t == null) {
            delete(was.id)
            part(was.id)
        } else if (t != null) {
            val id = was?.id ?: create(t.name, emptyList()).id
            if (t.items != was?.items) fill(id, t.items)
            if (was != null && t.name != was.name) rename(id, t.name)
            sql.run("INSERT OR REPLACE INTO twins VALUES(?,?,?,?,?,?,?)", id, t.far, t.made, playlist(id).name, t.farName, "${JSONArray(t.items)}", "${JSONArray(t.farItems)}")
        }
        true
    }

    /** Cuántas reproducciones de cada canción ya sabe la computadora. */
    fun shared() = sql.query("SELECT key,n FROM shared") { it.text(0)!! to it.long(1).toInt() }.toMap()

    /** Suma a cada canción las que le faltaban aquí, y apunta el total que ya es de los dos. */
    fun share(all: List<Shared>) = sql.atomic {
        for (s in all) {
            if (s.more > 0) sql.run("INSERT INTO plays VALUES(?,?,0) ON CONFLICT(key) DO UPDATE SET n=n+excluded.n", s.key, s.more)
            sql.run("INSERT OR REPLACE INTO shared VALUES(?,?)", s.key, s.total)
        }
    }

    // ---------- lo que falta mandar a ListenBrainz
    fun listen(body: String) = note("INSERT INTO listens(body) VALUES(?)", body)
    fun listens(max: Int) = sql.query("SELECT id,body FROM listens ORDER BY id LIMIT ?", max) { Kept(it.long(0), it.text(1)!!) }
    fun waiting() = sql.query("SELECT COUNT(*) FROM listens") { it.long(0).toInt() }.first()
    fun sent(some: List<Kept>) = sql.atomic { for (k in some) sql.run("DELETE FROM listens WHERE id=?", k.id) }

    internal companion object {
        val LOUDNESS = listOf("gain", "peak", "album_gain", "album_peak")
        val TABLES = listOf(
            "CREATE TABLE IF NOT EXISTS tracks(path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER, media INTEGER, title TEXT, artist TEXT, albumartist TEXT, " +
                "album TEXT, genre TEXT, year TEXT, track INTEGER, disc INTEGER, duration REAL, codec TEXT, sr INTEGER, bits INTEGER, ch INTEGER, " +
                "pic_off INTEGER, pic_len INTEGER, pic_mime TEXT, gain REAL, peak REAL, album_gain REAL, album_peak REAL)",
            "CREATE TABLE IF NOT EXISTS faces(dir TEXT PRIMARY KEY, found INTEGER, time REAL)",
            "CREATE TABLE IF NOT EXISTS plays(key TEXT PRIMARY KEY, n INTEGER, last REAL)",
            "CREATE TABLE IF NOT EXISTS heard(key TEXT PRIMARY KEY, n INTEGER, last REAL)",
            "CREATE TABLE IF NOT EXISTS colors(album TEXT PRIMARY KEY, color TEXT)",
            "CREATE TABLE IF NOT EXISTS playlists(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL)",
            "CREATE TABLE IF NOT EXISTS playlist_items(playlist_id INTEGER NOT NULL, pos INTEGER NOT NULL, track_key TEXT NOT NULL, PRIMARY KEY(playlist_id, pos))",
            "CREATE TABLE IF NOT EXISTS stars(kind TEXT, key TEXT, time REAL, PRIMARY KEY(kind, key))",
            "CREATE TABLE IF NOT EXISTS saved(key TEXT PRIMARY KEY, value TEXT)",
            "CREATE TABLE IF NOT EXISTS twins(list INTEGER PRIMARY KEY, far TEXT, made TEXT, name TEXT, far_name TEXT, items TEXT, far_items TEXT)",
            "CREATE TABLE IF NOT EXISTS shared(key TEXT PRIMARY KEY, n INTEGER)",
            "CREATE TABLE IF NOT EXISTS listens(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL)",
        )
    }
}
