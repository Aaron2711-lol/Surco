package surco.reloj

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.FrameLayout
import surco.core.Barred
import surco.core.FarPack
import surco.core.Pack
import surco.core.many
import surco.core.tr
import java.util.Locale
import kotlin.concurrent.thread

/** Lo común de las pantallas que son una pila de renglones. */
abstract class Page : Activity() {
    private lateinit var pile: Pile
    private val eye = ::draw

    internal abstract fun rows(): List<Row>
    protected fun draw() = pile.show(rows())

    /** Lo que se ve ahora es otra cosa: desde arriba. */
    protected fun top() = pile.setSelection(0)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        pile = Pile(this)
        setContentView(pile)
    }

    override fun onStart() {
        super.onStart()
        watch.open(eye)
        draw()
    }

    override fun onResume() {
        super.onResume()
        pile.requestFocus()
    }

    override fun onStop() {
        watch.close(eye)
        super.onStop()
    }

    protected fun <T : Activity> go(where: Class<T>, vararg extras: Pair<String, String>) =
        startActivity(Intent(this, where).apply { extras.forEach { (k, v) -> putExtra(k, v) } })

    /** Cómo va una lista o un disco. detail: lo que se dice cuando ya está completo. */
    internal fun state(p: Pack, detail: String): String {
        val here = p.songs.count { watch.crate.has(it.id) }
        return when {
            p.songs.isEmpty() -> if (watch.bringing) tr("Agregando…") else tr("Falta bajar todo")
            here == p.songs.size -> detail
            watch.bringing -> tr("Bajando {0} de {1}", here, p.songs.size)
            else -> many(p.songs.size - here, "Falta 1 canción", "Faltan {0} canciones")
        }
    }

    /** El lomo de algo que ya lleva el reloj. */
    internal fun spine(p: Pack) = Row(Kind.BAND, p.title, state(p, if (p.disc) p.artist else songs(p.songs.size)), watch.stripes(p.songs), key = p.key) { go(Sleeve::class.java, "cual" to p.key) }

    /** Lo que esté pasando con las descargas, si hay algo que decir. */
    internal fun news() = when {
        watch.trouble.isNotEmpty() -> listOf(Row(Kind.NOTE, sub = watch.trouble), again(watch.barred) { watch.bring() })
        watch.crate.packs.all { p -> p.songs.isNotEmpty() && p.songs.all { watch.crate.has(it.id) } } -> emptyList()
        watch.bringing -> listOf(Row(Kind.BAND, left(), tr("Toca para detener"), key = "falta") { watch.stop() })
        else -> listOf(Row(Kind.BAND, tr("Bajar lo que falta"), left(), key = "falta") { watch.bring() })
    }

    /** Lo que se puede hacer cuando algo salió mal. */
    internal fun again(barred: Boolean, act: () -> Unit) = if (barred) Row(Kind.BAND, tr("Conectar mi computadora")) { go(Meet::class.java) } else Row(Kind.BAND, tr("Intentar otra vez"), act = act)

    private fun left() = watch.crate.missing().size.let { if (it == 0) tr("Preparando la descarga") else many(it, "Falta 1 canción", "Faltan {0} canciones") }
}

internal fun songs(n: Int) = many(n, "1 canción", "{0} canciones")
internal fun lasts(seconds: Int) = (seconds + 30) / 60 / 60 to (seconds + 30) / 60 % 60
internal fun time(seconds: Int) = lasts(seconds).let { (h, m) -> if (h > 0) "$h h $m min" else "$m min" }
internal fun weight(bytes: Long) = if (bytes >= 1e9) String.format(Locale.getDefault(), "%.1f GB", bytes / 1e9) else "${(bytes + 500_000) / 1_000_000} MB"

/** La caja: lo que lleva el reloj. */
class Home : Page() {
    override fun rows() = buildList {
        val crate = watch.crate
        add(Row(Kind.CLOCK))
        if (crate.packs.isEmpty() && !watch.link.known) {
            add(Row(Kind.HEAD, "Surco"))
            add(Row(Kind.NOTE, sub = tr("Llévate tu música en el reloj, sin el teléfono.")))
            add(Row(Kind.BAND, tr("Conectar mi computadora")) { go(Meet::class.java) })
            return@buildList
        }
        watch.current()?.let {
            add(Row(Kind.BAND, it.title, if (watch.player?.isPlaying == true) tr("Sonando ahora") else tr("En pausa"), intArrayOf(watch.color(it)), key = "sonando") { go(Table::class.java) })
        }
        addAll(news())
        val all = crate.packs.flatMap { it.songs }.distinctBy { it.id }
        if (all.count { crate.has(it.id) } > 1) add(Row(Kind.BAND, tr("Todo al azar"), songs(all.count { crate.has(it.id) })) { watch.play(all.shuffled()); go(Table::class.java) })
        crate.packs.mapTo(this, ::spine)
        if (crate.packs.isEmpty()) add(Row(Kind.NOTE, sub = tr("Todavía no llevas música.")))
        add(Row(Kind.BAND, tr("Agregar música")) { go(Shop::class.java) })
        add(Row(Kind.BAND, tr("Ajustes")) { go(Settings::class.java) })
    }
}

/** Una lista o un disco por dentro. */
class Sleeve : Page() {
    private val key by lazy { intent.getStringExtra("cual") }
    private var picture: Bitmap? = null
    private var sure = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val disc = watch.crate.packs.find { it.key == key }?.takeIf { it.disc }?.songs?.firstOrNull()?.disc?.takeIf { it.isNotEmpty() } ?: return
        watch.work { picture(watch.crate.cover(disc), 400)?.let { picture = it; watch.tell() } }
    }

    override fun rows() = buildList {
        val p = watch.crate.packs.find { it.key == key }
        if (p == null) {
            finish()
            return@buildList
        }
        val detail = "${songs(p.songs.size)}, ${time(p.songs.sumOf { it.seconds })}"
        val art = picture
        if (art != null) add(Row(Kind.COVER, p.title, p.artist, picture = art)) else {
            add(Row(Kind.CLOCK))
            add(Row(Kind.HEAD, p.title, if (p.disc) p.artist else detail))
        }
        val here = p.songs.count { watch.crate.has(it.id) }
        if (here > 0) {
            add(Row(Kind.BAND, tr("Reproducir"), if (p.disc) detail else "", watch.stripes(p.songs)) { watch.play(p.songs); go(Table::class.java) })
            if (here > 1) add(Row(Kind.BAND, tr("Al azar")) { watch.play(p.songs.shuffled()); go(Table::class.java) })
        }
        if (here < p.songs.size || p.songs.isEmpty()) {
            if (watch.bringing) add(Row(Kind.NOTE, sub = state(p, ""), key = "falta"))
            else add(Row(Kind.BAND, tr("Bajar lo que falta"), state(p, "")) { watch.bring() })
        }
        val now = watch.current()?.id
        p.songs.forEachIndexed { i, t ->
            val has = watch.crate.has(t.id)
            add(Row(Kind.SONG, t.title, if (p.disc && t.artist == p.artist) "" else t.artist, if (t.id == now) intArrayOf(watch.color(t)) else null, faint = !has, key = "$i ${t.id}",
                act = if (has) ({ watch.play(p.songs, i); go(Table::class.java) }) else null))
        }
        add(Row(Kind.BAND, if (sure) tr("¿Seguro? Toca otra vez") else tr("Quitar del reloj"), if (sure) tr("En la computadora se queda") else "", key = "quitar") {
            if (sure) watch.drop(p) else {
                sure = true
                draw()
            }
        })
    }
}

/** Escoger qué llevar, de lo que hay en la computadora. Lo que ya está en el reloj sale con su color. */
class Shop : Page() {
    private val what by lazy { intent.getStringExtra("que") }
    private var packs: List<FarPack>? = null
    private var more = false
    private var busy = false
    private var wrong = ""
    private var barred = false

    override fun onStart() {
        super.onStart()
        watch.radio.take() // desde ahora: el Wi-Fi tarda en conectarse
        if (what != null && packs == null) load()
    }

    override fun onStop() {
        watch.radio.drop()
        super.onStop()
    }

    private fun load() {
        if (busy) return
        busy = true
        wrong = ""
        draw()
        val what = what!!
        val was = packs.orEmpty()
        thread {
            var got = was
            var next = false
            var said = ""
            var no = false
            try {
                watch.radio.await()
                val pc = watch.link.reach()
                val page = if (what == LISTS) pc.packs() else if (what.startsWith(FIND)) pc.search(what.removePrefix(FIND)) else pc.discs(what, was.size)
                got = was + page
                next = page.size == 100 && what != LISTS
            } catch (e: Exception) {
                said = e.message ?: "$e"
                no = e is Barred
            }
            watch.main {
                busy = false
                wrong = said
                barred = no
                more = next
                if (said.isEmpty()) packs = got
                draw()
            }
        }
    }

    override fun rows() = buildList {
        add(Row(Kind.CLOCK))
        if (what == null) {
            add(Row(Kind.HEAD, tr("Agregar música"), tr("de {0}", watch.link.name)))
            for ((name, id) in listOf(tr("Listas") to LISTS, tr("Recién agregados") to "newest", tr("Más escuchados") to "frequent", tr("Todos los discos") to "alphabeticalByArtist"))
                add(Row(Kind.BAND, name) { go(Shop::class.java, "que" to id) })
            add(Row(Kind.BAND, tr("Buscar un disco")) { startActivityForResult(Intent(this@Shop, Ask::class.java).putExtra("pista", tr("Disco o artista")), 1) })
            return@buildList
        }
        val all = packs
        all?.mapTo(this, ::row)
        if (all != null && all.isEmpty()) add(Row(Kind.NOTE, sub = if (what == LISTS) tr("En tu computadora todavía no hay listas.") else tr("No encontré ningún disco.")))
        if (watch.trouble.isNotEmpty() && wrong.isEmpty()) add(1, Row(Kind.NOTE, sub = watch.trouble))
        if (wrong.isNotEmpty()) {
            add(Row(Kind.NOTE, sub = wrong))
            add(again(barred) { load() })
        } else if (busy) add(Row(Kind.NOTE, sub = if (watch.radio.ready) tr("Preguntándole a tu computadora…") else tr("Encendiendo el Wi-Fi…")))
        else if (more) add(Row(Kind.BAND, tr("Ver más")) { load() })
    }

    private fun row(p: FarPack): Row {
        val mine = watch.crate.packs.find { it.key == p.key }
        if (mine != null) return spine(mine)
        val detail = if (p.disc) p.artist else "${songs(p.songs)}, ${weight(p.seconds * 20_000L)}" // a 160 kbps
        return Row(Kind.BAND, p.title, detail, key = p.key, act = if (p.songs > 0) ({ watch.add(p) }) else null)
    }

    @Deprecated("Lo nuevo pide una biblioteca más") override fun onActivityResult(request: Int, result: Int, data: Intent?) {
        val text = data?.getStringExtra("texto")?.trim().orEmpty()
        if (result == RESULT_OK && text.isNotEmpty()) go(Shop::class.java, "que" to FIND + text)
    }

    private companion object {
        const val LISTS = "listas"
        const val FIND = "buscar:"
    }
}

/** Los ajustes. */
class Settings : Page() {
    override fun rows() = buildList {
        add(Row(Kind.CLOCK))
        add(Row(Kind.HEAD, tr("Ajustes")))
        if (watch.link.known) {
            add(Row(Kind.BAND, tr("Actualizar ahora"), if (watch.bringing) tr("Actualizando…") else tr("Listas y canciones nuevas")) { if (!watch.bringing) watch.bring() })
            if (watch.trouble.isNotEmpty()) add(Row(Kind.NOTE, sub = watch.trouble)) // y abajo está cómo volver a conectarse
        }
        add(Row(Kind.BAND, if (watch.link.known) tr("Conectar otra computadora") else tr("Conectar mi computadora"), watch.link.name) { go(Meet::class.java) })
        add(Row(Kind.NOTE, sub = tr("Llevas {0} de música. Quedan {1} libres.", weight(watch.crate.size), weight(watch.crate.room))))
        add(Row(Kind.NOTE, sub = "Surco ${packageManager.getPackageInfo(packageName, 0).versionName}"))
    }
}

/** Escribir algo, con el teclado del reloj. */
class Ask : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val field = EditText(this).apply {
            typeface = Type.medium
            textSize = 17f
            setTextColor(PAPER)
            setHintTextColor(DIM)
            hint = intent.getStringExtra("pista")
            gravity = Gravity.CENTER
            isSingleLine = true
            inputType = intent.getIntExtra("tipo", InputType.TYPE_CLASS_TEXT)
            imeOptions = EditorInfo.IME_ACTION_DONE or EditorInfo.IME_FLAG_NO_EXTRACT_UI
            setBackgroundColor(Color.TRANSPARENT)
            setOnEditorActionListener { v, _, _ ->
                setResult(RESULT_OK, Intent().putExtra("texto", v.text.toString()))
                finish()
                true
            }
        }
        setContentView(FrameLayout(this).apply { addView(field, FrameLayout.LayoutParams((resources.displayMetrics.widthPixels * .84f).toInt(), FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER)) })
        field.requestFocus()
    }
}
