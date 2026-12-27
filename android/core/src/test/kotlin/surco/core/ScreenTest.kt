package surco.core

import org.json.JSONObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Dónde se dobla el teléfono y qué tapan las cámaras de afuera. Las medidas, en píxeles de una pantalla a 2 por punto. */
class ScreenTest {
    private fun corner(x: Int, y: Int, w: Int, h: Int, page: Pair<Int, Int> = 900 to 960) = corner(Area(x, y, w, h), page.first, page.second, 2f)

    private fun fields(o: JSONObject) = o.keys().asSequence().associateWith { o.get(it).toString() }

    @Test fun `junto a las cámaras caben los controles`() {
        assertEquals(Area(500, 760, 400, 200), corner(500, 760, 400, 200))
        assertEquals(Area(0, 760, 400, 200), corner(0, 760, 400, 200)) // o del otro lado
    }

    @Test fun `lo que queda entre las cámaras y la orilla no sirve para nada`() {
        assertEquals(Area(480, 760, 420, 200), corner(480, 760, 380, 200))
        assertEquals(Area(0, 760, 440, 200), corner(50, 760, 390, 200))
    }

    @Test fun `los botones de Android ya se comieron una parte`() {
        assertEquals(Area(500, 760, 400, 160), corner(500, 760, 400, 200, page = 900 to 920))
        assertNull(corner(500, 760, 400, 200, page = 900 to 760)) // con el teclado abierto ni se ven
        assertNull(corner(500, 760, 400, 200, page = 900 to 700))
    }

    @Test fun `si no hay lugar cómodo es mejor no meterse ahí`() {
        assertNull(corner(500, 860, 400, 100), "una franja muy baja")
        assertNull(corner(500, 500, 400, 460), "taparían media página")
        assertNull(corner(300, 760, 300, 200), "en medio: no queda lugar de ningún lado")
        assertNull(corner(380, 760, 520, 200), "queda muy angosto")
        assertNull(corner(500, 300, 400, 200), "no llegan hasta abajo")
    }

    @Test fun `un teléfono normal de cabeza se queda como siempre`() {
        assertNull(corner(0, 1690, 160, 130, page = 820 to 1820))
        assertNull(corner(0, 700, 160, 130, page = 1820 to 830)) // acostado
    }

    @Test fun `el mensaje para la página cuenta desde su esquina`() {
        val m = JSONObject(screen(Fold(upright = false, from = 1260, to = 1300, splits = true), Area(500, 760, 400, 200), left = 10, top = 60))
        assertEquals("pantalla", m.getString("ev"))
        assertEquals(mapOf("eje" to "h", "de" to "1200", "a" to "1240", "separa" to "true"), fields(m.getJSONObject("pliegue")))
        assertEquals("[500,760,400,200]", m.getJSONArray("camaras").toString())
        val v = JSONObject(screen(Fold(upright = true, from = 690, to = 690, splits = false), null, left = 10, top = 60))
        assertEquals(mapOf("eje" to "v", "de" to "680", "a" to "680", "separa" to "false"), fields(v.getJSONObject("pliegue")))
        assertTrue(v.has("camaras") && v.isNull("camaras"))
        assertEquals(mapOf("ev" to "pantalla", "pliegue" to "null", "camaras" to "null"), fields(JSONObject(screen(null, null, 0, 0))))
    }
}
