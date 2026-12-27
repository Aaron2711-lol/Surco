package surco.core

import java.security.MessageDigest
import java.text.Normalizer
import java.util.Locale

/* Las claves de las listas y los identificadores salen de estos textos: deben quedar letra por letra como en surco.py. */

internal val GENRES = ("Blues,Classic Rock,Country,Dance,Disco,Funk,Grunge,Hip-Hop,Jazz,Metal,New Age,Oldies,Other,Pop,R&B,Rap,Reggae," +
    "Rock,Techno,Industrial,Alternative,Ska,Death Metal,Pranks,Soundtrack,Euro-Techno,Ambient,Trip-Hop,Vocal,Jazz+Funk," +
    "Fusion,Trance,Classical,Instrumental,Acid,House,Game,Sound Clip,Gospel,Noise,Alternative Rock,Bass,Soul,Punk,Space," +
    "Meditative,Instrumental Pop,Instrumental Rock,Ethnic,Gothic,Darkwave,Techno-Industrial,Electronic,Pop-Folk,Eurodance," +
    "Dream,Southern Rock,Comedy,Cult,Gangsta,Top 40,Christian Rap,Pop/Funk,Jungle,Native American,Cabaret,New Wave," +
    "Psychedelic,Rave,Showtunes,Trailer,Lo-Fi,Tribal,Acid Punk,Acid Jazz,Polka,Retro,Musical,Rock & Roll,Hard Rock").split(",")

private const val HEX = "0123456789abcdef"
private val EXPLICIT = Regex("[(\\[](explicit|clean|explícita)[)\\]]$")
private val GENRE_ID = Regex("^\\(([0-9]+)\\)(.*)$")
private val GENRE_SEPARATOR = Regex("[;,]|\\s/\\s")
private val FORBIDDEN = Regex("[\\\\/:*?\"<>|\\x00-\\x1f]+")

private fun blank(c: Char) = c.isWhitespace() || c == '\u0085'

internal fun String.strip() = trim(::blank)

/** Los primeros n caracteres, sin partir un emoji. */
internal fun String.cut(n: Int) = if (codePointCount(0, length) <= n) this else substring(0, offsetByCodePoints(0, n))

/** Lo que sirve de una etiqueta: hasta el primer nulo y sin espacios alrededor. */
internal fun clean(s: String) = s.substringBefore('\u0000').strip()

/** casefold() de Python, letra por letra: «ß» y «ẞ» son «ss», y la sigma final es una sigma más. */
private fun fold(s: String) = buildString {
    s.codePoints().forEach { c ->
        if (c < 0x80) return@forEach Unit.also { append(c.toChar().lowercaseChar()) }
        val x = String(Character.toChars(c))
        append(when (c) {
            0x131 -> x
            in 0x13A0..0x13FD, in 0xAB70..0xABBF -> x.uppercase(Locale.ROOT) // el cheroqui se compara en mayúsculas
            else -> x.uppercase(Locale.ROOT).lowercase(Locale.ROOT).uppercase(Locale.ROOT).lowercase(Locale.ROOT)
        })
    }
}

/** Un texto listo para comparar: sin mayúsculas, espacios dobles ni «[Explicit]» al final. */
fun nkey(s: String): String {
    val words = (if (s.all { it < '\u0080' }) s.lowercase(Locale.ROOT) else fold(Normalizer.normalize(s, Normalizer.Form.NFKC))).strip().replace(EXPLICIT, "").strip()
    return buildString {
        for (c in words) if (!blank(c)) append(c) else if (last() != ' ') append(' ')
    }
}

fun hid(text: String, n: Int): String {
    val d = MessageDigest.getInstance("SHA-1").digest(text.toByteArray())
    return String(CharArray(n) { HEX[d[it / 2].toInt() shr (if (it % 2 == 0) 4 else 0) and 15] })
}

/** El género sin números de ID3v1 y sin segundas opciones: «(17)» y «Rock; Pop» son «Rock». */
fun normGenre(g: String): String {
    fun byId(n: String) = n.toIntOrNull()?.let(GENRES::getOrNull) ?: ""
    GENRE_ID.find(g)?.let { m -> return m.groupValues[2].strip().ifEmpty { byId(m.groupValues[1]) } }
    if (g.isNotEmpty() && g.all { it in '0'..'9' }) return byId(g)
    return g.split(GENRE_SEPARATOR, 2)[0].strip()
}

/** Un nombre de archivo que acepta cualquier sistema. */
fun safeName(s: String) = s.replace(FORBIDDEN, "_").trim(' ', '.', '_').cut(80).ifEmpty { "lista" }

private const val CHIP = 14
private val ASIDE = Regex("\\s*(\\([^)]*\\)|\\[[^\\]]*\\])\\s*")

/**
 * Un título para la barra de estado. Ahí caben unas diez letras, y si Android no alcanza a poner ni la mitad del texto, no pone ninguna:
 * mejor uno corto, sin lo que va entre paréntesis y que acabe donde acaba una palabra.
 */
fun chip(title: String): String {
    if (title.length <= CHIP) return title
    val main = title.replace(ASIDE, " ").substringBefore(" - ").strip().ifEmpty { title }
    val cut = main.cut(CHIP)
    if (cut == main || main[cut.length] == ' ') return cut
    return cut.substringBeforeLast(' ').strip().takeIf { it.length >= CHIP / 2 } ?: cut
}
