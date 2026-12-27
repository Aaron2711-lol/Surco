package surco.app

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.storage.StorageManager
import android.provider.MediaStore
import android.provider.MediaStore.Audio.Media
import android.provider.MediaStore.Files.FileColumns
import android.util.Size
import surco.core.AUDIO
import surco.core.FileInput
import surco.core.Files
import surco.core.Found
import surco.core.Song
import surco.core.tr
import java.io.IOException
import java.io.RandomAccessFile

/** La música del teléfono. Android ya sabe dónde está cada archivo (MediaStore); las etiquetas las lee el núcleo. */
class PhoneFiles(private val context: Context) : Files {
    override val allowed get() = context.checkSelfPermission(PERMISSION) == PackageManager.PERMISSION_GRANTED

    /** La del teléfono y, si hay, la tarjeta. */
    override val volumes get() = context.getSystemService(StorageManager::class.java).storageVolumes
        .mapNotNull { v -> v.directory?.path?.let { it to v.getDescription(context) } }.toMap()

    override val roots get() = volumes.keys.flatMap { listOf("$it/Music", it) }
    override val nameless get() = volumes.keys
    override fun away(path: String) = volumes.keys.none { path.startsWith("$it/") }

    override fun list() = find(ALL, "${Media.IS_MUSIC}!=0", AUDIO)

    /** El permiso de música alcanza para las listas, y también para los .lrc que están junto a las pistas. */
    @Suppress("DEPRECATION") // lo anticuado es que Android lleve las listas; aquí solo dice cuáles archivos lo son
    override fun lists() = find(MediaStore.Files.getContentUri(MediaStore.VOLUME_EXTERNAL), "${FileColumns.MEDIA_TYPE}=${FileColumns.MEDIA_TYPE_PLAYLIST}", LISTS)

    private fun find(where: Uri, which: String, endings: Set<String>): List<Found> {
        val found = ArrayList<Found>()
        val rows = try {
            context.contentResolver.query(where, arrayOf(FileColumns.DATA, FileColumns.DATE_MODIFIED, FileColumns.SIZE, FileColumns._ID), which, null, FileColumns.DATA)
        } catch (_: RuntimeException) { // recién encendido, o al reiniciar su servicio de archivos, Android todavía no sabe qué hay
            null
        }
        rows?.use { c ->
            while (c.moveToNext()) {
                val path = c.getString(0) ?: continue
                // En Android/ guardan lo suyo otras apps: los audios de WhatsApp no son discos
                if (path.substringAfterLast('.').lowercase() in endings && "/Android/" !in path) found += Found(path, c.getLong(1), c.getLong(2), c.getLong(3))
            }
        } ?: throw IOException(tr("Android no contestó qué música hay."))
        return found
    }

    override fun open(path: String) = FileInput(RandomAccessFile(path, "r"))

    /** La imagen que está junto a una pista. Con el permiso de música una app no la puede abrir, pero Android sí, y la presta como miniatura. */
    fun image(s: Song, side: Int): Bitmap? = try {
        context.contentResolver.loadThumbnail(ContentUris.withAppendedId(ALL, s.media), Size(side, side), null)
    } catch (_: IOException) { // no hay
        null
    }

    override fun pictured(s: Song) = image(s, 64) != null

    /** Avisa cuando cambia la música, un momento después del último cambio: al copiar un disco llegan muchos avisos. */
    fun watch(handler: Handler, changed: () -> Unit) {
        val tell = Runnable(changed)
        val eye = object : ContentObserver(handler) {
            override fun onChange(self: Boolean, uri: Uri?) {
                handler.removeCallbacks(tell)
                handler.postDelayed(tell, 2000)
            }
        }
        @Suppress("DEPRECATION")
        val lists = if (Build.VERSION.SDK_INT > 30) MediaStore.Audio.Playlists.getContentUri(MediaStore.VOLUME_EXTERNAL)
            else MediaStore.Files.getContentUri(MediaStore.VOLUME_EXTERNAL) // el 11 no avisa aparte de las listas: hay que oírlo todo
        for (what in listOf(ALL, lists)) context.contentResolver.registerContentObserver(what, true, eye)
    }

    companion object {
        val PERMISSION = if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_AUDIO else Manifest.permission.READ_EXTERNAL_STORAGE
        val ALL: Uri = Media.getContentUri(MediaStore.VOLUME_EXTERNAL)
        private val LISTS = setOf("m3u", "m3u8")
    }
}
