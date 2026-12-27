package surco.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.drawable.Icon
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import androidx.annotation.RequiresApi
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.common.util.Util
import androidx.media3.session.MediaSession
import org.json.JSONObject
import surco.core.chip
import surco.core.tr
import java.util.concurrent.ExecutionException

/**
 * La canción junto a la hora: una «notificación en vivo», desde Android 16. La de siempre, la de los controles, no puede subir ahí
 * porque Android no acepta las de ese estilo; esta va aparte y solo está mientras suena. Es un complemento y viene apagado.
 */
@RequiresApi(36)
class Isle(private val app: App) : Player.Listener {
    private val manager = app.getSystemService(NotificationManager::class.java)
    private var session: MediaSession? = null
    private var playing = false
    private var up = false // ya la mandé
    private var turn = 0
    private val handler = Handler(Looper.getMainLooper())

    /** Android tira los avisos que pasan de cinco por segundo, y saltando canciones rápido el último se pierde: si el que tiene es viejo, va de nuevo. */
    private val check = Runnable { if (manager.activeNotifications.any { it.id == ID && it.notification.extras.getInt(KEY) != turn }) show() }

    /** ¿La encendió el usuario? Si le falta un permiso se queda encendida: en cuanto lo dé, sale. */
    var on = app.store.kept(KEY) == "1"
        set(yes) {
            field = yes
            app.store.keep(KEY, if (yes) "1" else "")
        }

    /** ¿Puede Surco mandar notificaciones? */
    val allowed get() = manager.areNotificationsEnabled() && manager.getNotificationChannel(CHANNEL)?.importance != NotificationManager.IMPORTANCE_NONE

    fun attach(s: MediaSession) {
        session = s
        s.player.addListener(this)
        show() // o quita la que haya dejado la app, si Android la cerró de golpe
    }

    fun detach() {
        session?.player?.removeListener(this)
        session = null
        playing = false
        show()
    }

    /** La encendieron o la apagaron, contestaron lo del permiso, o la ventana está de vuelta: quizá vienen de los ajustes. */
    fun tell() {
        show()
        val missing = when {
            !on -> "lista"
            !allowed -> "permiso"
            !manager.canPostPromotedNotifications() -> "ajustes" // se manda igual: se ve entre las demás, y Android la sube en cuanto pueda
            else -> "lista"
        }
        app.page?.invoke(JSONObject().put("ev", "isla").put("on", on).put("estado", missing).toString())
    }

    override fun onEvents(player: Player, events: Player.Events) {
        val now = !Util.shouldShowPlayButton(player)
        if (now == playing && !events.contains(Player.EVENT_MEDIA_METADATA_CHANGED)) return
        playing = now
        show()
    }

    private fun show() {
        val mine = ++turn
        val s = session
        if (s == null || !playing || !on || !allowed) {
            up = false
            return manager.cancel(ID)
        }
        if (up && manager.activeNotifications.none { it.id == ID }) return // la quitaron con el dedo: no vuelve hasta que la música empiece otra vez
        val info = s.player.mediaMetadata
        val cover = s.bitmapLoader.loadBitmapFromMetadata(info) ?: return post(s, info, null)
        cover.addListener({
            if (mine == turn) post(s, info, try {
                cover.get()
            } catch (_: ExecutionException) { // no se pudo leer
                null
            })
        }, app.mainExecutor)
    }

    private fun post(s: MediaSession, info: MediaMetadata, cover: Bitmap?) {
        val title = "${info.title ?: ""}"
        manager.createNotificationChannel(NotificationChannel(CHANNEL, tr("Canción junto a la hora"), NotificationManager.IMPORTANCE_LOW))
        val n = Notification.Builder(app, CHANNEL)
            .setSmallIcon(R.drawable.media3_notification_small_icon)
            .setContentTitle(title)
            .setContentText(info.artist)
            .setShortCriticalText(chip(title))
            .setLargeIcon(cover?.let(Icon::createWithBitmap))
            .setContentIntent(s.sessionActivity)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .addExtras(Bundle().apply {
                putBoolean("android.requestPromotedOngoing", true)
                putInt(KEY, turn)
            })
            .addAction(button("Anterior", KeyEvent.KEYCODE_MEDIA_PREVIOUS))
            .addAction(button("Pausar", KeyEvent.KEYCODE_MEDIA_PAUSE))
            .addAction(button("Siguiente", KeyEvent.KEYCODE_MEDIA_NEXT))
        // El primer Android 16 pide además que sea «de color»; los que siguen, que no lo sea
        if (!n.build().hasPromotableCharacteristics()) n.setColorized(true).setColor(app.getColor(R.color.fondo))
        manager.notify(ID, n.build())
        up = true
        handler.removeCallbacks(check)
        handler.postDelayed(check, 1500)
    }

    /** Un botón, que hace lo mismo que el de unos audífonos. */
    private fun button(name: String, key: Int): Notification.Action {
        val press = Intent(Intent.ACTION_MEDIA_BUTTON).setClass(app, PlayerService::class.java).putExtra(Intent.EXTRA_KEY_EVENT, KeyEvent(KeyEvent.ACTION_DOWN, key))
        return Notification.Action.Builder(null, tr(name), PendingIntent.getService(app, key, press, PendingIntent.FLAG_IMMUTABLE)).build()
    }

    private companion object {
        const val KEY = "isla"
        const val CHANNEL = "isla"
        const val ID = 7 // la de Media3 es la 1001
    }
}
