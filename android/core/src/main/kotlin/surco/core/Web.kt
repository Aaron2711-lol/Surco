package surco.core

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InterruptedIOException
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.URI
import java.net.URISyntaxException
import java.net.URL
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

private const val BIGGEST_REPLY = 32 shl 20

/** Falló algo allá afuera: la red, la computadora o el servicio. El mensaje es para el usuario. */
open class Trouble(message: String) : Exception(message)

/** No contestó: puede que después sí. busy: está ahí, pero se tarda. */
class Away(message: String, val busy: Boolean = false) : Trouble(message)

/** Contestó que la contraseña no es esa. */
class Barred(message: String) : Trouble(message)

/** Contestó que eso ya no lo tiene. */
class Gone(message: String) : Trouble(message)

/** Lo que contestó un servidor. */
class Reply(val code: Int, val text: String, val header: (String) -> String? = { null })

/** Por donde Surco sale a la red. Con body es un POST; sin él, un GET. SocketTimeoutException: sí está ahí, pero no acabó a tiempo. */
fun interface Web {
    fun ask(url: String, body: ByteArray?, headers: Map<String, String>): Reply

    /** Lo mismo, pero la música y las portadas van a un archivo: completas o nada. La respuesta trae texto solo si no era eso. keep: ¿sigo? */
    fun fetch(url: String, body: ByteArray?, headers: Map<String, String>, to: File, keep: () -> Boolean): Reply = throw UnsupportedOperationException()
}

/** La red de verdad. Sin cifrar, solo con la casa; y no se deja mandar a otro lado. */
object Http : Web {
    override fun ask(url: String, body: ByteArray?, headers: Map<String, String>) = open(url, body, headers, ::read)

    override fun fetch(url: String, body: ByteArray?, headers: Map<String, String>, to: File, keep: () -> Boolean) = open(url, body, headers) { c ->
        val over = CountDownLatch(1)
        // la respuesta puede tardar un minuto: si mientras tanto ya no se quiere, otro hilo cuelga
        thread(isDaemon = true) { while (!over.await(200, TimeUnit.MILLISECONDS)) if (!keep()) return@thread c.disconnect() }
        try {
            save(c, to, keep)
        } finally {
            over.countDown()
        }
    }

    private fun save(c: HttpURLConnection, to: File, keep: () -> Boolean): Reply {
        if (c.responseCode != 200 || "json" in c.contentType.orEmpty()) return read(c)
        val size = c.contentLengthLong
        val part = File(to.path + PART)
        try {
            var got = 0L
            FileOutputStream(part).use { out ->
                val b = ByteArray(1 shl 16)
                c.inputStream.use { i ->
                    while (true) {
                        if (!keep()) throw InterruptedIOException()
                        val n = i.read(b)
                        if (n < 0) break
                        out.write(b, 0, n)
                        got += n
                    }
                }
                out.fd.sync() // si se apaga justo después, que no quede vacía
            }
            if (got != size || !part.renameTo(to)) throw IOException() // llegó a medias
        } finally {
            part.delete()
        }
        return Reply(200, "")
    }

    private fun read(c: HttpURLConnection): Reply {
        val code = c.responseCode
        val text = (if (code < 400) c.inputStream else c.errorStream)?.use { it.atMost(BIGGEST_REPLY) ?: throw IOException("Contestó demasiado") } ?: ByteArray(0)
        val seen = c.headerFields.entries.filter { it.key != null }.associate { it.key.lowercase() to it.value.last() }
        return Reply(code, text.decodeToString()) { seen[it.lowercase()] }
    }

    private fun open(url: String, body: ByteArray?, headers: Map<String, String>, read: (HttpURLConnection) -> Reply): Reply {
        val u = URL(url)
        val home = InetAddress.getAllByName(u.host).all(::isHome)
        if (!home && u.protocol != "https") throw Refused(tr("Esa dirección está fuera de tu red: para usarla tiene que empezar con https://."))
        val c = (if (home) u.openConnection(Proxy.NO_PROXY) else u.openConnection()) as HttpURLConnection
        try {
            c.connectTimeout = 5_000
            c.readTimeout = 60_000 // la computadora puede estar armando su biblioteca, o convirtiendo una canción
            c.instanceFollowRedirects = false
            c.useCaches = false
            headers.forEach(c::setRequestProperty)
            if (body != null) {
                c.doOutput = true
                c.setFixedLengthStreamingMode(body.size) // y así Java no la repite por su cuenta si se corta
            }
            try {
                c.connect()
            } catch (_: SocketTimeoutException) {
                throw ConnectException() // no está
            }
            if (body != null) c.outputStream.use { it.write(body) }
            return read(c)
        } finally {
            c.disconnect()
        }
    }
}

/** Lo que lleva al final el nombre de un archivo a medio bajar. */
internal const val PART = ".parte"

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
