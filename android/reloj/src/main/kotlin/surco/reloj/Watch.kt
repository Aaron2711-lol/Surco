package surco.reloj

import android.app.Application
import android.content.ComponentName
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.ConnectivityManager
import android.os.Handler
import android.os.Looper
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.common.util.concurrent.ListenableFuture
import surco.core.Barred
import surco.core.Crate
import surco.core.English
import surco.core.FarPack
import surco.core.Haul
import surco.core.Link
import surco.core.Pack
import surco.core.Secrets
import surco.core.Trouble
import surco.core.Tune
import surco.core.dominant
import surco.core.seek
import java.io.File
import java.net.DatagramSocket
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.locks.ReentrantLock

/** Lo que comparten las pantallas, la música y las descargas. */
class Watch : Application() {
    /** La música que lleva. */
    val crate by lazy { Crate(File(filesDir, "caja").apply { mkdirs() }) }

    /** La computadora de donde sale. Android no copia esa carpeta a la nube. */
    val link by lazy { Link(Secrets(File(noBackupFilesDir, "pc.json")), seek = ::look) }
    internal val radio by lazy { Radio(getSystemService(ConnectivityManager::class.java), ::tell) }

    private val handler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()

    override fun onCreate() {
        super.onCreate()
        if (getString(R.string.idioma) != "es") English.use(assets.open("en.json").use { it.readBytes().decodeToString() })
        Type.load(resources)
        Daily.schedule(this)
    }

    /** Quién tiene Surco en la red de casa. Con el Wi-Fi ya encendido. */
    internal fun look() = DatagramSocket().use { seek(it, radio.everyone()) }

    fun work(what: () -> Unit) = worker.execute(what)
    fun main(what: () -> Unit) = handler.post(what)

    // ---------- las pantallas a la vista
    private val eyes = LinkedHashSet<() -> Unit>()
    private val redraw = Runnable { eyes.toList().forEach { it() } }

    /** Algo cambió: que se vuelvan a dibujar. Desde cualquier hilo. */
    fun tell() {
        handler.removeCallbacks(redraw)
        handler.post(redraw)
    }

    fun open(eye: () -> Unit) {
        if (eyes.isEmpty()) call()
        eyes += eye
    }

    fun close(eye: () -> Unit) {
        eyes -= eye
        if (eyes.isEmpty()) hang()
    }

    // ---------- el reproductor, que vive en Deck y puede seguir sin pantallas
    /** Solo mientras se ve alguna pantalla, y un instante después de abrirla. */
    var player: MediaController? = null
        private set
    private var calling: ListenableFuture<MediaController>? = null
    private var later: (() -> Unit)? = null

    private fun call() {
        val c = MediaController.Builder(this, SessionToken(this, ComponentName(this, Deck::class.java))).buildAsync()
        calling = c
        c.addListener({
            if (c === calling) try {
                player = c.get().also { it.addListener(object : Player.Listener { override fun onEvents(p: Player, events: Player.Events) = tell() }) }
                later?.invoke()
                later = null
                tell()
            } catch (_: ExecutionException) { // el servicio no arrancó: se vuelve a intentar al abrir otra pantalla
            }
        }, mainExecutor)
    }

    private fun hang() {
        calling?.let(MediaController::releaseFuture)
        calling = null
        player = null
    }

    /** Toca estas canciones a partir de una. Las que todavía no llegan se saltan. */
    fun play(songs: List<Tune>, from: Int = 0) {
        val here = songs.filter { crate.has(it.id) }
        if (here.isEmpty()) return
        val at = songs.take(from).count { crate.has(it.id) } % here.size
        val go = { player!!.run { setMediaItems(here.map { MediaItem.Builder().setMediaId(it.id).build() }, at, 0); prepare(); play() } }
        if (player != null) go() else later = go
    }

    /** Quita una lista o un disco, también de lo que está sonando. */
    fun drop(p: Pack) {
        crate.drop(p.key)
        player?.run { for (i in mediaItemCount - 1 downTo 0) if (!crate.has(getMediaItemAt(i).mediaId)) removeMediaItem(i) }
        tell()
    }

    /** Lo que está sonando, o lo último que sonó. */
    internal fun current() = player?.currentMediaItem?.mediaId?.let(::tune)
    internal fun tune(id: String) = crate.packs.firstNotNullOfOrNull { p -> p.songs.find { it.id == id } }

    // ---------- bajar
    /** ¿Se está bajando algo? */
    @Volatile var bringing = false
        private set

    /** Lo que salió mal la última vez. */
    @Volatile var trouble = ""
        private set

    /** Cambiaron la contraseña en la computadora: hay que volver a conectarse. */
    @Volatile var barred = false
        private set
    @Volatile private var stopped = false
    @Volatile private var haul: Haul? = null
    private val turn = ReentrantLock()

    /** Apunta que quiere una lista o un disco, y lo baja. Cuáles son sus canciones se averigua en el camino. */
    internal fun add(p: FarPack) {
        if (crate.packs.none { it.key == p.key }) crate.put(Pack(p.id, p.disc, p.title, p.artist, emptyList()))
        bring()
    }

    /** Baja lo que falte, aunque se apague la pantalla. */
    fun bring() {
        startForegroundService(Intent(this, Loader::class.java))
        tell()
    }

    fun stop() {
        stopped = true
        haul?.stop()
    }

    /** Una vuelta por la computadora. No regresa hasta terminar. quiet: nadie la pidió, así que no estorba ni se queja. */
    internal fun round(quiet: Boolean = false) {
        if (quiet) {
            if (!turn.tryLock()) return
        } else {
            haul?.stop() // la de cada día
            turn.lock()
        }
        try {
            stopped = false
            bringing = true
            if (!quiet) trouble = ""
            tell()
            val wrong = radio.use {
                try {
                    radio.await()
                    val h = Haul(crate, link.reach(), rest = { Thread.sleep(it); radio.await() }) { paint(); tell() }
                    haul = h
                    barred = false
                    if (stopped) "" else h.run()
                } catch (e: Trouble) {
                    barred = e is Barred
                    e.message!!
                }
            }
            if (!quiet) trouble = wrong
        } finally {
            haul = null
            bringing = false
            turn.unlock()
            tell()
        }
    }

    /** Le saca el color a las portadas nuevas. */
    private fun paint() = synchronized(worker) {
        crate.plain().associateWith { d -> picture(crate.cover(d), 24)?.let(::average) ?: plain(d) }.let { if (it.isNotEmpty()) crate.paint(it) }
    }

    private fun average(b: Bitmap): Int {
        val small = Bitmap.createScaledBitmap(b, 24, 24, true)
        return dominant(IntArray(24 * 24).also { small.getPixels(it, 0, 24, 0, 0, 24, 24) })
    }

    /** El color de una canción: el de su disco. */
    internal fun color(t: Tune) = crate.color(t.disc) ?: plain(t.disc.ifEmpty { t.artist })

    /** Una franja por canción; 0 en las que no han llegado. */
    internal fun stripes(songs: List<Tune>) = IntArray(songs.size) { i -> songs[i].let { if (crate.has(it.id)) color(it) else 0 } }
}

internal val FarPack.key get() = (if (disc) "disco:" else "lista:") + id

/** Una portada, de más o menos ese tamaño. */
internal fun picture(f: File, side: Int): Bitmap? {
    val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(f.path, o)
    o.inSampleSize = maxOf(1, Integer.highestOneBit(maxOf(1, minOf(o.outWidth, o.outHeight) / side)))
    o.inJustDecodeBounds = false
    return BitmapFactory.decodeFile(f.path, o)
}
