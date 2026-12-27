package surco.reloj

import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.Path
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.ShapeDrawable
import android.graphics.drawable.shapes.OvalShape
import android.media.AudioManager
import android.os.Bundle
import android.text.TextPaint
import android.text.TextUtils
import android.text.format.DateFormat
import android.view.HapticFeedbackConstants
import android.view.InputDevice
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.view.animation.LinearInterpolator
import android.widget.ImageView
import androidx.media3.common.Player
import androidx.media3.common.util.Util
import surco.core.tr
import java.util.Date
import kotlin.math.PI
import kotlin.math.abs

/**
 * El tocadiscos: la pantalla es el disco. La portada es la etiqueta y se toca para poner y quitar; los surcos se pintan de afuera hacia adentro
 * conforme avanza la canción, como viaja la aguja.
 */
class Table : Activity() {
    private lateinit var disc: Vinyl
    private val eye = ::draw
    private val sound by lazy { getSystemService(AudioManager::class.java) }
    private var shown: String? = null // de qué disco es la portada que se ve
    private var turned = 0f

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        disc = Vinyl(this)
        setContentView(disc)
        disc.label.setOnClickListener { watch.player?.let(Util::handlePlayPauseButtonAction) }
        disc.sound.setOnClickListener { disc.loud(true) }
        side(disc.back, -1)
        side(disc.next, 1)
    }

    /** Los botones de los lados: otra canción, o el volumen si se escogió la bocina. Dejarlos presionados adelanta o regresa. */
    private fun side(v: ImageView, way: Int) {
        v.setOnClickListener { if (disc.loud) volume(way) else watch.player?.run { if (way > 0) seekToNext() else seekToPrevious() } }
        val run = object : Runnable {
            override fun run() {
                if (!v.isPressed) return
                watch.player?.let { it.seekTo((it.currentPosition + way * 10_000).coerceIn(0, maxOf(0, it.duration - 1000))) }
                v.postDelayed(this, 350)
            }
        }
        v.setOnLongClickListener { if (disc.loud) volume(way) else run.run(); true }
    }

    private fun volume(steps: Int) {
        disc.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
        sound.adjustStreamVolume(AudioManager.STREAM_MUSIC, if (steps > 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER, 0)
        disc.volume(sound.getStreamVolume(AudioManager.STREAM_MUSIC) / sound.getStreamMaxVolume(AudioManager.STREAM_MUSIC).toFloat())
    }

    /** El bisel mueve el volumen. Un reloj lo reporta por pasos y otro poco a poco. */
    override fun onGenericMotionEvent(e: MotionEvent): Boolean {
        if (e.action != MotionEvent.ACTION_SCROLL || !e.isFromSource(InputDevice.SOURCE_ROTARY_ENCODER)) return super.onGenericMotionEvent(e)
        turned -= e.getAxisValue(MotionEvent.AXIS_SCROLL)
        while (abs(turned) >= .9f) {
            val way = if (turned > 0) 1 else -1
            turned -= way
            if (abs(turned) < .1f) turned = 0f
            volume(way)
        }
        return true
    }

    private fun draw() {
        val p = watch.player ?: return // se está conectando
        val t = watch.current()
        if (t == null) { // quitaron del reloj lo que sonaba
            finish()
            return
        }
        val deaf = p.playbackSuppressionReason == Player.PLAYBACK_SUPPRESSION_REASON_UNSUITABLE_AUDIO_OUTPUT // sigue así aunque ya esté en pausa
        disc.say(if (deaf) tr("Conecta tus audífonos") else t.title, if (deaf) "" else t.artist)
        disc.tint = lit(watch.color(t))
        disc.play(p.isPlaying)
        disc.at = if (p.duration > 0) p.currentPosition / p.duration.toFloat() else 0f
        disc.hour = DateFormat.getTimeFormat(this).format(Date())
        if (shown != t.disc) {
            shown = t.disc
            watch.work {
                val b = t.disc.takeIf { it.isNotEmpty() }?.let { picture(watch.crate.cover(it), 240) }
                watch.main { if (shown == t.disc) disc.cover(b, watch.color(t)) }
            }
        }
        disc.removeCallbacks(tick)
        disc.postDelayed(tick, if (p.isPlaying) 1000 else 60_000 - System.currentTimeMillis() % 60_000) // en pausa, cuando cambie la hora
    }

    private val tick = Runnable { draw() }

    override fun onStart() {
        super.onStart()
        watch.open(eye)
        draw()
    }

    override fun onStop() {
        disc.removeCallbacks(tick)
        disc.play(false)
        watch.close(eye)
        super.onStop()
    }
}

/** El disco. Las medidas son partes del radio, para que se vea igual en cualquier reloj. */
@SuppressLint("ViewConstructor")
internal class Vinyl(context: Context) : ViewGroup(context) {
    val label = ImageView(context).apply {
        scaleType = ImageView.ScaleType.CENTER_CROP
        clipToOutline = true
        outlineProvider = object : ViewOutlineProvider() { override fun getOutline(v: View, o: Outline) = o.setOval(0, 0, v.width, v.height) }
    }
    private val hole = ImageView(context).apply {
        scaleType = ImageView.ScaleType.CENTER
        background = ShapeDrawable(OvalShape()).apply { paint.color = Color.BLACK }
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO // lo dice la etiqueta
    }
    val back = icon(R.drawable.anterior, tr("Anterior"))
    val next = icon(R.drawable.siguiente, tr("Siguiente"))
    val sound = icon(R.drawable.volumen, tr("Volumen"))
    private val spin = ObjectAnimator.ofFloat(label, ROTATION, 0f, 360f).apply {
        duration = 1800 * 4 // el de la página da una vuelta en 1.8 s; en la muñeca marea
        repeatCount = ValueAnimator.INFINITE
        interpolator = LinearInterpolator()
    }

    var loud = false
        private set
    var tint = PAPER
        set(c) { if (c != field) { field = c; invalidate() } }

    var hour = ""
        set(s) { if (s != field) { field = s; invalidate() } }

    /** Por dónde va la canción, de 0 a 1. */
    var at = 0f
        set(x) { if (abs(x - field) > .0005f) { field = x; invalidate() } }
    private var title = ""
    private var artist = ""
    private var level = -1f

    private val pen = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val big = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Type.heavy; textAlign = Paint.Align.CENTER; letterSpacing = .02f }
    private val small = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Type.plain; textAlign = Paint.Align.CENTER; letterSpacing = .02f }
    private val clock = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Type.medium; textAlign = Paint.Align.CENTER; letterSpacing = .04f }
    private val arc = Path()

    init {
        setBackgroundColor(Color.BLACK)
        for (v in listOf(label, hole, back, next, sound)) addView(v)
        label.isClickable = true
        label.foreground = ColorDrawable(Color.TRANSPARENT)
    }

    private fun icon(what: Int, name: String) = ImageView(context).apply {
        scaleType = ImageView.ScaleType.CENTER
        contentDescription = name
        setImageResource(what)
    }

    fun say(title: String, artist: String) {
        if (title == this.title && artist == this.artist) return
        this.title = title
        this.artist = artist
        contentDescription = if (artist.isEmpty()) title else "$title, $artist"
        invalidate()
    }

    fun cover(b: Bitmap?, color: Int) {
        label.background = ShapeDrawable(OvalShape()).apply { paint.color = color }
        label.setImageBitmap(b)
    }

    fun play(on: Boolean) {
        hole.setImageResource(if (on) R.drawable.pausa else R.drawable.tocar)
        label.contentDescription = if (on) tr("Pausar") else tr("Reproducir")
        if (on && ValueAnimator.areAnimatorsEnabled()) if (spin.isStarted) spin.resume() else spin.start() else spin.pause()
    }

    private val quiet = Runnable { loud(false) }

    /** Los botones de los lados mueven el volumen durante un momento. */
    fun loud(on: Boolean) {
        loud = on
        back.setImageResource(if (on) R.drawable.menos else R.drawable.anterior)
        next.setImageResource(if (on) R.drawable.mas else R.drawable.siguiente)
        back.contentDescription = if (on) tr("Bajar el volumen") else tr("Anterior")
        next.contentDescription = if (on) tr("Subir el volumen") else tr("Siguiente")
        if (!on) level = -1f
        removeCallbacks(quiet)
        if (on) postDelayed(quiet, 3000)
        invalidate()
    }

    /** Enseña cuánto volumen hay, en la orilla. */
    fun volume(level: Float) {
        this.level = level
        removeCallbacks(quiet)
        postDelayed(quiet, 2000)
        invalidate()
    }

    override fun onMeasure(w: Int, h: Int) {
        setMeasuredDimension(MeasureSpec.getSize(w), MeasureSpec.getSize(h))
        for (i in 0 until childCount) getChildAt(i).measure(MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED))
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val cx = width / 2f
        val cy = height / 2f
        val u = minOf(cx, cy)
        fun put(v: View, x: Float, y: Float, w: Float, h: Float) {
            v.measure(MeasureSpec.makeMeasureSpec(w.toInt(), MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(h.toInt(), MeasureSpec.EXACTLY))
            v.layout((cx + x - w / 2).toInt(), (cy + y - h / 2).toInt(), (cx + x + w / 2).toInt(), (cy + y + h / 2).toInt())
        }
        put(label, 0f, 0f, u * 2 * LABEL, u * 2 * LABEL)
        put(hole, 0f, 0f, u * .34f, u * .34f)
        put(back, -u * SIDE, 0f, u * .46f, u * .7f)
        put(next, u * SIDE, 0f, u * .46f, u * .7f)
        put(sound, 0f, -u * .62f, u * .5f, u * .3f)
    }

    override fun onDraw(c: Canvas) {
        val cx = width / 2f
        val cy = height / 2f
        val u = minOf(cx, cy)
        // los surcos: apagados, y encima los que ya sonaron
        val step = (OUTER - INNER) * u / TURNS
        pen.strokeCap = Paint.Cap.BUTT
        pen.strokeWidth = u * .012f
        pen.color = GROOVE
        for (i in 0..TURNS) c.drawCircle(cx, cy, OUTER * u - i * step, pen)
        pen.color = tint
        pen.strokeWidth = u * .017f
        val turns = at.coerceIn(0f, 1f) * TURNS
        for (i in 0 until turns.toInt()) c.drawCircle(cx, cy, OUTER * u - i * step, pen)
        val r = OUTER * u - turns.toInt() * step
        c.drawArc(cx - r, cy - r, cx + r, cy + r, -90f, 360 * (turns - turns.toInt()), false, pen)
        if (level >= 0) {
            pen.strokeCap = Paint.Cap.ROUND
            pen.strokeWidth = u * .04f
            pen.color = Color.BLACK
            c.drawCircle(cx, cy, u * .975f, pen)
            pen.color = PAPER
            c.drawArc(cx - u * .975f, cy - u * .975f, cx + u * .975f, cy + u * .975f, -90f, 360 * level, false, pen)
        }
        // la canción, impresa alrededor como en una etiqueta
        bent(c, title, big, context.dp(16), PAPER, u * .905f, below = true, u * 2.3f)
        bent(c, artist, small, context.dp(12.5f), PAPER, u * .7f, below = true, u * 1.7f)
        bent(c, hour, clock, context.dp(13), PAPER, u * .845f, below = false, u)
    }

    /** Un texto que sigue el círculo, sobre un hueco en los surcos para que se lea. Si no cabe se achica un poco, y después se corta. */
    private fun bent(c: Canvas, text: String, p: TextPaint, size: Float, color: Int, r: Float, below: Boolean, room: Float) {
        if (text.isEmpty()) return
        p.textSize = size * resources.configuration.fontScale.coerceAtMost(1.15f)
        val wide = p.measureText(text)
        if (wide > room) p.textSize *= maxOf(.82f, room / wide)
        val fit = TextUtils.ellipsize(text, p, room, TextUtils.TruncateAt.END).toString()
        val x = width / 2f
        val y = height / 2f
        // el hueco: del ancho del texto y un poco más, a la altura de las minúsculas
        val mid = r + p.textSize * if (below) -.3f else .3f
        val half = ((p.measureText(fit) / 2 + p.textSize * .55f) / mid * 180 / PI).toFloat()
        pen.color = Color.BLACK
        pen.strokeCap = Paint.Cap.BUTT
        pen.strokeWidth = p.textSize * 1.3f
        c.drawArc(x - mid, y - mid, x + mid, y + mid, if (below) 90 - half else 270 - half, 2 * half, false, pen)
        arc.rewind()
        if (below) arc.addArc(x - r, y - r, x + r, y + r, 180f, -180f) else arc.addArc(x - r, y - r, x + r, y + r, 180f, 180f)
        p.color = color
        c.drawTextOnPath(fit, arc, 0f, 0f, p)
    }

    private companion object {
        const val LABEL = .46f
        const val SIDE = .73f
        const val OUTER = .985f
        const val INNER = .5f
        const val TURNS = 16
    }
}
