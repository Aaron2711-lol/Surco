package surco.core

import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Volumen parejo (ReplayGain). Los archivos los inventa tests/contrato.py. */
class LoudnessTest {
    private val dir = File(System.getProperty("surco.contrato"), "volumen")
    private val both = Loudness(-9.4, 0.988553, -8.12, 1.05)

    private fun read(name: String) = File(dir, name).let { f -> Folder(dir).open(f.path).use { readTags(it, f.extension) } }.loudness

    @Test fun everyWayOfWritingIt() {
        for (f in listOf("flac.flac", "ogg.ogg", "opus.opus", "mp3.mp3", "mp3_v23.mp3", "itunes.m4a")) assertEquals(both, read(f), f)
        assertEquals(Loudness(-3.25, 0.5, null, null), read("minusculas.mp3"))
        assertEquals(Loudness(null, null, -6.0, null), read("v22.mp3"))
    }

    @Test fun opusCountsFromAnotherLevel() {
        assertEquals(Loudness(-5.0, null, 6.0, null), read("r128.opus")) // -10 y 1 respecto a -23 LUFS
        assertEquals(-1.5, read("los_dos.opus").gain)
    }

    @Test fun whatMakesNoSenseIsNotThere() {
        assertEquals(Loudness(null, null, null, null), read("nada.flac"))
        assertEquals(Loudness(null, null, 3.5, null), read("raro.flac"))
        assertEquals(null, read("imposible.flac").gain)
    }

    @Test fun theLibraryRemembersIt() {
        val library = Library(Store(JdbcSql()), Folder(dir)).also { it.scan() }
        val by = library.shelf().tracks.values.associate { File(it.song.path).name to it.song.loudness }
        assertEquals(both, by["flac.flac"])
        assertEquals(Loudness(null, null, null, null), by["nada.flac"])
        assertEquals(Loudness(-5.0, null, 6.0, null), by["r128.opus"])
    }

    @Test fun aLibraryFromAnOlderVersionIsReadAgainWithoutEmptyingIt() {
        val sql = JdbcSql()
        sql.run("CREATE TABLE tracks(path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER, media INTEGER, title TEXT, artist TEXT, albumartist TEXT, album TEXT, " +
            "genre TEXT, year TEXT, track INTEGER, disc INTEGER, duration REAL, codec TEXT, sr INTEGER, bits INTEGER, ch INTEGER, pic_off INTEGER, pic_len INTEGER, pic_mime TEXT)")
        val f = Folder(dir).list().first { it.path.endsWith("/flac.flac") }
        sql.run("INSERT INTO tracks VALUES(?,?,?,?,'De antes',NULL,NULL,NULL,NULL,NULL,0,0,1.0,'FLAC',44100,16,2,0,0,NULL)", f.path, f.mtime, f.size, f.media)
        val library = Library(Store(sql), Folder(dir))
        assertEquals(listOf("De antes"), library.shelf().tracks.values.map { it.title })
        library.scan()
        assertEquals(both, library.shelf().tracks.values.first { it.song.path == f.path }.song.loudness)
        assertEquals(library.shelf().tracks.size, Store(sql).songs().size) // y abrirla otra vez no la vuelve a ampliar
        assertTrue(Store(sql).known().values.all { it.mtime > 0 })
    }

    @Test fun howMuchToMoveEachSong() {
        fun db(x: Double) = Math.round(20 * Math.log10(x) * 100) / 100.0
        fun level(l: Loudness, disc: Boolean = false) = db(level(l, disc, -9.0).toDouble())
        assertEquals(-9.4, level(both))
        assertEquals(-8.12, level(both, disc = true))
        assertEquals(-6.0, level(Loudness(null, null, -6.0, null)), "falta el de la pista: vale el del disco")
        assertEquals(-4.0, level(Loudness(-4.0, 1.0, null, null), disc = true))
        assertEquals(-9.0, level(Loudness(null, null, null, null)), "no trae nada: como la mayoría, o sonaría de golpe más fuerte")
        assertEquals(6.0, level(Loudness(6.0, 0.25, null, null)))
        assertEquals(db(1 / 0.8), level(Loudness(6.0, 0.8, null, null)), "sin pasarse de lo máximo")
        assertEquals(0.0, level(Loudness(6.0, null, null, null)), "no se sabe cuánto cabe")
    }

    private fun song(i: Int, album: String = "b", gain: Double? = null) =
        Song("/m/$album/$i.flac", 1, 1, 1, "$album $i", "a", null, album, null, null, i, 1, 1.0, "FLAC", 44100, 16, 2, 0, 0, null, Loudness(gain, null, null, null))

    @Test fun whichSongsBelongTogether() {
        val t = Shelf(assemble(listOf(song(1), song(2), song(3), song(1, "c")), listOf("/m"))).tracks.values.associateBy { it.title }
        assertTrue(t["b 1"]!! leadsTo t["b 2"]!! && t["b 2"]!! leadsTo t["b 3"]!!)
        assertTrue(listOf("b 1" to "b 3", "b 2" to "b 1", "b 1" to "b 1", "b 3" to "c 1", "c 1" to "b 2").none { (x, y) -> t[x]!! leadsTo t[y]!! })
    }

    @Test fun whatIsUsualInALibrary() {
        fun shelf(vararg gains: Double?) = Shelf(assemble(gains.mapIndexed { i, g -> song(i, gain = g) }, listOf("/m")))
        assertEquals(-9.0, shelf(-20.0, null, -9.0, 5.0).usual)
        assertEquals(0.0, shelf(null, null).usual)
        assertEquals(0.0, Shelf(emptyList()).usual)
        assertEquals(2, shelf(-1.0, null, -2.0).measured)
    }
}
