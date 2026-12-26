package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Random
import kotlin.math.round
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Todo lo de aquí se compara con lo que contesta surco.py: ver tests/contrato.py. */
class ContractTest {
    private val dir = File(System.getProperty("surco.contrato"))
    private val want = JSONObject(File(dir, "esperado.json").readText())
    private val music = File(dir, "musica")

    private fun tags(f: File) = Folder(music).open(f.path).use { readTags(it, f.extension) }

    private fun songs() = Folder(music).list().map { song(it, tags(File(it.path))) }

    @Test fun tags() {
        val all = want.getJSONObject("tags")
        assertTrue(all.length() > 60)
        check(all.keySet().sorted().map { name ->
            val o = tags(File(dir, "etiquetas/$name"))
            val got = JSONObject()
            for (f in Field.entries) {
                val v = o[f]
                got.put(f.name.lowercase(), if (f == Field.TRACK || f == Field.DISC) v?.toInt() ?: JSONObject.NULL else v ?: JSONObject.NULL)
            }
            got.put("codec", o.codec ?: JSONObject.NULL).put("duration", round(o.duration * 1e6) / 1e6)
            got.put("sr", o.sr).put("bits", o.bits).put("ch", o.ch)
            got.put("pic", o.picture?.let { JSONArray(listOf(it.type, it.mime, it.off, it.len)) } ?: JSONObject.NULL)
            got.put("lyrics", JSONArray(o.lyrics.map { JSONArray(listOf(it.text, it.source)) }))
            got.put("sylt", JSONArray(o.sylt.map { JSONArray(listOf(it.t, it.line)) }))
            same(name, all.getJSONObject(name), got)
        })
    }

    @Test fun pictures() {
        val all = want.getJSONObject("pictures")
        val folder = Folder(File(dir, "etiquetas"))
        val got = folder.list().associate { f -> File(f.path).name to picture(folder, song(f, tags(File(f.path)))) }
        assertTrue(got.values.count { it != null } > 8)
        check(all.keySet().sorted().map { same(it, if (all.isNull(it)) "ninguna" else all.getString(it), got[it]?.let { b -> hid(String(b, Charsets.ISO_8859_1), 40) } ?: "ninguna") })
    }

    @Test fun aSongWhoseFileIsGoneHasNoPicture() {
        val f = File(dir, "etiquetas/portada_flac.flac")
        val s = song(Found(f.path, 0, f.length(), 1), tags(f))
        assertTrue(picture(Folder(dir), s) != null)
        assertEquals(null, picture(Folder(dir), s.copy(path = "$dir/etiquetas/ya no.flac")))
    }

    @Test fun damagedFilesNeverBreakTheReader() {
        val random = Random(11)
        for (f in File(dir, "etiquetas").listFiles()!!.filter { it.length() in 1..60_000 }.sortedBy { it.name }) {
            val good = f.readBytes()
            repeat(40) {
                val b = good.copyOf()
                repeat(1 + random.nextInt(12)) { b[random.nextInt(minOf(b.size, 2000))] = random.nextInt(256).toByte() }
                readTags(BytesInput(b), f.extension)
            }
        }
    }

    @Test fun library() {
        val lib = want.getJSONObject("library")
        val json = lib.getJSONObject("json")
        val plays = HashMap<String, Int>()
        val colors = HashMap<String, String>()
        val expected = json.getJSONArray("albums").all().map { it as JSONObject }
        for (a in expected) {
            if (!a.isNull("color")) colors[a.getString("id")] = a.getString("color")
            for (t in a.getJSONArray("tracks").all()) (t as JSONObject).let { plays[it.getString("pk")] = it.getInt("plays") }
        }
        val discs = assemble(songs(), listOf(music.path))
        val got = JSONObject(libraryJson(json.getInt("version"), discs, plays, colors))
        assertEquals(json.getInt("version"), got.getInt("version"))
        val byId = got.getJSONArray("albums").all().map { it as JSONObject }.associateBy { it.getString("id") }
        assertEquals(expected.map { it.getString("id") }.toSet(), byId.keys)
        check(expected.map { same(it.getString("title"), it, byId[it.getString("id")]) })
        val files = lib.getJSONObject("files")
        check(discs.flatMap { it.tracks }.map { same("archivo de ${it.title}", files.getString(it.id), File(it.song.path).relativeTo(music).path) })
        val covers = lib.getJSONObject("covers")
        assertEquals(covers.keySet(), discs.filter { it.cover != null }.map { it.id }.toSet())
        check(discs.mapNotNull { d -> d.cover?.let { s ->
            same("portada de ${d.title}", covers.getJSONArray(d.id), JSONArray(listOf(File(s.path).relativeTo(music).path, s.picOff, s.picLen, s.picMime)))
        } })
    }

    @Test fun lyrics() {
        val all = want.getJSONObject("library").getJSONObject("lyrics")
        check(all.keySet().map { same(it, all.getJSONObject(it), findLyrics(File(music, it)).json()) })
    }

    @Test fun texts() {
        val t = want.getJSONObject("text")
        fun cases(k: String, fn: (String) -> String) =
            t.getJSONArray(k).all().map { it as JSONArray }.map { same("$k «${it.getString(0)}»", it.getString(1), fn(it.getString(0))) }
        check(cases("nkey", ::nkey) + cases("lower") { it.lowercase(java.util.Locale.ROOT) } + cases("genre", ::normGenre) + cases("safe", ::safeName))
        val fold = t.getJSONObject("fold")
        check((0x21 until 0x20000).filter { Character.isDefined(it) && it !in 0xD800..0xDFFF }.map {
            val s = String(Character.toChars(it))
            same("U+%04X".format(it), fold.optString("$it", s), nkey(s))
        })
    }
}
