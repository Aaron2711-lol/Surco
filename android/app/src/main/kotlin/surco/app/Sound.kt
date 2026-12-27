package surco.app

import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioMixerAttributes
import android.media.MediaFormat
import android.os.Handler
import android.os.Looper
import androidx.annotation.RequiresApi
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.util.Util
import androidx.media3.exoplayer.RenderersFactory
import androidx.media3.exoplayer.audio.AudioOutput
import androidx.media3.exoplayer.audio.AudioOutput.WriteException
import androidx.media3.exoplayer.audio.AudioOutputProvider.FormatConfig
import androidx.media3.exoplayer.audio.AudioOutputProvider.InitializationException
import androidx.media3.exoplayer.audio.AudioOutputProvider.OutputConfig
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.AudioTrackAudioOutputProvider
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.audio.ForwardingAudioOutput
import androidx.media3.exoplayer.audio.ForwardingAudioOutputProvider
import androidx.media3.exoplayer.audio.MediaCodecAudioRenderer
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import org.json.JSONObject
import surco.core.Shape
import surco.core.exactShape
import surco.core.pack
import surco.core.usbState
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Lo que decodifica y saca el audio. Va con decimales: con enteros de 16 bits, lo normal en Media3, un FLAC de 24 perdería 8. */
fun renderers(app: App) = RenderersFactory { handler, _, listener, _, _ ->
    val sink = DefaultAudioSink.Builder(app).setEnableFloatOutput(true)
    val usb = app.usb?.also { sink.setAudioOutputProvider(it.outputs()) }
    val effects = Effects(app, sink.build())
    arrayOf(object : MediaCodecAudioRenderer(app, DECODERS, true, handler, listener, effects) {
        override fun render(positionUs: Long, elapsedRealtimeUs: Long) {
            super.render(positionUs, elapsedRealtimeUs)
            try {
                effects.tend()
            } catch (e: AudioSink.InitializationException) {
                throw createRendererException(e, e.format, e.isRecoverable, PlaybackException.ERROR_CODE_AUDIO_TRACK_INIT_FAILED)
            } catch (e: AudioSink.WriteException) {
                throw createRendererException(e, e.format, e.isRecoverable, PlaybackException.ERROR_CODE_AUDIO_TRACK_WRITE_FAILED)
            }
        }

        override fun onOutputFormatChanged(format: Format, mediaFormat: MediaFormat?) {
            usb?.bits = if (format.pcmEncoding == Format.NO_VALUE) 0 else Util.getByteDepth(format.pcmEncoding) * 8
            super.onOutputFormatChanged(format, mediaFormat)
        }
    })
}

/** Para FLAC, primero el decodificador de Android: el de algunos fabricantes entrega solo 16 bits. */
private val DECODERS = MediaCodecSelector { mime, secure, tunneling ->
    MediaCodecSelector.DEFAULT.getDecoderInfos(mime, secure, tunneling).sortedBy { mime == MimeTypes.AUDIO_FLAC && !it.name.startsWith("c2.android.") }
}

/**
 * La salida USB exacta («bit-perfect»), de Android 14 en adelante: le pide a Android que no toque lo que va al DAC. Cada fabricante
 * decide si lo permite; si no se puede, la música suena de la forma normal y la página lo dice. Ver android/README.md.
 */
@RequiresApi(34)
class Usb(private val app: App) {
    private val audio = app.getSystemService(AudioManager::class.java)

    /** El DAC por el que sale la música, y todo lo que Android le puede pasar sin tocarlo. */
    private class Dac(val device: AudioDeviceInfo, val offers: Map<Shape, AudioMixerAttributes>)

    private val on get() = app.taste.exact

    /** Los del archivo que se empieza a decodificar; 0 si no lo dice, como un MP3. */
    @Volatile var bits = 0

    // La pista que está abierta y qué pasó con ella
    @Volatile private var file: Shape? = null
    @Volatile private var state = ""
    private var known = dac()?.device?.id

    /** Android dijo que sí y a la hora de sonar no pudo: la siguiente salida, normal. */
    @Volatile private var refused = false

    init {
        audio.registerAudioDeviceCallback(object : AudioDeviceCallback() {
            override fun onAudioDevicesAdded(added: Array<AudioDeviceInfo>) = look()
            override fun onAudioDevicesRemoved(removed: Array<AudioDeviceInfo>) = look()
        }, Handler(Looper.getMainLooper()))
    }

    private fun dac(): Dac? {
        val d = audio.getAudioDevicesForAttributes(MUSIC).firstOrNull { it.type == AudioDeviceInfo.TYPE_USB_DEVICE || it.type == AudioDeviceInfo.TYPE_USB_HEADSET }
        return d?.let { Dac(d, audio.getSupportedMixerAttributes(d).mapNotNull { a -> shape(a)?.let { it to a } }.toMap()) }
    }

    private fun shape(a: AudioMixerAttributes): Shape? {
        val f = a.format
        val bits = PCM.entries.find { it.value == f.encoding }?.key
        return if (bits == null || a.mixerBehavior != AudioMixerAttributes.MIXER_BEHAVIOR_BIT_PERFECT || f.channelMask != Util.getAudioTrackChannelConfig(f.channelCount)) null
        else Shape(bits, f.sampleRate, f.channelCount)
    }

    /** ¿Lo que suena llega intacto al DAC? */
    val exact get() = file != null && state == "si"

    // ---------- desde el hilo principal
    /** ¿Hay un DAC conectado con el que se pueda? */
    val ready get() = dac()?.offers.orEmpty().isNotEmpty()

    /** Conectaron o quitaron algo. */
    private fun look() {
        val d = dac()
        if (d?.device?.id != known) {
            known = d?.device?.id
            if (on && d != null && d.offers.isNotEmpty()) app.engine.reopen(pause = true) // sin volumen propio sonaría de golpe al máximo
        }
        tell()
    }

    /** No se pudo abrir la salida. ¿Era la exacta? Entonces hay que intentarlo otra vez, y ahora será normal. */
    fun refuse(): Boolean {
        if (!exact) return false
        refused = true
        val here = audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { it.id == known } // dac() ya no lo encuentra: se quedó sin salida
        if (here && audio.mode == AudioManager.MODE_NORMAL) { // ni lo desconectaron ni hay una llamada: con este DAC no se puede
            app.taste.receive(JSONObject().put("exacta", false))
            app.remote.say("apagada")
            tell()
        }
        return true
    }

    fun tell() {
        val d = dac()
        app.page?.invoke(usbState(on, d?.device?.productName?.toString(), d?.offers?.keys.orEmpty(), file, state).toString())
    }

    // ---------- desde el hilo de reproducción
    /** Le abre a Media3 las salidas de audio. */
    fun outputs() = object : ForwardingAudioOutputProvider(AudioTrackAudioOutputProvider.Builder(app).build()) {
        private var held: AudioDeviceInfo? = null

        override fun getAudioOutput(config: OutputConfig): AudioOutput {
            val d = if (on) dac() else null
            val shape = d?.let { fit(it, config) }
            file = fileOf(config)
            state = if (shape == null) "pista" else "fallo"
            val skip = refused
            refused = false
            var out: AudioOutput? = null
            if (shape != null && !skip && audio.setPreferredMixerAttributes(MUSIC, d.device, d.offers.getValue(shape))) {
                held = d.device
                val size = config.bufferSize / (sample(config) * channels(config)) * (shape.bits / 8 * shape.channels)
                val exact = config.buildUpon().setEncoding(PCM.getValue(shape.bits)).setChannelMask(Util.getAudioTrackChannelConfig(shape.channels)).setBufferSize(size).build()
                try {
                    out = Output(super.getAudioOutput(exact), config, shape)
                    state = "si"
                } catch (_: InitializationException) { // en una llamada, por ejemplo
                }
            }
            if (out == null) {
                free()
                out = Output(super.getAudioOutput(config), config, null)
            }
            app.main(::tell)
            return out
        }

        private fun free() {
            held?.let { audio.clearPreferredMixerAttributes(MUSIC, it) }
            held = null
        }

        override fun release() {
            file = null
            free()
            app.main(::tell)
            super.release()
        }
    }

    private fun sample(c: OutputConfig) = Util.getByteDepth(c.encoding)
    private fun channels(c: OutputConfig) = Integer.bitCount(c.channelMask)
    private fun carried(c: OutputConfig) = if (c.encoding == C.ENCODING_PCM_FLOAT) 24 else 16
    private fun fileOf(c: OutputConfig) = Shape(if (bits > 0) bits else carried(c), c.sampleRate, channels(c))

    /** En qué forma le llega intacta al DAC una pista así. null: no se puede, o el decodificador ya no la entrega completa. */
    private fun fit(d: Dac, c: OutputConfig) = fileOf(c).takeIf { it.bits <= carried(c) }?.let { exactShape(d.offers.keys, it) }

    /**
     * Una salida abierta. Con shape, le da al DAC cada muestra como la recibe, y Media3 cree que llegó como la mandó.
     *
     * Android abre la salida exacta apenas cuando la pista empieza a sonar, y tira lo que ya le hubieran escrito. Por eso lo que
     * llega antes de play() se queda guardado aquí.
     */
    private inner class Output(out: AudioOutput, config: OutputConfig, private val shape: Shape?) : ForwardingAudioOutput(out) {
        private val float = config.encoding == C.ENCODING_PCM_FLOAT
        private val copies = if (shape == null) 1 else shape.channels / channels(config)
        private val from = sample(config) * channels(config)
        private val to = if (shape == null) from else shape.bits / 8 * shape.channels
        private val early = memory(if (shape == null) 0 else out.bufferSizeInFrames.toInt())
        private val part = memory(if (shape == null) 0 else 1024)
        private var started = false
        private var ended = false

        private fun memory(frames: Int) = ByteBuffer.allocateDirect(frames * to).order(ByteOrder.nativeOrder())

        // Solo cuenta como escrito lo que ya salió de buffer: Media3 lo devuelve al decodificador en cuanto queda vacío
        override fun write(buffer: ByteBuffer, encodedAccessUnitCount: Int, presentationTimeUs: Long): Boolean {
            if (shape == null) return super.write(buffer, encodedAccessUnitCount, presentationTimeUs)
            if (!started) {
                buffer.position(buffer.position() + convert(buffer, early))
                return !buffer.hasRemaining()
            }
            if (early.hasRemaining() && !super.write(early, 1, presentationTimeUs)) return false
            while (buffer.remaining() >= from) {
                part.clear()
                convert(buffer, part)
                part.flip()
                val all = super.write(part, 1, presentationTimeUs)
                buffer.position(buffer.position() + part.position() / to * from)
                if (!all) return false
            }
            return !buffer.hasRemaining()
        }

        /** Agrega a into lo que le quepa de buffer, sin moverlo. Cuántos bytes de buffer fueron. */
        private fun convert(buffer: ByteBuffer, into: ByteBuffer): Int {
            val size = minOf(buffer.remaining() / from, into.remaining() / to) * from
            val some = buffer.duplicate().order(ByteOrder.nativeOrder())
            some.limit(some.position() + size)
            pack(some, float, shape!!.bits, copies, into)
            return size
        }

        override fun play() {
            super.play()
            if (shape == null || started) return
            started = true
            early.flip()
            try {
                super.write(early, 1, 0) // cabe entero: mide lo mismo que la pista de Android
            } catch (_: WriteException) { // lo repetirá el próximo write()
            }
            if (ended) super.stop()
        }

        override fun stop() {
            if (shape == null || started) super.stop() else ended = true
        }

        override fun flush() {
            if (started) early.limit(0) else early.clear()
            ended = false
            super.flush()
        }

        override fun canReuseAudioOutput(currentConfig: OutputConfig, newFormat: FormatConfig, newConfig: OutputConfig): Boolean {
            if (newConfig != currentConfig || (if (on) dac()?.let { fit(it, newConfig) } else null) != shape) return false
            file = fileOf(newConfig)
            app.main(::tell)
            return true
        }
    }

    private companion object {
        val MUSIC: android.media.AudioAttributes =
            android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_MEDIA).setContentType(android.media.AudioAttributes.CONTENT_TYPE_MUSIC).build()
        val PCM = mapOf(16 to AudioFormat.ENCODING_PCM_16BIT, 24 to AudioFormat.ENCODING_PCM_24BIT_PACKED, 32 to AudioFormat.ENCODING_PCM_32BIT)
    }
}
