package surco.core

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.math.BigInteger
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.security.MessageDigest
import java.security.SecureRandom

/** Una computadora con Surco que contestó en la red de casa. */
class FarPc(val name: String, val url: String)

/** Pregunta en la red quién tiene Surco y junta a quienes contesten en ese rato. to: a quién; lo normal es la dirección que oyen todos. */
fun seek(socket: DatagramSocket, to: List<InetAddress>, port: Int = 4533, wait: Int = 1500): List<FarPc> {
    val found = LinkedHashMap<String, FarPc>()
    val ask = "surco?".toByteArray()
    val end = System.nanoTime() + wait * 1_000_000L
    val packet = DatagramPacket(ByteArray(1024), 1024)
    socket.broadcast = true
    socket.soTimeout = wait / 3
    while (System.nanoTime() < end) { // se puede perder en el camino: insiste
        for (a in to) try {
            socket.send(DatagramPacket(ask, ask.size, a, port))
        } catch (_: IOException) { // por esa red no se puede
        }
        try {
            while (System.nanoTime() < end) {
                packet.length = 1024
                socket.receive(packet)
                val o = try {
                    JSONObject(String(packet.data, 0, packet.length))
                } catch (_: JSONException) {
                    continue
                }
                if (o.optString("app") != "surco" || o.optInt("port") !in 1..65535 || !isHome(packet.address)) continue
                val url = "http://${packet.address.hostAddress}:${o.getInt("port")}"
                found.putIfAbsent(url, FarPc(o.optString("name").split(BLANKS).joinToString(" ").strip().cut(40), url))
            }
        } catch (_: SocketTimeoutException) {
        } catch (_: IOException) { // se fue la red
            break
        }
    }
    return found.values.toList()
}

private val BLANKS = Regex("\\s+")

/**
 * Conectarse a la computadora sin escribir la contraseña. Las dos partes acuerdan una clave (Diffie-Hellman) y enseñan el mismo número, que su
 * dueño compara: con alguien en medio saldrían distintos. Allá se acepta en «Agregar un reloj», y la contraseña llega cifrada con esa clave.
 */
class Meeting(private val url: String, private val name: String, private val web: Web = Http) {
    private var id = ""
    private var secret = BigInteger.ZERO
    private var mine = BigInteger.ZERO
    private var theirs = BigInteger.ZERO

    /** El número que también enseña la computadora. Vacío: allá todavía no le dan a «Agregar un reloj». */
    @Volatile var code = ""
        private set

    /** Lo que toca hacer ahora; hay que llamarlo cada segundo. Devuelve la contraseña cuando allá dicen que sí. */
    fun step(): String? {
        if (id.isEmpty() && !begin()) return null
        val r = say("id" to id, "key" to mine.wide().hex())
        when {
            r.optBoolean("wait") -> return null
            r.optBoolean("no") -> throw Refused(tr("En la computadora dijeron que no."))
            r.has("password") -> {
                val pad = sha("surco".toByteArray() + theirs.modPow(secret, GROUP).wide())
                return r.getString("password").chunked(2).mapIndexed { i, x -> (x.toInt(16) xor pad[i].toInt()).toByte() }.toByteArray().decodeToString()
            }
        }
        id = "" // tardó demasiado, o cerraron: otra vez desde el principio, con otro número
        code = ""
        return null
    }

    private fun begin(): Boolean {
        secret = BigInteger(256, SecureRandom())
        mine = TWO.modPow(secret, GROUP)
        val r = say("name" to name, "hash" to sha(mine.wide()).hex()) // la huella primero: ya no la puede cambiar
        if (r.optBoolean("closed")) return false
        theirs = r.optString("key").takeIf { HEX.matches(it) }?.let { BigInteger(it, 16) } ?: throw Trouble(stranger())
        if (theirs <= BigInteger.ONE || theirs >= GROUP - BigInteger.ONE) throw Trouble(stranger())
        id = r.optString("id")
        code = "%04d".format(BigInteger(1, sha(mine.wide() + theirs.wide()).copyOf(4)).toLong() % 10_000)
        return true
    }

    private fun say(vararg what: Pair<String, String>): JSONObject {
        val r = try {
            web.ask("$url/enlace", JSONObject(what.toMap()).toString().toByteArray(), mapOf("Content-Type" to "application/json"))
        } catch (_: IOException) {
            throw Away(nobody())
        }
        if (r.code == 404) throw Trouble(tr("Actualiza Surco en tu computadora: esa versión todavía no sabe conectar relojes."))
        return try {
            JSONObject(r.text)
        } catch (_: JSONException) {
            throw Trouble(stranger())
        }
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b)

    /** En 256 bytes, con sus ceros. */
    private fun BigInteger.wide() = toByteArray().let { b -> ByteArray(256).also { b.copyInto(it, maxOf(0, 256 - b.size), maxOf(0, b.size - 256)) } }

    private companion object {
        val TWO: BigInteger = BigInteger.valueOf(2)
        val HEX = Regex("[0-9a-f]{512}")
    }
}

/** El grupo 14 del RFC 3526, el mismo que MEET_P en surco.py. */
internal val GROUP = BigInteger(
    "ffffffffffffffffc90fdaa22168c234c4c6628b80dc1cd129024e088a67cc74020bbea63b139b22514a08798e3404ddef9519b3cd3a431b302b0a6df25f1437" +
        "4fe1356d6d51c245e485b576625e7ec6f44c42e9a637ed6b0bff5cb6f406b7edee386bfb5a899fa5ae9f24117c4b1fe649286651ece45b3dc2007cb8a163bf05" +
        "98da48361c55d39a69163fa8fd24cf5f83655d23dca3ad961c62f356208552bb9ed529077096966d670c354e4abc9804f1746c08ca18217c32905e462e36ce3b" +
        "e39e772c180e86039b2783a2ec07a28fb5c55df06f4c52c9de2bcbf6955817183995497cea956ae515d2261898fa051015728e5a8aacaa68ffffffffffffffff", 16)

/** La computadora con la que ya se conectó el reloj. seek: busca las que haya en la red, por si le cambiaron la dirección. */
class Link(private val secrets: Secrets, private val web: Web = Http, private val seek: () -> List<FarPc>) {
    val known get() = secrets[NAME].has("url")
    val name: String get() = secrets[NAME].optString("name")

    fun set(pc: FarPc, key: String) = secrets.edit(NAME) { put("name", pc.name).put("url", pc.url).put("key", key) }
    fun forget() = secrets.edit(NAME) { keys().asSequence().toList().forEach(::remove) }

    /** La encuentra, o dice por qué no se puede. */
    fun reach(): Pc {
        val m = secrets[NAME]
        if (!known) throw Trouble(tr("Primero conecta el reloj con tu computadora."))
        fun at(url: String) = Pc(url, m.getString("key"), web, "Surco reloj").also { it.ping() }
        try {
            return at(m.getString("url"))
        } catch (e: Away) {
            for (other in seek()) try {
                return at(other.url).also { set(other, m.getString("key")) }
            } catch (_: Trouble) { // es la de alguien más
            }
            throw e
        }
    }

    private companion object {
        const val NAME = "pc"
    }
}
