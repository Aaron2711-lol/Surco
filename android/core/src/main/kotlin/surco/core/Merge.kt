package surco.core

/**
 * Junta lo que le hicieron a una lista en el teléfono y en la computadora desde la última vez (phoneWas, pcWas). onPc: las canciones que
 * la computadora tiene ahora; que le falte una de otra no quiere decir que la hayan quitado de la lista.
 */
fun merge(phone: List<String>, phoneWas: List<String>, pc: List<String>, pcWas: List<String>, onPc: (String) -> Boolean): List<String> {
    val out = (phoneWas - phone.toSet()).toSet() + (pcWas - pc.toSet()).filter(onPc)
    // El orden es el de quien la reacomodó; si fueron los dos, el del teléfono
    val all = if (moved(pcWas, pc) && !moved(phoneWas, phone)) weave(pc, phone) else weave(phone, pc)
    return all.filter { it !in out }
}

private fun moved(was: List<String>, now: List<String>): Boolean {
    val a = was.toSet()
    val b = now.toSet()
    return was.filter { it in b } != now.filter { it in a }
}

/** La lista main, con lo que solo está en other: al final si allá iba después de todo, y si no, detrás de lo que allá lo antecede. */
private fun weave(main: List<String>, other: List<String>): List<String> {
    val have = main.toSet()
    val last = other.indexOfLast { it in have }
    val after = HashMap<String?, MutableList<String>>()
    var before: String? = null
    for (k in other.take(last + 1)) if (k in have) before = k else after.getOrPut(before) { ArrayList() } += k
    return after[null].orEmpty() + main.flatMap { listOf(it) + after[it].orEmpty() } + other.drop(last + 1)
}
