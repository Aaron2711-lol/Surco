package surco.core

import kotlin.test.Test
import kotlin.test.assertEquals

/** La repisa de la pantalla de inicio. */
class RecentTest {
    private val store = Store(JdbcSql())
    private var recent = Recent(store)
    private val gone = HashSet<String>()
    private fun shelf(n: Int, vararg more: String) = recent.shelf(n, { it !in gone }) { more.asSequence() }

    @Test fun theNewOneEntersOnTheLeft() {
        listOf("a", "b", "c").forEach(recent::put)
        assertEquals(listOf("c", "b", "a"), shelf(5))
    }

    /** Volver a tocar un lomo no mueve los demás. */
    @Test fun eachOneKeepsItsPlace() {
        listOf("a", "b", "c", "a").forEach(recent::put)
        assertEquals(listOf("c", "b", "a"), shelf(3))
        assertEquals(listOf("c", "a"), shelf(2)) // sale el que lleva más tiempo sin ponerse
    }

    @Test fun whatIsMissingIsFilledOnce() {
        recent.put("a")
        assertEquals(listOf("a", "x", "y"), shelf(3, "x", "a", "y", "z"))
        assertEquals(listOf("a", "x", "y"), shelf(3, "m", "n")) // aunque después se oiga otra cosa
        assertEquals(listOf("a", "x", "y", "m"), shelf(4, "m", "n"))
        recent.put("b")
        assertEquals(listOf("b", "a", "x"), shelf(3)) // de los que completaban, sale el menos reciente
    }

    @Test fun whatIsNoLongerThere() {
        listOf("a", "b", "c").forEach(recent::put)
        gone += "b"
        assertEquals(listOf("c", "a"), shelf(3))
        assertEquals(listOf("c", "a", "x"), shelf(3, "x"))
        gone -= "b" // solo habían sacado la tarjeta de memoria
        assertEquals(listOf("c", "b", "a", "x"), shelf(9))
    }

    @Test fun itIsRemembered() {
        listOf("a", "b", "a").forEach(recent::put)
        shelf(3, "x")
        recent = Recent(store)
        assertEquals(listOf("b", "a", "x"), shelf(9))
        recent.put("c")
        assertEquals(listOf("c", "a"), shelf(2))
    }

    @Test fun itDoesNotGrowForever() {
        for (i in 1..200) recent.put("$i")
        assertEquals((200 downTo 1).take(Recent.MOST).map { "$it" }, shelf(999))
    }

    @Test fun whatWasSavedIsNotUnderstood() {
        for (bad in listOf("", "{", "[1,2]", """[["a"]]""", """{"a":1}""")) {
            store.keep("recientes", bad)
            recent = Recent(store)
            assertEquals(listOf("x"), shelf(1, "x"), bad)
        }
    }

    @Test fun whatWasHeardLately() {
        var now = 0.0
        val store = Store(JdbcSql()) { ++now }
        listOf("a", "b", "a", "c").forEach(store::played)
        store.share(listOf(Shared("d", 9, 9))) // se oyó en la computadora, y no se sabe cuándo
        assertEquals(listOf("c", "a", "b"), store.lately(9))
        assertEquals(listOf("c"), store.lately(1))
    }

    @Test fun whatFillsIt() {
        fun song(album: String, n: Int, time: Long) =
            Song("/m/$album/$n.flac", time, 1, 1, "$n", "Alguien", null, album, null, null, n, 1, 60.0, "FLAC", 44100, 16, 2, 0, 0, null, Loudness(null, null, null, null))
        val shelf = Shelf(assemble(listOf(song("Viejo", 1, 10), song("Oído", 1, 5), song("Oído", 2, 6), song("Nuevo", 1, 20), song("Nuevo", 2, 90), song("Medio", 1, 50)), listOf("/m")))
        val heard = listOf("alguien|oído|2", "alguien|ya no está|1", "alguien|viejo|1", "alguien|oído|1")
        assertEquals(listOf("Oído", "Viejo", "Nuevo", "Medio"), shelf.before(heard).map { shelf.byId[it.removePrefix("disco:")]!!.title }.toList())
    }
}
