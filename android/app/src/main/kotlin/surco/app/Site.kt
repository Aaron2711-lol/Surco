package surco.app

import android.content.Intent
import android.content.ActivityNotFoundException
import android.util.Log
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.IOException
import java.io.InputStream

/** Contesta lo que pide la página: a ella le parece un servidor, pero nada sale del teléfono. */
class Site(private val app: App, private val died: () -> Unit) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val path = request.url.path ?: "/"
        return try {
            when {
                request.url.host != HOST -> missing()
                path.startsWith("/api/") -> app.api.get(path)?.let { answer("application/json", it.byteInputStream()) }
                path.startsWith("/cover/") -> app.covers.get(path.substring(7))?.let { answer("image/jpeg", it.inputStream(), keep = true) }
                else -> file(path)
            } ?: missing()
        } catch (_: IOException) {
            missing()
        } catch (e: RuntimeException) { // de aquí no puede salir un error: cerraría la app, y con ella la música
            Log.e("Surco", path, e)
            missing()
        }
    }

    private fun file(path: String): WebResourceResponse? {
        if (path == "/") return answer("text/html", page().inputStream())
        val type = TYPES[path.substringAfterLast('.')] ?: return null
        return answer(type, app.assets.open(path.substring(1)), keep = true)
    }

    /** Igual que surco.py: en inglés, la página lleva sus textos adentro. */
    private fun page(): ByteArray {
        val page = app.assets.open("index.html").use { it.readBytes() }
        val en = app.english ?: return page
        return page.decodeToString().replaceFirst("<html lang=\"es\">", "<html lang=\"en\">").replaceFirst(SLOT, SLOT + en).toByteArray()
    }

    private fun answer(type: String, body: InputStream, keep: Boolean = false) = WebResourceResponse(type, "utf-8", 200, "OK",
        mapOf("Cache-Control" to if (keep) "max-age=86400" else "no-store", "Content-Security-Policy" to CSP), body)

    private fun missing() = WebResourceResponse("text/plain", "utf-8", 404, "Not Found", emptyMap(), "".byteInputStream())

    /** Un enlace a otro sitio se abre en el navegador. */
    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
        if (request.url.host == HOST) return false
        try {
            view.context.startActivity(Intent(Intent.ACTION_VIEW, request.url))
        } catch (_: ActivityNotFoundException) {
        }
        return true
    }

    /** Android cerró la página, por falta de memoria o por un error: si no se contesta que sí, se lleva también la música. */
    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
        died()
        return true
    }

    companion object {
        const val HOST = "appassets.androidplatform.net" // reservado para esto: nunca será un sitio de verdad
        const val ORIGIN = "https://$HOST"
        private const val SLOT = "<script id=\"en\" type=\"application/json\">"
        private val TYPES = mapOf("svg" to "image/svg+xml", "woff2" to "font/woff2", "txt" to "text/plain")

        // La misma de surco.py
        private const val CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; " +
            "img-src 'self' blob: data:; media-src 'self'; font-src 'self'; connect-src 'self'; " +
            "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
    }
}
