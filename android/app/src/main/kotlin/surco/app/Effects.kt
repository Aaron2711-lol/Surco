package surco.app

import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.Timeline
import androidx.media3.common.util.Util
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.AudioSink.AudioSinkConfig
import androidx.media3.exoplayer.audio.ForwardingAudioSink
import surco.core.Marks
import surco.core.Mixer
import surco.core.Reel
import surco.core.Track
import surco.core.leadsTo
import surco.core.level
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToLong

/**
 * Lo que se le hace al sonido entre el decodificador y la salida. Si el usuario no pidió nada, todo pasa sin tocarse.
 *
 * Media3 llama a configure() una vez por pista, justo antes de su primera muestra: por eso el volumen cambia en la muestra exacta. A la salida se
 * le da un solo flujo, siempre en decimales y con un tiempo corrido; qué tiempo es para Media3 lo dice marks. Al mezclar, la canción que viene
 * empieza cuando se empieza a oír, y a la que acaba se le acorta el tiempo. Todo se llama desde el hilo que reproduce.
 */
class Effects(private val app: App, sink: AudioSink) : ForwardingAudioSink(sink) {
    private var on = false
    private var empty = true // no hay nada puesto: se puede cambiar de idea
    private var track: AudioSinkConfig? = null
    private var coming = false // track todavía no empieza a entrar
    private var trackStart = 0L
    private var last: Track? = null // la que entró antes
    private var fade = 0 // segundos de una canción sobre la otra

    private var mixer: Mixer? = null
    private var zero = 0L // a qué hora de la salida empezó mixer
    private val marks = Marks()
    private val out = ByteBuffer.allocateDirect(1 shl 15).order(ByteOrder.nativeOrder()).apply { limit(0) }
    private var outTime = 0L

    private fun clock(m: Mixer, frame: Long) = zero + frame * C.MICROS_PER_SECOND / m.rate

    override fun configure(config: AudioSinkConfig) {
        track = config
        if (empty) on = app.taste.touched
        if (on) coming = true else super.configure(config)
    }

    override fun setOutputStreamOffsetUs(us: Long) {
        trackStart = us
        super.setOutputStreamOffsetUs(us)
    }

    override fun handleBuffer(buffer: ByteBuffer, time: Long, count: Int): Boolean {
        if (empty) {
            val was = on
            on = app.taste.touched
            coming = on
            if (was && !on) super.configure(track!!)
        }
        if (!on) {
            empty = false
            return super.handleBuffer(buffer, time, count)
        }
        if (coming && !begin(time)) return false
        pump()
        mixer!!.put(buffer)
        pump()
        return !buffer.hasRemaining()
    }

    /** Lo que sigue es de track, y su primera muestra va en time. false: la salida tiene que cambiar, y antes debe irse lo que ya había. */
    private fun begin(time: Long): Boolean {
        val f = track!!.format
        val channels = maxOf(2, f.channelCount)
        var m = mixer
        if (empty) fade = app.taste.blend
        // Para mezclarlas hay que pasarlas a la misma frecuencia; si no se mezclan, cada una sale en la suya
        if (empty || m == null || m.channels != channels || fade == 0 && m.rate != f.sampleRate) {
            if (!empty) {
                m!!.finish()
                if (!pump()) return false
                zero = clock(m, m.taken)
            } else zero = time
            val rate = if (fade == 0) f.sampleRate else minOf(f.sampleRate, 48000) // de ahí no pasa Android de todos modos, y mide la cuarta parte
            val all = Format.Builder().setSampleMimeType(MimeTypes.AUDIO_RAW).setPcmEncoding(C.ENCODING_PCM_FLOAT).setSampleRate(rate).setChannelCount(channels)
            if (channels > 2) all.setChannelMask(f.channelMask)
            super.configure(AudioSinkConfig.Builder(all.build()).setOutputChannelMapping(if (channels > 2) track!!.outputChannelMapping else null).build())
            m = m?.takeIf { it.rate == rate && it.channels == channels && it.fade == fade * rate }?.apply { clear() }
                ?: Mixer(rate, channels, if (fade == 0) rate / 4 else (fade + 2) * rate, fade * rate)
            mixer = m
            empty = false
        }
        marks.put(clock(m, m.start(reel(f, time))), time)
        coming = false
        return true
    }

    /** Lo que hay que hacerle a track, que entra en time. */
    private fun reel(f: Format, time: Long): Reel {
        val t = track!!
        val i = t.mediaPeriodId?.let { t.timeline.getIndexOfPeriod(it.periodUid) } ?: C.INDEX_UNSET
        val shelf = app.library.shelf()
        val song = if (i == C.INDEX_UNSET) null else shelf.tracks[t.timeline.getWindow(t.timeline.getPeriod(i, Timeline.Period()).windowIndex, Timeline.Window()).mediaItem.mediaId]
        val before = last
        last = song
        val into = maxOf(0, ((time - trackStart) / 1e6 * f.sampleRate).roundToLong()) // cuántos cuadros se saltó
        val length = ((song?.song?.duration ?: 0.0) * f.sampleRate).roundToLong()
        return Reel(
            f.sampleRate, f.channelCount, Util.getByteDepth(f.pcmEncoding) * 8, f.pcmEncoding == C.ENCODING_PCM_FLOAT,
            skip = maxOf(0, f.encoderDelay - into).toInt(), // el relleno del principio solo está si entra desde el principio
            drop = maxOf(0, f.encoderPadding),
            level = if (app.taste.even && song != null) level(song.song.loudness, app.remote.album == song.home.id, shelf.usual) else 1f,
            length = length, left = maxOf(0, length - into),
            blend = fade > 0 && before != null && song != null && !(before leadsTo song),
        )
    }

    /** Le da a la salida lo que ya se puede oír. true: lo aceptó todo. */
    private fun pump(): Boolean {
        val m = mixer ?: return true
        while (true) {
            if (!out.hasRemaining()) {
                outTime = clock(m, m.taken)
                out.clear()
                m.take(out)
                out.flip()
                if (!out.hasRemaining()) return true
            }
            if (!super.handleBuffer(out, outTime, 1)) return false
        }
    }

    /**
     * Se llama a cada rato mientras hay música. Normalmente la canción que sigue llega con segundos de sobra; si no (el archivo está dañado, o la
     * memoria es lenta), lo que se guardaba para mezclarla sale antes de que se oiga un hueco.
     */
    fun tend() {
        val m = mixer
        if (!on || m == null) return
        if (m.held > 0 && m.ready == 0L && !out.hasRemaining()) {
            val at = super.getCurrentPositionUs(false)
            if (at != AudioSink.CURRENT_POSITION_NOT_SET && clock(m, m.taken) - at < 200_000) m.hurry()
        }
        pump()
    }

    private val waiting get() = on && (out.hasRemaining() || (mixer?.ready ?: 0) > 0)

    override fun playToEndOfStream() {
        if (on) mixer?.finish()
        if (!on || pump()) super.playToEndOfStream()
    }

    override fun hasPendingData() = waiting || super.hasPendingData()
    override fun isEnded() = !waiting && super.isEnded()

    override fun getCurrentPositionUs(sourceEnded: Boolean): Long {
        val at = super.getCurrentPositionUs(sourceEnded)
        return if (on && at != AudioSink.CURRENT_POSITION_NOT_SET) marks.real(at) else at
    }

    /** Media3 avisa que el tiempo da un salto. En el flujo corrido no hay saltos: de eso se encarga marks. */
    override fun handleDiscontinuity() {
        if (!on) super.handleDiscontinuity()
    }

    override fun flush() {
        super.flush()
        forget()
    }

    override fun reset() {
        super.reset()
        forget()
    }

    private fun forget() {
        last = null
        mixer?.clear()
        marks.clear()
        out.limit(0)
        empty = true
    }
}
