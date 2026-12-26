package surco.core

import java.net.URLDecoder

private val DRIVE = Regex("^/[A-Za-z]:/")
private val URL = Regex("^[a-z][a-z0-9+.-]*://", RegexOption.IGNORE_CASE)
private val LEADING_NUMBER = Regex("^[0-9]{1,3}[\\s.\\-_]+")

internal const val BIGGEST_LIST = 8 shl 20

/** Lo que se encontró de una lista hecha en otro lado. */
internal class Matched(val title: String, val keys: List<String>, val missing: List<String>)

internal fun stem(path: String) = path.substringAfterLast('/').let { n -> n.substringBeforeLast('.').ifEmpty { n } }

/** Artista/Disco/archivo: empata listas hechas para otra copia de la misma biblioteca, como la de un DAP. */
private fun tail(path: String): String? {
    val parts = path.replace('\\', '/').let { it.substringBeforeLast('/', "") + "/" + stem(it) }.split(Regex("/+")).takeLast(3)
    return if (parts.size == 3) parts.joinToString("/") { nkey(it) } else null
}

/** La ruta sin «.» ni «..». */
private fun straight(path: String): String {
    val out = ArrayList<String>()
    for (p in path.split('/')) if (p == "..") out.removeLastOrNull() else if (p.isNotEmpty() && p != ".") out += p
    return "/" + out.joinToString("/")
}

/** Busca en la biblioteca lo que dicen las listas. */
internal class Finder(discs: List<Disc>) {
    private val byPath = HashMap<String, Track>()
    private val byTail = HashMap<String, Track>()
    private val byName = HashMap<Pair<String, String>, Track>()

    init {
        for (d in discs) for (t in d.tracks) {
            byPath[t.song.path] = t
            tail(t.song.path)?.let { byTail.putIfAbsent(it, t) }
            for (a in listOf(t.artist, d.artist)) if (a.isNotEmpty()) byName.putIfAbsent(nkey(a) to nkey(t.title), t)
        }
    }

    /** Cada renglón se busca por ruta, por carpeta y nombre, o por «Artista - Título». base: la carpeta donde estaba la lista. */
    fun match(text: String, base: String): Matched {
        var title = ""
        var info: String? = null
        val keys = ArrayList<String>()
        val missing = ArrayList<String>()
        for (row in text.lineSequence()) {
            val line = row.strip().trimStart('\uFEFF')
            if (line.isEmpty()) continue
            if (line.startsWith("#")) {
                if (line.startsWith("#EXTINF:", true)) info = line.substringAfter(',', "").strip().ifEmpty { null }
                else if (line.startsWith("#PLAYLIST:", true)) title = line.substring(10).strip()
                continue
            }
            var entry = line
            if (entry.startsWith("file://", true)) {
                entry = entry.substring(7).let { it.substring(maxOf(0, it.indexOf('/'))) }
                entry = runCatching { URLDecoder.decode(entry.replace("+", "%2B"), "UTF-8") }.getOrDefault(entry)
                if (DRIVE.containsMatchIn(entry)) entry = entry.substring(1)
            } else if (URL.containsMatchIn(entry)) { // una transmisión por red: no se puede empatar
                missing += info ?: line
                info = null
                continue
            }
            entry = entry.replace('\\', '/')
            val path = straight(if (entry.startsWith("/")) entry else "$base/$entry")
            val guesses = listOfNotNull(info, stem(entry).replace(LEADING_NUMBER, "")).filter { " - " in it }
            val t = byPath[path] ?: tail(path)?.let(byTail::get)
                ?: guesses.firstNotNullOfOrNull { byName[nkey(it.substringBefore(" - ")) to nkey(it.substringAfter(" - "))] }
            if (t != null) keys += t.pk else missing += info ?: entry.substringAfterLast('/')
            info = null
        }
        return Matched(title, keys, missing)
    }
}
