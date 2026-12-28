package surco.core

import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Qué cabe en el widget. */
class WidgetTest {
    @Test fun theUsualSizes() {
        // Los de un teléfono: una cuadrícula de 4 columnas
        assertEquals(Fit(Form.STRIP, 57, words = true, lines = 1, next = true, back = false, spines = 0, tall = 0), arrange(345, 77))
        assertEquals(Form.TABLE, arrange(345, 200).form)
        assertEquals(Form.PILE, arrange(165, 200).form)
        assertEquals(Form.TABLE, arrange(352, 339).form) // la pantalla de afuera de un Flip
        assertEquals(Form.PILE, arrange(345, 500).form)
        assertEquals(Form.TABLE, arrange(553, 117).form) // el teléfono acostado
        assertEquals(Form.STRIP, arrange(553, 51).form)
    }

    /** Junto al botón queda poco: el título va en dos renglones. */
    @Test fun aNarrowOneBreaksTheTitle() {
        assertEquals(2, arrange(165, 200).lines)
        assertEquals(2, arrange(130, 130).lines)
        assertEquals(1, arrange(345, 500).lines)
    }

    @Test fun theLedgeNeedsRoom() {
        assertEquals(0, arrange(345, 150).spines)
        assertTrue(arrange(345, 200).let { it.spines == 7 && it.tall >= SPINE })
        assertEquals(0, arrange(165, 190).spines)
        assertTrue(arrange(165, 300).let { it.spines == 3 && it.tall >= SPINE })
        assertTrue(arrange(800, 400).spines in 15..20)
    }

    @Test fun whatIsLeftOutFirst() {
        fun row(w: Int) = arrange(w, 77).let { listOf(it.words, it.next, it.back) }
        assertEquals(listOf(false, false, false), row(180))
        assertEquals(listOf(true, false, false), row(260))
        assertEquals(listOf(true, true, false), row(340))
        assertEquals(listOf(true, true, true), row(420))
    }

    /** El de 3 × 1 de un Flip7: sin lugar para un título que se lea, «siguiente» no deja el hueco vacío. */
    @Test fun aButtonWhereNoTitleFits() {
        assertEquals(Fit(Form.STRIP, 84, words = false, lines = 1, next = true, back = false, spines = 0, tall = 0), arrange(252, 104))
    }

    /** Nada se encima ni se sale, mida lo que mida. */
    @Test fun everythingFits() {
        for (w in 110..900 step 7) for (h in 40..900 step 7) {
            val f = arrange(w, h)
            val at = "$w × $h: $f"
            val deck = f.side * (1 + OUT)
            val buttons = BUTTON * listOf(true, f.next, f.back).count { it }
            assertTrue(f.side >= 20, at)
            when (f.form) {
                Form.STRIP -> {
                    assertTrue(f.side + 2 * f.pad <= h, at)
                    assertTrue(deck + buttons + 2 * f.pad + (if (f.words) GAP + WORDS else 0) <= w, at)
                }
                Form.PILE -> {
                    assertTrue(deck + 2 * f.pad <= w, at)
                    assertTrue(buttons + (if (f.words) WORDS / 2 else 0) + 2 * f.pad <= w, at)
                    assertTrue(f.side + GAP + BUTTON + (if (f.spines > 0) f.tall + LEDGE + GAP else 0) + 2 * f.pad <= h, at)
                }
                Form.TABLE -> {
                    assertTrue(deck + GAP + maxOf(buttons, WORDS) + 2 * f.pad <= w, at)
                    assertTrue(maxOf(f.side, TEXT * f.lines + TEXT + BUTTON) + (if (f.spines > 0) f.tall + LEDGE + GAP else 0) + 2 * f.pad <= h, at)
                }
            }
            if (f.spines > 0) assertTrue((w - 2 * f.pad) / f.spines >= 44 && f.tall >= SPINE, at) else assertEquals(0, f.tall, at)
        }
    }

    /** Los mismos colores que la página les pone a los discos sin portada. */
    @Test fun discsWithoutACover() {
        val page = File(System.getProperty("surco.programa")).resolveSibling("web/index.html").readText()
        val colors = Regex("const FALL=\\[(.*?)]").find(page)!!.groupValues[1].split(',').map { it.trim('\'') }
        fun js(s: String): Int { // hash() de la página
            var h = 0
            for (c in s) h = h * 31 + c.code
            return if (h < 0) -h else h
        }
        for (name in listOf("FarosMarea Alta", "Nocturnos", "", "ñandú 東京")) assertEquals(colors[js(name) % colors.size], "#%06x".format(plain(name) and 0xFFFFFF), name)
        assertEquals(0xFF, plain("x") ushr 24)
    }
}
