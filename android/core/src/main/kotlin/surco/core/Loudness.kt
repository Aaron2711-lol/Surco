package surco.core

import kotlin.math.abs
import kotlin.math.pow

/**
 * El volumen que le midieron a una pista y a su disco (ReplayGain): cuántos decibeles hay que moverla para que suene como las demás, y
 * su muestra más alta, donde 1 es lo máximo. null: el archivo no lo dice.
 */
data class Loudness(val gain: Double?, val peak: Double?, val albumGain: Double?, val albumPeak: Double?)

/**
 * Por cuánto multiplicar una pista para que suene tan fuerte como las demás. disc: está sonando su disco, y entonces se mueve completo:
 * una canción tranquila debe seguir siéndolo junto a las otras. usual: lo de la mayoría, para las que no lo traen.
 */
fun level(l: Loudness, disc: Boolean, usual: Double): Float {
    val gain = (if (disc) l.albumGain ?: l.gain else l.gain ?: l.albumGain) ?: usual
    val peak = (if (disc) l.albumPeak ?: l.peak else l.peak ?: l.albumPeak) ?: 1.0
    return minOf(10.0.pow(gain / 20), 1 / peak).toFloat()
}

/** Junta lo que van diciendo las etiquetas de un archivo. */
internal class Measures {
    private val said = HashMap<String, Double>()

    fun hear(tag: String, value: String) {
        val key = tag.uppercase()
        if (KEY.matches(key) && key !in said) NUMBER.find(value)?.value?.replace(',', '.')?.toDoubleOrNull()?.let { said[key] = it }
    }

    fun loudness() = Loudness(gain("TRACK"), peak("TRACK"), gain("ALBUM"), peak("ALBUM"))

    /** Opus cuenta en partes de 256 y desde -23 LUFS; los demás, desde -18. */
    private fun gain(of: String) = (said["REPLAYGAIN_${of}_GAIN"] ?: said["R128_${of}_GAIN"]?.let { it / 256 + 5 })?.takeIf { abs(it) < 60 }

    private fun peak(of: String) = said["REPLAYGAIN_${of}_PEAK"]?.takeIf { it > 0 }

    private companion object {
        val KEY = Regex("REPLAYGAIN_(TRACK|ALBUM)_(GAIN|PEAK)|R128_(TRACK|ALBUM)_GAIN")
        val NUMBER = Regex("[+-]?[0-9]+(?:[.,][0-9]+)?")
    }
}
