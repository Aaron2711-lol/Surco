package surco.app

import android.Manifest.permission.MEDIA_CONTENT_CONTROL
import android.content.ContentProvider
import android.content.ContentValues
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Binder
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.os.Process
import android.provider.MediaStore
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaConstants
import androidx.media3.session.MediaLibraryService.LibraryParams
import androidx.media3.session.MediaLibraryService.MediaLibrarySession
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSession.ConnectionResult
import androidx.media3.session.MediaSession.ControllerInfo
import androidx.media3.session.MediaSession.MediaItemsWithStartPosition
import androidx.media3.session.SessionError
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.SettableFuture
import surco.core.Choice
import surco.core.Rack
import surco.core.Wish
import java.io.FileNotFoundException

/** Qué puede hacer cada quien: el coche, el reloj, la notificación u otra app. */
class Manners(private val app: App) : MediaLibrarySession.Callback {
    /** Quien Android considera de confianza lleva la música y escoge de la biblioteca. Una app cualquiera, solo mirar qué suena. */
    override fun onConnect(session: MediaSession, controller: ControllerInfo): ConnectionResult {
        val answer = ConnectionResult.AcceptedResultBuilder(session, controller)
        if (controller.isTrusted || session.isAutoCompanionController(controller)) {
            app.guests += controller.uid
            // Repetir y revolver son cosa de la página, que no se enteraría
            answer.setAvailableSessionCommands(ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS).setAvailablePlayerCommands(
                ConnectionResult.DEFAULT_PLAYER_COMMANDS.buildUpon().removeAll(Player.COMMAND_CHANGE_MEDIA_ITEMS, Player.COMMAND_SET_REPEAT_MODE,
                    Player.COMMAND_SET_SHUFFLE_MODE, Player.COMMAND_SET_SPEED_AND_PITCH).build())
        } else answer.setAvailableSessionCommands(ConnectionResult.DEFAULT_UNTRUSTED_SESSION_COMMANDS) // si no, Media3 le enseña la biblioteca a cualquiera
        return answer.build()
    }

    // ---------- la biblioteca
    override fun onGetLibraryRoot(session: MediaLibrarySession, browser: ControllerInfo, params: LibraryParams?): ListenableFuture<LibraryResult<MediaItem>> =
        Futures.immediateFuture(LibraryResult.ofItem(item(Choice(Rack.ROOT, "Surco", opens = true)), null)) // sin tocar la biblioteca: el coche espera poco

    override fun onGetItem(session: MediaLibrarySession, browser: ControllerInfo, id: String): ListenableFuture<LibraryResult<MediaItem>> = later {
        app.rack.item(id)?.let { LibraryResult.ofItem(item(it), null) } ?: LibraryResult.ofError(SessionError.ERROR_BAD_VALUE)
    }

    override fun onGetChildren(session: MediaLibrarySession, browser: ControllerInfo, id: String, page: Int, size: Int, params: LibraryParams?) =
        later { list(app.rack.rows(id), page, size, params) }

    override fun onSearch(session: MediaLibrarySession, browser: ControllerInfo, text: String, params: LibraryParams?): ListenableFuture<LibraryResult<Void>> = later {
        val n = app.rack.find(text).size
        app.main { session.notifySearchResultChanged(browser, text, n, params) }
        LibraryResult.ofVoid()
    }

    override fun onGetSearchResult(session: MediaLibrarySession, browser: ControllerInfo, text: String, page: Int, size: Int, params: LibraryParams?) =
        later { list(app.rack.find(text), page, size, params) }

    private fun list(rows: List<Choice>?, page: Int, size: Int, params: LibraryParams?): LibraryResult<ImmutableList<MediaItem>> =
        if (rows == null) LibraryResult.ofError(SessionError.ERROR_BAD_VALUE)
        else LibraryResult.ofItemList(rows.drop((page.toLong() * size).coerceAtMost(rows.size.toLong()).toInt()).take(size).map(::item), params)

    private fun item(c: Choice) = MediaItem.Builder().setMediaId(c.id).setMediaMetadata(
        MediaMetadata.Builder().setTitle(c.title).setArtist(c.sub.ifEmpty { null }).setIsBrowsable(c.opens).setIsPlayable(c.plays)
            .setArtworkUri(c.cover?.let(app::art)).setExtras(Bundle().apply {
                if (c.pictures) putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_BROWSABLE, MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_GRID_ITEM)
                if (c.group.isNotEmpty()) putString(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_GROUP_TITLE, c.group)
            }).build(),
    ).build()

    /** Con la biblioteca se trabaja fuera del hilo principal. */
    private fun <T> later(make: () -> T): ListenableFuture<T> = SettableFuture.create<T>().also { answer ->
        app.work {
            try {
                answer.set(make())
            } catch (e: Exception) {
                answer.setException(e)
            }
        }
    }

    // ---------- lo que suena
    /** Tocaron un renglón o pidieron algo hablando. Media3 pone la cola que se le conteste. */
    override fun onSetMediaItems(session: MediaSession, controller: ControllerInfo, items: List<MediaItem>, i: Int, t: Long): ListenableFuture<MediaItemsWithStartPosition> {
        val answer = SettableFuture.create<MediaItemsWithStartPosition>()
        val asked = items.firstOrNull() ?: return answer.also { it.setException(IllegalArgumentException()) }
        val wish = asked.requestMetadata.let { wish(it.searchQuery, it.extras) }
        if (asked.mediaId.isEmpty() && wish == Wish() && app.engine.has) return onPlaybackResumption(session, controller, true) // «pon música»: la que ya estaba
        app.work {
            val order = if (asked.mediaId.isEmpty()) app.rack.speak(wish) else app.rack.order(asked.mediaId)
            app.main {
                if (order == null) {
                    session.sendError(controller, SessionError(SessionError.ERROR_BAD_VALUE, sorry(wish)))
                    answer.setException(NoSuchElementException())
                } else {
                    app.remote.adopt(order)
                    answer.set(MediaItemsWithStartPosition(app.engine.items(), order.i, 0))
                }
            }
        }
        return answer
    }

    /** Pidieron reproducir desde unos audífonos, el coche o la notificación, y la app estaba cerrada: sigue donde iba. */
    override fun onPlaybackResumption(session: MediaSession, controller: ControllerInfo, play: Boolean): ListenableFuture<MediaItemsWithStartPosition> {
        val answer = SettableFuture.create<MediaItemsWithStartPosition>()
        app.work {
            app.library.shelf()
            app.main {
                if (!app.engine.has) answer.setException(UnsupportedOperationException("No hay nada que seguir."))
                else answer.set(MediaItemsWithStartPosition(app.engine.items(), app.engine.index, (app.engine.position * 1000).toLong()))
            }
        }
        return answer
    }
}

/** Lo que pidieron con la voz, como lo manda Android. */
@Suppress("DEPRECATION") // las listas de MediaStore ya no se usan, pero la voz las sigue nombrando así
fun wish(text: String?, x: Bundle?): Wish {
    fun said(key: String) = x?.getString(key)?.ifBlank { null }
    return Wish(text?.trim() ?: "", said(MediaStore.EXTRA_MEDIA_ARTIST), said(MediaStore.EXTRA_MEDIA_ALBUM), said(MediaStore.EXTRA_MEDIA_TITLE),
        said(MediaStore.EXTRA_MEDIA_GENRE), said(MediaStore.EXTRA_MEDIA_PLAYLIST))
}

fun sorry(w: Wish) = "No encontré «${w.text.ifEmpty { w.title ?: w.album ?: w.artist ?: w.playlist ?: w.genre ?: "eso" }}» en tu música."

/** Las portadas para el coche y el sistema, que no pueden leer los archivos de la app. Solo para quien ya puede ver la biblioteca. */
class CoverProvider : ContentProvider() {
    override fun onCreate() = true
    override fun getType(uri: Uri) = "image/jpeg"

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        val c = context!!
        val who = Binder.getCallingUid()
        if (who != Process.myUid() && who !in c.app.guests && c.checkCallingPermission(MEDIA_CONTENT_CONTROL) != PackageManager.PERMISSION_GRANTED)
            throw SecurityException("Las portadas solo son para el coche y el sistema.")
        val file = c.app.covers.get(uri.lastPathSegment ?: "") ?: throw FileNotFoundException()
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun query(uri: Uri, what: Array<String>?, where: String?, args: Array<String>?, order: String?) = null
    override fun insert(uri: Uri, values: ContentValues?) = null
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<String>?) = 0
    override fun delete(uri: Uri, where: String?, args: Array<String>?) = 0
}
