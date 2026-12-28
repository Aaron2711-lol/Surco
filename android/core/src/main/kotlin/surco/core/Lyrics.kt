package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset
import kotlin.math.round

private val STAMP = Regex("^\\[([0-9]{1,3}):([0-9]{1,2}(?:[.:][0-9]{1,3})?)\\]")
private val WORD_STAMP = Regex("<[0-9]{1,3}:[0-9]{1,2}(?:[.:][0-9]{1,3})?>")
private val DATA = Regex("\\[(?:ar|al|ti|au|lr|by|re|ve|tool|length|offset|la|id|encoding|#):[^\\]]*\\]", RegexOption.IGNORE_CASE) // no son letra
private val OFFSET = Regex("^\\s*\\[offset:\\s*([+-]?[0-9]+)\\s*\\]", setOf(RegexOption.IGNORE_CASE, RegexOption.MULTILINE))

/** La letra de una pista: con tiempos si los tiene, y siempre como texto simple. */
class Lyrics(val synced: List<Line> = emptyList(), val plain: String = "", val source: String? = null) {
    fun json(): JSONObject = JSONObject().put("plain", plain).put("source", source ?: JSONObject.NULL)
        .put("synced", JSONArray(synced.map { JSONObject().put("t", it.t).put("line", it.line) }))
}

/** Entiende varias marcas por renglón, [offset:] y marcas por palabra. null si no hay nada que mostrar. */
internal fun parseLrc(raw: String, source: String): Lyrics? {
    val text = raw.replace("\r\n", "\n").replace('\r', '\n').trim('\uFEFF')
    val offset = OFFSET.find(text)?.groupValues?.get(1)?.toDoubleOrNull()?.div(1000) ?: 0.0
    val synced = ArrayList<Line>()
    val plain = ArrayList<String>()
    for (row in text.split('\n')) {
        var line = row.strip()
        val at = ArrayList<Double>()
        while (true) {
            val m = STAMP.find(line) ?: break
            at += m.groupValues[1].toInt() * 60 + m.groupValues[2].replace(':', '.').toDouble()
            line = line.substring(m.value.length).strip()
        }
        if (at.isEmpty()) {
            if (!DATA.matches(line)) plain += row
            continue
        }
        line = line.replace(WORD_STAMP, "").strip()
        plain += line
        at.mapTo(synced) { Line(round(maxOf(0.0, it - offset) * 1000) / 1000, line) }
    }
    if (synced.size < 2) return plain.joinToString("\n").strip().ifEmpty { null }?.let { Lyrics(plain = it, source = source) }
    val lines = synced.sortedBy { it.t }.dropLastWhile { it.line.isEmpty() }
    return lines.joinToString("\n") { it.line }.ifEmpty { null }?.let { Lyrics(lines, it, source) }
}

/** Texto de un archivo que no dice en qué codificación está: UTF-16 con marca, UTF-8 o la de Windows. */
internal fun decodeText(b: ByteArray): String {
    if (b.size >= 2 && (b[0].toInt() == -1 && b[1].toInt() == -2 || b[0].toInt() == -2 && b[1].toInt() == -1)) return String(b, Charsets.UTF_16)
    return try {
        Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(b)).toString().removePrefix("\uFEFF")
    } catch (_: CharacterCodingException) {
        String(b, Charset.forName("windows-1252"))
    }
}

/** Pista.lrc o Pista.txt junto a la pista, con la extensión en mayúsculas o minúsculas. */
private fun sidecar(song: File): Lyrics? {
    val names = song.absoluteFile.parentFile?.list() ?: return null
    for (ext in listOf("lrc", "txt")) {
        val name = names.firstOrNull { it.equals("${song.nameWithoutExtension}.$ext", ignoreCase = true) } ?: continue
        try {
            val b = FileInput(RandomAccessFile(File(song.absoluteFile.parentFile, name), "r")).use { it.read(0, 1 shl 20) }
            parseLrc(decodeText(b), ext)?.let { return it }
        } catch (_: IOException) {
        }
    }
    return null
}

/** Primero la letra que está junto a la pista; si no hay, la que trae adentro, de preferencia con tiempos. */
fun findLyrics(song: File): Lyrics {
    sidecar(song)?.let { return it }
    val o = try {
        FileInput(RandomAccessFile(song, "r")).use { readTags(it, song.extension.lowercase()) }
    } catch (_: IOException) {
        return Lyrics()
    }
    if (o.sylt.size > 1) return Lyrics(o.sylt, o.sylt.joinToString("\n") { it.line }, "sylt")
    val all = o.lyrics.mapNotNull { parseLrc(it.text, it.source) }
    return all.firstOrNull { it.synced.isNotEmpty() } ?: all.firstOrNull() ?: Lyrics()
}
