@file:Suppress("DEPRECATION") // Android Auto sigue hablando con lo de antes

package surco.coche

import android.app.Activity
import android.app.Instrumentation
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.service.notification.NotificationListenerService
import android.support.v4.media.MediaBrowserCompat
import android.support.v4.media.session.MediaControllerCompat
import android.support.v4.media.session.PlaybackStateCompat
import org.json.JSONArray
import org.json.JSONObject
import org.xmlpull.v1.XmlPullParser
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ExecutionException
import java.util.concurrent.TimeUnit

/** A quien puede leer las notificaciones, Android le confía los controles de la música, como al coche. Y puede oprimir sus botones, como un reloj. */
class Oidos : NotificationListenerService() {
    override fun onListenerConnected() {
        here.complete(this)
    }

    companion object {
        val here = CompletableFuture<Oidos>()
    }
}

/**
 * Hace lo que le pidan, en orden, y contesta en JSON:
 *     am instrument -w -e app PAQUETE -e haz '[["entra"],["abre","discos"],["di","los faros"]]' surco.coche/.Coche
 */
class Coche : Instrumentation() {
    private lateinit var args: Bundle
    private lateinit var browser: MediaBrowserCompat
    private lateinit var car: MediaControllerCompat
    private val complaints = JSONArray()
    private val app get() = args.getString("app")!!

    override fun onCreate(args: Bundle) {
        super.onCreate(args)
        this.args = args
        start()
    }

    override fun onStart() {
        val todo = JSONArray(args.getString("haz"))
        val out = JSONArray(List(todo.length()) {
            try {
                todo.getJSONArray(it).let { x -> run(x.getString(0), x.optString(1), x.optJSONObject(2)) } ?: JSONObject.NULL
            } catch (e: ExecutionException) {
                e.cause!!.message
            } catch (e: Exception) {
                e.toString()
            }
        })
        finish(Activity.RESULT_OK, Bundle().apply { putString("r", out.toString()) })
    }

    private fun run(what: String, x: String, more: JSONObject?): Any? = when (what) {
        "entra" -> enter()
        "raiz" -> JSONObject().put("id", browser.root).put("extras", json(browser.extras))
        "abre" -> open(x, 0)
        "cambia" -> open(x, 1) // lo que manda la app por su cuenta cuando cambia
        "busca" -> rows { f ->
            browser.search(x, null, object : MediaBrowserCompat.SearchCallback() {
                override fun onSearchResult(query: String, extras: Bundle?, rows: List<MediaBrowserCompat.MediaItem>) = done(f, rows)
                override fun onError(query: String, extras: Bundle?) = fail(f, "No sabe buscar")
            })
        }
        "toca" -> car.transportControls.playFromMediaId(x, null).let { null }
        "di" -> car.transportControls.playFromSearch(x, Bundle().apply { more?.keys()?.forEach { putString(it, more.getString(it)) } }).let { null }
        "sigue" -> car.transportControls.play().let { null }
        "espera" -> Thread.sleep(x.toLong()).let { null }
        "quejas" -> complaints
        "oprime" -> press(x, more!!.getString("canal")).let { null }
        "portada" -> context.contentResolver.openInputStream(Uri.parse(x))!!.use(BitmapFactory::decodeStream).let { JSONArray(listOf(it.width, it.height)) }
        "auto" -> declared()
        else -> error("¿$what?")
    }

    /** Un botón de una notificación de la app. */
    private fun press(button: String, channel: String) {
        NotificationListenerService.requestRebind(ComponentName(context, Oidos::class.java)) // al empezar, Android cierra lo que hubiera de esta app
        val n = Oidos.here.get(15, TimeUnit.SECONDS).activeNotifications.single { it.packageName == app && it.notification.channelId == channel }
        n.notification.actions.single { "${it.title}" == button }.actionIntent.send()
    }

    private fun open(id: String, skip: Int): JSONArray {
        var n = 0
        return rows { f ->
            browser.subscribe(id, object : MediaBrowserCompat.SubscriptionCallback() {
                override fun onChildrenLoaded(id: String, rows: List<MediaBrowserCompat.MediaItem>) {
                    if (n++ == skip) f.complete(rows)
                }
                override fun onError(id: String) = fail(f, "No existe")
            })
        }
    }

    private fun <T> done(f: CompletableFuture<T>, x: T) = Unit.also { f.complete(x) }
    private fun fail(f: CompletableFuture<*>, why: String) = Unit.also { f.completeExceptionally(Exception(why)) }

    /** Lo que conteste la app. A todo se le habla desde el hilo principal. */
    private fun <T> answer(ask: (CompletableFuture<T>) -> Unit): T = CompletableFuture<T>().also { f -> runOnMainSync { ask(f) } }.get(15, TimeUnit.SECONDS)

    private fun enter() {
        val service = context.packageManager.queryIntentServices(Intent("android.media.browse.MediaBrowserService").setPackage(app), 0).single().serviceInfo
        answer { f ->
            browser = MediaBrowserCompat(context, ComponentName(service.packageName, service.name), object : MediaBrowserCompat.ConnectionCallback() {
                override fun onConnected() = done(f, Unit)
                override fun onConnectionFailed() = fail(f, "No me dejó entrar")
            }, null)
            browser.connect()
        }
        car = MediaControllerCompat(context, browser.sessionToken)
        car.registerCallback(object : MediaControllerCompat.Callback() {
            override fun onPlaybackStateChanged(state: PlaybackStateCompat?) {
                state?.errorMessage?.let { complaints.put("$it") }
            }
        }, Handler(Looper.getMainLooper()))
    }

    private fun rows(ask: (CompletableFuture<List<MediaBrowserCompat.MediaItem>>) -> Unit) = JSONArray(answer(ask).map {
        val d = it.description
        JSONObject().put("id", it.mediaId).put("title", "${d.title}").put("sub", "${d.subtitle ?: ""}").put("icon", d.iconUri?.toString())
            .put("opens", it.isBrowsable).put("plays", it.isPlayable).put("extras", json(d.extras))
    })

    private fun json(b: Bundle?) = JSONObject().apply { @Suppress("DEPRECATION") b?.keySet()?.forEach { put(it, b.get(it)) } }

    /** Lo que dice la app que sabe hacer en un coche: sin esto, Android Auto ni la enseña. */
    private fun declared(): JSONArray {
        val info = context.packageManager.getApplicationInfo(app, PackageManager.GET_META_DATA)
        val x = context.packageManager.getResourcesForApplication(info).getXml(info.metaData!!.getInt("com.google.android.gms.car.application"))
        val out = JSONArray()
        while (x.next() != XmlPullParser.END_DOCUMENT) if (x.eventType == XmlPullParser.START_TAG && x.name == "uses") out.put(x.getAttributeValue(null, "name"))
        return out
    }
}
