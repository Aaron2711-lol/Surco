package surco.app

import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.os.Bundle

/** El widget de la pantalla de inicio. Aquí solo llegan los avisos de Android y los toques; lo que enseña es cosa de Front. */
open class Widget : AppWidgetProvider() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.app
        val touched = intent.getStringExtra(TOUCHED)
        when {
            app.trouble() != null -> return // con el teléfono lleno no hay de dónde sacar nada
            touched != null -> goAsync().let { app.front.touched(touched, it::finish) }
            else -> super.onReceive(context, intent)
        }
    }

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) = show(context)
    override fun onAppWidgetOptionsChanged(context: Context, manager: AppWidgetManager, id: Int, options: Bundle) = show(context) // le cambiaron el tamaño

    /** Android puede cerrar la app en cuanto acabe el aviso: hay que decirle que espere. */
    private fun show(context: Context) = goAsync().let { context.app.front.show(it::finish) }

    companion object {
        const val TOUCHED = "tocado"
    }
}

/** El mismo, para la pantalla de afuera de un Galaxy Z Flip: Samsung lo busca aparte. */
class WidgetOutside : Widget()
