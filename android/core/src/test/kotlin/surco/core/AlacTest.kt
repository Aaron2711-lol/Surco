package surco.core

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import kotlin.random.Random
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Sin pérdida quiere decir que sale cada muestra que entró. Las hace tests/alac.py, con ffmpeg y con el codificador de Apple. */
class AlacTest {
    private val dir = File(System.getProperty("surco.contrato"), "alac")
    private val names = dir.list()!!.filter { it.endsWith(".alac") }.map { it.removeSuffix(".alac") }.sorted()

    private inner class Sample(name: String) {
        private val file = ByteBuffer.wrap(File(dir, "$name.alac").readBytes())
        val cookie = ByteArray(24).also(file::get)
        val packets = ArrayList<ByteArray>().apply { while (file.hasRemaining()) add(ByteArray(file.getInt()).also(file::get)) }
        val pcm = File(dir, "$name.pcm").readBytes()
        val alac = Alac.open(cookie)!!
        val whole = alac.channels * alac.bytes * ByteBuffer.wrap(cookie).getInt() // lo que mide un paquete completo
    }

    private fun Alac.decode(p: ByteArray) = out.copyOf(decode(p, 0, p.size))

    @Test fun everySampleIsTheOriginal() {
        assertEquals(26, names.size)
        for (name in names) {
            val s = Sample(name)
            val got = ByteArrayOutputStream().apply { for (p in s.packets) write(s.alac.decode(p)) }.toByteArray()
            val wrong = got.indices.firstOrNull { it >= s.pcm.size || got[it] != s.pcm[it] }
            assertNull(wrong, "$name: falla en el cuadro ${wrong?.div(s.alac.channels * s.alac.bytes)}, canal ${wrong?.div(s.alac.bytes)?.rem(s.alac.channels)}")
            assertEquals(s.pcm.size, got.size, name)
        }
    }

    @Test fun saysHowTheMusicIs() {
        val a = Sample("ffmpeg 24 6 6").alac
        assertEquals(listOf(24, 6, 48000, 3), listOf(a.bits, a.channels, a.rate, a.bytes))
        val b = Sample("apple 20 1").alac
        assertEquals(listOf(20, 1, 44100, 3), listOf(b.bits, b.channels, b.rate, b.bytes))
    }

    @Test fun thePacketMayComeInTheMiddleOfSomethingElse() {
        val s = Sample("apple 24 2")
        val p = s.packets[0]
        assertEquals(s.whole, s.alac.decode(ByteArray(7) { -1 } + p + ByteArray(9) { -1 }, 7, p.size))
        assertContentEquals(s.pcm.copyOf(s.whole), s.alac.out)
    }

    @Test fun aDamagedPacketIsSilence() {
        val s = Sample("ffmpeg 16 2 6")
        s.alac.decode(s.packets[0])
        assertContentEquals(ByteArray(s.whole), s.alac.decode(s.packets[1].copyOf(3)))
        assertContentEquals(s.pcm.copyOfRange(s.whole * 2, s.whole * 3), s.alac.decode(s.packets[2])) // y la música sigue
    }

    @Test fun aFileThatOnlyHasDamagedPacketsIsUseless() {
        val s = Sample("ffmpeg 16 2 6")
        val bad = ByteArray(50) { -1 }
        repeat(3) {
            repeat(10) { assertEquals(s.whole, s.alac.decode(bad, 0, bad.size)) }
            s.alac.decode(s.packets[0]) // uno bueno, y se vuelve a contar
        }
        repeat(10) { s.alac.decode(bad) }
        assertFailsWith<IOException> { s.alac.decode(bad) }
    }

    /** Un archivo dañado puede decir cualquier cosa: no debe tumbar la app ni dejarla dando vueltas. */
    @Test(timeout = 60_000) fun damagedInAnyWay() {
        val chance = Random(5)
        for (name in names) {
            val s = Sample(name)
            repeat(300) {
                val p = s.packets.random(chance).copyOf()
                repeat(chance.nextInt(1, 6)) { p[chance.nextInt(minOf(p.size, if (chance.nextBoolean()) 80 else p.size))] = chance.nextInt().toByte() }
                val size = if (chance.nextInt(4) == 0) chance.nextInt(p.size) else p.size
                try {
                    assertTrue(s.alac.decode(p, 0, size) in 1..s.whole)
                } catch (_: IOException) {
                }
            }
        }
    }

    @Test fun theSettingsMayBeDamagedToo() {
        val s = Sample("apple 16 2")
        val chance = Random(6)
        repeat(2000) {
            val alac = Alac.open(s.cookie.copyOf().also { c -> repeat(3) { c[chance.nextInt(4, 24)] = chance.nextInt().toByte() } }) ?: return@repeat
            try {
                alac.decode(s.packets.random(chance))
            } catch (_: IOException) {
            }
        }
    }

    @Test fun whatItCannotRead() {
        val good = Sample("apple 16 2").cookie
        fun with(at: Int, vararg v: Int) = Alac.open(good.copyOf().also { c -> v.forEachIndexed { i, x -> c[at + i] = x.toByte() } })
        assertNotNull(with(0))
        assertNull(Alac.open(good.copyOf(23)))
        assertNull(with(0, 0, 0, 0, 0)) // paquetes vacíos
        assertNull(with(0, 127, 0, 0, 0)) // o enormes
        assertNull(with(4, 1)) // una versión que todavía no existe
        assertNull(with(5, 12)) // bits
        assertNull(with(9, 0)) // canales
        assertNull(with(9, 9))
        assertNull(with(20, 0, 0, 0, 0)) // muestras por segundo
    }
}
