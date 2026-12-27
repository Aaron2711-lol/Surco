package surco.core

import org.json.JSONArray
import org.json.JSONObject

/** Un pedazo de la página, en píxeles de la pantalla. */
data class Area(val x: Int, val y: Int, val w: Int, val h: Int)

/** Por dónde se dobla: parado (de arriba abajo) o acostado, de qué píxel a qué píxel, y si parte la pantalla en dos. */
data class Fold(val upright: Boolean, val from: Int, val to: Int, val splits: Boolean)

/**
 * En algunos teléfonos que se doblan, la pantalla de afuera llega hasta las cámaras, que quedan en una esquina de abajo.
 * Si junto a ellas hay lugar cómodo para los controles, dice qué parte de la página hay que esquivar; si no, null, y se queda libre
 * toda la franja, como con cualquier cámara. La página solo sabe acomodarse ahí en una pantalla chica: las mismas medidas que en web/index.html.
 */
fun corner(cut: Area, width: Int, height: Int, density: Float): Area? {
    val tall = height - cut.y
    if (width > 600 * density || height > 500 * density) return null
    if (cut.y + cut.h < height || tall < 56 * density || tall > height * .4) return null
    val after = width - cut.x - cut.w
    if (maxOf(cut.x, after) < 200 * density) return null
    return if (cut.x >= after) Area(cut.x, cut.y, width - cut.x, tall) else Area(0, cut.y, cut.x + cut.w, tall)
}

/** El mensaje `pantalla`. El doblez llega contado desde la ventana, y la página empieza en [left], [top]. */
fun screen(fold: Fold?, cameras: Area?, left: Int, top: Int): String {
    val bend = fold?.let {
        val start = if (it.upright) left else top
        JSONObject().put("eje", if (it.upright) "v" else "h").put("de", it.from - start).put("a", it.to - start).put("separa", it.splits)
    }
    return JSONObject().put("ev", "pantalla").put("pliegue", bend ?: JSONObject.NULL)
        .put("camaras", cameras?.let { JSONArray(listOf(it.x, it.y, it.w, it.h)) } ?: JSONObject.NULL).toString()
}
