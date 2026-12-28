package surco.reloj

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings.Global
import android.text.InputType
import android.view.WindowManager
import surco.core.Away
import surco.core.FarPc
import surco.core.Meeting
import surco.core.Refused
import surco.core.Trouble
import surco.core.readAddress
import surco.core.tr
import kotlin.concurrent.thread

/** Conectarse a la computadora: la busca sola, y los dos enseñan el mismo número. Nadie escribe la contraseña. */
class Meet : Page() {
    private var show: List<Row> = emptyList()
    private var typed: FarPc? = null
    @Volatile private var turn = 0 // cambia cuando lo de antes ya no importa

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) // hay que ir a la computadora y regresar
    }

    override fun rows() = listOf(Row(Kind.CLOCK)) + show

    override fun onStart() {
        super.onStart()
        watch.radio.take()
        val pc = typed
        if (pc == null) find() else talk(pc)
    }

    override fun onStop() {
        turn++
        watch.radio.drop()
        super.onStop()
    }

    private fun say(mine: Int, vararg rows: Row) = watch.main {
        if (mine == turn) {
            val other = rows[0].key != show.firstOrNull()?.key
            show = rows.toList()
            draw()
            if (other) top()
        }
    }

    /** Hace algo fuera de la pantalla, y si no se puede dice por qué. */
    private fun start(what: (Int) -> Unit) {
        val mine = ++turn
        thread {
            try {
                what(mine)
            } catch (e: Exception) {
                say(mine, Row(Kind.NOTE, sub = e.message ?: "$e"), *ways())
            }
        }
    }

    private fun ways(): Array<Row> = arrayOf(
        Row(Kind.BAND, tr("Buscar otra vez")) { typed = null; find() },
        Row(Kind.BAND, tr("Escribir la dirección")) {
            startActivityForResult(Intent(this, Ask::class.java).putExtra("pista", "192.168.1.70").putExtra("tipo", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI), 1)
        },
    )

    private fun find() = start { mine ->
        val hint = Row(Kind.NOTE, sub = tr("Tiene que estar encendida, con Surco abierto y en la misma red."))
        if (!watch.radio.ready) say(mine, Row(Kind.HEAD, tr("Encendiendo el Wi-Fi…")), hint)
        watch.radio.await()
        say(mine, Row(Kind.HEAD, tr("Buscando tu computadora…")), hint)
        val found = watch.look()
        when (found.size) {
            0 -> say(mine, Row(Kind.HEAD, tr("No la encontré")), Row(Kind.NOTE, sub = tr("En tu computadora abre Surco y enciende «Servidor para otras apps», en Configuración → Complementos.")), *ways())
            1 -> talk(found[0], mine)
            else -> say(mine, Row(Kind.HEAD, tr("¿Cuál es la tuya?")), *found.map { pc -> Row(Kind.BAND, pc.name, pc.url.substringAfter("//"), key = pc.url) { talk(pc) } }.toTypedArray())
        }
    }

    private fun talk(pc: FarPc) = start { mine ->
        watch.radio.await()
        talk(pc, mine)
    }

    private fun talk(pc: FarPc, mine: Int) {
        val name = Global.getString(contentResolver, Global.DEVICE_NAME)?.takeIf { it.isNotBlank() } ?: Build.MODEL
        val m = Meeting(pc.url, name)
        var lost = 0
        while (mine == turn) {
            val key = try {
                m.step().also { lost = 0 }
            } catch (e: Away) { // el Wi-Fi del reloj va y viene
                if (++lost < 4) null else throw e
            }
            if (key != null) {
                watch.link.set(pc, key)
                // recién estrenado se lleva solo lo más escuchado: así ya trae música sin tener que escoger
                val top = if (watch.crate.packs.isEmpty()) try {
                    watch.link.reach().packs().find { it.auto }
                } catch (_: Trouble) {
                    null
                } else null
                watch.main {
                    if (mine == turn) {
                        if (top != null) watch.add(top) else go(Shop::class.java)
                        finish()
                    }
                }
                return
            }
            if (m.code.isEmpty()) say(mine, Row(Kind.HEAD, pc.name, tr("Ya la encontré")), Row(Kind.NOTE, sub = tr("Ahora, en Surco de tu computadora: Configuración → Complementos → Servidor para otras apps → «Agregar un reloj».")))
            else say(mine, Row(Kind.NUMBER, m.code), Row(Kind.NOTE, sub = tr("Si {0} enseña este mismo número, di allá que sí.", pc.name)))
            Thread.sleep(1000)
        }
    }

    @Deprecated("Lo nuevo pide una biblioteca más") override fun onActivityResult(request: Int, result: Int, data: Intent?) {
        val text = data?.getStringExtra("texto").orEmpty()
        if (result != RESULT_OK || text.isBlank()) return
        try {
            talk(readAddress(text).first.let { FarPc(it.substringAfter("//").substringBefore(":"), it) }.also { typed = it })
        } catch (e: Refused) {
            typed = null
            say(++turn, Row(Kind.NOTE, sub = e.message!!), *ways())
        }
    }
}
