package surco.inicio

import android.app.Activity
import android.appwidget.AppWidgetHost
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Intent
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.util.SizeF
import android.view.ViewGroup
import android.view.WindowInsets
import android.widget.FrameLayout
import org.json.JSONArray
import kotlin.math.roundToInt

/**
 * Pone widgets de los tamaños que le pidan, en dp, uno junto a otro:
 *     am start -n surco.inicio/.Inicio -e de PAQUETE/CLASE -e medidas '[[345,200],[165,200]]'
 * Con «-e calla si» no le dice a la app de qué tamaño quedaron, como algunos lanzadores. Sin medidas, deja los que ya estaban. Antes hay que darle permiso: appwidget grantbind --package surco.inicio
 */
class Inicio : Activity() {
    private lateinit var host: AppWidgetHost
    private lateinit var wall: FrameLayout
    private val manager by lazy { AppWidgetManager.getInstance(this) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        host = AppWidgetHost(applicationContext, 1)
        wall = FrameLayout(this)
        wall.background = GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(0xFF6D8B9E.toInt(), 0xFFB8A58C.toInt(), 0xFF4E5B4B.toInt()))
        setContentView(wall)
        if (Build.VERSION.SDK_INT < 35) @Suppress("DEPRECATION") window.setDecorFitsSystemWindows(false)
        wall.setOnApplyWindowInsetsListener { v, insets ->
            insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout()).let { v.setPadding(it.left, it.top, it.right, it.bottom) }
            WindowInsets.CONSUMED
        }
        put(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        put(intent)
    }

    private fun put(intent: Intent) {
        val sizes = JSONArray(intent.getStringExtra("medidas") ?: return)
        host.deleteHost()
        host.startListening()
        wall.removeAllViews()
        val dp = resources.displayMetrics.density
        val across = resources.displayMetrics.widthPixels
        var x = 0
        var y = 0
        var row = 0
        for (i in 0 until sizes.length()) {
            val w = sizes.getJSONArray(i).getInt(0)
            val h = sizes.getJSONArray(i).getInt(1)
            val id = host.allocateAppWidgetId()
            val who = ComponentName.unflattenFromString(intent.getStringExtra("de")!!)
            val options = if (intent.hasExtra("calla")) null else Bundle().apply {
                putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, w)
                putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, h)
                putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, w + 200) // acostado es más ancho y más bajo
                putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, h * 6 / 10)
                if (Build.VERSION.SDK_INT >= 31) putParcelableArrayList(AppWidgetManager.OPTION_APPWIDGET_SIZES, arrayListOf(SizeF(w.toFloat(), h.toFloat()), SizeF(w + 200f, h * .6f)))
            }
            check(manager.bindAppWidgetIdIfAllowed(id, who, options)) { "Falta: appwidget grantbind --package surco.inicio" }
            val view = host.createView(applicationContext, id, manager.getAppWidgetInfo(id))
            view.setPadding(0, 0, 0, 0)
            val gap = (8 * dp).roundToInt()
            val box = Rect(0, 0, (w * dp).roundToInt(), (h * dp).roundToInt())
            if (x > 0 && x + box.width() > across) {
                x = 0
                y += row + gap
                row = 0
            }
            wall.addView(view, FrameLayout.LayoutParams(box.width(), box.height()).apply {
                leftMargin = x
                topMargin = y
            })
            x += box.width() + gap
            row = maxOf(row, box.height())
        }
    }

    override fun onDestroy() {
        host.stopListening()
        (wall.parent as? ViewGroup)?.removeView(wall)
        super.onDestroy()
    }
}
