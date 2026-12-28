package surco.app

import android.app.ActivityOptions
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.hardware.display.DisplayManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.util.SizeF
import android.util.TypedValue
import android.view.KeyEvent
import android.view.View
import android.widget.RemoteViews
import androidx.media3.common.Player
import surco.core.Disc
import surco.core.Fit
import surco.core.Form
import surco.core.Spine
import surco.core.arrange
import surco.core.before
import surco.core.plain
import surco.core.tr

/**
 * Lo que se ve en la pantalla de inicio: qué suena, y en la repisa lo último que se puso. Se dibuja otra vez solo cuando algo cambia, y si hay
 * algún widget puesto. Se usa desde el hilo principal.
 */
class Front(private val app: App) : Player.Listener {
    /** Lo que suena, y de qué disco o lista salió. */
    private data class Now(val song: String?, val from: String?, val playing: Boolean)

    private val manager: AppWidgetManager? = app.getSystemService(AppWidgetManager::class.java) // no todos los dispositivos tienen dónde ponerlos
    private val handler = Handler(Looper.getMainLooper())
    private val draw = Runnable { show() }
    private var player: Player? = null
    private var shown: Now? = null

    private fun now(): Now {
        val from = app.remote.from // primero, para que recuerde la cola
        return Now(app.engine.song, from, app.engine.playing)
    }

    fun attach(p: Player) {
        player = p
        p.addListener(this)
        soon()
    }

    fun detach() {
        player?.removeListener(this)
        player = null
        soon()
    }

    override fun onEvents(player: Player, events: Player.Events) {
        if (now() != shown) soon()
    }

    /** Algo cambió. Al saltar canciones rápido se dibuja solo la última. */
    fun soon() {
        handler.removeCallbacks(draw)
        handler.postDelayed(draw, 150)
    }

    /** Dibuja los que haya. done: ya quedaron. */
    fun show(done: () -> Unit = {}) {
        handler.removeCallbacks(draw)
        val m = manager ?: return done()
        val all = listOf(Widget::class.java, WidgetOutside::class.java).flatMap { kind -> m.getAppWidgetIds(ComponentName(app, kind)).map { it to (kind == WidgetOutside::class.java) } }
        if (all.isEmpty()) return done()
        val now = now().also { shown = it }
        app.work {
            try {
                val scene = Scene(now)
                for ((id, outside) in all) m.getAppWidgetOptions(id).let { size ->
                    try {
                        m.updateAppWidget(id, scene.views(size, outside))
                    } catch (_: IllegalArgumentException) { // Android no acepta imágenes que pesen más que pantalla y media, y uno enorme se pasa
                        m.updateAppWidget(id, Scene(now, .5f).views(size, outside))
                    }
                }
            } catch (e: RuntimeException) { // un dibujo que no sale no debe callar la música
                Log.e("Surco", "No se pudo dibujar el widget", e)
            } finally {
                done()
            }
        }
    }

    // ---------- los toques
    /** what: uno de los botones, o el disco o la lista de un lomo. done: ya se hizo. */
    fun touched(what: String, done: () -> Unit) {
        val now = now()
        val e = app.engine
        when {
            what == PAUSE || what == now.from && now.playing -> e.pause()
            what == NEXT || what == BACK -> if (e.step(if (what == NEXT) 1 else -1)) play()
            what == now.from || what == PLAY && e.has -> play()
            else -> return app.work { // otra cosa; o nada estaba puesto, y va todo en aleatorio
                val order = app.rack.order(if (what == PLAY) "~:todo" else what)
                app.main {
                    if (order == null) soon() // ya no está
                    else {
                        app.remote.adopt(order)
                        if (e.awake) e.open(order.ids, order.i) // si no, el servicio la encuentra al empezar
                        play()
                    }
                    done()
                }
            }
        }
        done()
    }

    /** Lo mismo que el botón de unos audífonos: despierta al servicio si hace falta, y sigue donde iba. */
    private fun play() {
        val press = Intent(Intent.ACTION_MEDIA_BUTTON).setClass(app, PlayerService::class.java)
            .putExtra(Intent.EXTRA_KEY_EVENT, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_MEDIA_PLAY))
        try {
            app.startForegroundService(press)
        } catch (e: IllegalStateException) { // Android lo permite porque alguien tocó el widget; si algún teléfono no, que no se cierre la app
            Log.e("Surco", "Android no dejó empezar la música", e)
        }
    }

    // ---------- el dibujo
    /** Todo lo que hace falta para dibujar, leído una sola vez. No va en el hilo principal. */
    private inner class Scene(private val now: Now, fine: Float = 1f) {
        private val shelf = app.library.shelf()
        private val music = app.files.allowed && shelf.tracks.isNotEmpty()
        private val track = shelf.tracks[now.song]
        private val paints = app.store.colors()
        private val brush = Brush(app, fine)
        private val spines = HashMap<String, Spine?>()
        private val picture by lazy { track?.let { app.covers.get(it.home.id) } }

        private fun color(d: Disc) = paints[d.id]?.let(Color::parseColor) ?: plain(d.title + d.artist)
        private fun spine(id: String) = if (id in spines) spines[id] else app.rack.spine(id).also { spines[id] = it }

        fun views(options: Bundle, outside: Boolean): RemoteViews {
            @Suppress("DEPRECATION") // la nueva es de Android 13
            val sizes = if (Build.VERSION.SDK_INT >= 31) options.getParcelableArrayList<SizeF>(AppWidgetManager.OPTION_APPWIDGET_SIZES) else null
            if (!sizes.isNullOrEmpty()) return RemoteViews(sizes.associateWith { views(it.width.toInt(), it.height.toInt(), outside) })
            fun side(key: String, usual: Int) = options.getInt(key).takeIf { it > 0 } ?: usual
            val (w, h) = if (outside) 352 to 339 else 320 to 180 // por si el lanzador no lo dice; el de afuera siempre mide eso
            val tall = views(side(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, w), side(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, h), outside)
            val wide = views(side(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, w), side(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, h), outside)
            return RemoteViews(wide, tall)
        }

        private fun views(w: Int, h: Int, outside: Boolean): RemoteViews {
            if (!music) return RemoteViews(app.packageName, R.layout.widget_vacio).apply {
                setTextViewText(R.id.titulo, tr("Toca para buscar tu música"))
                setOnClickPendingIntent(android.R.id.background, open(outside))
            }
            val fit = arrange(w, h)
            val v = RemoteViews(app.packageName, when (fit.form) { Form.STRIP -> R.layout.widget_tira; Form.PILE -> R.layout.widget_pila; Form.TABLE -> R.layout.widget_mesa })
            val disc = track?.home
            v.setInt(R.id.tinte, "setColorFilter", disc?.let(::color) ?: 0)
            v.setInt(R.id.tinte, "setImageAlpha", if (disc == null) 0 else TINT)
            v.setImageViewBitmap(R.id.funda, if (disc == null) brush.record(fit.side) else brush.sleeve(fit.side, cover(fit.side), color(disc), disc.title, now.playing))
            write(v, fit)
            buttons(v, fit)
            ledge(v, fit, w - 2 * fit.pad)
            for (id in listOf(R.id.funda, R.id.letrero)) v.setOnClickPendingIntent(id, open(outside))
            return v
        }

        private fun write(v: RemoteViews, fit: Fit) {
            val title = track?.title ?: tr("Todo en aleatorio")
            v.setTextViewText(R.id.titulo, title)
            v.setContentDescription(R.id.funda, if (fit.words) tr("Abrir el reproductor") else title)
            val who = track?.run { artist.ifEmpty { home.artist } } ?: ""
            v.setTextViewText(R.id.artista, who)
            v.setViewVisibility(R.id.artista, if (who.isEmpty()) View.GONE else View.VISIBLE)
            v.setViewVisibility(R.id.letrero, if (fit.words) View.VISIBLE else if (fit.form == Form.STRIP) View.INVISIBLE else View.GONE)
            val tight = fit.form == Form.PILE && fit.lines > 1 // los tres renglones, a lo alto del botón
            val big = if (tight) 1f else app.resources.configuration.fontScale.coerceIn(1f, 1.15f) // más grande ya no cabe
            v.setTextViewTextSize(R.id.titulo, TypedValue.COMPLEX_UNIT_DIP, big * if (tight) 14 else if (fit.lines > 1) 17 else 15)
            v.setTextViewTextSize(R.id.artista, TypedValue.COMPLEX_UNIT_DIP, big * if (tight) 12 else 13)
            v.setInt(R.id.titulo, "setMaxLines", if (who.isEmpty()) maxOf(2, fit.lines) else fit.lines)
        }

        private fun buttons(v: RemoteViews, fit: Fit) {
            fun button(id: Int, name: String, what: String, there: Boolean = true) {
                v.setViewVisibility(id, if (there) View.VISIBLE else View.GONE)
                v.setContentDescription(id, tr(name))
                v.setOnClickPendingIntent(id, touch(what))
            }
            v.setImageViewResource(R.id.tocar, if (now.playing) R.drawable.pausa else R.drawable.tocar)
            if (now.playing) button(R.id.tocar, "Pausar", PAUSE) else button(R.id.tocar, "Reproducir", PLAY)
            button(R.id.siguiente, "Siguiente", NEXT, fit.next && track != null)
            button(R.id.anterior, "Anterior", BACK, fit.back && track != null)
        }

        private fun ledge(v: RemoteViews, fit: Fit, w: Int) {
            if (fit.form == Form.STRIP) return
            val ids = if (fit.spines == 0) emptyList() else app.recent.shelf(fit.spines, { spine(it) != null }) { shelf.before(app.store.lately(300)) }
            for (id in listOf(R.id.repisa, R.id.tabla)) v.setViewVisibility(id, if (ids.isEmpty()) View.GONE else View.VISIBLE)
            if (ids.isEmpty()) return
            val some = ids.map { spine(it)!! }
            v.setImageViewBitmap(R.id.lomos, brush.ledge(some, w, fit.tall, some.indexOfFirst { it.id == now.from }, ::color))
            v.removeAllViews(R.id.toques)
            for (s in some) v.addView(R.id.toques, RemoteViews(app.packageName, when (s.width) { 5 -> R.layout.widget_lomo_delgado; 6 -> R.layout.widget_lomo_normal; else -> R.layout.widget_lomo_grueso }).apply {
                setContentDescription(R.id.lomo, if (s.list) tr("Lista · {0}", s.title) else tr("{0}, de {1}", s.title, s.artist))
                setOnClickPendingIntent(R.id.lomo, touch(s.id))
            })
        }

        /** La portada, ya reducida a más o menos lo que se va a ver. */
        private fun cover(side: Int): Bitmap? {
            val file = picture?.path ?: return null
            val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }.also { BitmapFactory.decodeFile(file, it) }
            val need = side * app.resources.displayMetrics.density
            return BitmapFactory.decodeFile(file, BitmapFactory.Options().apply { inSampleSize = 1; while (minOf(size.outWidth, size.outHeight) / (inSampleSize * 2) >= need) inSampleSize *= 2 })
        }
    }

    private fun touch(what: String) = PendingIntent.getBroadcast(app, 0,
        Intent(app, Widget::class.java).setData(Uri.fromParts("surco", what, null)).putExtra(Widget.TOUCHED, what).addFlags(Intent.FLAG_RECEIVER_FOREGROUND), PendingIntent.FLAG_IMMUTABLE)

    /** Abre la app; desde la pantalla de afuera, ahí mismo. */
    private fun open(outside: Boolean): PendingIntent {
        val front = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val there = outside && app.getSystemService(DisplayManager::class.java).getDisplay(1) != null
        return PendingIntent.getActivity(app, if (there) 1 else 0, front, PendingIntent.FLAG_IMMUTABLE, if (there) ActivityOptions.makeBasic().setLaunchDisplayId(1).toBundle() else null)
    }

    private companion object {
        const val PLAY = "tocar"
        const val PAUSE = "pausar"
        const val NEXT = "siguiente"
        const val BACK = "anterior"
        const val TINT = 56 // de 255: con más, la tinta deja de leerse sobre las portadas oscuras
    }
}
