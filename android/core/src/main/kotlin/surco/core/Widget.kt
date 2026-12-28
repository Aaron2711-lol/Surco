package surco.core

import kotlin.math.abs
import kotlin.math.ceil

/** Las tres maneras de acomodar el widget: en un renglón, una cosa sobre otra, o la funda a un lado y los controles al otro. */
enum class Form { STRIP, PILE, TABLE }

/**
 * Qué cabe en el widget de la pantalla de inicio, en dp. side: el lado de la funda. words: el título, de hasta lines renglones, y el artista.
 * spines: cuántos lomos hay en la repisa, y tall, qué tan altos; 0 si no hay repisa.
 */
data class Fit(
    val form: Form, val side: Int, val words: Boolean, val lines: Int, val next: Boolean, val back: Boolean, val spines: Int, val tall: Int,
) {
    /** Lo que se deja libre en la orilla. */
    val pad get() = if (form == Form.STRIP) THIN else PAD
}

const val OUT = .3 // cuánto se asoma el disco de su funda, como en la página cuando suena
const val GAP = 10 // entre una cosa y otra
const val BUTTON = 48
const val LEDGE = 4 // el grueso de la repisa
internal const val TEXT = 20 // un renglón
internal const val WORDS = 96 // lo menos que sirve de ancho para leer un título
internal const val SPINE = 56 // y de alto para leer un lomo
private const val PAD = 12
private const val THIN = 10 // con menos, las esquinas redondas alcanzan a la funda
private const val WIDE = 44 // un lomo, para el dedo
private const val MOST = 20
private const val TALLEST = 320
private const val TALK = 2 * TEXT + BUTTON // el título, el artista y los botones

/** Lo que mide la funda con el disco afuera. */
fun deck(side: Int) = ceil(side * (1 + OUT)).toInt()

/** El lado de la funda más grande que, con el disco afuera, cabe en ese ancho. */
private fun sleeve(w: Int) = (w / (1 + OUT)).toInt()

fun arrange(w: Int, h: Int): Fit {
    if (h < TALK + 2 * PAD || w < 250 && h < 130) {
        val side = minOf(h - 2 * THIN, 84, sleeve(w - 2 * THIN - BUTTON))
        val rest = w - 2 * THIN - deck(side) - BUTTON - GAP
        // donde no cabe un título que se lea, «siguiente» ocupa el hueco
        return Fit(Form.STRIP, side, rest >= WORDS, 1, next = rest >= 120 + BUTTON || rest in BUTTON until WORDS, back = rest >= 130 + 2 * BUTTON, 0, 0)
    }
    val inner = w - 2 * PAD
    val shelf = LEDGE + GAP
    val spines = minOf(inner / WIDE, MOST)
    if (w < 250 || h > 1.2 * w) {
        val room = h - 2 * PAD - BUTTON - GAP
        val most = minOf(sleeve(inner), room)
        // si por poco no cabe la repisa, la funda le cede algo
        val side = if (room - most < SPINE + shelf && room - SPINE - shelf >= most * .85) room - SPINE - shelf else most
        val tall = (room - side - shelf).coerceAtMost(TALLEST).takeIf { it >= SPINE } ?: 0
        val next = inner >= 2 * BUTTON + 84
        return Fit(Form.PILE, side, inner >= BUTTON + WORDS / 2, if (next) 1 else 2, next, back = inner >= 3 * BUTTON + WORDS, if (tall > 0) spines else 0, tall)
    }
    val room = h - 2 * PAD
    val most = minOf(maxOf(TALK, sleeve(inner - GAP - 3 * BUTTON)), sleeve(inner - GAP - WORDS))
    val tall = if (room < TALK + SPINE + shelf) 0
        else maxOf(((room - shelf) * .44).toInt(), room - shelf - most).coerceIn(SPINE, minOf(TALLEST, room - shelf - TALK))
    val top = if (tall > 0) room - shelf - tall else room
    val side = minOf(top, most)
    val right = inner - deck(side) - GAP
    return Fit(Form.TABLE, side, true, if (top >= TALK + TEXT) 2 else 1, next = right >= 2 * BUTTON, back = right >= 3 * BUTTON, if (tall > 0) spines else 0, tall)
}

/** Para los discos sin portada: los colores que les pone la página (FALL en web/index.html). */
private val PLAIN = intArrayOf(0x2F4A5C, 0x8C3B2E, 0xC9A24A, 0x3F5E45, 0x6B4A7A, 0xB35D3F, 0x25303B, 0x9A8F7A, 0x425B8A, 0x7D2E3E, 0x4B6B6B, 0xD08A3A, 0x5C5146, 0xA24B6A)

fun plain(name: String) = PLAIN[abs(name.hashCode() % PLAIN.size)] or (0xFF shl 24)
