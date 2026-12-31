package surco.app

import android.app.Application
import android.app.LocaleManager
import android.content.Context
import android.content.res.Configuration
import android.database.sqlite.SQLiteException
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.LocaleList
import android.os.Looper
import android.os.SystemClock
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.SettableFuture
import org.json.JSONObject
import surco.core.Api
import surco.core.Disc
import surco.core.English
import surco.core.Ear
import surco.core.Library
import surco.core.Listens
import surco.core.Partner
import surco.core.Rack
import surco.core.Recent
import surco.core.Remote
import surco.core.Secrets
import surco.core.Store
import surco.core.Sync
import surco.core.Taste
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/**
 * Lo que comparten la ventana y el reproductor. Los dos viven en este proceso, pero cualquiera puede faltar: la música sigue sin
 * ventana, y Android quita el servicio cuando lleva un rato en pausa.
 */
class App : Application() {
    val files by lazy { PhoneFiles(this) }
    val store by lazy { Store(PhoneSql(this)) }
    val library: Library by lazy { Library(store, files) { main(::changed) } }

    /** Por qué no se puede trabajar, si no se puede: con el teléfono lleno, la base ni siquiera abre. */
    fun trouble(): String? = try {
        store
        null
    } catch (e: SQLiteException) {
        e.message
    }

    private val version by lazy { packageManager.getPackageInfo(packageName, 0).versionName ?: "" }
    val api by lazy { Api(library, store, version, partner, listens) }
    val covers by lazy { Covers(this) }

    /** Android no copia esa carpeta a la nube ni a otro teléfono. */
    private val secrets by lazy { Secrets(File(noBackupFilesDir, "cuentas.json")) }

    /** La computadora con la que se sincroniza. */
    val partner: Partner by lazy {
        Partner(secrets, Sync(store, library::shelf), go = { net.execute(it) }) { news ->
            main {
                remote.say("complementos")
                if (news) library.touch()
            }
        }
    }

    /** La cuenta de ListenBrainz. */
    val listens: Listens by lazy { Listens(secrets, store, version, go = { net.execute(it) }) { main { remote.say("complementos") } } }

    /** Lo último que se puso a sonar, para la pantalla de inicio. */
    val recent by lazy { Recent(store) }

    /** Lo que se ve en el coche. */
    val rack by lazy { Rack(library::shelf, api::playlists) }

    /** Las apps que ya pueden ver la biblioteca. */
    val guests: MutableSet<Int> = ConcurrentHashMap.newKeySet()

    /** Por dónde pueden leer una portada las demás apps. */
    fun art(d: Disc): Uri? = if (d.cover == null) null else Uri.parse("content://$packageName.portadas/${d.id}")

    // Lo de abajo, solo desde el hilo principal
    val engine by lazy { PhoneEngine(this) }
    val remote: Remote by lazy {
        fun track(id: String) = library.shelf().tracks[id]
        val ear = Ear({ track(it)?.song?.duration }, { System.currentTimeMillis() / 1000.0 }, { track(it)?.let(listens::began) }) { id, at ->
            remote.count(id, at)
            track(id)?.let { listens.heard(it, at) }
        }
        Remote(engine, store, { track(it)?.pk }, { SystemClock.elapsedRealtime() / 1000.0 }, ::alarm, ear, recent::put) { page?.invoke(it) }.also { r -> r.saved()?.let(engine::restore) }
    }

    /** Cómo quiere el usuario el sonido. */
    val taste by lazy { Taste(store) }

    /** La salida USB exacta; antes de Android 14 no existe. */
    val usb by lazy { if (Build.VERSION.SDK_INT >= 34) Usb(this) else null }

    /** Por dónde sale el sonido. */
    val way by lazy { Way(this) }

    /** La canción junto a la hora; antes de Android 16 no existe. */
    val isle by lazy { if (Build.VERSION.SDK_INT >= 36) Isle(this) else null }

    /** El widget de la pantalla de inicio. */
    val front by lazy { Front(this) }

    /** Le manda un mensaje a la página, si hay una abierta. */
    var page: ((String) -> Unit)? = null

    /** Le avisa al coche que la biblioteca es otra, si el servicio está vivo. */
    var car: (() -> Unit)? = null
    private var seen = 0

    /** Empezó o terminó un escaneo. */
    private fun changed() {
        remote.say("biblioteca")
        tellTaste()
        if (library.status.version != seen) {
            car?.invoke()
            front.soon()
        }
        seen = library.status.version
    }

    /** La página cambió cómo quiere el sonido. */
    fun tune(m: JSONObject) {
        val exact = taste.exact
        val before = taste.even to taste.blend
        taste.receive(m)
        val swap = exact != taste.exact && usb?.ready == true
        // Al pasar a la salida exacta, la música se pausa: sin volumen propio sonaría de golpe al máximo
        if (swap || before != taste.even to taste.blend) engine.reopen(pause = swap && taste.exact)
        usb?.tell()
        tellTaste()
    }

    fun tellTaste() = work {
        val m = taste.json(library.shelf()).toString()
        main { page?.invoke(m) }
    }

    private val handler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private val net = Executors.newSingleThreadExecutor() // aparte: esperar a alguien que no contesta no debe detener lo demás
    private val meet = Runnable { partner.start() }

    /** El usuario cambió una lista: se sincroniza cuando deje de moverle. */
    fun edited() {
        handler.removeCallbacks(meet)
        handler.postDelayed(meet, 10_000)
    }

    private val tick = Runnable { remote.sleep.tick() }

    private fun alarm(seconds: Double) {
        handler.removeCallbacks(tick)
        handler.postDelayed(tick, (seconds * 1000).toLong())
    }

    fun main(what: () -> Unit) {
        handler.post(what)
    }

    /** Fuera del hilo principal, de uno en uno y en orden. */
    fun work(what: () -> Unit) = worker.execute(what)

    /** Lo mismo, para contestarle a Android cuando esté. Un error también se contesta: suelto en ese hilo cerraría la app. */
    fun <T> later(make: () -> T): ListenableFuture<T> = SettableFuture.create<T>().also { answer ->
        work {
            try {
                answer.set(make())
            } catch (e: Exception) {
                answer.setException(e)
            }
        }
    }

    /** Los textos en inglés, si el teléfono no está en español. Lo deciden los recursos de Android: así dicen lo mismo que la página y el coche. */
    @Volatile var english: String? = null
        private set

    /** ¿Cambió el idioma? */
    private fun speak(): Boolean {
        // El que el usuario le puso solo a Surco se pregunta aparte: Android lo olvida cuando no queda una ventana, y la música sigue
        val own = if (Build.VERSION.SDK_INT >= 33) getSystemService(LocaleManager::class.java).applicationLocales else LocaleList.getEmptyLocaleList()
        val here = if (own.isEmpty) this else createConfigurationContext(Configuration().apply { setLocales(own) })
        val was = english
        english = if (here.getString(R.string.idioma) == "es") null else was ?: assets.open("en.json").use { it.readBytes().decodeToString() }
        if (was == english) return false
        English.use(english)
        return true
    }

    override fun onConfigurationChanged(now: Configuration) {
        super.onConfigurationChanged(now)
        if (speak() && trouble() == null) {
            library.relabel()
            front.soon()
        }
    }

    override fun onCreate() {
        super.onCreate()
        speak()
        work {
            if (trouble() == null) {
                library.shelf() // que ya esté armada cuando la pidan
                main(front::soon) // si Android cerró la app de golpe, el widget se quedó en lo que sonaba
            }
        }
        files.watch(handler) { if (trouble() == null) library.rescan() }
    }
}

val Context.app get() = applicationContext as App
