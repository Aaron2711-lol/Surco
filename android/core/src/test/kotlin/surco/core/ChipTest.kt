package surco.core

import kotlin.test.Test
import kotlin.test.assertEquals

/** El título junto a la hora: ahí caben unas diez letras, y si Android no alcanza a poner ni la mitad, no pone ninguna. */
class ChipTest {
    @Test fun `un título corto va completo`() {
        for (t in listOf("Norte", "Let It Happen", "El triste amor", "Yo", "")) assertEquals(t, chip(t))
    }

    @Test fun `uno largo se corta donde acaba una palabra`() {
        assertEquals("Bohemian", chip("Bohemian Rhapsody"))
        assertEquals("El triste amor", chip("El triste amor de ayer"))
        assertEquals("Yo no sé", chip("Yo no sé mañana"))
    }

    @Test fun `si la palabra no cabe, se parte`() {
        assertEquals("Supercalifragi", chip("Supercalifragilístico"))
        assertEquals("A supercalifra", chip("A supercalifragilístico")) // con «A» no se entiende nada
    }

    @Test fun `lo que va entre paréntesis sobra`() {
        assertEquals("Dreams", chip("Dreams (Remastered 2004)"))
        assertEquals("Dreams", chip("Dreams - 2004 Remaster"))
        assertEquals("Satisfaction", chip("(I Can't Get No) Satisfaction"))
        assertEquals("Mil horas", chip("Mil horas [En vivo] (feat. Los Faros)"))
        assertEquals("(Interludio de", chip("(Interludio de la noche)")) // si no hay más, es el título
    }

    @Test fun `un emoji no se parte`() {
        assertEquals("🌊".repeat(14), chip("🌊".repeat(20)))
    }
}
