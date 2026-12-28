package surco.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.SweepGradient
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import android.text.TextUtils
import surco.core.Disc
import surco.core.OUT
import surco.core.Spine
import surco.core.deck
import kotlin.math.roundToInt

/**
 * Los dibujos del widget: la funda con su disco y los lomos de la repisa, como en la página. Van en imágenes porque un widget no admite vistas ni
 * letras propias. Las medidas llegan en dp. fine: qué tan finas salen, de 0 a 1; se ven del mismo tamaño.
 */
internal class Brush(app: App, fine: Float) {
    private val dots = (app.resources.displayMetrics.densityDpi * fine).roundToInt()
    private val dp = dots / 160f
    private val pen = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val letters = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { typeface = app.resources.getFont(R.font.courier_fuerte) }

    private fun sheet(w: Float, h: Float) = Bitmap.createBitmap(w.roundToInt(), h.roundToInt(), Bitmap.Config.ARGB_8888).apply { density = dots }

    // ---------- la funda
    /** Con el disco afuera si suena; si no, apenas asomado. */
    fun sleeve(side: Int, cover: Bitmap?, color: Int, title: String, out: Boolean): Bitmap {
        val b = sheet(deck(side) * dp, side * dp)
        val c = Canvas(b)
        val s = b.height.toFloat()
        val r = s * .48f
        val x = s * (.52f + if (out) OUT.toFloat() - .02f else .06f)
        vinyl(c, x, s / 2, r)
        pen.shader = LinearGradient(s, 0f, s + 7 * dp, 0f, 0x73000000, 0, Shader.TileMode.CLAMP) // la sombra de la funda
        c.drawCircle(x, s / 2, r, pen)
        pen.shader = null
        val round = Path().apply { addRoundRect(0f, 0f, s, s, 2 * dp, 2 * dp, Path.Direction.CW) }
        c.save()
        c.clipPath(round)
        c.drawColor(color)
        if (cover != null) {
            val edge = minOf(cover.width, cover.height)
            val left = (cover.width - edge) / 2
            val top = (cover.height - edge) / 2
            c.drawBitmap(cover, Rect(left, top, left + edge, top + edge), RectF(0f, 0f, s, s), pen)
        } else {
            val room = (s - 12 * dp).toInt()
            letters.color = ink(color)
            letters.textSize = (s * .15f).coerceIn(9 * dp, 18 * dp)
            c.translate(6 * dp, 6 * dp)
            text(title, room, (room / letters.fontSpacing).toInt().coerceAtLeast(1)).draw(c)
        }
        c.restore()
        return b
    }

    /** Cuando no hay nada puesto: el disco del icono. */
    fun record(side: Int): Bitmap {
        val b = sheet(side * dp, side * dp)
        val c = Canvas(b)
        val s = b.height / 2f
        vinyl(c, s, s, s)
        pen.color = 0xFFD65A3A.toInt()
        c.drawCircle(s, s, s * .34f, pen)
        pen.color = 0xFFF2EFE9.toInt()
        c.drawCircle(s, s, s * .06f, pen)
        return b
    }

    private fun vinyl(c: Canvas, x: Float, y: Float, r: Float) {
        pen.color = 0xFF121110.toInt()
        c.drawCircle(x, y, r, pen)
        pen.style = Paint.Style.STROKE
        pen.color = 0xFF2A2825.toInt()
        pen.strokeWidth = .7f * dp
        var groove = r - 2 * dp
        while (groove > r * .4f) {
            c.drawCircle(x, y, groove, pen)
            groove -= 2.4f * dp
        }
        pen.style = Paint.Style.FILL
        // el brillo, en dos gajos encontrados
        pen.shader = SweepGradient(x, y, intArrayOf(0, 0, 0x2EFFFFFF, 0, 0, 0x20FFFFFF, 0, 0), floatArrayOf(0f, .06f, .11f, .17f, .52f, .58f, .64f, 1f))
            .apply { setLocalMatrix(Matrix().apply { setRotate(-70f, x, y) }) }
        c.drawCircle(x, y, r, pen)
        pen.shader = null
    }

    // ---------- la repisa
    /** Los lomos, uno junto a otro. up: el que suena, que sobresale; -1 si ninguno. */
    fun ledge(some: List<Spine>, w: Int, tall: Int, up: Int, color: (Disc) -> Int): Bitmap {
        val b = sheet(w * dp, (tall + RISE) * dp)
        val c = Canvas(b)
        val all = some.sumOf { it.width }.toFloat()
        var x = 0f
        for ((i, s) in some.withIndex()) {
            val wide = b.width * s.width / all
            val r = RectF(x, if (i == up) 0f else RISE * dp, x + wide - 1 * dp, b.height.toFloat())
            if (s.list) box(c, r, tall, s, color) else spine(c, r, tall, s, color(s.discs[0]))
            x += wide
        }
        return b
    }

    private fun spine(c: Canvas, r: RectF, tall: Int, s: Spine, color: Int) {
        pen.color = color
        c.drawRect(r, pen)
        write(c, r, tall * dp, s.title, s.artist, color)
        shade(c, r)
        edge(c, r)
    }

    /** Una lista es una caja de cartón, con los discos de donde salió asomándose. */
    private fun box(c: Canvas, r: RectF, tall: Int, s: Spine, color: (Disc) -> Int) {
        val lid = maxOf(12f, tall * .14f) * dp
        val front = r.top + lid
        val each = (r.width() - 4 * dp) / s.discs.size
        for ((i, d) in s.discs.withIndex()) {
            pen.color = color(d)
            val x = r.left + 2 * dp + i * each
            val disc = RectF(x, r.top + (i * 2 % 5) * dp, x + each - .5f * dp, front)
            c.drawRect(disc, pen)
            edge(c, disc)
        }
        val face = RectF(r.left, front, r.right, r.bottom)
        pen.color = CARDBOARD
        c.drawRoundRect(face, 2 * dp, 2 * dp, pen)
        write(c, face, tall * dp - lid, s.title, "", CARDBOARD)
        shade(c, face)
    }

    /** Un filo de luz: de noche, sin él, un lomo oscuro no se distingue del fondo. */
    private fun edge(c: Canvas, r: RectF) {
        pen.color = 0x2EFFFFFF
        c.drawRect(r.left, r.top, r.right, r.top + .8f * dp, pen)
        c.drawRect(r.left, r.top + .8f * dp, r.left + .8f * dp, r.bottom, pen)
    }

    /** Las orillas más oscuras: el lomo es redondo. */
    private fun shade(c: Canvas, r: RectF) {
        pen.color = Color.BLACK
        pen.shader = LinearGradient(r.left, 0f, r.right, 0f, intArrayOf(0x42000000, 0, 0, 0x38000000), floatArrayOf(0f, .22f, .78f, 1f), Shader.TileMode.CLAMP)
        c.drawRect(r, pen)
        pen.shader = null
    }

    /**
     * El título, de abajo hacia arriba y en los renglones que haga falta, y el artista si queda lugar. tall: lo alto del lomo sin contar lo que
     * sobresale, para que la letra no cambie de tamaño cuando empieza a sonar.
     */
    private fun write(c: Canvas, r: RectF, tall: Float, title: String, artist: String, color: Int) {
        val room = (tall - 10 * dp).toInt()
        val wide = r.width() - 6 * dp
        val under = if (artist.isEmpty()) 0f else SMALL * dp * 1.15f
        var space = 0f
        val best = CASTS.take(4).find { cast(it); fits(title, room, wide - under) }?.also { space = under } ?: CASTS.find { cast(it); fits(title, room, wide) }
        letters.color = ink(color)
        cast(best ?: CASTS.last())
        val lines = if (best == null && long(title, room)) 1 else ((wide - space) / letters.fontSpacing).toInt().coerceAtLeast(1)
        val name = text(title, room, lines)
        c.save()
        c.translate(r.left + (r.width() - name.height - space) / 2, r.bottom - 5 * dp)
        c.rotate(-90f)
        name.draw(c)
        if (space > 0) {
            cast(SMALL to .9f)
            letters.alpha = 190
            c.translate(0f, name.height.toFloat())
            text(artist, room, 1).draw(c)
        }
        c.restore()
        letters.textScaleX = 1f
    }

    /** De qué tamaño y qué tan apretada va la letra. */
    private fun cast(c: Pair<Float, Float>) {
        letters.textSize = c.first * dp
        letters.textScaleX = c.second
    }

    /** ¿Trae una palabra que no cabe en un renglón? */
    private fun long(title: String, room: Int) = title.split(' ').any { letters.measureText(it) > room }
    private fun fits(title: String, room: Int, wide: Float) = !long(title, room) && text(title, room, 99).height <= wide

    private fun text(s: String, room: Int, lines: Int) = StaticLayout.Builder.obtain(s, 0, s.length, TextPaint(letters), room.coerceAtLeast(1)).setMaxLines(lines)
        .setEllipsize(TextUtils.TruncateAt.END).setIncludePad(false).setBreakStrategy(Layout.BREAK_STRATEGY_HIGH_QUALITY).build()

    /** Tinta o papel: lo que mejor se lea encima. */
    private fun ink(c: Int) = if (Color.luminance(c) > .18f) 0xFF15130F.toInt() else 0xFFF6F3EC.toInt()

    private companion object {
        const val RISE = 7 // lo que sobresale el que suena
        const val SMALL = 10.5f
        val CASTS = listOf(13f to 1f, 12f to 1f, 11f to 1f, 11f to .9f, 10f to .9f, 10f to .82f)
        val CARDBOARD = 0xFFCBB994.toInt()
    }
}
