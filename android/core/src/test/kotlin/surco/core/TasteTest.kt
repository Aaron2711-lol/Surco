package surco.core

import org.json.JSONObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Cómo quiere el sonido: tal cual, o con arreglos. Una cosa o la otra. */
class TasteTest {
    private val store = Store(JdbcSql())
    private val taste = Taste(store)
    private fun set(json: String) = taste.receive(JSONObject(json))

    @Test fun atFirstNothingIsDoneToTheMusic() {
        assertFalse(taste.exact || taste.even || taste.touched)
        assertEquals(0, taste.blend)
    }

    @Test fun oneThingOrTheOther() {
        set("""{"parejo":true,"mezcla":6}""")
        assertTrue(taste.even && taste.blend == 6 && taste.touched && !taste.exact)
        set("""{"exacta":true}""")
        assertTrue(taste.exact && !taste.even && taste.blend == 0 && !taste.touched)
        set("""{"mezcla":3}""")
        assertTrue(!taste.exact && taste.blend == 3 && !taste.even)
        set("""{"exacta":true}""")
        set("""{"parejo":true}""")
        assertTrue(!taste.exact && taste.even && taste.blend == 0)
    }

    @Test fun turningSomethingOffLeavesTheRestAlone() {
        set("""{"exacta":true}""")
        set("""{"parejo":false,"mezcla":0}""")
        assertTrue(taste.exact)
        set("""{"exacta":false}""")
        assertFalse(taste.exact || taste.touched)
    }

    @Test fun itIsRemembered() {
        set("""{"parejo":true,"mezcla":12}""")
        Taste(store).let { assertTrue(it.even && it.blend == 12 && !it.exact) }
        set("""{"exacta":true}""")
        Taste(store).let { assertTrue(!it.even && it.blend == 0 && it.exact) }
    }

    @Test fun nonsenseIsIgnored() {
        set("""{"parejo":true,"mezcla":4}""")
        for (bad in listOf("""{}""", """{"parejo":"x","mezcla":"y"}""", """{"exacta":null}""")) set(bad)
        assertTrue(taste.even && taste.blend == 4)
        set("""{"mezcla":500}""")
        assertEquals(12, taste.blend)
        set("""{"mezcla":-1}""")
        assertEquals(0, taste.blend)
    }

    @Test fun whatThePageIsTold() {
        set("""{"parejo":true}""")
        val shelf = Shelf(emptyList())
        check(listOf(same("sonido", JSONObject("""{"ev":"sonido","parejo":true,"mezcla":0,"medidas":0,"pistas":0}"""), taste.json(shelf))))
    }
}
