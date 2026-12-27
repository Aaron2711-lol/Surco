package surco.core

import kotlin.test.Test
import kotlin.test.assertEquals

/** Una lista que cambió en el teléfono, en la computadora o en los dos. Cada letra es una canción. */
class MergeTest {
    private fun list(s: String) = s.map { "$it" }

    private fun merged(phone: String, phoneWas: String, pc: String, pcWas: String, onPc: String = "abcdefghxyz") =
        merge(list(phone), list(phoneWas), list(pc), list(pcWas)) { it in onPc }.joinToString("")

    @Test fun theFirstTimeNothingIsLost() {
        assertEquals("abc", merged("abc", "", "", ""))
        assertEquals("abc", merged("", "", "abc", ""))
        assertEquals("abcz", merged("abc", "", "caz", "")) // el orden es el del teléfono
        assertEquals("azbc", merged("abc", "", "azb", "")) // lo que solo está allá entra después de lo que allá lo antecede
        assertEquals("zab", merged("ab", "", "za", ""))
    }

    @Test fun whatOneSideDidReachesTheOther() {
        assertEquals("abcd", merged("abcd", "abc", "abc", "abc"))
        assertEquals("abcd", merged("abc", "abc", "abcd", "abc"))
        assertEquals("ac", merged("ac", "abc", "abc", "abc"))
        assertEquals("ac", merged("abc", "abc", "ac", "abc"))
        assertEquals("cab", merged("cab", "abc", "abc", "abc"))
        assertEquals("cab", merged("abc", "abc", "cab", "abc"))
        assertEquals("", merged("", "abc", "abc", "abc"))
        assertEquals("", merged("abc", "abc", "", "abc"))
    }

    @Test fun whatBothDidIsJoined() {
        assertEquals("abcyx", merged("abcy", "abc", "abcx", "abc"))
        assertEquals("b", merged("bc", "abc", "ab", "abc")) // una quitó a, la otra quitó c
        assertEquals("cbay", merged("cba", "abc", "bacy", "abc")) // las dos la reacomodaron: gana el teléfono
        assertEquals("cabx", merged("abx", "ab", "cab", "ab"))
        assertEquals("cbax", merged("abcx", "abc", "cba", "abc")) // aquí solo se agregó; el orden nuevo es el de allá
    }

    @Test fun whatTheComputerCannotHaveIsNotMissingThere() {
        assertEquals("axb", merged("axb", "axb", "ab", "ab", onPc = "ab"))
        assertEquals("axbc", merged("axb", "axb", "abc", "ab", onPc = "abc"))
        assertEquals("axb", merged("axb", "axb", "ab", "ab", onPc = "abx")) // ya la consiguió: que también la tenga en la lista
        assertEquals("abc", merged("abc", "abc", "", "abc", onPc = "")) // la computadora no encuentra su música: nadie quitó nada
        assertEquals("ac", merged("abc", "abc", "a", "abc", onPc = "ab"))
    }

    @Test fun nothingAppearsTwice() {
        assertEquals("abz", merged("ab", "ab", "abz", "abz"))
        assertEquals("abz", merged("abz", "ab", "abz", "ab"))
    }
}
