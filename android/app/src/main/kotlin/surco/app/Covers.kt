package surco.app

import android.graphics.Bitmap
import android.graphics.ImageDecoder
import surco.core.hid
import surco.core.picture
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import kotlin.math.roundToInt

/** Las portadas, ya reducidas y guardadas: las que traen adentro los archivos de alta resolución pesan varios megas. */
class Covers(private val app: App) {
    private val dir = File(app.cacheDir, "portadas").apply { mkdirs() }
    private val locks = Array(8) { Any() } // que dos pedidos de la misma no la hagan dos veces

    /** null si el disco no tiene portada o no se pudo leer. */
    fun get(disc: String): File? {
        val song = app.library.shelf().byId[disc]?.cover ?: return null
        val file = File(dir, hid("${song.path}|${song.mtime}|${song.size}", 20) + ".jpg")
        synchronized(locks[file.hashCode() and 7]) {
            if (file.exists()) return file
            val small = shrink(picture(app.files, song) ?: return null) ?: return null
            val new = File.createTempFile("nueva", null, dir)
            if (new.outputStream().use { small.compress(Bitmap.CompressFormat.JPEG, 88, it) } && new.renameTo(file)) return file
            new.delete() // no hubo espacio: a medias se quedaría así para siempre
            return null
        }
    }

    private fun shrink(image: ByteArray): Bitmap? = try {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(image))) { decoder, info, _ ->
            val k = SIDE / maxOf(info.size.width, info.size.height)
            if (k < 1) decoder.setTargetSize((info.size.width * k).roundToInt().coerceAtLeast(1), (info.size.height * k).roundToInt().coerceAtLeast(1))
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
    } catch (_: IOException) { // no era una imagen
        null
    }

    private companion object {
        const val SIDE = 800f
    }
}
