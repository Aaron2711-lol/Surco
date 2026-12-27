package surco.core

import java.io.File
import java.nio.file.Files.createTempDirectory
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** La computadora con la que ya se conectó el reloj. Contra el Surco de verdad. */
class LinkTest {
    private val pc = RealPc(File(System.getProperty("surco.contrato"), "musica"))
    private val dir = createTempDirectory("surco-enlace").toFile()
    private var asked = 0
    private var found = listOf<FarPc>()
    private val nobody = FarPc("Vieja", "http://127.0.0.1:9")

    @AfterTest fun close() {
        pc.close()
        dir.deleteRecursively()
    }

    private fun link() = Link(Secrets(File(dir, "pc.json"))) { asked++; found }

    @Test fun itGoesStraightThere() {
        assertFalse(link().known)
        link().set(FarPc("Mi PC", pc.url), pc.key)
        assertTrue(link().known)
        assertEquals("Mi PC", link().name)
        assertTrue(link().reach().songs().isNotEmpty())
        assertEquals(0, asked)
    }

    @Test fun itHasAnotherAddressNow() {
        link().set(nobody, pc.key)
        found = listOf(FarPc("De alguien más", "http://127.0.0.1:10"), FarPc("Mi PC", pc.url))
        assertTrue(link().reach().songs().isNotEmpty())
        assertEquals("Mi PC", link().name)
        link().reach()
        assertEquals(1, asked) // ya la recuerda
    }

    @Test fun itIsNotThere() {
        link().set(nobody, pc.key)
        assertTrue("¿Está encendida" in assertFailsWith<Away> { link().reach() }.message!!)
        assertEquals("Vieja", link().name) // no la olvida: puede estar apagada
    }

    /** La que contesta es otra, que no conoce la contraseña: no es la suya. */
    @Test fun onlyAnotherOneIsThere() {
        link().set(nobody, "otra-clave")
        found = listOf(FarPc("De alguien más", pc.url))
        assertFailsWith<Away> { link().reach() }
        assertEquals("Vieja", link().name)
    }

    @Test fun theyChangedThePassword() {
        link().set(FarPc("Mi PC", pc.url), "otra-clave")
        assertEquals("La contraseña no es la que dice tu computadora.", assertFailsWith<Barred> { link().reach() }.message)
        assertEquals(0, asked)
    }

    @Test fun forgetting() {
        link().set(FarPc("Mi PC", pc.url), pc.key)
        link().forget()
        assertFalse(link().known)
        assertFalse(pc.key in File(dir, "pc.json").readText())
        assertFailsWith<Trouble> { link().reach() }
    }
}
