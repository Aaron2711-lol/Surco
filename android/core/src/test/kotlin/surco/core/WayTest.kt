package surco.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull

/** «Recorrido del sonido»: lo que se entiende de lo que Android dice del Bluetooth. */
class WayTest {
    private fun text(name: String, rate: String, bits: String) =
        "{codecName:$name,mCodecType:8,mCodecPriority:8001,mSampleRate:$rate,mBitsPerSample:$bits,mChannelMode:0x2(STEREO),mCodecSpecific1:0}"

    @Test fun readsTheCodec() {
        assertEquals(Codec("SSC", 96000, 24), codecOf(text("SSC", "0x8(96000)", "0x8(8_24)"))) // así lo escribe Samsung
        assertEquals(Codec("AAC", 44100, 16), codecOf(text("AAC", "0x1(44100)", "0x1(16)")))
        assertEquals(Codec("aptX HD", 48000, 24), codecOf(text("aptX HD", "0x2(48000)", "0x2(24)")))
        assertEquals(Codec("LDAC", 96000, 32), codecOf(text("LDAC", "0x8(96000)", "0x4(32)")))
    }

    @Test fun whatIsNotDecidedIsNotTold() {
        assertEquals(Codec("SBC", null, null), codecOf(text("SBC", "0x3(44100|48000)", "0x0(NONE)")))
        assertEquals(Codec("SBC", null, null), codecOf("{codecName:SBC}"))
        for (x in listOf(null, "", "null", text("UNKNOWN CODEC(9)", "0x1(44100)", "0x1(16)"), text("INVALID CODEC", "0x0(NONE)", "0x0(NONE)"))) assertNull(codecOf(x))
    }

    @Test fun whatThePageGets() {
        val m = wayState("Audífonos", "bt", null, Codec("SSC", 96000, 24), false)
        assertEquals(listOf("camino", "Android", "Audífonos", "bt", 96000, "SSC", 96000, 24, false), listOf("ev", "sys", "name", "kind", "hz", "codec", "codecHz", "codecBits", "ask").map(m::get))
        val none = wayState(null, "bocina", 48000, null, false)
        assertEquals(48000, none.getInt("hz"))
        assertFalse(none.has("codec") || none.has("name"))
    }
}
