package surco.core

import java.io.IOException

/** La portada que una pista trae adentro. null: no trae, o el archivo ya no está. */
fun picture(files: Files, s: Song): ByteArray? {
    if (s.picLen <= 0) return null
    return try {
        files.open(s.path).use { f ->
            if (s.picOff >= 0) f.read(s.picOff, s.picLen)
            else readTags(f, s.path.substringAfterLast('.').lowercase(), wantPicture = true).pictureBytes
        }?.takeIf { it.isNotEmpty() }
    } catch (_: IOException) {
        null
    }
}
