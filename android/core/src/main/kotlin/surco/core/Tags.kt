package surco.core

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.Base64
import java.util.EnumMap

val AUDIO = setOf("flac", "mp3", "m4a", "mp4", "aac", "wav", "wave", "ogg", "oga", "opus")

enum class Field { TITLE, ARTIST, ALBUM, ALBUMARTIST, TRACK, DISC, YEAR, GENRE }

/** Una portada dentro del archivo. off = -1: viene en base64 dentro de un Ogg, y hay que volver a leer las etiquetas. */
class Picture(val type: Int, val mime: String, val off: Long, val len: Int)

/** Una letra tal como viene en el archivo, y de qué etiqueta salió. */
class Lyric(val text: String, val source: String)

/** Un renglón de una letra sincronizada: en qué segundo se canta. */
class Line(val t: Double, val line: String)

/** Lo que dice un archivo de música de sí mismo. */
class Tags internal constructor() {
    private val values = EnumMap<Field, String>(Field::class.java)
    var codec: String? = null; internal set
    var duration = 0.0; internal set
    var sr = 0; internal set
    var bits = 0; internal set
    var ch = 0; internal set
    var picture: Picture? = null; private set
    var pictureBytes: ByteArray? = null; private set
    val lyrics: List<Lyric> = ArrayList()
    var sylt: List<Line> = emptyList(); internal set
    internal val measures = Measures()
    val loudness get() = measures.loudness()

    operator fun get(f: Field): String? = values[f]

    /** Si un campo viene repetido, vale el primero. */
    internal operator fun set(f: Field, raw: String) {
        val v = clean(raw)
        if (v.isEmpty() || f in values) return
        val x = when (f) {
            Field.YEAR -> YEAR.find(v)?.value
            Field.TRACK, Field.DISC -> v.takeWhile { it in '0'..'9' }.toIntOrNull()?.takeIf { it > 0 }?.toString()
            Field.GENRE -> normGenre(v)
            else -> v
        }
        if (!x.isNullOrEmpty()) values[f] = x
    }

    internal fun addLyric(raw: String, source: String) {
        val text = raw.replace("\u0000", "").strip()
        if (text.isNotEmpty()) (lyrics as ArrayList).add(Lyric(text, source))
    }

    /** La portada de frente (tipo 3) le gana a cualquier otra; si no hay, vale la primera. */
    internal fun offer(p: Picture?, bytes: ByteArray? = null) {
        if (p == null || p.len <= 0 || picture.let { it != null && (p.type != 3 || it.type == 3) }) return
        picture = p
        pictureBytes = bytes
    }

    private companion object {
        val YEAR = Regex("[0-9]{4}")
    }
}

/** Lee un archivo. Si está dañado, entrega lo que se haya alcanzado a leer. */
fun readTags(f: Input, ext: String, wantPicture: Boolean = false): Tags {
    val o = Tags()
    try {
        when (ext) {
            "flac" -> { o.codec = "FLAC"; flac(f, o) }
            "mp3" -> { o.codec = "MP3"; mp3(f, o) }
            "m4a", "mp4" -> { o.codec = "AAC"; mp4(f, o) }
            "aac" -> { o.codec = "AAC"; id3(f, 0, o) }
            "wav", "wave" -> wav(f, o)
            else -> ogg(f, o, wantPicture)
        }
    } catch (_: IOException) {
    } catch (_: RuntimeException) {
    }
    return o
}

private fun ByteArray.u8(i: Int) = this[i].toInt() and 255
private fun ByteArray.be(i: Int, n: Int) = (i until i + n).fold(0L) { v, k -> v shl 8 or u8(k).toLong() }
private fun ByteArray.le(i: Int, n: Int) = (i + n - 1 downTo i).fold(0L) { v, k -> v shl 8 or u8(k).toLong() }
private fun ByteArray.syncsafe(i: Int) = (i until i + 4).fold(0L) { v, k -> v shl 7 or (u8(k) and 127).toLong() }
private fun ByteArray.latin(from: Int, to: Int) = String(this, from, minOf(to, size) - from, Charsets.ISO_8859_1)
private fun ByteArray.has(i: Int, s: String) = i + s.length <= size && s.indices.all { u8(i + it) == s[it].code }

// ---------------------------------------------------------------- Vorbis y FLAC
private val VORBIS = mapOf("TITLE" to Field.TITLE, "ARTIST" to Field.ARTIST, "ALBUM" to Field.ALBUM, "ALBUMARTIST" to Field.ALBUMARTIST,
    "ALBUM ARTIST" to Field.ALBUMARTIST, "GENRE" to Field.GENRE, "TRACKNUMBER" to Field.TRACK, "DISCNUMBER" to Field.DISC,
    "DATE" to Field.YEAR, "YEAR" to Field.YEAR)

private fun vorbis(b: ByteArray, from: Int, o: Tags, wantPicture: Boolean = false) {
    var p = from + 4 + b.le(from, 4)
    val n = b.le(p.toInt(), 4)
    p += 4
    for (i in 0 until n) {
        if (p + 4 > b.size) break
        val at = p.toInt() + 4
        p = at + b.le(p.toInt(), 4)
        val s = String(b, at, (minOf(p, b.size.toLong()) - at).toInt())
        val value = s.substringAfter('=', "")
        when (val key = s.substringBefore('=').uppercase()) {
            in VORBIS -> o[VORBIS.getValue(key)] = value
            "LYRICS", "UNSYNCEDLYRICS", "UNSYNCED LYRICS" -> o.addLyric(value, "vorbis")
            "METADATA_BLOCK_PICTURE" -> {
                val raw = runCatching { Base64.getMimeDecoder().decode(value) }.getOrNull() ?: continue
                val pic = flacPicture(raw, 0) ?: continue
                val bytes = if (wantPicture && pic.off + pic.len <= raw.size) raw.copyOfRange(pic.off.toInt(), pic.off.toInt() + pic.len) else null
                o.offer(Picture(pic.type, pic.mime, -1, pic.len), bytes)
            }
            else -> o.measures.hear(key, value)
        }
    }
}

/** Un bloque PICTURE que empieza en `base`; null si b no alcanza a traer su cabecera completa. */
private fun flacPicture(b: ByteArray, base: Long): Picture? {
    if (b.size < 8) return null
    val desc = 8 + b.be(4, 4)
    if (desc + 4 > b.size) return null
    val len = desc + 4 + b.be(desc.toInt(), 4) + 16
    if (len + 4 > b.size) return null
    val mime = b.latin(8, desc.toInt())
    return Picture(b.be(0, 4).toInt(), if ('/' in mime) mime else "image/jpeg", base + len + 4, b.be(len.toInt(), 4).toInt())
}

private fun flac(f: Input, o: Tags) {
    var p = id3(f, 0, Tags())
    if (!f.read(p, 4).has(0, "fLaC")) return
    p += 4
    while (true) {
        val h = f.read(p, 4)
        if (h.size < 4) return
        val at = p + 4
        val len = h.be(1, 3)
        when (h.u8(0) and 127) {
            0 -> {
                val s = f.read(at, 18)
                o.ch = (s.u8(12) shr 1 and 7) + 1
                o.bits = (s.u8(12) and 1 shl 4 or (s.u8(13) shr 4)) + 1
                o.sr = (s.be(10, 3) shr 4).toInt()
                val samples = s.be(13, 5) and 0xFFFFFFFFFL
                if (o.sr > 0 && samples > 0) o.duration = samples.toDouble() / o.sr
            }
            4 -> vorbis(f.read(at, len), 0, o)
            6 -> o.offer(flacPicture(f.read(at, minOf(len, 8192)), at) ?: flacPicture(f.read(at, len), at))
        }
        p = at + len
        if (h.u8(0) and 128 != 0) return
    }
}

// ---------------------------------------------------------------- ID3 y MP3
private val ID3 = mapOf("TIT2" to Field.TITLE, "TT2" to Field.TITLE, "TPE1" to Field.ARTIST, "TP1" to Field.ARTIST,
    "TPE2" to Field.ALBUMARTIST, "TP2" to Field.ALBUMARTIST, "TALB" to Field.ALBUM, "TAL" to Field.ALBUM, "TCON" to Field.GENRE,
    "TCO" to Field.GENRE, "TRCK" to Field.TRACK, "TRK" to Field.TRACK, "TPOS" to Field.DISC, "TPA" to Field.DISC,
    "TYER" to Field.YEAR, "TYE" to Field.YEAR, "TDRC" to Field.YEAR)

/** Texto según la codificación de ID3: 0 latin1, 1 UTF-16 con marca, 2 UTF-16 BE, 3 UTF-8. */
private fun decode(enc: Int, b: ByteArray, from: Int, to: Int = b.size): String {
    val n = to - from
    val mark = if (enc != 0 && enc != 2 && enc != 3 && n >= 2) b.be(from, 2).toInt() else 0
    return when {
        n <= 0 -> ""
        enc == 0 -> String(b, from, n, Charsets.ISO_8859_1)
        enc == 3 -> String(b, from, n)
        enc == 2 -> String(b, from, n, Charsets.UTF_16BE)
        mark == 0xFEFF -> String(b, from + 2, n - 2, Charsets.UTF_16BE)
        mark == 0xFFFE -> String(b, from + 2, n - 2, Charsets.UTF_16LE)
        else -> String(b, from, n, Charsets.UTF_16LE)
    }
}

private fun wide(enc: Int) = if (enc == 0 || enc == 3) 1 else 2

/** Dónde termina (en un nulo, de uno o dos bytes) la cadena que empieza en `from`. */
private fun ending(enc: Int, b: ByteArray, from: Int): Int {
    var j = from
    if (wide(enc) == 1) while (j < b.size && b.u8(j) != 0) j++
    else while (j + 1 < b.size && b.be(j, 2) != 0L) j += 2
    return j
}

/** SYLT: letra sincronizada. Solo entiende las marcas en milisegundos (formato 2). */
private fun sylt(d: ByteArray): List<Line> {
    val enc = d.u8(0)
    if (d.u8(4) != 2) return emptyList()
    var i = ending(enc, d, 6) + wide(enc)
    var all = ArrayList<Line>()
    while (i < d.size) {
        val j = ending(enc, d, i)
        val text = decode(enc, d, i, j)
        i = j + wide(enc)
        if (i + 4 > d.size) break
        all += Line(d.be(i, 4) / 1000.0, text)
        i += 4
    }
    fun starts(l: Line) = l.line.startsWith("\n") || l.line.startsWith("\r")
    if (all.any(::starts)) { // viene por sílabas: se unen hasta el siguiente salto de línea
        val lines = ArrayList<Line>()
        for (x in all) {
            if (starts(x) || lines.isEmpty()) lines += Line(x.t, x.line.trimStart('\r', '\n'))
            else lines[lines.lastIndex] = lines.last().let { Line(it.t, it.line + x.line) }
        }
        all = lines
    }
    return all.map { Line(it.t, it.line.strip()) }.filter { it.line.isNotEmpty() || it.t > 0 }
}

/** La portada de un cuadro APIC (o PIC). `d` es solo el principio del cuadro, que empieza en `at` y mide `len`. */
private fun id3Picture(d: ByteArray, old: Boolean, at: Long, len: Long): Picture? {
    val enc = d.u8(0)
    val end = if (old) 4 else ending(0, d, 1)
    if (end + 1 >= d.size) return null
    var mime = d.latin(1, end).lowercase()
    if ('/' !in mime) mime = if ("png" in mime) "image/png" else "image/jpeg"
    if (mime == "image/jpg") mime = "image/jpeg"
    val type = if (old) end else end + 1
    val data = ending(enc, d, type + 1) + wide(enc)
    return if (data < d.size) Picture(d.u8(type), mime, at + data, (len - data).toInt()) else null
}

/** La etiqueta ID3v2 que empieza en `base`. Devuelve cuánto mide, o 0 si ahí no hay ninguna. */
private fun id3(f: Input, base: Long, o: Tags): Long {
    val h = f.read(base, 10)
    if (h.size < 10 || !h.has(0, "ID3")) return 0
    val ver = h.u8(3)
    val flags = h.u8(5)
    val size = h.syncsafe(6)
    val end = minOf(base + 10 + size, f.size)
    var p = base + 10
    if (flags and 0x40 != 0) p += f.read(p, 4).let { if (ver == 4) it.syncsafe(0) else it.be(0, 4) + 4 }
    val name = if (ver == 2) 3 else 4
    val head = if (ver == 2) 6 else 10
    while (p + head <= end) {
        val fh = f.read(p, head)
        val id = fh.latin(0, name)
        if (!id.all { it in 'A'..'Z' || it in '0'..'9' }) break
        val len = when (ver) { 2 -> fh.be(3, 3); 4 -> fh.syncsafe(4); else -> fh.be(4, 4) }
        val at = p + head
        p = at + len
        if (len <= 0 || p > end) break
        when (id) {
            in ID3 -> f.read(at, len).let { o[ID3.getValue(id)] = decode(it.u8(0), it, 1) }
            "USLT", "ULT" -> f.read(at, len).let { if (it.size > 4) o.addLyric(decode(it.u8(0), it, ending(it.u8(0), it, 4) + wide(it.u8(0))), "uslt") }
            "SYLT", "SLT" -> if (len > 6 && o.sylt.isEmpty()) o.sylt = sylt(f.read(at, len))
            "TXXX", "TXX" -> f.read(at, len).let { ending(it.u8(0), it, 1).let { end -> o.measures.hear(decode(it.u8(0), it, 1, end), decode(it.u8(0), it, end + wide(it.u8(0)))) } }
            "APIC", "PIC" -> o.offer(id3Picture(f.read(at, minOf(len, 8192)), id == "PIC", at, len))
        }
    }
    return 10 + size + if (flags and 0x10 != 0) 10 else 0
}

private val RATES1 = intArrayOf(0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
private val RATES2 = intArrayOf(0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)

private fun mp3(f: Input, o: Tags) {
    val start = id3(f, 0, o)
    for (n in intArrayOf(8192, 131072)) { // casi siempre el audio empieza ahí mismo; si no, se busca más adelante
        val b = f.read(start, n)
        for (i in 0 until b.size - 4) {
            if (b.u8(i) != 0xFF || b.u8(i + 1) and 0xE0 != 0xE0) continue
            val ver = b.u8(i + 1) shr 3 and 3
            val rate = b.u8(i + 2) shr 4
            val sri = b.u8(i + 2) shr 2 and 3
            if (ver == 1 || b.u8(i + 1) shr 1 and 3 != 1 || rate == 0 || rate == 15 || sri == 3) continue
            if (n == 8192 && i + 64 > n) break // la cabecera quedó a la mitad
            val one = ver == 3
            val mono = b.u8(i + 3) shr 6 == 3
            val spf = if (one) 1152.0 else 576.0
            o.sr = intArrayOf(44100, 48000, 32000)[sri] / (if (one) 1 else if (ver == 2) 2 else 4)
            val x = i + if (one) (if (mono) 21 else 36) else (if (mono) 13 else 21)
            if (b.has(x, "Xing") || b.has(x, "Info")) {
                if (b.be(x + 4, 4) and 1 != 0L) o.duration = b.be(x + 8, 4) * spf / o.sr
            } else if (b.has(i + 36, "VBRI")) o.duration = b.be(i + 50, 4) * spf / o.sr
            if (o.duration == 0.0) o.duration = (f.size - start - i) * 8.0 / ((if (one) RATES1 else RATES2)[rate] * 1000)
            return
        }
    }
}

// ---------------------------------------------------------------- MP4
private class Box(val type: String, val start: Long, val end: Long)

/** Las cajas entre dos posiciones. cut: acepta que a la última le falte el final, como en una descarga a medias. */
private fun boxes(f: Input, from: Long, to: Long, cut: Boolean = false) = sequence {
    var s = from
    while (s + 8 <= to) {
        val h = f.read(s, 16)
        var len = h.be(0, 4)
        val head = if (len == 1L) 16 else 8
        if (len == 1L) len = h.be(8, 8) else if (len == 0L) len = to - s
        if (len < head || len > to - s && !cut) return@sequence
        yield(Box(h.latin(4, 8), s + head, minOf(s + len, to)))
        if (len > to - s) return@sequence
        s += len
    }
}

private val MP4 = mapOf("\u00a9nam" to Field.TITLE, "\u00a9ART" to Field.ARTIST, "aART" to Field.ALBUMARTIST, "\u00a9alb" to Field.ALBUM,
    "\u00a9gen" to Field.GENRE, "\u00a9day" to Field.YEAR)
private val CODECS = mapOf("alac" to "ALAC", "mp4a" to "AAC", "fLaC" to "FLAC", "Opus" to "Opus")

private fun mp4(f: Input, o: Tags) {
    fun Box.kid(type: String, skip: Int = 0) = boxes(f, start + skip, end).firstOrNull { it.type == type }
    val moov = boxes(f, 0, f.size, cut = true).firstOrNull { it.type == "moov" } ?: return
    moov.kid("mvhd")?.let {
        val h = f.read(it.start, 32)
        val long = h.u8(0) != 0
        val scale = h.be(if (long) 20 else 12, 4)
        if (scale > 0) o.duration = (if (long) h.be(24, 8) else h.be(16, 4)).toDouble() / scale
    }
    for (trak in boxes(f, moov.start, moov.end)) {
        if (trak.type != "trak") continue
        val stsd = trak.kid("mdia")?.kid("minf")?.kid("stbl")?.kid("stsd") ?: continue
        val e = f.read(stsd.start + 8, 80)
        val codec = CODECS[e.latin(4, 8)] ?: continue
        o.codec = codec
        o.ch = e.be(24, 2).toInt()
        o.bits = if (codec == "AAC") 0 else e.be(26, 2).toInt()
        o.sr = (e.be(32, 4) shr 16).toInt()
        if (e.has(4, "alac") && e.has(40, "alac")) {
            o.bits = e.u8(53)
            o.ch = e.u8(57)
            o.sr = e.be(68, 4).toInt()
        }
        break
    }
    val ilst = moov.kid("udta")?.kid("meta")?.kid("ilst", 4) ?: return
    for (item in boxes(f, ilst.start, ilst.end)) {
        val data = item.kid("data") ?: continue
        val at = data.start + 8
        val len = data.end - at
        when (item.type) {
            in MP4 -> o[MP4.getValue(item.type)] = String(f.read(at, len))
            "trkn" -> o[Field.TRACK] = "${f.read(at, 4).be(2, 2)}"
            "disk" -> o[Field.DISC] = "${f.read(at, 4).be(2, 2)}"
            "gnre" -> o[Field.GENRE] = GENRES.getOrNull(f.read(at, 2).be(0, 2).toInt() - 1) ?: ""
            "\u00a9lyr" -> o.addLyric(String(f.read(at, len)), "mp4")
            "----" -> item.kid("name", 0)?.let { o.measures.hear(String(f.read(it.start + 4, it.end - it.start - 4)), String(f.read(at, len))) }
            "covr" -> o.offer(Picture(3, if (f.read(data.start, 4).be(1, 3) == 14L) "image/png" else "image/jpeg", at, len.toInt()))
        }
    }
}

// ---------------------------------------------------------------- WAV
private val INFO = mapOf("INAM" to Field.TITLE, "IART" to Field.ARTIST, "IPRD" to Field.ALBUM, "IGNR" to Field.GENRE, "ICRD" to Field.YEAR,
    "ITRK" to Field.TRACK, "IPRT" to Field.TRACK)

private fun wav(f: Input, o: Tags) {
    val riff = f.read(0, 12)
    if (!riff.has(0, "RIFF") || !riff.has(8, "WAVE")) return
    o.codec = "WAV"
    val info = ArrayList<Pair<Field, String>>()
    var rate = 0L
    var p = 12L
    while (p + 8 <= f.size) {
        val c = f.read(p, 8)
        val at = p + 8
        val len = c.le(4, 4)
        when (c.latin(0, 4)) {
            "fmt " -> f.read(at, 16).let {
                o.bits = it.le(14, 2).toInt()
                o.ch = it.le(2, 2).toInt()
                o.sr = it.le(4, 4).toInt()
                rate = it.le(8, 4)
            }
            "data" -> if (rate > 0) o.duration = len.toDouble() / rate
            "LIST" -> f.read(at, minOf(len, 65536)).let { b ->
                var i = 4
                while (b.has(0, "INFO") && i + 8 <= b.size) {
                    val n = b.le(i + 4, 4)
                    val end = minOf(i + 8 + n, b.size.toLong()).toInt()
                    INFO[b.latin(i, i + 4)]?.let { k -> info += k to String(b, i + 8, end - i - 8) }
                    i = minOf(i + 8 + n + (n and 1), b.size.toLong()).toInt()
                }
            }
            "id3 ", "ID3 " -> try {
                id3(f, at, o) // tiene prioridad sobre INFO, que no tiene todos los campos
            } catch (_: RuntimeException) {
            }
        }
        p = at + len + (len and 1)
    }
    for ((k, v) in info) o[k] = v
}

// ---------------------------------------------------------------- Ogg
private fun ogg(f: Input, o: Tags, wantPicture: Boolean) {
    // La cabecera y los comentarios son los dos primeros paquetes; una portada puede repartirlos en muchas páginas.
    val packets = ArrayList<ByteArray>()
    val packet = ByteArrayOutputStream()
    var serial: Long? = null
    var p = 0L
    while (packets.size < 2) {
        val h = f.read(p, 27)
        if (h.size < 27 || !h.has(0, "OggS")) break
        val lace = f.read(p + 27, h.u8(26))
        val body = f.read(p + 27 + lace.size, lace.sumOf { it.toInt() and 255 })
        p += 27 + lace.size + body.size
        if (serial == null) serial = h.le(14, 4)
        if (serial != h.le(14, 4)) continue
        var at = 0
        for (i in lace.indices) {
            val n = minOf(lace.u8(i), body.size - at)
            packet.write(body, at, n)
            at += n
            if (lace.u8(i) == 255) continue
            packets += packet.toByteArray()
            packet.reset()
            if (packets.size == 2) break
        }
    }
    val id = packets.firstOrNull() ?: return
    var rate = 0
    var skip = 0L
    if (id.has(0, "\u0001vorbis")) {
        o.codec = "Vorbis"
        o.ch = id.u8(11)
        rate = id.le(12, 4).toInt()
    } else if (id.has(0, "OpusHead")) {
        o.codec = "Opus"
        o.ch = id.u8(9)
        rate = 48000
        skip = id.le(10, 2)
    } else return
    o.sr = rate
    if (packets.size > 1) try {
        vorbis(packets[1], if (o.codec == "Vorbis") 7 else 8, o, wantPicture)
    } catch (_: RuntimeException) { // aun así se puede saber cuánto dura
    }
    if (rate <= 0) return
    val tail = f.read(maxOf(0, f.size - 65536), 65536)
    val last = (tail.size - 14 downTo 0).firstOrNull { tail.has(it, "OggS") } ?: return
    val samples = tail.le(last + 6, 8)
    if (samples > 0) o.duration = (samples - skip).toDouble() / rate
}
