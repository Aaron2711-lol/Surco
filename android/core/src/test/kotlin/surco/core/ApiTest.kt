package surco.core

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.io.File
import java.io.InputStream
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** La página no debe notar si le contesta surco.py o la app: las mismas órdenes, las mismas respuestas. */
class ApiTest {
    private val dir = File(System.getProperty("surco.contrato"))
    private val music = File(dir, "musica")
    private val want = JSONObject(File(dir, "esperado.json").readText()).getJSONObject("api")
    private val store = Store(JdbcSql()) { 0.0 }
    private val library = Library(store, Folder(music)).also { it.scan() }
    private val api = Api(library, store, want.getJSONObject("off").getJSONObject("/api/update").getString("version"))

    private fun get(path: String) = api.get(path)?.let { JSONTokener(it).nextValue() }

    @Test fun sameAnswers() {
        check(want.getJSONArray("talk").all().map { it as JSONArray }.map { step ->
            val path = step.getString(0)
            val got = if (step.isNull(1)) get(path) else api.post(path, step.getJSONObject(1))
            same("$path ${step.opt(1)}", step.opt(2).takeIf { it != JSONObject.NULL }, got)
        })
    }

    @Test fun importsListsMadeElsewhere() {
        val all = want.getJSONObject("import")
        check(all.keySet().map { name ->
            val got = File(dir, "listas/$name").inputStream().use { api.import(name, it, "$dir/listas") }
            got.getJSONObject("playlist").remove("id")
            same(name, all.getJSONObject(name), got)
        })
    }

    @Test fun importsOnlyLists() {
        var read = 0L
        val endless = object : InputStream() { // en el selector es fácil tocar un video por error: no hay que leerlo entero para decir que no
            override fun read() = 0.also { read++ }
            override fun read(b: ByteArray, off: Int, len: Int) = len.also { read += it }
        }
        assertEquals("Solo puedo importar archivos .m3u o .m3u8.", api.import("video.mp4", endless).getString("error"))
        assertEquals(0, read)
        assertEquals("El archivo es demasiado grande para ser una lista.", api.import("enorme.m3u", endless).getString("error"))
        assertTrue(read < 2L * BIGGEST_LIST, "leyó $read bytes")
        assertEquals(0, JSONArray(api.get("/api/playlists")).length())
    }

    @Test fun exportsLikeTheComputer() {
        val keys = listOf("los faros|marea alta|tres", "nadie|nada|nunca", "ana|verano|tema 1")
        val list = api.post("/api/playlists", JSONObject().put("name", "Para exportar").put("keys", JSONArray(keys)))!!.getJSONObject("playlist")
        val (name, text) = api.export(list.getLong("id"))
        assertEquals("Para exportar.m3u8", name)
        assertEquals(want.getString("export"), text.replace(music.path, "RAIZ"))
    }

    @Test fun whatThePhoneDoesNotHaveYetIsOff() {
        val off = want.getJSONObject("off")
        for (path in off.keySet() - "/api/status") {
            val got = get(path) as JSONObject
            assertEquals(false, got.get("enabled"), path)
            check(got.keySet().map { same("$path $it", off.getJSONObject(path).opt(it), got.get(it)) })
        }
        val status = get("/api/status") as JSONObject
        assertEquals(off.getJSONObject("/api/status").keySet() + "permiso" + "apagadas", status.keySet())
        assertEquals(20, status.getInt("found"))
        assertTrue(status.getBoolean("permiso") && status.getBoolean("ffmpeg") && !status.getBoolean("scanning"))
    }

    @Test fun lyricsAndPlaysReachThePage() {
        val lib = get("/api/library") as JSONObject
        val tracks = lib.getJSONArray("albums").all().flatMap { (it as JSONObject).getJSONArray("tracks").all() }.map { it as JSONObject }
        val uno = tracks.first { it.getString("title") == "Tema 1" }
        assertEquals("uno\ndos", (get("/api/lyrics/${uno.getString("id")}") as JSONObject).getString("plain"))
        api.post("/api/play", JSONObject().put("pk", uno.getString("pk")))
        val again = (get("/api/library") as JSONObject).toString()
        assertTrue("\"plays\":1" in again)
    }

    @Test fun strangeRequestsAreRefusedNotCrashed() {
        for (path in listOf("", "/", "/api/playlists/99999999999999999999/delete", "/api/lyrics/", "/api/playlists/1/")) assertNull(api.post(path, JSONObject()), path)
        val odd = JSONObject().put("colors", "rojo").put("keys", 7).put("positions", JSONArray(listOf(1.5, "a"))).put("pk", JSONObject())
        api.post("/api/colors", odd)
        api.post("/api/play", odd)
        assertTrue(api.post("/api/playlists/star", odd)!!.has("error"))
    }
}
