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
    private val dir = File(app.cacheDir, "portadas")
    private val locks = Array(8) { Any() } // que dos pedidos de la misma no la hagan dos veces

    /** null si el disco no tiene portada o no se pudo leer. */
    fun get(disc: String): File? {
        val song = app.library.shelf().byId[disc]?.cover ?: return null
        val file = File(dir, hid("${song.path}|${song.mtime}|${song.size}", 20) + ".jpg")
        synchronized(locks[file.hashCode() and 7]) {
            if (file.exists()) return file
            val small = (if (song.picLen > 0) picture(app.files, song)?.let(::shrink) else app.files.image(song, SIDE)?.let(::fit)) ?: return null
            dir.mkdirs() // Android vacía la caché cuando le falta espacio, con la app abierta y sin avisar
            val new = File.createTempFile("nueva", null, dir)
            if (new.outputStream().use { small.compress(Bitmap.CompressFormat.JPEG, 88, it) } && new.renameTo(file)) return file
            new.delete() // no hubo espacio: a medias se quedaría así para siempre
            return null
        }
    }

    private fun shrink(image: ByteArray): Bitmap? = try {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(image))) { decoder, info, _ ->
            small(info.size.width, info.size.height)?.let { (w, h) -> decoder.setTargetSize(w, h) }
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
    } catch (_: IOException) { // no era una imagen
        null
    }

    /** Lo que presta Android puede llegar hasta del doble de lo que se le pidió. */
    private fun fit(image: Bitmap) = small(image.width, image.height)?.let { (w, h) -> Bitmap.createScaledBitmap(image, w, h, true) } ?: image

    /** A qué medidas hay que reducirla; null si ya cabe. */
    private fun small(w: Int, h: Int) = (SIDE.toFloat() / maxOf(w, h)).takeIf { it < 1 }?.let { k -> (w * k).roundToInt().coerceAtLeast(1) to (h * k).roundToInt().coerceAtLeast(1) }

    private companion object {
        const val SIDE = 800
    }
}
