package surco.core

import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.URI
import java.net.URISyntaxException
import java.net.URL

private const val BIGGEST_REPLY = 32 shl 20

/** Falló algo allá afuera: la red, la computadora o el servicio. El mensaje es para el usuario. */
class Trouble(message: String) : Exception(message)

/** Lo que contestó un servidor. */
class Reply(val code: Int, val text: String, val header: (String) -> String? = { null })

/** Por donde Surco sale a la red. Con body es un POST; sin él, un GET. */
fun interface Web {
    fun ask(url: String, body: ByteArray?, headers: Map<String, String>): Reply
}

/** La red de verdad. Sin cifrar, solo con la casa; y no se deja mandar a otro lado. */
object Http : Web {
    override fun ask(url: String, body: ByteArray?, headers: Map<String, String>): Reply {
        val u = URL(url)
        val home = InetAddress.getAllByName(u.host).all(::isHome)
        if (!home && u.protocol != "https") throw Refused(tr("Esa dirección está fuera de tu red: para usarla tiene que empezar con https://."))
        val c = (if (home) u.openConnection(Proxy.NO_PROXY) else u.openConnection()) as HttpURLConnection
        try {
            c.connectTimeout = 5_000
            c.readTimeout = 60_000 // la computadora puede estar armando su biblioteca
            c.instanceFollowRedirects = false
            c.useCaches = false
            headers.forEach(c::setRequestProperty)
            if (body != null) {
                c.doOutput = true
                c.setFixedLengthStreamingMode(body.size) // y así Java no la repite por su cuenta si se corta
                c.outputStream.use { it.write(body) }
            }
            val code = c.responseCode
            val text = (if (code < 400) c.inputStream else c.errorStream)?.use { it.atMost(BIGGEST_REPLY) ?: throw IOException("Contestó demasiado") } ?: ByteArray(0)
            val seen = c.headerFields.entries.filter { it.key != null }.associate { it.key.lowercase() to it.value.last() }
            return Reply(code, text.decodeToString()) { seen[it.lowercase()] }
        } finally {
            c.disconnect()
        }
    }
}

/** ¿Es una dirección de la casa, o de una red privada como Tailscale? */
internal fun isHome(a: InetAddress): Boolean {
    val b = a.address
    return a.isSiteLocalAddress || a.isLinkLocalAddress || a.isLoopbackAddress ||
        b.size == 4 && b[0].toInt() == 100 && (b[1].toInt() and 0xC0) == 64 || b.size == 16 && (b[0].toInt() and 0xFE) == 0xFC
}

/**
 * La dirección de una computadora como la escribe la gente, y la contraseña si venía con ella: el código QR de Surco es la dirección con la
 * contraseña detrás del «#».
 */
fun readAddress(typed: String): Pair<String, String?> {
    val text = typed.strip()
    val u = try {
        URI(if ("://" in text) text else "http://$text")
    } catch (_: URISyntaxException) {
        null
    }
    val scheme = u?.scheme?.lowercase()
    if (u?.host == null || u.rawUserInfo != null || scheme !in setOf("http", "https", "surco")) throw Refused(tr("Esa dirección no está bien escrita."))
    val port = if (u.port >= 0) ":${u.port}" else if (scheme == "https") "" else ":4533"
    return "${if (scheme == "https") "https" else "http"}://${u.host}$port${u.rawPath.trimEnd('/')}" to u.fragment?.ifEmpty { null }
}
