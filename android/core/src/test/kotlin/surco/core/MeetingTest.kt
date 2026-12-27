package surco.core

import org.json.JSONObject
import java.io.File
import java.math.BigInteger
import java.net.DatagramSocket
import java.net.InetAddress
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Un reloj encuentra la computadora y se conecta sin que nadie escriba la contraseña. Contra el Surco de verdad. */
class MeetingTest {
    private val pc = RealPc(File(System.getProperty("surco.contrato"), "musica"))
    private val here = listOf(InetAddress.getByName("127.0.0.1"))

    @AfterTest fun close() = pc.close()

    private fun open(on: Boolean = true) = pc.tell("/api/subsonic/meet", "open" to on)
    private fun asks() = (pc.ask("/api/subsonic") as JSONObject).getJSONObject("meet").getJSONArray("asks").all().map { it as JSONObject }
    private fun answer(yes: Boolean) = pc.tell("/api/subsonic/answer", "id" to asks().single().getString("id"), "ok" to yes)

    @Test fun itFindsTheComputer() {
        val found = DatagramSocket().use { seek(it, here, wait = 600) }
        assertEquals(listOf(pc.url), found.map { it.url }) // una vez, aunque haya preguntado varias
        assertEquals(InetAddress.getLocalHost().hostName, found[0].name)
    }

    @Test fun nobodyAnswers() = assertEquals(emptyList(), DatagramSocket().use { seek(it, here, port = 9, wait = 300) })

    /** Se va el Wi-Fi mientras pregunta. */
    @Test fun theNetworkGoesAway() {
        val gone = object : DatagramSocket() { override fun receive(p: java.net.DatagramPacket) = throw java.net.SocketException("se fue la red") }
        assertEquals(emptyList(), gone.use { seek(it, here, wait = 300) })
    }

    /** Cualquiera en la red puede contestar lo que quiera. */
    @Test fun nonsenseIsIgnored() {
        DatagramSocket(0, here[0]).use { other ->
            val said = listOf("hola", "[]", """{"app":"otra","port":4533}""", """{"app":"surco","port":99999}""", """{"app":"surco","name":"Mi\nPC${"x".repeat(100)}","port":4600}""")
            Thread {
                val p = java.net.DatagramPacket(ByteArray(64), 64)
                other.receive(p)
                for (s in said) s.toByteArray().let { other.send(java.net.DatagramPacket(it, it.size, p.socketAddress)) }
            }.start()
            val found = DatagramSocket().use { seek(it, here, port = other.localPort, wait = 600) }
            assertEquals(listOf("http://127.0.0.1:4600"), found.map { it.url })
            assertEquals("Mi PC" + "x".repeat(35), found[0].name)
        }
    }

    @Test fun theNumbersMatchAndThePasswordArrives() {
        val m = Meeting(pc.url, "Reloj de prueba")
        assertNull(m.step())
        assertEquals("", m.code) // en la computadora todavía no le dan a «Agregar un reloj»
        open()
        assertNull(m.step())
        assertTrue(Regex("[0-9]{4}").matches(m.code), m.code)
        assertEquals(listOf("Reloj de prueba" to m.code), asks().map { it.getString("name") to it.getString("code") })
        assertNull(m.step())
        answer(true)
        assertEquals(pc.key, m.step())
        assertTrue(Pc(pc.url, m.step()!!).songs().isNotEmpty())
    }

    @Test fun theySaidNo() {
        open()
        val m = Meeting(pc.url, "Reloj")
        m.step()
        answer(false)
        assertFailsWith<Refused> { m.step() }
    }

    @Test fun theyClosedAndOpenedAgain() {
        open()
        val m = Meeting(pc.url, "Reloj")
        m.step()
        val before = m.code
        open(false)
        assertNull(m.step())
        assertEquals("", m.code)
        open()
        m.step()
        assertEquals(m.code, asks().single().getString("code"))
        assertNotEquals("" to before, m.code to before)
        answer(true)
        assertEquals(pc.key, m.step())
    }

    @Test fun whoAnswersIsNotSurco() {
        for (said in listOf("<html>El módem</html>", "{}", """{"id":"x"}""", """{"id":"x","key":"zz"}""", """{"id":"x","key":"${"0".repeat(512)}"}""", """{"id":"x","key":"${"f".repeat(512)}"}"""))
            assertEquals("En esa dirección no contestó Surco.", assertFailsWith<Trouble>(said) { Meeting("http://x", "Reloj") { _, _, _ -> Reply(200, said) }.step() }.message)
        assertTrue("¿Está encendida" in assertFailsWith<Trouble> { Meeting("http://127.0.0.1:9", "Reloj").step() }.message!!)
    }

    /** Una versión anterior de Surco no sabe de relojes. */
    @Test fun anOlderSurco() = assertEquals("Actualiza Surco en tu computadora: esa versión todavía no sabe conectar relojes.",
        assertFailsWith<Trouble> { Meeting("http://x", "Reloj") { _, _, _ -> Reply(404, "<html>") }.step() }.message)

    @Test fun theSameGroupOnBothSides() {
        val p = (Regex("MEET_P = int\\(((?:\\s*\"[0-9a-f]+\")+)").find(File(System.getProperty("surco.programa")).readText())!!.groupValues[1])
        assertEquals(BigInteger(p.filter { it in "0123456789abcdef" }, 16), GROUP)
    }
}
