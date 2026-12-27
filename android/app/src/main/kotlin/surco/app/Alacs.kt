package surco.app

import android.media.AudioFormat
import android.net.Uri
import android.os.Build
import androidx.media3.common.C
import androidx.media3.common.DataReader
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.ParserException
import androidx.media3.common.util.ParsableByteArray
import androidx.media3.common.util.Util
import androidx.media3.extractor.DefaultExtractorsFactory
import androidx.media3.extractor.Extractor
import androidx.media3.extractor.ExtractorInput
import androidx.media3.extractor.ExtractorOutput
import androidx.media3.extractor.ExtractorsFactory
import androidx.media3.extractor.PositionHolder
import androidx.media3.extractor.SeekMap
import androidx.media3.extractor.TrackOutput
import androidx.media3.extractor.mp4.FragmentedMp4Extractor
import androidx.media3.extractor.mp4.Mp4Extractor
import surco.core.Alac
import java.io.EOFException
import java.io.IOException

/** Con qué se abren los archivos: lo de Media3, que además sabe de ALAC. */
class Extractors : ExtractorsFactory {
    private val all = DefaultExtractorsFactory()

    override fun createExtractors() = wrap(all.createExtractors())
    override fun createExtractors(uri: Uri, headers: Map<String, List<String>>) = wrap(all.createExtractors(uri, headers))

    private fun wrap(list: Array<Extractor>) = Array(list.size) { i ->
        list[i].let { if (it.underlyingImplementation is Mp4Extractor || it.underlyingImplementation is FragmentedMp4Extractor) Alacs(it) else it }
    }
}

/**
 * Android no trae con qué leer ALAC. Aquí cada paquete se cambia por lo que dice, sin comprimir, en cuanto sale del archivo; de ahí en adelante es
 * igual que un WAV, y ni la salida exacta ni el volumen parejo ni la mezcla se enteran. Es lo que hace Media3 con los subtítulos.
 */
private class Alacs(private val file: Extractor) : Extractor {
    private val tracks = HashMap<Int, Track>()

    override fun init(output: ExtractorOutput) = file.init(object : ExtractorOutput {
        override fun track(id: Int, type: Int) = tracks.getOrPut(id) { Track(output.track(id, type)) }
        override fun endTracks() = output.endTracks()
        override fun seekMap(seekMap: SeekMap) = output.seekMap(seekMap)
    })

    override fun seek(position: Long, timeUs: Long) {
        for (t in tracks.values) t.size = 0 // de lo que iba a la mitad ya no llega el resto
        file.seek(position, timeUs)
    }

    override fun sniff(input: ExtractorInput) = file.sniff(input)
    override fun getSniffFailureDetails() = file.sniffFailureDetails
    override fun read(input: ExtractorInput, seekPosition: PositionHolder) = file.read(input, seekPosition)
    override fun release() = file.release()
    override fun getUnderlyingImplementation(): Extractor = file.underlyingImplementation

    private class Track(private val out: TrackOutput) : TrackOutput {
        private var alac: Alac? = null
        private var data = ByteArray(0)
        private val pcm = ParsableByteArray()
        var size = 0

        override fun format(format: Format) {
            val a = if (format.sampleMimeType == MimeTypes.AUDIO_ALAC) format.initializationData.firstOrNull()?.let(Alac::open) else null
            alac = a
            out.format(if (a == null) format else format.buildUpon().setSampleMimeType(MimeTypes.AUDIO_RAW).setCodecs(null).setInitializationData(null)
                .setMaxInputSize(a.out.size).setPcmEncoding(Util.getPcmEncoding(a.bytes * 8)).setSampleRate(a.rate).setChannelCount(a.channels)
                .setChannelMask(speakers(a.channels)).build())
        }

        override fun sampleData(input: DataReader, length: Int, allowEndOfInput: Boolean, sampleDataPart: Int): Int {
            if (alac == null) return out.sampleData(input, length, allowEndOfInput, sampleDataPart)
            room(length)
            val n = input.read(data, size, length)
            if (n != C.RESULT_END_OF_INPUT) size += n else if (!allowEndOfInput) throw EOFException()
            return n
        }

        override fun sampleData(data: ParsableByteArray, length: Int, sampleDataPart: Int) {
            if (alac == null) return out.sampleData(data, length, sampleDataPart)
            room(length)
            data.readBytes(this.data, size, length)
            size += length
        }

        private fun room(more: Int) {
            if (data.size < size + more) data = data.copyOf(maxOf(size + more, data.size * 2))
        }

        /** Ya está un paquete completo. offset: cuántos bytes de los que llegaron son del que sigue. */
        override fun sampleMetadata(timeUs: Long, flags: Int, size: Int, offset: Int, cryptoData: TrackOutput.CryptoData?) {
            val a = alac ?: return out.sampleMetadata(timeUs, flags, size, offset, cryptoData)
            val end = this.size - offset
            val n = try {
                a.decode(data, end - size, size)
            } catch (e: IOException) {
                throw ParserException.createForMalformedContainer(null, e)
            }
            pcm.reset(a.out, n)
            out.sampleData(pcm, n)
            out.sampleMetadata(timeUs, flags, n, 0, null)
            data.copyInto(data, 0, end, this.size)
            this.size = offset
        }

        override fun durationUs(durationUs: Long) = out.durationUs(durationUs)
    }

    private companion object {
        /** Con cuatro y con ocho canales, los de ALAC no son los que Android supone. Las bocinas de junto al centro no las acepta antes del 12L. */
        fun speakers(channels: Int) = when {
            channels == 4 -> AudioFormat.CHANNEL_OUT_STEREO or AudioFormat.CHANNEL_OUT_FRONT_CENTER or AudioFormat.CHANNEL_OUT_BACK_CENTER
            channels == 8 && Build.VERSION.SDK_INT >= 32 ->
                AudioFormat.CHANNEL_OUT_5POINT1 or AudioFormat.CHANNEL_OUT_FRONT_LEFT_OF_CENTER or AudioFormat.CHANNEL_OUT_FRONT_RIGHT_OF_CENTER
            else -> Format.NO_VALUE // los que él suponga
        }
    }
}
