package surco.reloj

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import surco.core.Trouble
import surco.core.tr
import java.net.InetAddress
import java.net.NetworkInterface
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.thread
import kotlin.concurrent.withLock

/**
 * El Wi-Fi. Con el teléfono cerca el reloj lo tiene apagado, porque su internet le llega por Bluetooth, que para música es lentísimo: hay que
 * pedirlo, esperar a que se conecte y soltarlo al terminar.
 */
internal class Radio(private val cm: ConnectivityManager, private val tell: () -> Unit) {
    private val lock = ReentrantLock()
    private val news = lock.newCondition()
    private val handler = Handler(Looper.getMainLooper())
    private var users = 0
    private var asked = false
    private var none = false
    @Volatile private var net: Network? = null

    private val ear = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(n: Network) = change(n)
        override fun onLost(n: Network) = if (n == net) change(null) else Unit
        override fun onUnavailable() = lock.withLock {
            none = true
            asked = false
            news.signalAll()
        }
    }

    /** ¿Ya hay por dónde? */
    val ready get() = net != null

    private fun change(n: Network?) = lock.withLock {
        net = n
        cm.bindProcessToNetwork(n)
        news.signalAll()
        tell()
    }

    private fun ask() {
        none = false
        asked = true
        // los relojes de prueba están conectados por cable
        val wired = cm.getNetworkCapabilities(cm.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) == true
        cm.requestNetwork(NetworkRequest.Builder().addTransportType(if (wired) NetworkCapabilities.TRANSPORT_ETHERNET else NetworkCapabilities.TRANSPORT_WIFI).build(), ear, PATIENCE)
    }

    private val leave = Runnable {
        lock.withLock {
            if (users == 0 && asked) {
                asked = false
                cm.unregisterNetworkCallback(ear)
                change(null)
            }
        }
    }

    /** Se queda encendido hasta que nadie lo use, y un poco más: pasar de una pantalla a otra no debe apagarlo. */
    fun take() = lock.withLock {
        users++
        handler.removeCallbacks(leave)
        if (!asked) ask()
    }

    fun drop() {
        lock.withLock { if (--users == 0) handler.postDelayed(leave, 15_000) }
    }

    inline fun <T> use(what: () -> T): T {
        take()
        try {
            return what()
        } finally {
            drop()
        }
    }

    /** Espera a que haya por dónde, también si se fue a la mitad. */
    fun await() = lock.withLock {
        if (!asked) ask()
        var left = PATIENCE * 1_000_000L
        while (net == null && !none && left > 0) left = news.awaitNanos(left)
        if (net == null) throw Trouble(tr("No hay Wi-Fi. En los ajustes del reloj, revisa que esté encendido y que tenga guardada la red de tu casa."))
    }

    /** Las direcciones que oyen todos los de esta red. */
    fun everyone(): List<InetAddress> {
        val name = lock.withLock { net }?.let(cm::getLinkProperties)?.interfaceName
        return listOf(InetAddress.getByName("255.255.255.255")) + NetworkInterface.getByName(name ?: "wlan0")?.interfaceAddresses.orEmpty().mapNotNull { it.broadcast }
    }

    private companion object {
        const val PATIENCE = 45_000 // milisegundos: encender la antena, buscar la red y entrar
    }
}

internal val Context.watch get() = applicationContext as Watch

/** Mantiene viva la descarga con la pantalla apagada. */
class Loader : Service() {
    @Volatile private var latest = 0
    private var busy = false

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(i: Intent?, flags: Int, id: Int): Int {
        latest = id
        val news = getSystemService(NotificationManager::class.java)
        news.createNotificationChannel(NotificationChannel(CHANNEL, tr("Descargas"), NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, Home::class.java), PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.media3_notification_small_icon).setContentTitle(tr("Bajando música")).setContentIntent(open).setOngoing(true).build()
        startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        if (!busy) thread(block = ::work)
        busy = true
        return START_NOT_STICKY
    }

    private fun work() {
        val awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "surco:descarga")
        awake.acquire(LONGEST)
        try {
            do {
                val asked = latest
                watch.round()
            } while (!stopSelfResult(asked)) // mientras tanto lo volvieron a pedir
        } finally {
            if (awake.isHeld) awake.release()
        }
    }

    /** Android 15 no deja bajar más de seis horas al día. */
    override fun onTimeout(id: Int, type: Int) {
        watch.stop()
        stopSelf()
    }

    private companion object {
        const val CHANNEL = "descargas"
        const val LONGEST = 3 * 3600_000L
    }
}

/** Una vez al día, mientras carga: pone al día las listas y baja lo nuevo. */
class Daily : JobService() {
    override fun onStartJob(p: JobParameters): Boolean {
        if (!watch.link.known || watch.crate.packs.isEmpty()) return false
        thread {
            watch.round(quiet = true)
            jobFinished(p, false)
        }
        return true
    }

    override fun onStopJob(p: JobParameters): Boolean {
        watch.stop()
        return false
    }

    companion object {
        fun schedule(c: Context) {
            val jobs = c.getSystemService(JobScheduler::class.java)
            if (jobs.getPendingJob(1) == null)
                jobs.schedule(JobInfo.Builder(1, ComponentName(c, Daily::class.java)).setRequiresCharging(true).setPeriodic(24 * 3600_000L).setPersisted(true).build())
        }
    }
}
