package surco.core

import org.junit.Before
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** El escaneo: solo lee lo que cambió y nunca borra por error. */
class LibraryTest {
    private val source = File(System.getProperty("surco.contrato"), "musica")
    private val root = createTempDirectory("surco").toFile().also { it.deleteOnExit() }
    private val folder = Folder(root)
    private val store = Store(JdbcSql())
    private val library = Library(store, folder)
    private fun titles() = library.shelf().discs.flatMap { it.tracks }.map { it.title }.toSet()

    @Before fun copy() {
        source.copyRecursively(root, overwrite = true)
        library.scan()
    }

    @Test fun firstScan() {
        assertEquals(20, folder.opened.get())
        assertEquals(20, library.shelf().tracks.size)
        assertEquals(1, library.status.version)
        assertEquals("", library.status.error)
    }

    @Test fun secondScanReadsNothing() {
        library.scan()
        assertEquals(20, folder.opened.get())
        assertEquals(1, library.status.version)
    }

    @Test fun readsOnlyWhatChanged() {
        val f = File(root, "Compilados/Verano/1.mp3")
        f.writeBytes(File(root, "Compilados/Verano/2.mp3").readBytes())
        f.setLastModified(1_000_000)
        File(root, "Compilados/Verano/5.mp3").delete()
        library.scan()
        assertEquals(21, folder.opened.get())
        assertEquals(2, library.status.version)
        assertTrue("Tema 1" !in titles() && "Tema 5" !in titles() && "Tema 2" in titles())
    }

    @Test fun aMissingCardKeepsItsMusic() {
        folder.away = File(root, "Los Faros").path
        library.scan()
        assertTrue("Marea alta" in library.shelf().discs.map { it.title })
        assertEquals(1, library.status.version)
    }

    @Test fun withoutPermissionNothingIsLost() {
        folder.allowed = false
        library.scan()
        assertEquals(20, library.shelf().tracks.size)
        assertEquals("", library.status.error)
    }

    @Test fun aFailedScanKeepsTheLibraryAndSaysWhy() {
        folder.broken = true
        library.scan()
        assertEquals(20, library.shelf().tracks.size)
        assertTrue("MediaStore" in library.status.error)
        folder.broken = false
        library.scan()
        assertEquals("", library.status.error)
    }

    @Test fun aScanThatBreaksAtTheEndCanBeRepeated() {
        var broken = false
        val library = Library(Store(JdbcSql()), object : Files by folder {
            override val roots get() = if (broken) throw IllegalStateException("sin memoria") else folder.roots
        })
        library.scan()
        broken = true
        File(root, "Compilados/Verano/1.mp3").copyTo(File(root, "Compilados/Verano/9.mp3"))
        library.scan()
        assertEquals(false, library.status.scanning)
        assertTrue("sin memoria" in library.status.error)
        broken = false
        library.scan()
        assertEquals("", library.status.error)
        assertEquals(21, library.shelf().tracks.size)
    }

    @Test fun aChangeDuringTheScanIsNotMissed() {
        lateinit var library: Library
        var lists = 0
        val late = object : Files by folder {
            override fun list() = folder.list().also {
                if (lists++ == 0) { // llega una canción cuando ya se había hecho la lista, y Android avisa
                    File(root, "Compilados/Verano/1.mp3").copyTo(File(root, "Compilados/Verano/9.mp3"))
                    library.scan()
                }
            }
        }
        library = Library(Store(JdbcSql()), late)
        library.scan()
        assertEquals(2, lists)
        assertEquals(21, library.shelf().tracks.size)
        assertEquals(false, library.status.scanning)
    }

    /** Lo pide el hilo principal cuando llega algo de la computadora, y a la vez puede haber un escaneo contando sus archivos. */
    @Test fun newsFromTwoThreadsAreAllCounted() {
        val before = library.status.version
        List(2) { kotlin.concurrent.thread { repeat(20_000) { library.touch() } } }.forEach { it.join() }
        assertEquals(before + 40_000, library.status.version)
    }

    @Test fun reopeningDoesNotStartFromZero() {
        val again = Library(store, folder)
        assertEquals(1, again.status.version)
        assertEquals(library.shelf().tracks.keys, again.shelf().tracks.keys)
    }

    @Test fun looseFilesDoNotTakeTheNameOfTheStorage() {
        val disc = assemble(listOf(song(Found("/storage/emulated/0/Music/hola.mp3", 0, 1, 1), Tags()), song(Found("/storage/emulated/0/x.mp3", 0, 1, 2), Tags())),
            listOf("/storage/emulated/0/Music", "/storage/emulated/0"), setOf("/storage/emulated/0"))
        assertEquals(setOf("Artista desconocido / Music", "Artista desconocido / Sin título"), disc.map { "${it.artist} / ${it.title}" }.toSet())
    }
}
