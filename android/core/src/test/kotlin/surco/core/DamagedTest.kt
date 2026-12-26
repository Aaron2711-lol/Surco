package surco.core

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import kotlin.random.Random
import kotlin.test.Test
import kotlin.test.assertTrue

/** En un teléfono hay de todo. Un archivo dañado puede quedarse sin etiquetas, pero nunca tirar la app ni trabarla. */
class DamagedTest {
    private val source = File(System.getProperty("surco.contrato")).walk().filter { it.isFile && it.extension in AUDIO }.sorted().toList()
    private val copy = File.createTempFile("surco", null).also { it.deleteOnExit() }

    @Test fun damagedFilesNeverBreakTheReader() {
        val luck = Random(7)
        val problems = ArrayList<String>()
        var slowest = 0L
        for (f in source) {
            val good = f.readBytes()
            repeat(60) { n ->
                val bad = good.copyOf(if (n % 3 == 0) luck.nextInt(good.size + 1) else good.size)
                // Los daños caen casi siempre en el principio, que es donde van las etiquetas
                if (bad.isNotEmpty()) repeat(luck.nextInt(1, 12)) {
                    bad[luck.nextInt(minOf(bad.size, if (luck.nextInt(4) == 0) bad.size else 600))] = if (luck.nextBoolean()) -1 else luck.nextInt(256).toByte()
                }
                copy.writeBytes(bad)
                val t = System.nanoTime()
                try {
                    read(copy, f.extension)
                } catch (e: Throwable) {
                    if (e !is IOException) problems += "${f.name} #$n: $e\n    ${e.stackTrace.filter { "surco" in it.className }.take(3).joinToString("\n    ")}"
                }
                slowest = maxOf(slowest, System.nanoTime() - t)
            }
        }
        println("${source.size * 60} archivos dañados, el más lento tardó ${slowest / 1_000_000} ms")
        assertTrue(problems.isEmpty(), "${problems.size} problemas\n" + problems.distinctBy { it.substringAfter('#').substringAfter(' ') }.take(12).joinToString("\n"))
        assertTrue(slowest < 2_000_000_000, "Un archivo dañado tardó ${slowest / 1_000_000} ms")
    }

    private fun read(f: File, ext: String) {
        val tags = FileInput(RandomAccessFile(f, "r")).use { readTags(it, ext) }
        val song = song(Found(f.path, 1, f.length(), 1), tags)
        assemble(listOf(song), listOf(f.parent), emptySet())
        val files = object : Files {
            override val allowed = true
            override fun list() = emptyList<Found>()
            override fun lists() = emptyList<Found>()
            override fun open(path: String) = FileInput(RandomAccessFile(path, "r"))
            override fun away(path: String) = false
            override val roots = listOf(f.parent)
        }
        picture(files, song)
        findLyrics(f)
    }
}
