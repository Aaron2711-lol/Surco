package surco.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.text.Collator

/**
 * Qué carpetas del teléfono cuentan como música: todas, menos las que apague el usuario. Cada una hace lo que diga la regla más cercana
 * hacia arriba, y así una carpeta nueva no se tiene que escoger.
 */
class Folders(private val rules: Map<String, Boolean> = emptyMap()) {
    fun on(dir: String): Boolean {
        var d = dir
        while (d.isNotEmpty()) {
            rules[d]?.let { return it }
            d = parent(d)
        }
        return true
    }

    /** La carpeta y todo lo que tiene adentro. */
    fun set(dir: String, on: Boolean): Folders {
        val rest = rules.filterKeys { it != dir && !it.startsWith("$dir/") }
        return Folders(if (Folders(rest).on(dir) == on) rest else rest + (dir to on))
    }

    fun json() = JSONObject(rules).toString()

    companion object {
        fun read(json: String?) = Folders(try {
            JSONObject(json ?: "{}").let { all -> all.keys().asSequence().associateWith(all::getBoolean) }
        } catch (_: JSONException) {
            emptyMap()
        })
    }
}

/**
 * Las carpetas que hay dentro de una, con cuántas canciones entran de las que tiene cada una. dirs: cuántas hay directo en cada carpeta.
 * Sin decir cuál (""), las primeras: las de la memoria del teléfono, o las memorias si son varias o si alguna canción anda suelta.
 */
internal fun Folders.inside(top: String, dirs: Map<String, Int>, volumes: Map<String, String>): JSONArray {
    fun row(path: String, name: String, all: Collection<String>) = JSONObject().put("path", path).put("name", name).put("n", all.sumOf(dirs::getValue))
        .put("on", all.filter(::on).sumOf(dirs::getValue)).put("more", all.any { it != path })
    val at = top.ifEmpty { volumes.keys.singleOrNull()?.takeIf { it !in dirs } }
        ?: return JSONArray(volumes.map { (root, name) -> row(root, name, dirs.keys.filter { "$it/".startsWith("$root/") }) }.filter { it.getInt("n") > 0 })
    val names = dirs.keys.filter { it.startsWith("$at/") }.groupBy { it.substring(at.length + 1).substringBefore('/') }
    return JSONArray(names.entries.sortedWith(compareBy(Collator.getInstance(ES)) { it.key }).map { (name, all) -> row("$at/$name", name, all) })
}
