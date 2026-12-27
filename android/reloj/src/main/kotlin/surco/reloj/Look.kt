package surco.reloj

import android.content.Context
import android.content.res.Resources
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.fonts.Font
import android.graphics.fonts.FontFamily
import android.util.TypedValue
import android.view.Gravity
import android.widget.TextView
import kotlin.math.abs
import kotlin.math.pow

/* Lo mismo que la página en oscuro (web/index.html), sobre negro de verdad. */
internal const val PAPER = 0xFFECE7DE.toInt()
internal const val DIM = 0xFF9D968A.toInt()
internal const val BLANK = 0xFF1A1916.toInt()
internal const val GROOVE = 0xFF2E2B26.toInt()
internal const val INK = 0xFF15130F.toInt()

/** Para los discos sin portada: los de la página. */
private val PLAIN = intArrayOf(0x2F4A5C, 0x8C3B2E, 0xC9A24A, 0x3F5E45, 0x6B4A7A, 0xB35D3F, 0x25303B, 0x9A8F7A, 0x425B8A, 0x7D2E3E, 0x4B6B6B, 0xD08A3A, 0x5C5146, 0xA24B6A)
internal fun plain(name: String) = PLAIN[abs(name.hashCode() % PLAIN.size)] or (0xFF shl 24)

private fun dim(c: Int, f: Double) = Color.rgb((Color.red(c) * f).toInt(), (Color.green(c) * f).toInt(), (Color.blue(c) * f).toInt())

/** El mismo color, tan oscuro como haga falta para leer encima en claro. */
internal fun shade(c: Int) = Color.luminance(c).let { if (it <= DARK) c else dim(c, (DARK / it.toDouble()).pow(1 / 2.2)) }

/** El mismo color, con la luz que le falte para verse sobre negro. */
internal fun lit(c: Int): Int {
    var f = 0f
    while (f < 1 && Color.luminance(mix(c, f)) < .16f) f += .05f
    return mix(c, f)
}

private fun mix(c: Int, f: Float) = Color.rgb((Color.red(c) + (236 - Color.red(c)) * f).toInt(), (Color.green(c) + (231 - Color.green(c)) * f).toInt(), (Color.blue(c) + (222 - Color.blue(c)) * f).toInt())

/** De qué color se escribe sobre un lomo: tinta en los claros y papel en los demás, que con shade siempre alcanza. */
internal fun ink(c: Int) = if (Color.luminance(c) > .204f) INK else PAPER

private const val DARK = .139f

/** Las letras de la página. Lo que no traen (griego, japonés, emojis) lo pone el reloj. */
internal object Type {
    lateinit var heavy: Typeface private set
    lateinit var medium: Typeface private set
    lateinit var plain: Typeface private set
    lateinit var digits: Typeface private set

    fun load(r: Resources) {
        heavy = archivo(r, 800)
        medium = archivo(r, 600)
        plain = of(Font.Builder(r, R.font.courier), Font.Builder(r, R.font.courier_ext))
        digits = of(Font.Builder(r, R.font.courier_numeros))
    }

    private fun archivo(r: Resources, weight: Int) =
        of(*intArrayOf(R.font.archivo, R.font.archivo_ext).map { Font.Builder(r, it).setWeight(weight).setFontVariationSettings("'wght' $weight") }.toTypedArray())

    private fun of(vararg fonts: Font.Builder) = Typeface.CustomFallbackBuilder(family(fonts[0]))
        .apply { fonts.drop(1).forEach { addCustomFallback(family(it)) } }.setSystemFallback("sans-serif").build()

    private fun family(f: Font.Builder) = FontFamily.Builder(f.build()).build()
}

internal fun Context.dp(n: Number) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, n.toFloat(), resources.displayMetrics)

/** Un texto centrado: en una pantalla redonda no hay orilla de dónde agarrarse. */
internal fun Context.words(face: Typeface, size: Float, color: Int, lines: Int) = TextView(this).apply {
    typeface = face
    textSize = size
    setTextColor(color)
    maxLines = lines
    gravity = Gravity.CENTER
    ellipsize = android.text.TextUtils.TruncateAt.END
    includeFontPadding = false
}

/**
 * Un lomo. Cada canción es una franja del color de su portada, y sin color la que todavía no está en el reloj: así un disco se va pintando
 * mientras baja, y una lista se ve como lo que es, una caja con los lomos de muchos discos.
 */
internal class Stripes(private val colors: IntArray, private val flat: Boolean) : Drawable() {
    private val pen = Paint()
    private val light = Paint()

    override fun draw(c: Canvas) {
        val b = bounds
        val n = minOf(colors.size, MOST)
        for (i in 0 until n) {
            pen.color = colors[i * colors.size / n].let { if (it == 0) BLANK else if (flat) it else shade(it) }
            c.drawRect(b.left + b.width() * i / n.toFloat(), b.top.toFloat(), b.left + b.width() * (i + 1f) / n, b.bottom.toFloat(), pen)
        }
        if (light.shader == null) light.shader = LinearGradient(0f, 0f, 0f, b.height().toFloat(), intArrayOf(0x16FFFFFF, 0, 0x33000000), floatArrayOf(0f, .4f, 1f), Shader.TileMode.CLAMP)
        c.save()
        c.translate(0f, b.top.toFloat())
        c.drawRect(b.left.toFloat(), 0f, b.right.toFloat(), b.height().toFloat(), light)
        c.restore()
    }

    override fun onBoundsChange(bounds: android.graphics.Rect) {
        light.shader = null
    }

    override fun setAlpha(alpha: Int) = Unit
    override fun setColorFilter(f: ColorFilter?) = Unit
    @Deprecated("Android ya no lo usa") override fun getOpacity() = PixelFormat.OPAQUE

    private companion object {
        const val MOST = 60
    }
}
