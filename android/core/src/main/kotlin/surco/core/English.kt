package surco.core

import org.json.JSONObject

private val DATA = Regex("\\{([0-9])\\}")

// Los nombres que Surco inventa cuando faltan etiquetas. Son parte de los identificadores, así que se traducen solo al mostrarlos.
private val UNNAMED = setOf("Sin título", "Varios artistas", "Artista desconocido", "Sin clasificar")

/**
 * Los textos van en español. Si el teléfono está en otro idioma se cambian por los de web/en.json, el mismo archivo que usan la página y
 * surco.py: cada texto en inglés, con el español como clave y {0}, {1}… donde va un dato.
 */
object English {
    @Volatile private var texts = emptyMap<String, String>()

    /** json: lo que trae web/en.json; null, de vuelta al español. */
    fun use(json: String?) {
        texts = json?.let(::JSONObject)?.let { all -> all.keys().asSequence().associateWith(all::getString) } ?: emptyMap()
    }

    internal operator fun get(es: String) = texts[es] ?: es
}

/** Un texto en el idioma del teléfono. */
fun tr(es: String, vararg data: Any): String = English[es].let { s -> if (data.isEmpty()) s else DATA.replace(s) { "${data[it.groupValues[1].toInt()]}" } }

/** Lo mismo, en singular o en plural. */
fun many(n: Int, one: String, more: String) = tr(if (n == 1) one else more, n)

internal fun shown(name: String) = if (name in UNNAMED) tr(name) else name
