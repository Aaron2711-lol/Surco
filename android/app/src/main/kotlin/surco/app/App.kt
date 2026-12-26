package surco.app

import android.app.Application
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import surco.core.Api
import surco.core.Library
import surco.core.Remote
import surco.core.Store
import java.util.concurrent.Executors

/**
 * Lo que comparten la ventana y el reproductor. Los dos viven en este proceso, pero cualquiera puede faltar: la música sigue sin
 * ventana, y Android quita el servicio cuando lleva un rato en pausa.
 */
class App : Application() {
    val files by lazy { PhoneFiles(this) }
    val store by lazy { Store(PhoneSql(this)) }
    val library: Library by lazy { Library(store, files) { main { remote.say("biblioteca") } } }
    val api by lazy { Api(library, store, packageManager.getPackageInfo(packageName, 0).versionName ?: "") }
    val covers by lazy { Covers(this) }

    // Lo de abajo, solo desde el hilo principal
    val engine by lazy { PhoneEngine(this) }
    val remote: Remote by lazy {
        Remote(engine, store, { library.shelf().tracks[it]?.pk }) { page?.invoke(it) }.also { r -> r.saved()?.let(engine::restore) }
    }

    /** La salida USB exacta; antes de Android 14 no existe. */
    val usb by lazy { if (Build.VERSION.SDK_INT >= 34) Usb(this) else null }

    /** Le manda un mensaje a la página, si hay una abierta. */
    var page: ((String) -> Unit)? = null

    private val handler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()

    fun main(what: () -> Unit) {
        handler.post(what)
    }

    /** Fuera del hilo principal, de uno en uno y en orden. */
    fun work(what: () -> Unit) = worker.execute(what)

    override fun onCreate() {
        super.onCreate()
        work { library.shelf() } // que ya esté armada cuando la pidan
        files.watch(handler) { library.rescan() }
    }
}

val Context.app get() = applicationContext as App
