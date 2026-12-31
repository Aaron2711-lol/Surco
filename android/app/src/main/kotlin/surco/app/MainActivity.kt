package surco.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.SearchManager
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.IntentSender
import android.content.res.Configuration
import android.graphics.Insets
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.provider.Settings
import android.view.Gravity
import android.view.KeyEvent
import android.view.WindowInsets
import android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
import android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
import android.webkit.WebView
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import android.window.OnBackInvokedDispatcher
import androidx.annotation.RequiresApi
import androidx.core.util.Consumer
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import androidx.window.java.layout.WindowInfoTrackerCallbackAdapter
import androidx.window.layout.FoldingFeature
import androidx.window.layout.WindowInfoTracker
import androidx.window.layout.WindowLayoutInfo
import com.google.common.util.concurrent.ListenableFuture
import org.json.JSONException
import org.json.JSONObject
import surco.core.Area
import surco.core.Fold
import surco.core.Wish
import surco.core.corner
import surco.core.screen
import surco.core.tr
import java.io.IOException
import kotlin.math.abs
import kotlin.math.roundToInt

/** La ventana: la página de siempre en un WebView. El contrato con ella está en android/README.md. */
class MainActivity : Activity() {
    private lateinit var frame: FrameLayout
    private var web: WebView? = null
    private var talk: ((String) -> Unit)? = null
    private var player: ListenableFuture<MediaController>? = null
    private var picked: ((Uri?) -> Unit)? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        app.trouble()?.let {
            Toast.makeText(this, it, Toast.LENGTH_LONG).show()
            return finish()
        }
        frame = FrameLayout(this)
        setContentView(frame)
        dpi = resources.configuration.densityDpi
        @Suppress("DEPRECATION") // desde Android 15 siempre es así; antes hay que pedirlo
        window.setDecorFitsSystemWindows(false)
        frame.setOnApplyWindowInsetsListener { _, insets ->
            fit(insets)
            WindowInsets.CONSUMED
        }
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, ::back)
        paint()
        if (old) outdated() // si no, la página se abre al verse la ventana
        if (state == null) asked(intent) // al rehacerse la ventana llega otra vez el mismo
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        asked(intent)
    }

    private var link: String? = null

    /** Los datos de la computadora, si venían en un enlace. Solo se ponen en la pantalla: conectarse lo decide el usuario. */
    private fun fill() {
        val page = app.page ?: return
        link?.let { page(JSONObject().put("ev", "conectar").put("url", it).toString()) }
        link = null
    }

    /** «Ok Google, pon Los Faros en Surco», o el enlace del código QR. */
    private fun asked(intent: Intent) {
        if (intent.action == Intent.ACTION_VIEW) {
            link = intent.dataString
            return fill()
        }
        if (intent.action != MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH) return
        val wish = wish(intent.getStringExtra(SearchManager.QUERY), intent.extras)
        app.remote // que recuerde la cola
        if (wish == Wish() && app.engine.has) return app.engine.play()
        app.work {
            val order = app.rack.speak(wish)
            app.main {
                if (order == null) Toast.makeText(this, sorry(wish), Toast.LENGTH_LONG).show()
                else {
                    app.remote.adopt(order)
                    app.engine.open(order.ids, order.i)
                }
            }
        }
    }

    /** El WebView del teléfono es muy viejo para la página: en su lugar va un aviso. */
    private val old by lazy {
        val version = WebViewCompat.getCurrentWebViewPackage(this)?.versionName?.substringBefore('.')?.toIntOrNull() ?: 0
        version < OLDEST || !WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)
    }

    @SuppressLint("SetJavaScriptEnabled") // es la página de Surco, y no puede cargar otra
    private fun open() {
        if (packageName.endsWith(".prueba")) WebView.setWebContentsDebuggingEnabled(true)
        val w = WebView(this)
        w.settings.javaScriptEnabled = true
        w.settings.domStorageEnabled = true // recuerda la vista y el orden
        w.settings.allowContentAccess = false
        w.settings.blockNetworkLoads = true // la página no sale a la red: lo que necesita se lo da Site
        w.setBackgroundColor(getColor(R.color.fondo))
        w.isVerticalScrollBarEnabled = false
        w.isHorizontalScrollBarEnabled = false
        w.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, true) // si falta memoria y no se ve, que se vaya antes que la música
        w.webViewClient = Site(app) {
            close()
            if (player != null) open() // si no se ve, espera a onStart
        }
        WebViewCompat.addWebMessageListener(w, "SurcoNative", setOf(Site.ORIGIN)) { _, message, _, _, reply -> hear(message.data ?: "", reply) }
        frame.addView(w)
        w.loadUrl(Site.ORIGIN + "/")
        web = w
    }

    private fun close() {
        if (app.page === talk) app.page = null // otra ventana pudo abrirse antes de que esta se cerrara
        web?.let {
            frame.removeView(it)
            it.destroy()
        }
        web = null
    }

    // ---------- los mensajes de la página
    private fun hear(text: String, to: JavaScriptReplyProxy) {
        val m = try {
            JSONObject(text)
        } catch (_: JSONException) {
            return
        }
        when (m.optString("op")) {
            "post" -> post(m.optString("path"), m.optJSONObject("body") ?: JSONObject()) { data ->
                app.main { to.postMessage(JSONObject().put("n", m.optInt("n")).put("data", data).toString()) }
            }
            "permiso" -> ask()
            "sonido" -> app.tune(m)
            "camino" -> if (m.optBoolean("codec")) link() else app.way.tell()
            "isla" -> app.isle?.let { if (m.optBoolean("ajustes")) allow(it) else turn(it, m.optBoolean("on")) }
            "salir" -> moveTaskToBack(true)
            "hola" -> {
                app.page = { s: String -> to.postMessage(s) }.also { talk = it }
                tellScreen()
                tellThrift()
                app.remote.receive(m)
                app.usb?.tell()
                app.way.tell()
                app.tellTaste()
                app.isle?.tell()
                fill()
            }
            else -> app.remote.receive(m)
        }
    }

    private fun post(path: String, body: JSONObject, answer: (JSONObject) -> Unit) {
        val list = EXPORT.find(path)?.groupValues?.get(1)?.toLongOrNull()
        when {
            path == "/api/playlists/import" -> import(answer)
            list != null -> export(list, answer)
            else -> work({
                answer(it)
                if (path.startsWith("/api/playlists")) app.edited()
                if (path.startsWith("/api/playlists") || path == "/api/colors") app.main(app.front::soon)
            }) { app.api.post(path, body) ?: error(tr("Esta parte todavía no está en la app.")) }
        }
    }

    private fun error(why: String) = JSONObject().put("error", why)

    /** La página siempre recibe respuesta, aunque algo falle. */
    private fun work(answer: (JSONObject) -> Unit, what: () -> JSONObject) = app.work {
        answer(try {
            what()
        } catch (e: Exception) {
            error(e.message ?: e.toString())
        })
    }

    // ---------- listas: el archivo se elige con el selector de Android
    private fun import(answer: (JSONObject) -> Unit) = pick(Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*"), answer) { uri ->
        val (name, file) = reach(tr("No pude abrir el archivo.")) { nameOf(uri) to contentResolver.openInputStream(uri)!! }
        file.use { app.api.import(name, it) }
    }

    private fun export(list: Long, answer: (JSONObject) -> Unit) = work(answer = { if (it.length() > 0) answer(it) }) {
        val (name, text) = app.api.export(list)
        app.main {
            pick(Intent(Intent.ACTION_CREATE_DOCUMENT).setType("audio/x-mpegurl").putExtra(Intent.EXTRA_TITLE, name), answer) { uri ->
                reach(tr("No pude guardar el archivo.")) { contentResolver.openOutputStream(uri, "wt")!!.use { it.write(text.toByteArray()) } }
                JSONObject().put("path", nameOf(uri))
            }
        }
        JSONObject()
    }

    /** El archivo puede ser de la nube y no haber internet, o ya no estar. Lo que dice Android está en inglés y es para programadores. */
    private fun <T> reach(why: String, what: () -> T) = try {
        what()
    } catch (e: Exception) {
        throw IOException(why, e)
    }

    private fun pick(intent: Intent, answer: (JSONObject) -> Unit, use: (Uri) -> JSONObject) {
        picked?.invoke(null)
        picked = { uri -> if (uri == null) answer(JSONObject().put("cancelado", true)) else work(answer) { use(uri) } }
        try {
            @Suppress("DEPRECATION") // lo nuevo obligaría a traer otra biblioteca
            startActivityForResult(intent.addCategory(Intent.CATEGORY_OPENABLE), 1)
        } catch (_: ActivityNotFoundException) {
            picked = null
            answer(error(tr("Este dispositivo no tiene con qué elegir archivos.")))
        }
    }

    @Deprecated("Lo nuevo obligaría a traer otra biblioteca")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (code == LINK) return app.way.tell()
        picked?.invoke(data?.data.takeIf { result == RESULT_OK })
        picked = null
    }

    private fun nameOf(uri: Uri) = contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
        if (c.moveToFirst()) c.getString(0) else null
    } ?: uri.lastPathSegment ?: ""

    // ---------- el permiso para leer la música
    private var refused = false

    private fun ask() {
        if (refused && !shouldShowRequestPermissionRationale(PhoneFiles.PERMISSION)) // Android ya no vuelve a preguntar: queda la pantalla de ajustes
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
        else requestPermissions(arrayOf(PhoneFiles.PERMISSION), 1)
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<String>, results: IntArray) {
        if (code == LINK) {
            if (app.way.allowed) link() else nearby = !shouldShowRequestPermissionRationale(Manifest.permission.BLUETOOTH_CONNECT)
            return
        }
        if (code != 1) return // el de las notificaciones lo ve onResume
        refused = !app.files.allowed
        refresh()
    }

    /** Pone al día la biblioteca y le avisa a la página. */
    private fun refresh() {
        app.library.rescan()
        app.remote.say("biblioteca")
    }

    // ---------- con qué comprime el Bluetooth: Android lo dice si el usuario vincula Surco con sus audífonos
    private var nearby = false // dijo que no, y Android ya no vuelve a preguntar

    private fun link() {
        if (Build.VERSION.SDK_INT < 31) return
        if (app.way.allowed) return app.way.link({ sender ->
            try {
                @Suppress("DEPRECATION") // lo nuevo obligaría a traer otra biblioteca
                startIntentSenderForResult(sender, LINK, null, 0, 0, 0)
            } catch (_: IntentSender.SendIntentException) {
                unlinked()
            }
        }, ::unlinked)
        if (nearby) startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
        else requestPermissions(arrayOf(Manifest.permission.BLUETOOTH_CONNECT), LINK)
    }

    private fun unlinked() = Toast.makeText(this, tr("Android no pudo vincular los audífonos. Revisa que sigan conectados."), Toast.LENGTH_LONG).show()

    // ---------- la canción junto a la hora
    @RequiresApi(36)
    private fun turn(isle: Isle, on: Boolean) {
        isle.on = on
        if (on && !isle.allowed) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 2)
        isle.tell()
    }

    /** Adonde se enciende lo que falte. No todos los teléfonos tienen la pantalla de las notificaciones en vivo. */
    @RequiresApi(36)
    private fun allow(isle: Isle) {
        val open = { where: String -> startActivity(Intent(where).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)) }
        try {
            open(if (isle.allowed) Settings.ACTION_APP_NOTIFICATION_PROMOTION_SETTINGS else Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        } catch (_: ActivityNotFoundException) {
            open(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        }
    }

    /** Los botones de unos audífonos con cable: si pasan por el WebView, él también los reparte y «siguiente» salta dos. */
    override fun dispatchKeyEvent(e: KeyEvent) = e.keyCode !in MEDIA_KEYS && super.dispatchKeyEvent(e)

    // ---------- por dónde se dobla el teléfono y qué tapan sus cámaras: la página no tiene cómo saberlo
    private var bend: Fold? = null
    private var cameras: Area? = null
    private val folds by lazy { WindowInfoTrackerCallbackAdapter(WindowInfoTracker.getOrCreate(this)) }
    private val folded = Consumer<WindowLayoutInfo> { info ->
        val size = windowManager.currentWindowMetrics.bounds
        bend = info.displayFeatures.filterIsInstance<FoldingFeature>().map {
            val upright = it.orientation == FoldingFeature.Orientation.VERTICAL
            if (upright) Fold(true, it.bounds.left, it.bounds.right, it.isSeparating) else Fold(false, it.bounds.top, it.bounds.bottom, it.isSeparating)
        }.minByOrNull { abs(it.from + it.to - if (it.upright) size.width() else size.height()) } // si son dos, el de más al centro
        tellScreen()
    }

    /** La página no debe quedar debajo de la hora, los botones, la cámara ni el teclado; solo junto a las cámaras de afuera, si ahí cabe algo. */
    private fun fit(insets: WindowInsets) {
        val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
        val all = Insets.max(bars, insets.getInsets(WindowInsets.Type.displayCutout()))
        val size = windowManager.currentWindowMetrics.bounds
        val cut = insets.displayCutout?.boundingRectBottom ?: Rect()
        cameras = corner(Area(cut.left - all.left, cut.top - all.top, cut.width(), cut.height()),
            size.width() - all.left - all.right, size.height() - all.top - bars.bottom, resources.displayMetrics.density)
        frame.setPadding(all.left, all.top, all.right, if (cameras == null) all.bottom else bars.bottom)
        tellScreen()
    }

    private fun tellScreen() {
        if (app.page === talk) talk?.invoke(screen(bend, cameras, frame.paddingLeft, frame.paddingTop))
    }

    // ---------- con el ahorro de batería, la página deja quieto lo que se mueve todo el tiempo
    private val thrift = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) = tellThrift()
    }

    private fun tellThrift() {
        if (app.page === talk) talk?.invoke(JSONObject().put("ev", "ahorro").put("on", getSystemService(PowerManager::class.java).isPowerSaveMode).toString())
    }

    // ---------- «atrás», ir y venir, girar y cambiar de tema
    private fun back() {
        if (app.page == null) moveTaskToBack(true) else app.remote.say("atras")
    }

    @Deprecated("En Android 12 y anteriores sigue siendo así")
    override fun onBackPressed() = back()

    override fun onStart() {
        super.onStart()
        // Mientras la ventana esté a la vista, el reproductor existe. Al sonar, se queda solo.
        player = MediaController.Builder(this, SessionToken(this, ComponentName(this, PlayerService::class.java))).buildAsync()
        folds.addWindowLayoutInfoListener(this, mainExecutor, folded)
        registerReceiver(thrift, IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED))
        if (web == null && !old) open()
        tellThrift()
        app.remote.tell()
        refresh()
        app.partner.wake()
        app.listens.wake()
    }

    /** También después de contestar lo del permiso, y de los ajustes si se abrieron en media pantalla. */
    override fun onResume() {
        super.onResume()
        app.isle?.tell()
    }

    override fun onStop() {
        player?.let(MediaController::releaseFuture)
        player = null
        folds.removeWindowLayoutInfoListener(folded)
        unregisterReceiver(thrift)
        super.onStop()
    }

    override fun onDestroy() {
        close()
        super.onDestroy()
    }

    override fun onConfigurationChanged(new: Configuration) {
        super.onConfigurationChanged(new)
        if (old) return recreate() // el aviso de abajo no sabe cambiar de tema
        web?.settings?.textZoom = (new.fontScale * 100).roundToInt() // el WebView solo lo mira al crearse
        if (new.densityDpi != dpi) {
            web?.post(::reseat) // después de que la ventana llegue a la otra pantalla
            stretch(5)
        }
        dpi = new.densityDpi
        frame.requestApplyInsets()
        paint()
    }

    private var dpi = 0

    /**
     * Al pasar la app de una pantalla de un plegable a la otra, el WebView mide bien la página y la sigue pintando con la densidad de antes:
     * agrandada y cortada en la de afuera, encogida en la de adentro. Toma la nueva cuando se vuelve a poner en la ventana. Se vio en un
     * Flip7 con el WebView 159; en los teléfonos virtuales no pasa.
     */
    private fun reseat() {
        val w = web ?: return
        val typing = w.hasFocus()
        frame.removeView(w)
        frame.addView(w)
        if (typing) w.requestFocus()
    }

    /**
     * Las dos pantallas de un plegable no siempre tienen la misma densidad, y en Android 11 y 12 el WebView a veces se queda con el ancho
     * de antes: ocupa un pedazo de la ventana, o se sale. Al cambiar de tamaño vuelve a medir, aunque sea un pixel.
     */
    private fun stretch(tries: Int) {
        val w = web ?: return
        w.postDelayed({
            w.evaluateJavascript("innerWidth*devicePixelRatio") { wide ->
                if (w !== web || tries == 0 || abs((wide.toDoubleOrNull() ?: 0.0) - w.width) < 2 * resources.displayMetrics.density) return@evaluateJavascript
                frame.setPadding(frame.paddingLeft, frame.paddingTop, frame.paddingRight + 1, frame.paddingBottom)
                w.postDelayed({ frame.requestApplyInsets() }, 100)
                stretch(tries - 1)
            }
        }, 400)
    }

    private fun paint() {
        val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
        val light = APPEARANCE_LIGHT_STATUS_BARS or APPEARANCE_LIGHT_NAVIGATION_BARS
        frame.setBackgroundColor(getColor(R.color.fondo))
        web?.setBackgroundColor(getColor(R.color.fondo))
        window.insetsController?.setSystemBarsAppearance(if (night) 0 else light, light)
    }

    /** El aviso, y el botón para actualizarlo. */
    private fun outdated() {
        val pad = (24 * resources.displayMetrics.density).toInt()
        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.gravity = Gravity.CENTER
        box.setPadding(pad, pad, pad, pad)
        box.addView(TextView(this).apply {
            setText(R.string.viejo)
            textSize = 18f
            gravity = Gravity.CENTER
        })
        box.addView(Button(this).apply {
            setText(R.string.actualizar)
            setOnClickListener {
                val name = WebViewCompat.getCurrentWebViewPackage(context)?.packageName ?: "com.google.android.webview"
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$name")))
                } catch (_: ActivityNotFoundException) {
                    startActivity(Intent(Settings.ACTION_SETTINGS))
                }
            }
        }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = pad })
        frame.addView(box)
    }

    private companion object {
        const val LINK = 3
        const val OLDEST = 123 // la página usa light-dark()
        val MEDIA_KEYS = setOf(KeyEvent.KEYCODE_HEADSETHOOK, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_MEDIA_PLAY, KeyEvent.KEYCODE_MEDIA_PAUSE,
            KeyEvent.KEYCODE_MEDIA_STOP, KeyEvent.KEYCODE_MEDIA_NEXT, KeyEvent.KEYCODE_MEDIA_PREVIOUS, KeyEvent.KEYCODE_MEDIA_REWIND, KeyEvent.KEYCODE_MEDIA_FAST_FORWARD)
        val EXPORT = Regex("^/api/playlists/([0-9]{1,18})/export$")
    }
}
