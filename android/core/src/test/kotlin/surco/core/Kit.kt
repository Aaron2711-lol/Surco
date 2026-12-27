package surco.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.RandomAccessFile
import java.sql.DriverManager
import java.sql.PreparedStatement
import java.sql.ResultSet
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.assertTrue

/* Lo que en la app pone Android: el SQLite, los archivos y el reproductor. */

class JdbcSql : Sql {
    private val c = DriverManager.getConnection("jdbc:sqlite::memory:")

    private fun <T> prepared(sql: String, args: Array<out Any?>, body: (PreparedStatement) -> T): T =
        c.prepareStatement(sql).use { s -> args.forEachIndexed { i, x -> s.setObject(i + 1, x) }; body(s) }

    override fun run(sql: String, vararg args: Any?) = prepared(sql, args) { it.execute(); Unit }

    override fun insert(sql: String, vararg args: Any?): Long {
        run(sql, *args)
        return query("SELECT last_insert_rowid()") { it.long(0) }[0]
    }

    override fun <T> query(sql: String, vararg args: Any?, row: (Row) -> T): List<T> = prepared(sql, args) { s ->
        val r = s.executeQuery()
        generateSequence { if (r.next()) row(Jdbc(r)) else null }.toList()
    }

    override fun <T> atomic(body: () -> T): T {
        if (!c.autoCommit) return body() // ya va dentro de otra
        c.autoCommit = false
        try {
            return body().also { c.commit() }
        } catch (e: Throwable) {
            c.rollback()
            throw e
        } finally {
            c.autoCommit = true
        }
    }

    private class Jdbc(private val r: ResultSet) : Row {
        override fun text(i: Int): String? = r.getString(i + 1)
        override fun long(i: Int) = r.getLong(i + 1)
        override fun real(i: Int) = r.getDouble(i + 1)
    }
}

/** Una carpeta de la PC haciendo de memoria del teléfono. */
class Folder(private val root: File) : Files {
    override var allowed = true
    var broken = false
    var away: String? = null
    val opened = AtomicInteger()
    val looked = AtomicInteger()
    var looking: () -> Unit = {}

    override fun list(): List<Found> {
        if (broken) throw IllegalStateException("se cayó MediaStore")
        return root.walk().filter { it.isFile && it.extension in AUDIO && !gone(it.path) }.sorted()
            .map { Found(it.path, it.lastModified(), it.length(), it.path.hashCode().toLong()) }.toList()
    }

    override fun lists(): List<Found> {
        if (broken) throw IllegalStateException("se cayó MediaStore")
        return root.walk().filter { it.isFile && it.extension in setOf("m3u", "m3u8") }.sorted().map { Found(it.path, it.lastModified(), it.length(), 0) }.toList()
    }

    override fun open(path: String): FileInput {
        opened.incrementAndGet()
        return FileInput(RandomAccessFile(path, "r"))
    }

    /** Como Android: en la carpeta de la pista, y nada más archivos .jpg y .png. */
    override fun pictured(s: Song): Boolean {
        looked.incrementAndGet()
        looking()
        return File(s.path).parentFile.listFiles()!!.any { it.extension.lowercase() in setOf("jpg", "png") }
    }

    private fun gone(path: String) = away.let { it != null && path.startsWith(it) }
    override fun away(path: String) = gone(path)
    override var volumes = mapOf(root.path to "Memoria")
    override val roots get() = listOf(root.path)
}

fun same(name: String, want: Any?, got: Any?) = if (equal(want, got)) null else "$name\n  quería $want\n  obtuvo $got"

/** Lo mismo dicho en JSON: 1 y 1.0 son el mismo número. El org.json de Android no trae su propia comparación. */
private fun equal(a: Any?, b: Any?): Boolean = when {
    a is JSONObject && b is JSONObject -> a.keys().asSequence().toSet() == b.keys().asSequence().toSet() && a.keys().asSequence().all { equal(a.opt(it), b.opt(it)) }
    a is JSONArray && b is JSONArray -> a.length() == b.length() && (0 until a.length()).all { equal(a.opt(it), b.opt(it)) }
    a is Number && b is Number -> a.toDouble() == b.toDouble()
    else -> a == b
}

/** Como lista: el de Android no se deja recorrer. */
fun JSONArray.all() = List(length()) { get(it)!! }

fun check(problems: List<String?>) = problems.filterNotNull().let { assertTrue(it.isEmpty(), it.joinToString("\n")) }
