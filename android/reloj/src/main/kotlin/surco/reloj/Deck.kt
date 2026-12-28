package surco.reloj

import android.app.PendingIntent
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.RenderersFactory
import androidx.media3.exoplayer.audio.MediaCodecAudioRenderer
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import androidx.media3.ui.WearUnsuitableOutputPlaybackSuppressionResolverListener
import com.google.common.util.concurrent.Futures
import surco.core.Ear
import surco.core.Tune

/** La música, que sigue sin pantalla. Media3 pone los controles del reloj, los de los audífonos y el dibujo en la carátula. */
class Deck : MediaSessionService() {
    private var session: MediaSession? = null
    private lateinit var player: ExoPlayer
    private val handler = Handler(Looper.getMainLooper())
    private val ear = Ear({ watch.tune(it)?.seconds?.toDouble() }, { System.currentTimeMillis() / 1000.0 }, {}) { id, at -> watch.work { watch.crate.heard(id, at) } }
    private var broken = 0

    override fun onCreate() {
        super.onCreate()
        val music = AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build()
        val sound = RenderersFactory { h, _, audio, _, _ -> arrayOf(MediaCodecAudioRenderer(this, MediaCodecSelector.DEFAULT, h, audio)) }
        player = ExoPlayer.Builder(this, sound, DefaultMediaSourceFactory(this))
            .setAudioAttributes(music, true) // se calla si entra una llamada
            .setHandleAudioBecomingNoisy(true) // y si se desconectan los audífonos
            .setSuppressPlaybackOnUnsuitableOutput(true) // sin audífonos no suena de golpe por la bocina: los pide
            .setWakeMode(C.WAKE_MODE_LOCAL)
            .build()
        player.addListener(WearUnsuitableOutputPlaybackSuppressionResolverListener(this))
        restore()
        player.addListener(notes)
        session = MediaSession.Builder(this, player).setCallback(Manners())
            .setSessionActivity(PendingIntent.getActivity(this, 0, Intent(this, Table::class.java), PendingIntent.FLAG_IMMUTABLE)).build()
    }

    private val notes = object : Player.Listener {
        override fun onIsPlayingChanged(playing: Boolean) {
            handler.removeCallbacks(tick)
            if (playing) {
                broken = 0
                handler.postDelayed(tick, 1000)
            } else save()
        }

        override fun onMediaItemTransition(item: MediaItem?, reason: Int) {
            ear.fresh()
            save()
        }

        override fun onPositionDiscontinuity(from: Player.PositionInfo, to: Player.PositionInfo, reason: Int) {
            if (reason == Player.DISCONTINUITY_REASON_SEEK && to.positionMs == 0L) ear.fresh() // otra vez desde el principio
        }

        /** Un archivo dañado no detiene lo demás. */
        override fun onPlayerError(e: PlaybackException) {
            if (++broken > player.mediaItemCount || !player.hasNextMediaItem()) return
            player.seekToNextMediaItem()
            player.prepare()
        }
    }

    private val tick = object : Runnable {
        override fun run() {
            player.currentMediaItem?.let { ear.second(it.mediaId) }
            handler.postDelayed(this, 1000)
        }
    }

    /** De una pantalla, o del sistema, solo llega cuál canción es. */
    private inner class Manners : MediaSession.Callback {
        override fun onAddMediaItems(s: MediaSession, c: MediaSession.ControllerInfo, items: List<MediaItem>) =
            Futures.immediateFuture(items.mapNotNull { watch.tune(it.mediaId)?.let(::item) }.toMutableList())
    }

    private fun item(t: Tune): MediaItem {
        val art = watch.crate.cover(t.disc).takeIf { t.disc.isNotEmpty() && it.exists() }?.let(Uri::fromFile)
        val about = MediaMetadata.Builder().setTitle(t.title).setArtist(t.artist).setArtworkUri(art).build()
        return MediaItem.Builder().setMediaId(t.id).setUri(Uri.fromFile(watch.crate.file(t.id))).setMediaMetadata(about).build()
    }

    // ---------- dónde se quedó, para la próxima vez
    private val kept by lazy { getSharedPreferences("tocadiscos", MODE_PRIVATE) }

    private fun save() {
        val all = List(player.mediaItemCount) { player.getMediaItemAt(it).mediaId }
        kept.edit().putString("canciones", all.joinToString(" ")).putInt("cual", player.currentMediaItemIndex).putLong("donde", player.currentPosition).apply()
    }

    private fun restore() {
        val all = kept.getString("canciones", "")!!.split(" ")
        val was = all.getOrNull(kept.getInt("cual", 0))
        val here = all.filter(watch.crate::has).mapNotNull(watch::tune)
        if (here.isEmpty()) return
        val i = here.indexOfFirst { it.id == was }
        player.setMediaItems(here.map(::item), maxOf(0, i), if (i < 0) 0 else kept.getLong("donde", 0))
    }

    override fun onGetSession(c: MediaSession.ControllerInfo) = session

    override fun onDestroy() {
        save()
        handler.removeCallbacks(tick)
        session?.release()
        player.release()
        session = null
        super.onDestroy()
    }
}
