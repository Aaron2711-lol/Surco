package surco.reloj

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.BaseAdapter
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.TextClock
import kotlin.math.abs
import kotlin.math.sqrt

/** Las clases de renglones: la hora, un título, un párrafo, el número para conectarse, un lomo, una canción y la portada de un disco. */
internal enum class Kind { CLOCK, HEAD, NOTE, NUMBER, BAND, SONG, COVER }

/** Un renglón de una pantalla. colors: las franjas del lomo, una por canción; 0 en las que faltan. faint: todavía no se puede tocar. */
internal class Row(
    val kind: Kind, val title: String = "", val sub: String = "", val colors: IntArray? = null, val picture: Bitmap? = null, val faint: Boolean = false,
    val key: String = title, val act: (() -> Unit)? = null,
) {
    /** Se ve igual que otro. */
    fun like(o: Row) = kind == o.kind && key == o.key && title == o.title && sub == o.sub && colors.contentEquals(o.colors) && picture === o.picture &&
        faint == o.faint && (act == null) == (o.act == null)
}

/** Una pantalla: renglones de orilla a orilla, que el círculo recorta. El bisel los recorre. */
internal class Pile(context: Context) : ListView(context) {
    private val round = resources.configuration.isScreenRound
    private var rows = emptyList<Row>()

    private val shown = object : BaseAdapter() {
        override fun getCount() = rows.size
        override fun getItem(i: Int) = rows[i]
        override fun getItemId(i: Int) = rows[i].run { kind.ordinal * 31L + key.hashCode() }
        override fun hasStableIds() = true
        override fun getViewTypeCount() = 2
        override fun getItemViewType(i: Int) = if (rows[i].kind == Kind.CLOCK) 0 else 1
        override fun areAllItemsEnabled() = false
        override fun isEnabled(i: Int) = rows[i].act != null
        override fun getView(i: Int, old: View?, parent: ViewGroup): View =
            if (rows[i].kind == Kind.CLOCK) old ?: clock() else ((old as Slab?) ?: Slab(context)).also { it.show(rows[i]) }
    }

    init {
        divider = null
        dividerHeight = context.dp(2).toInt()
        selector = StateListDrawable().apply { addState(intArrayOf(android.R.attr.state_enabled), ColorDrawable(0x26FFFFFF)) } // solo al tocar
        isDrawSelectorOnTop = true
        clipToPadding = false
        setPadding(0, 0, 0, if (round) context.dp(64).toInt() else context.dp(12).toInt())
        isFocusableInTouchMode = true // el bisel le habla a quien tiene el foco
        defaultFocusHighlightEnabled = false
        adapter = shown
        setOnItemClickListener { _, _, i, _ -> rows.getOrNull(i)?.act?.invoke() }
    }

    private fun clock() = TextClock(context).apply {
        typeface = Type.medium
        textSize = 14f
        setTextColor(PAPER)
        gravity = Gravity.CENTER
        includeFontPadding = false
        setPadding(0, context.dp(10).toInt(), 0, context.dp(8).toInt())
    }

    fun show(new: List<Row>) {
        val same = new.size == rows.size && new.indices.all { new[it].like(rows[it]) }
        rows = new
        if (!same) shown.notifyDataSetChanged()
    }

    /** Otra vez desde el primer renglón. setSelection no sirve: después de usar un teclado solo cuenta los que hacen algo. */
    fun top() {
        adapter = shown
    }

    override fun layoutChildren() {
        super.layoutChildren()
        fit()
    }

    override fun onScrollChanged(l: Int, t: Int, oldl: Int, oldt: Int) {
        super.onScrollChanged(l, t, oldl, oldt)
        fit()
    }

    /** Cerca de la orilla el círculo se cierra: ahí las letras se achican lo necesario para no quedar cortadas. */
    private fun fit() {
        if (!round) return
        val r = height / 2f
        for (i in 0 until childCount) (getChildAt(i) as? Slab)?.fit(r)
    }
}

/** Un renglón ya dibujado. */
private class Slab(context: Context) : FrameLayout(context) {
    private var long = false // un párrafo puede medir más que la pantalla: se lee por partes, sin achicarse
    private val title = context.words(Type.heavy, 16f, PAPER, 2)
    private val sub = context.words(Type.plain, 12.5f, DIM, 1)
    private val words: LinearLayout = LinearLayout(context).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.CENTER
        addView(title, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        addView(sub, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = context.dp(3).toInt() })
    }
    private val picture = ImageView(context).apply {
        scaleType = ImageView.ScaleType.CENTER_CROP
        foreground = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(0x33000000, 0x33000000, 0xCC000000.toInt(), Color.BLACK)) // para leer el título encima
    }

    init {
        addView(picture, LayoutParams(MATCH_PARENT, context.dp(COVER).toInt()))
        addView(words, LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.CENTER))
    }

    fun show(r: Row) {
        contentDescription = listOf(r.title, r.sub).filter { it.isNotEmpty() }.joinToString(", ") // aunque las letras se apaguen en la orilla
        long = r.kind == Kind.NOTE
        val band = r.kind == Kind.BAND
        val live = band || r.kind == Kind.SONG && r.colors != null
        val whole = r.colors?.takeIf { live && it.isNotEmpty() && it.all { c -> c == it[0] && c != 0 } }?.get(0) // un solo color, y completo: con toda su luz
        background = if (live) Stripes(r.colors?.takeIf { it.isNotEmpty() } ?: intArrayOf(0), whole != null && ink(whole) == INK) else null
        val color = if (r.faint) DIM else if (whole != null) ink(whole) else PAPER

        picture.visibility = if (r.kind == Kind.COVER) VISIBLE else GONE
        picture.setImageBitmap(r.picture)
        title.visibility = if (r.title.isEmpty()) GONE else VISIBLE
        title.text = r.title
        title.setTextColor(color)
        title.typeface = if (r.kind == Kind.NUMBER) Type.digits else if (r.kind == Kind.SONG) Type.medium else Type.heavy
        title.textSize = when (r.kind) {
            Kind.NUMBER -> 48f
            Kind.HEAD, Kind.COVER -> 19f
            Kind.SONG -> 15f
            else -> 16f
        }
        title.maxLines = if (r.kind == Kind.HEAD || r.kind == Kind.COVER) 3 else 2
        sub.visibility = if (r.sub.isEmpty()) GONE else VISIBLE
        sub.text = r.sub
        sub.textSize = if (r.kind == Kind.NOTE) 14f else 12.5f
        sub.isFallbackLineSpacing = r.kind != Kind.NOTE // las flechas son de otra letra: que no separen los renglones
        sub.maxLines = if (r.kind == Kind.NOTE) 12 else if (r.kind == Kind.SONG) 1 else 2
        for (v in listOf(title, sub)) if (live && whole == null) v.setShadowLayer(context.dp(3), 0f, 0f, 0xB0000000.toInt()) else v.setShadowLayer(0f, 0f, 0f, 0) // sobre muchos colores
        sub.setTextColor(if (r.kind == Kind.NOTE) PAPER else if (live && !r.faint && r.colors != null) color else DIM)
        (sub.layoutParams as LinearLayout.LayoutParams).topMargin = if (r.title.isEmpty()) 0 else context.dp(3).toInt()

        val wide = (resources.displayMetrics.widthPixels * if (r.kind == Kind.NOTE) .8f else .86f).toInt()
        title.maxWidth = wide
        sub.maxWidth = wide
        val longest = r.title.split(' ').maxOf(title.paint::measureText)
        if (longest > wide) title.setTextSize(TypedValue.COMPLEX_UNIT_PX, title.textSize * maxOf(.7f, .98f * wide / longest)) // que no se parta una palabra
        (words.layoutParams as LayoutParams).gravity = if (r.kind == Kind.COVER) Gravity.CENTER_HORIZONTAL or Gravity.BOTTOM else Gravity.CENTER
        val pad = context.dp(if (r.kind == Kind.NOTE || r.kind == Kind.NUMBER) 6 else if (r.kind == Kind.SONG) 7 else 9).toInt()
        words.setPadding(0, pad, 0, pad)
        minimumHeight = context.dp(when (r.kind) { Kind.BAND -> 58; Kind.SONG -> 48; Kind.COVER -> COVER; else -> 0 }).toInt()
    }

    fun fit(r: Float) {
        val far = abs(top + words.top + words.height / 2f - r) + words.height * .35f
        val room = if (far < r) 2 * sqrt(r * r - far * far) - context.dp(18) else 0f
        val s = if (long) 1f else (room / maxOf(1, words.width)).coerceIn(0f, 1f)
        words.scaleX = maxOf(s, .5f)
        words.scaleY = maxOf(s, .5f)
        words.alpha = ((s - .3f) / .3f).coerceIn(0f, 1f)
    }

    private companion object {
        const val COVER = 156
    }
}
