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
import androidx.media3.session.CacheBitmapLoader
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSession.MediaItemsWithStartPosition
import androidx.media3.session.MediaSessionService
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.SettableFuture
import java.io.IOException

/** Mantiene la música sonando sin la ventana. Media3 pone la notificación y los controles de la pantalla de bloqueo. */
class PlayerService : MediaSessionService() {
    private var session: MediaSession? = null

    override fun onCreate() {
        super.onCreate()
        val music = AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build()
        val player = ExoPlayer.Builder(this, renderers(app))
            .setAudioAttributes(music, true) // se calla si entra una llamada
            .setHandleAudioBecomingNoisy(true) // y si desconectan los audífonos
            .setWakeMode(C.WAKE_MODE_LOCAL)
            // Para mezclar, la canción que sigue tiene que estar lista varios segundos antes. Lo normal en Media3 es cargar cuando queda uno
            .setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMsForLocalPlayback(20_000, 50_000, 1000, 1000).build())
            .build()
        session = MediaSession.Builder(this, player)
            .setSessionActivity(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
            .setBitmapLoader(CacheBitmapLoader(CoverLoader(app)))
            .setCallback(Manners(app))
            .build()
        app.remote // que recuerde la cola antes de recibir el reproductor
        app.engine.attach(player)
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
        session?.run {
            player.release()
            release()
        }
        session = null
        super.onDestroy()
    }

    private class Manners(private val app: App) : MediaSession.Callback {
        /** El coche, el reloj o la notificación llevan la música, pero la cola y su orden son de la página. Una app cualquiera, solo mirar. */
        override fun onConnect(session: MediaSession, controller: MediaSession.ControllerInfo): MediaSession.ConnectionResult {
            val answer = MediaSession.ConnectionResult.AcceptedResultBuilder(session, controller)
            if (controller.isTrusted) answer.setAvailablePlayerCommands(MediaSession.ConnectionResult.DEFAULT_PLAYER_COMMANDS.buildUpon().removeAll(
                Player.COMMAND_SET_MEDIA_ITEM, Player.COMMAND_CHANGE_MEDIA_ITEMS, Player.COMMAND_SET_REPEAT_MODE, Player.COMMAND_SET_SHUFFLE_MODE,
                Player.COMMAND_SET_SPEED_AND_PITCH).build())
            return answer.build()
        }

        /** Pidieron reproducir desde unos audífonos o la notificación y la app estaba cerrada: sigue donde iba. */
        override fun onPlaybackResumption(session: MediaSession, controller: MediaSession.ControllerInfo, play: Boolean): ListenableFuture<MediaItemsWithStartPosition> {
            val answer = SettableFuture.create<MediaItemsWithStartPosition>()
            app.work {
                app.library.shelf()
                app.main {
                    val items = app.engine.items()
                    if (items.isEmpty()) answer.setException(UnsupportedOperationException("No hay nada que seguir."))
                    else answer.set(MediaItemsWithStartPosition(items, app.engine.index, (app.engine.position * 1000).toLong()))
                }
            }
            return answer
        }
    }

    /** La portada para la notificación y la pantalla de bloqueo. */
    private class CoverLoader(private val app: App) : BitmapLoader {
        override fun supportsMimeType(mimeType: String) = true
        override fun decodeBitmap(data: ByteArray) = later { BitmapFactory.decodeByteArray(data, 0, data.size) }
        override fun loadBitmap(uri: Uri) = later { app.covers.get(uri.schemeSpecificPart.substringAfter('/'))?.let { BitmapFactory.decodeFile(it.path) } }

        private fun later(make: () -> Bitmap?): ListenableFuture<Bitmap> = SettableFuture.create<Bitmap>().also { answer ->
            app.work { make()?.let(answer::set) ?: answer.setException(IOException("Sin portada")) }
        }
    }
}
