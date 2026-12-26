package surco.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.storage.StorageManager
import android.provider.MediaStore
import android.provider.MediaStore.Audio.Media
import surco.core.AUDIO
import surco.core.FileInput
import surco.core.Files
import surco.core.Found
import java.io.IOException
import java.io.RandomAccessFile

/** La música del teléfono. Android ya sabe dónde está cada archivo (MediaStore); las etiquetas las lee el núcleo. */
class PhoneFiles(private val context: Context) : Files {
    override val allowed get() = context.checkSelfPermission(PERMISSION) == PackageManager.PERMISSION_GRANTED

    /** La raíz de cada memoria que está puesta: la del teléfono y, si hay, la tarjeta. */
    private fun volumes() = context.getSystemService(StorageManager::class.java).storageVolumes.mapNotNull { it.directory?.path }

    override val roots get() = volumes().flatMap { listOf("$it/Music", it) }
    override val nameless get() = volumes().toSet()
    override fun away(path: String) = volumes().none { path.startsWith("$it/") }

    override fun list(): List<Found> {
        val found = ArrayList<Found>()
        val rows = context.contentResolver.query(ALL, arrayOf(Media.DATA, Media.DATE_MODIFIED, Media.SIZE, Media._ID), "${Media.IS_MUSIC}!=0", null, Media.DATA)
        rows?.use { c ->
            while (c.moveToNext()) {
                val path = c.getString(0) ?: continue
                // En Android/ guardan lo suyo otras apps: los audios de WhatsApp no son discos
                if (path.substringAfterLast('.').lowercase() in AUDIO && "/Android/" !in path) found += Found(path, c.getLong(1), c.getLong(2), c.getLong(3))
            }
        } ?: throw IOException("Android no contestó qué música hay.")
        return found
    }

    override fun open(path: String) = FileInput(RandomAccessFile(path, "r"))

    /** Avisa cuando cambia la música, un momento después del último cambio: al copiar un disco llegan muchos avisos. */
    fun watch(handler: Handler, changed: () -> Unit) {
        val tell = Runnable(changed)
        context.contentResolver.registerContentObserver(ALL, true, object : ContentObserver(handler) {
            override fun onChange(self: Boolean, uri: Uri?) {
                handler.removeCallbacks(tell)
                handler.postDelayed(tell, 2000)
            }
        })
    }

    companion object {
        val PERMISSION = if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_AUDIO else Manifest.permission.READ_EXTERNAL_STORAGE
        val ALL: Uri = Media.getContentUri(MediaStore.VOLUME_EXTERNAL)
    }
}
