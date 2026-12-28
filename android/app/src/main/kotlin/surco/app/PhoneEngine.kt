package surco.app

import android.content.ContentUris
import android.os.Handler
import android.os.Looper
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.Tracks
import androidx.media3.common.util.Util
import androidx.media3.exoplayer.ExoPlayer
import surco.core.Engine
import surco.core.Saved
import surco.core.Track

/**
 * El reproductor. El de Media3 vive en PlayerService, que Android crea y quita cuando le conviene; por eso la cola también queda
 * apuntada aquí, para dársela completa al siguiente.
 */
class PhoneEngine(private val app: App) : Engine, Player.Listener {
    private var player: ExoPlayer? = null
    private var ids = emptyList<String>()
    private var i = 0
    private var t = 0.0
    private var wanted = false // ¿debe sonar en cuanto haya con qué?
    private var failures = 0

    /** El reproductor, si ya tiene la cola. */
    private val live get() = player?.takeIf { it.mediaItemCount > 0 }

    override val index get() = live?.currentMediaItemIndex ?: i
    override val playing get() = live?.let { !Util.shouldShowPlayButton(it) } ?: wanted
    override val position get() = live?.let { it.currentPosition / 1000.0 } ?: t
    override val duration get() = live?.duration?.takeIf { it != C.TIME_UNSET }?.let { it / 1000.0 }
        ?: ids.getOrNull(index)?.let { app.library.shelf().tracks[it]?.song?.duration } ?: 0.0

    fun attach(p: ExoPlayer) {
        player = p
        p.addListener(this)
        p.pauseAtEndOfMediaItems = app.remote.sleep.left == "fin"
        // La biblioteca puede no estar lista, si a Android se le ocurrió abrir la app solo para reproducir
        if (ids.isNotEmpty()) app.work {
            app.library.shelf()
            app.main { if (player === p && p.mediaItemCount == 0) load(p) }
        }
    }

    fun detach() {
        app.remote.mark()
        i = index
        t = position
        wanted = false
        player?.removeListener(this)
        player = null
        clock.removeCallbacks(tick)
    }

    fun restore(s: Saved) {
        ids = s.ids
        i = s.i
        t = s.t
    }

    /** ¿Hay una cola, aunque la app estuviera cerrada? */
    val has get() = ids.isNotEmpty()

    /** ¿Ya hay con qué tocarla? */
    val awake get() = player != null

    /** La pista que suena, o la que va a sonar. */
    val song get() = ids.getOrNull(index)
    fun items() = items(ids)

    private fun load(p: ExoPlayer) {
        p.setMediaItems(items(), i, (t * 1000).toLong())
        if (wanted) play()
    }

    override fun open(ids: List<String>, i: Int) {
        expect(ids, i)
        wanted = true
        player?.let(::load)
    }

    override fun expect(ids: List<String>, i: Int) {
        this.ids = ids
        this.i = i
        t = 0.0
        failures = 0
    }

    override fun swap(ids: List<String>, i: Int) {
        this.ids = ids
        val p = live
        if (p == null) {
            this.i = i
            return
        }
        val new = items(ids)
        val now = p.currentMediaItemIndex
        p.removeMediaItems(now + 1, p.mediaItemCount)
        p.removeMediaItems(0, now)
        p.addMediaItems(0, new.subList(0, i))
        p.addMediaItems(new.subList(i + 1, new.size))
    }

    override fun play() {
        wanted = true
        live?.let(Util::handlePlayButtonAction) // también la prepara, o la empieza otra vez si ya había terminado
    }

    override fun pause() {
        wanted = false
        player?.pause()
    }

    /** La que sigue o la de antes, desde un botón de fuera de la app, que puede estar cerrada. Si ya va avanzada, «antes» la empieza otra vez. false: no hay más. */
    fun step(by: Int): Boolean {
        if (if (by > 0) index >= ids.lastIndex else ids.isEmpty()) return false
        val p = live
        if (p != null) {
            if (by > 0) p.seekToNext() else p.seekToPrevious()
            return true
        }
        if (by > 0 || t <= 3 && i > 0) i += by
        t = 0.0
        app.remote.mark()
        return true
    }

    override fun seek(t: Double) {
        this.t = t
        live?.seekTo((t * 1000).toLong())
    }

    override fun level(x: Double) {
        if (x == 1.0 || app.usb?.exact != true) player?.volume = x.toFloat() // en lo exacto el volumen no se toca
    }

    override fun stopAtEnd(on: Boolean) {
        player?.pauseAtEndOfMediaItems = on
    }

    /** Cierra la salida de audio y la abre otra vez en el mismo punto. O casi: a un salto al milisegundo donde ya está, Media3 no le hace caso. */
    fun reopen(pause: Boolean) {
        if (pause) pause()
        live?.let { it.seekTo(if (it.currentPosition > 0) it.currentPosition - 1 else 1) }
    }

    /** Las que ya no están en la biblioteca se quedan como estaban en la cola: quizá solo apagaron su carpeta. */
    private fun items(ids: List<String>): List<MediaItem> {
        val tracks = app.library.shelf().tracks
        val old by lazy { player?.let { p -> List(p.mediaItemCount, p::getMediaItemAt).associateBy { it.mediaId } } ?: emptyMap() }
        return ids.map { id -> tracks[id].let { if (it == null) old[id] ?: item(id, null) else item(id, it) } }
    }

    private fun item(id: String, t: Track?): MediaItem {
        val info = MediaMetadata.Builder().setIsPlayable(true).setIsBrowsable(false).setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
        if (t != null) info.setTitle(t.title).setArtist(t.artist.ifEmpty { t.home.artist }).setAlbumTitle(t.home.title).setAlbumArtist(t.home.artist)
            .setTrackNumber(t.track).setDiscNumber(t.disc).setArtworkUri(app.art(t.home))
        // El número 0 falla, y se pasa a la que sigue
        return MediaItem.Builder().setMediaId(id).setUri(ContentUris.withAppendedId(PhoneFiles.ALL, t?.song?.media ?: 0)).setMediaMetadata(info.build()).build()
    }

    // ---------- lo que cuenta Media3
    override fun onPositionDiscontinuity(old: Player.PositionInfo, new: Player.PositionInfo, reason: Int) {
        if (reason == Player.DISCONTINUITY_REASON_AUTO_TRANSITION) app.remote.heard(old.mediaItemIndex, old.positionMs / 1000.0, ended = true)
    }

    override fun onEvents(p: Player, events: Player.Events) {
        if (p.playbackState == Player.STATE_ENDED && events.contains(Player.EVENT_PLAYBACK_STATE_CHANGED)) app.remote.heard(index, position, ended = true)
        if (events.contains(Player.EVENT_MEDIA_ITEM_TRANSITION)) {
            app.remote.moved()
            app.remote.mark()
        } else if (events.containsAny(Player.EVENT_PLAY_WHEN_READY_CHANGED, Player.EVENT_PLAYBACK_STATE_CHANGED, Player.EVENT_POSITION_DISCONTINUITY,
                Player.EVENT_PLAYBACK_SUPPRESSION_REASON_CHANGED)) app.remote.tell()
    }

    override fun onPlayWhenReadyChanged(play: Boolean, reason: Int) {
        wanted = play
        if (reason == Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM) app.remote.slept()
    }

    override fun onIsPlayingChanged(playing: Boolean) {
        clock.removeCallbacks(tick)
        if (playing) {
            if (player?.currentTracks?.let(::mute) != true) failures = 0
            clock.postDelayed(tick, 1000)
        } else {
            app.remote.mark()
            // En pausa Android cierra la salida exacta, y al abrirla otra vez tira lo que ya tenía escrito: que lo decodifique de nuevo
            val p = player ?: return
            if (app.usb?.exact == true && p.playbackState == Player.STATE_READY) p.seekTo(maxOf(0, p.currentPosition - 150))
        }
    }

    override fun onPlayerError(error: PlaybackException) {
        val p = player ?: return
        if (error.errorCode == PlaybackException.ERROR_CODE_AUDIO_TRACK_INIT_FAILED || error.errorCode == PlaybackException.ERROR_CODE_AUDIO_TRACK_WRITE_FAILED) {
            // El archivo no tiene la culpa: no hay que saltárselo
            if (app.usb?.refuse() == true) return p.prepare()
            p.pause()
            return app.remote.say("muda")
        }
        skip(p)
    }

    /** Media3 no avisa cuando el teléfono no sabe leer una pista: la «toca» en silencio, como si nada. */
    override fun onTracksChanged(tracks: Tracks) {
        if (mute(tracks)) player?.let(::skip)
    }

    private fun mute(tracks: Tracks) = tracks.containsType(C.TRACK_TYPE_AUDIO) && !tracks.isTypeSelected(C.TRACK_TYPE_AUDIO)

    /** La que toca no se puede oír: se avisa y sigue la que viene. */
    private fun skip(p: Player) {
        app.remote.failed(p.currentMediaItemIndex)
        if (++failures < 5 && p.hasNextMediaItem()) {
            p.seekToNextMediaItem()
            p.prepare()
        } else p.pause()
    }

    private val clock = Handler(Looper.getMainLooper())
    private var seconds = 0
    private val tick = object : Runnable {
        override fun run() {
            app.remote.heard(index, position)
            if (++seconds % 30 == 0) app.remote.mark()
            clock.postDelayed(this, 1000)
        }
    }
}
