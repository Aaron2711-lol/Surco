package surco.app

import android.app.PendingIntent
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.Player
import androidx.media3.common.util.BitmapLoader
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.CacheBitmapLoader
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.SettableFuture
import surco.core.Rack
import java.io.IOException

/** Mantiene la música sonando sin la ventana. Media3 pone la notificación y los controles de la pantalla de bloqueo, y atiende al coche. */
class PlayerService : MediaLibraryService() {
    private var session: MediaLibrarySession? = null

    override fun onCreate() {
        super.onCreate()
        val music = AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build()
        val player = ExoPlayer.Builder(this, renderers(app), DefaultMediaSourceFactory(this, Extractors()))
            .setAudioAttributes(music, true) // se calla si entra una llamada
            .setHandleAudioBecomingNoisy(true) // y si desconectan los audífonos
            .setWakeMode(C.WAKE_MODE_LOCAL)
            // Para mezclar, la canción que sigue tiene que estar lista varios segundos antes. Lo normal en Media3 es cargar cuando queda uno
            .setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMsForLocalPlayback(20_000, 50_000, 1000, 1000).build())
            .build()
        session = MediaLibrarySession.Builder(this, player, Manners(app))
            .setSessionActivity(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
            .setBitmapLoader(CacheBitmapLoader(CoverLoader(app)))
            .build()
        app.remote // que recuerde la cola antes de recibir el reproductor
        app.engine.attach(player)
        app.car = { for (id in Rack.PAGES) session?.notifyChildrenChanged(id, Int.MAX_VALUE, null) }
        player.addListener(object : Player.Listener {
            /** Si la quitaron de las recientes con el coche conectado, el servicio sigue pero ya no tenía notificación: sin ella Android la calla. */
            override fun onIsPlayingChanged(playing: Boolean) {
                if (playing) session?.let(::addSession)
            }
        })
    }

    /** La quitaron de las apps recientes: si suena, sigue; si no, Media3 la cierra. */
    override fun onTaskRemoved(intent: Intent?) {
        val s = session
        if (s != null && !app.engine.playing) { // primero la notificación: Android mata la app en cuanto deja el primer plano
            removeSession(s)
            onUpdateNotification(s, false)
        }
        super.onTaskRemoved(intent)
    }

    override fun onGetSession(controller: MediaSession.ControllerInfo) = session

    override fun onDestroy() {
        app.engine.detach()
        app.car = null
        session?.run {
            player.release()
            release()
        }
        session = null
        super.onDestroy()
    }

    /** La portada para la notificación y la pantalla de bloqueo. */
    private class CoverLoader(private val app: App) : BitmapLoader {
        override fun supportsMimeType(mimeType: String) = true
        override fun decodeBitmap(data: ByteArray) = later { BitmapFactory.decodeByteArray(data, 0, data.size) }
        override fun loadBitmap(uri: Uri) = later { app.covers.get(uri.lastPathSegment ?: "")?.let { BitmapFactory.decodeFile(it.path) } }

        private fun later(make: () -> Bitmap?): ListenableFuture<Bitmap> = SettableFuture.create<Bitmap>().also { answer ->
            app.work { make()?.let(answer::set) ?: answer.setException(IOException("Sin portada")) }
        }
    }
}
