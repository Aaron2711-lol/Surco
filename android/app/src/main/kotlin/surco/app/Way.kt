package surco.app

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothA2dp
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.companion.AssociationRequest
import android.companion.BluetoothDeviceFilter
import android.companion.CompanionDeviceManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.IntentSender
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import surco.core.Codec
import surco.core.codecOf
import surco.core.wayState
import java.lang.reflect.InvocationTargetException

/**
 * Por dónde sale el sonido, para «Recorrido del sonido». Ver android/README.md.
 *
 * Android dice el aparato a cualquiera, pero con qué comprime el Bluetooth, solo a la app que tenga permiso de dispositivos cercanos y que el
 * usuario haya vinculado con esos audífonos. Sin eso la página dice que no se sabe, y ofrece pedirlo.
 */
@SuppressLint("MissingPermission") // se revisa en allowed, y si lo quitan a media pregunta Android lanza SecurityException
class Way(private val app: App) {
    private val audio = app.getSystemService(AudioManager::class.java)
    private val handler = Handler(Looper.getMainLooper())
    @Volatile private var a2dp: BluetoothA2dp? = null
    private var waiting: (() -> Unit)? = null // lo que se hará cuando conteste el Bluetooth
    private var asked = false
    private val later = Runnable(::tell)

    init {
        audio.registerAudioDeviceCallback(object : AudioDeviceCallback() {
            override fun onAudioDevicesAdded(added: Array<AudioDeviceInfo>) = soon()
            override fun onAudioDevicesRemoved(removed: Array<AudioDeviceInfo>) = soon()
        }, handler)
    }

    /** ¿Android deja preguntar por los aparatos Bluetooth? Antes de Android 12 el códec no se le dice a nadie. */
    val allowed get() = Build.VERSION.SDK_INT >= 31 && app.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED

    /** El sonido tarda un momento en mudarse al aparato nuevo, y sus audífonos en ponerse de acuerdo. */
    private fun soon() {
        handler.removeCallbacks(later)
        handler.postDelayed(later, 1200)
    }

    fun tell() {
        val page = app.page ?: return
        if (allowed && !asked) connect()
        app.work { // contesta otro proceso
            val m = state().toString()
            app.main { page(m) }
        }
    }

    private fun state() = here().let { d ->
        val kind = KINDS[d?.type] ?: ""
        var codec: Codec? = null
        var ask = false
        if (d?.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP) try {
            if (allowed) codec = codec(d) else ask = Build.VERSION.SDK_INT >= 31
        } catch (_: SecurityException) { // falta vincularlos
            ask = true
        }
        // La bocina y lo que va por cable no tienen nombre propio: Android da el del teléfono
        val name = d?.productName?.toString()?.takeIf { it.isNotBlank() && kind != "bocina" && kind != "cable" }
        val rate = if (kind == "bocina" || kind == "cable") audio.getProperty(AudioManager.PROPERTY_OUTPUT_SAMPLE_RATE)?.toIntOrNull() else null
        wayState(name, kind, rate, codec, ask)
    }

    private fun here(): AudioDeviceInfo? {
        if (Build.VERSION.SDK_INT >= 33) return audio.getAudioDevicesForAttributes(MUSIC).firstOrNull()
        val all = audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
        return ORDER.firstNotNullOfOrNull { t -> all.find { it.type == t } } // antes no lo decía, pero siempre escoge así
    }

    // ---------- el códec
    private fun connect() {
        asked = true
        app.getSystemService(BluetoothManager::class.java)?.adapter?.getProfileProxy(app, object : BluetoothProfile.ServiceListener {
            override fun onServiceConnected(profile: Int, proxy: BluetoothProfile) {
                a2dp = proxy as BluetoothA2dp
                tell()
                waiting?.invoke()
                waiting = null
            }

            override fun onServiceDisconnected(profile: Int) { // apagaron el Bluetooth: al encenderlo, Android lo conecta otra vez
                a2dp = null
            }
        }, BluetoothProfile.A2DP)
        val news = object : BroadcastReceiver() { // solo es la señal de volver a preguntar: lo que traiga no se usa
            override fun onReceive(context: Context, intent: Intent) = soon()
        }
        val change = IntentFilter("android.bluetooth.a2dp.profile.action.CODEC_CONFIG_CHANGED")
        if (Build.VERSION.SDK_INT >= 33) app.registerReceiver(news, change, Context.RECEIVER_EXPORTED) else app.registerReceiver(news, change)
    }

    /** Los audífonos por los que sale la música, vistos por el Bluetooth. Puede haber varios conectados: se reconocen por su nombre. */
    private fun paired(d: AudioDeviceInfo): BluetoothDevice? {
        val all = a2dp?.connectedDevices ?: return null
        val name = d.productName?.toString()
        return all.find { it.name == name || it.alias == name } ?: all.singleOrNull()
    }

    /** getCodecStatus existe desde Android 8, pero no está en la lista de lo que las apps pueden llamar por su nombre. */
    private fun codec(d: AudioDeviceInfo): Codec? {
        val it = paired(d) ?: return null
        val status = try {
            BluetoothA2dp::class.java.getMethod("getCodecStatus", BluetoothDevice::class.java).invoke(a2dp, it)
        } catch (e: InvocationTargetException) {
            if (e.cause is SecurityException) throw SecurityException(e.cause)
            null
        } catch (_: ReflectiveOperationException) {
            null
        }
        // El primero que viene es el que está en uso; después, los que podría usar
        return codecOf(status?.toString()?.substringAfter("mCodecConfig:", "")?.substringBefore('}'))
    }

    /** Le pide a Android vincular Surco con los audífonos que están sonando. show: la ventana donde el usuario acepta. */
    fun link(show: (IntentSender) -> Unit, fail: () -> Unit) {
        if (a2dp == null) { // recién dio el permiso: el Bluetooth tarda un momento en contestar
            val mine = { link(show, fail) }
            waiting = mine
            handler.postDelayed({ if (waiting === mine) { waiting = null; fail() } }, 5000)
            if (!asked) connect()
            return
        }
        app.work {
            val it = try {
                here()?.let(::paired)
            } catch (_: SecurityException) {
                null
            }
            app.main {
                val link = app.getSystemService(CompanionDeviceManager::class.java)
                if (it == null || link == null) return@main fail()
                val these = AssociationRequest.Builder().setSingleDevice(true).addDeviceFilter(BluetoothDeviceFilter.Builder().setAddress(it.address).build()).build()
                @Suppress("DEPRECATION") // lo nuevo es de Android 13, y hace lo mismo
                link.associate(these, object : CompanionDeviceManager.Callback() {
                    @Deprecated("Lo nuevo es de Android 13")
                    override fun onDeviceFound(sender: IntentSender) = show(sender)
                    override fun onFailure(error: CharSequence?) = fail()
                }, handler)
            }
        }
    }

    private companion object {
        val MUSIC: AudioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build()
        val KINDS = mapOf(
            AudioDeviceInfo.TYPE_BLUETOOTH_A2DP to "bt", AudioDeviceInfo.TYPE_BLE_HEADSET to "bt", AudioDeviceInfo.TYPE_BLE_SPEAKER to "bt",
            AudioDeviceInfo.TYPE_BLE_BROADCAST to "bt", AudioDeviceInfo.TYPE_HEARING_AID to "bt", AudioDeviceInfo.TYPE_BLUETOOTH_SCO to "bt",
            AudioDeviceInfo.TYPE_USB_DEVICE to "usb", AudioDeviceInfo.TYPE_USB_HEADSET to "usb", AudioDeviceInfo.TYPE_USB_ACCESSORY to "usb",
            AudioDeviceInfo.TYPE_WIRED_HEADPHONES to "cable", AudioDeviceInfo.TYPE_WIRED_HEADSET to "cable", AudioDeviceInfo.TYPE_LINE_ANALOG to "cable",
            AudioDeviceInfo.TYPE_BUILTIN_SPEAKER to "bocina", AudioDeviceInfo.TYPE_BUILTIN_EARPIECE to "bocina",
            AudioDeviceInfo.TYPE_HDMI to "hdmi", AudioDeviceInfo.TYPE_HDMI_ARC to "hdmi", AudioDeviceInfo.TYPE_HDMI_EARC to "hdmi",
            AudioDeviceInfo.TYPE_REMOTE_SUBMIX to "red", AudioDeviceInfo.TYPE_IP to "red",
        )
        val ORDER = listOf(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioDeviceInfo.TYPE_HEARING_AID, AudioDeviceInfo.TYPE_USB_DEVICE, AudioDeviceInfo.TYPE_USB_HEADSET,
            AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_HDMI, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER)
    }
}
