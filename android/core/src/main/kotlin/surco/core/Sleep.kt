package surco.core

import org.json.JSONObject

/**
 * El temporizador para dormir. A la hora, la música baja de a poco y se pausa; o se pausa cuando acaba la pista que suena. Los tiempos van en
 * segundos. wake pide que se llame a tick() dentro de un rato, y olvida lo que se hubiera pedido antes. done: ya se cumplió.
 */
class Sleep(private val engine: Engine, private val now: () -> Double, private val wake: (Double) -> Unit, private val done: () -> Unit) {
    private var at: Double? = null
    private var end = false

    /** Cuánto falta, «fin» si espera a que acabe la pista, o null si no está puesto. */
    val left: Any? get() = if (end) "fin" else at?.let { maxOf(0.0, it - now()) }

    fun set(m: JSONObject) {
        val min = m.optDouble("min")
        stop()
        end = m.optBoolean("fin")
        if (end) engine.stopAtEnd(true)
        else if (min.isFinite() && min > 0) {
            at = now() + min * 60
            tick()
        }
    }

    fun stop() {
        if (end) engine.stopAtEnd(false)
        end = false
        at = null
        engine.level(1.0)
    }

    fun tick() {
        val left = (at ?: return engine.level(1.0)) - now()
        when {
            left > FADE -> wake(left - FADE)
            left > 0 && engine.playing -> {
                engine.level(left / FADE)
                wake(STEP)
            }
            else -> {
                at = null
                if (engine.playing) {
                    engine.pause()
                    wake(1.0) // hasta que se calle del todo no hay que regresarle el volumen
                } else engine.level(1.0) // ya la habían pausado
                done()
            }
        }
    }

    private companion object {
        const val FADE = 10.0
        const val STEP = 0.1
    }
}
