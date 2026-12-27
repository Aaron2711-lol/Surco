package surco.core

import org.json.JSONObject
import java.io.File
import java.io.IOException
import kotlin.io.path.createTempDirectory
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** El complemento «Sincronizar con tu computadora», sin computadora: lo que se le pide a la red y lo que ve la página. */
class PartnerTest {
    private val file = File.createTempFile("surco", ".json").also { it.delete() }
    private val store = Store(JdbcSql()) { 0.0 }
    private val shelf = Shelf(emptyList())
    private var time = 1000.0
    private val asked = ArrayList<String>()
    private val told = ArrayList<Boolean>()
    private var answer: (String) -> String = { """"searchResult3":{},"playlists":{}""" }
    private val waiting = ArrayDeque<() -> Unit>()
    private var later = false

    private val web = Web { url, body, _ ->
        asked += url
        Reply(200, """{"subsonic-response":{"status":"ok","type":"surco",${answer(url + "?" + body!!.decodeToString())}}}""")
    }

    private fun partner() = Partner(Secrets(file), Sync(store) { shelf }, web, { time }, { if (later) waiting += it else it() }, { told += it })
    private val p = partner()

    @AfterTest fun clean() { file.delete() }

    private fun Partner.set(vararg body: Pair<String, Any>) = set(JSONObject(body.toMap()))
    private fun link() = p.set("url" to "192.168.1.71", "key" to "secreta")

    @Test fun itIsOffUntilAsked() {
        p.wake()
        p.start()
        assertEquals("""{"busy":false,"enabled":false,"error":"","last":0,"url":""}""", p.json().sorted())
        p.set("enabled" to true) // aún no dice con cuál
        p.wake()
        assertEquals(emptyList(), asked)
    }

    private fun JSONObject.sorted() = keySet().sorted().joinToString(",", "{", "}") { "\"$it\":" + get(it).let { v -> if (v is Number) "${v.toLong()}" else if (v is String) "\"$v\"" else "$v" } }

    @Test fun connectingSynchronizesAtOnce() {
        val r = link()
        assertEquals("http://192.168.1.71:4533/rest/search3", asked[0])
        assertEquals("""{"busy":false,"enabled":true,"error":"","last":1000,"url":"http://192.168.1.71:4533"}""", r.sorted())
        assertEquals(listOf(false, false), told) // al empezar y al terminar
        assertFalse("secreta" in p.json().toString())
    }

    @Test fun itIsRememberedButNotIfTheFileBreaks() {
        link()
        assertEquals("http://192.168.1.71:4533", partner().json().getString("url"))
        file.writeText("{\"pc\":")
        assertFalse(partner().json().getBoolean("enabled"))
    }

    @Test fun thePasswordMayComeInTheAddress() {
        var used = ""
        answer = { used = it; """"searchResult3":{},"playlists":{}""" }
        p.set("url" to "http://192.168.1.71:4533/#la-del-codigo")
        val sent = used.substringAfter('?').split("&").associate { it.substringBefore("=") to it.substringAfter("=") }
        val md5 = java.security.MessageDigest.getInstance("MD5").digest(("la-del-codigo" + sent["s"]).toByteArray()).joinToString("") { "%02x".format(it) }
        assertEquals(md5, sent["t"])
        p.set("url" to "192.168.1.71", "key" to "") // la misma computadora: no hay que escribirla otra vez
        assertEquals("", p.json().getString("error"))
        assertEquals("Falta la contraseña.", assertFailsWith<Refused> { p.set("url" to "192.168.1.72", "key" to " ") }.message)
        assertEquals("http://192.168.1.71:4533", p.json().getString("url")) // y no se perdió la que ya servía
    }

    @Test fun aFailureIsSaidAndTheLastGoodTimeStays() {
        link()
        time = 5000.0
        answer = { throw IOException() }
        p.start()
        assertTrue("¿Está encendida" in p.json().getString("error"))
        assertEquals(1000.0, p.json().getDouble("last"))
        time = 6000.0
        answer = { """"searchResult3":{},"playlists":{}""" }
        p.start()
        assertEquals("" to 6000.0, p.json().getString("error") to p.json().getDouble("last"))
    }

    /** Nadie atrapa lo que falle fuera del hilo de la página: Android cerraría la app. */
    @Test fun aFullPhoneIsSaidAndNothingElse() {
        val folder = createTempDirectory("surco").toFile()
        val p = Partner(Secrets(File(folder, "cuentas.json")), Sync(store) { shelf }, web, { time }, { waiting += it }, { told += it })
        p.set("url" to "192.168.1.71", "key" to "secreta")
        folder.deleteRecursively() // ya no se puede escribir ahí
        waiting.removeFirst()()
        assertEquals("No pude guardar el archivo." to false, p.json().getString("error") to p.json().getBoolean("busy"))
        assertEquals(1000.0, p.json().getDouble("last")) // sí sincronizó
        folder.mkdirs()
        p.start()
        waiting.removeFirst()()
        assertEquals("", p.json().getString("error"))
    }

    @Test fun openingTheAppDoesNotInsist() {
        link()
        asked.clear()
        time += 599
        p.wake()
        assertEquals(emptyList(), asked)
        time += 2
        p.wake()
        assertTrue(asked.isNotEmpty())
    }

    @Test fun thePageAsksLikeAnythingElse() {
        val api = Api(Library(store, Folder(file)), store, "1", p)
        fun post(path: String, vararg body: Pair<String, Any>) = api.post(path, JSONObject(body.toMap()))!!
        assertFalse(JSONObject(api.get("/api/sync")!!).getBoolean("enabled"))
        assertEquals("Esa dirección no está bien escrita.", post("/api/sync/config", "url" to "hola mundo", "key" to "x").getString("error"))
        assertEquals(1000.0, post("/api/sync/config", "url" to "192.168.1.71", "key" to "x").getDouble("last"))
        time = 2000.0
        assertEquals(2000.0, post("/api/sync/now").getDouble("last"))
    }

    @Test fun offIsOff() {
        link()
        asked.clear()
        p.set("enabled" to false)
        time += 5000
        p.wake()
        p.start()
        assertEquals(emptyList(), asked)
        p.set("enabled" to true) // sigue siendo la misma computadora
        assertTrue(asked.isNotEmpty())
    }

    @Test fun oneAtATime() {
        later = true
        link()
        p.start()
        p.wake()
        assertEquals(1, waiting.size)
        assertTrue(p.json().getBoolean("busy"))
        waiting.removeFirst()()
        assertFalse(p.json().getBoolean("busy"))
    }

    @Test fun changingTheComputerInTheMiddle() {
        later = true
        link()
        p.set("url" to "192.168.1.99", "key" to "otra")
        waiting.removeFirst()()
        assertEquals(0.0, p.json().getDouble("last")) // la que contestó era la de antes
        waiting.removeFirst()()
        assertEquals("http://192.168.1.99:4533/rest/search3", asked.last { "search3" in it })
        assertEquals(1000.0, p.json().getDouble("last"))
        assertTrue(waiting.isEmpty())
    }

    /** Aunque se corte a la mitad, la página debe enterarse de lo que sí llegó. */
    @Test fun whatArrivedBeforeAFailureIsTold() {
        val song = """{"id":"1","title":"Uno","album":"Disco","albumId":"d","artist":"Ana","duration":9,"playCount":%d}"""
        store.played("ana|disco|uno")
        answer = { url ->
            when {
                "search3" in url && "songCount=1000" in url -> """"searchResult3":{"song":[${song.format(3)}]}"""
                "search3" in url -> """"searchResult3":{"album":[{"id":"d","artist":"Ana"}]}"""
                "scrobble" in url -> """"x":0"""
                else -> throw IOException()
            }
        }
        link()
        assertEquals(4, store.plays()["ana|disco|uno"])
        assertEquals(listOf(false, true), told)
        assertTrue(p.json().getString("error").isNotEmpty())
    }
}
