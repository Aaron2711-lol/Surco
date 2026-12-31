"""Recorrido del sonido: qué cuenta cada sistema de su salida, y cómo lo dice la página."""
import json, os, platform, struct, subprocess, unittest
from unittest import mock
from tests.base import surco
from tests.test_app_page import SIM
from tests.test_page import PageBase

SINKS = """Sink #70
	State: SUSPENDED
	Name: alsa_output.usb-Marca_DAC-00.analog-stereo
	Description: DAC Estéreo analógico
	Sample Specification: s24le 2ch 96000Hz
	Properties:
		device.bus = "usb"
		device.api = "alsa"
		device.description = "DAC de prueba"
		device.string = "0"
	Ports:
		analog-output: Salida analógica (type: Analog, priority: 9900, availability unknown)
	Active Port: analog-output
	Formats:
		pcm

Sink #81
	State: RUNNING
	Name: bluez_output.00_11_22_33_44_55.1
	Description: Bocina azul
	Sample Specification: s16le 2ch 48000Hz
	Properties:
		api.bluez5.codec = "aptx_hd"
		device.api = "bluez5"
		device.description = "Bocina azul"
	Ports:
		headset-output: Auriculares (type: Headset, priority: 0, available)
	Active Port: headset-output

Sink #90
	State: IDLE
	Name: alsa_output.pci-0000_00_1f.3.analog-stereo
	Description: Audio interno
	Sample Specification: float32le 2ch 44100Hz
	Properties:
		device.bus = "pci"
	Ports:
		analog-output-speaker: Speakers (type: Speaker, priority: 10000, not available)
		analog-output-headphones: Headphones (type: Headphones, priority: 9900, available)
	Active Port: analog-output-headphones
"""
INPUT = 'Sink Input #7\n\tDriver: PipeWire\n\tSink: 70\n\tProperties:\n\t\tapplication.process.id = "%s"\n'


def pactl(default, inputs=""):
    return lambda *a: SINKS if a[-1] == "sinks" else inputs if a[-1] == "sink-inputs" else f"Server Name: x\nDefault Sink: {default}\n"


class Linux(unittest.TestCase):
    def ask(self, default, inputs="", mine=False):
        with mock.patch.object(surco, "out_ask", pactl(default, inputs)), mock.patch.object(surco, "out_window", lambda p: mine and p == "42"):
            return surco.out_linux()

    def test_kinds(self):
        self.assertEqual(self.ask("alsa_output.usb-Marca_DAC-00.analog-stereo"), {"name": "DAC de prueba", "kind": "usb", "hz": 96000, "bits": 24, "codec": None})
        self.assertEqual(self.ask("bluez_output.00_11_22_33_44_55.1"), {"name": "Bocina azul", "kind": "bt", "hz": 48000, "bits": 16, "codec": "aptX HD"})
        self.assertEqual(self.ask("alsa_output.pci-0000_00_1f.3.analog-stereo"), {"name": "Audio interno", "kind": "cable", "hz": 44100, "bits": 24, "codec": None})
        self.assertIsNone(self.ask("ya no está"))

    def test_the_window_can_go_elsewhere(self):
        """Si mandaron solo a Surco a otra salida, cuenta esa y no la de todos."""
        self.assertEqual(self.ask("bluez_output.00_11_22_33_44_55.1", INPUT % 42, True)["kind"], "usb")
        self.assertEqual(self.ask("bluez_output.00_11_22_33_44_55.1", INPUT % 9, True)["kind"], "bt")

    @unittest.skipUnless(os.path.isdir("/proc/self"), "solo en Linux")
    def test_whose_process(self):
        self.assertFalse(surco.out_window(os.getpid()))
        self.assertFalse(surco.out_window(None))
        self.assertFalse(surco.out_window("0"))


class MacAndWindows(unittest.TestCase):
    def test_mac(self):
        def one(**kw):
            other = {"_name": "Otro", "coreaudio_device_transport": "coreaudio_device_type_usb"}
            return surco.out_mac_read({"SPAudioDataType": [{"_items": [other, {"coreaudio_default_audio_output_device": "spaudio_yes", **kw}]}]})
        self.assertEqual(one(_name="AirPods", coreaudio_device_srate=48000, coreaudio_device_transport="coreaudio_device_type_bluetooth"),
                         {"name": "AirPods", "kind": "bt", "hz": 48000, "bits": None, "codec": None})
        self.assertEqual(one(_name="Bocinas", coreaudio_device_srate="44100", coreaudio_device_transport="coreaudio_device_type_builtin")["kind"], "bocina")
        self.assertEqual(one(_name="External Headphones", coreaudio_device_transport="coreaudio_device_type_builtin"), {"name": "External Headphones", "kind": "cable", "hz": None, "bits": None, "codec": None})
        self.assertEqual(one(_name="Tele", coreaudio_device_transport="coreaudio_device_type_airplay")["kind"], "red")
        self.assertIsNone(surco.out_mac_read({}))

    def test_windows(self):
        plain = struct.pack("<HHIIHHH", 1, 2, 44100, 176400, 4, 16, 0)
        wide = struct.pack("<HHIIHHHHI", 0xFFFE, 2, 48000, 384000, 8, 32, 22, 24, 3) + bytes(16)
        self.assertEqual([surco.out_wave(x) for x in (plain, wide, b"")], [(44100, 16), (48000, 24), (None, None)])
        self.assertEqual([surco.out_windows_kind(*x) for x in (("BTHENUM", 5), ("BTHLEENUM", 3), ("USB", 5), ("HDAUDIO", 1), ("HDAUDIO", 3), ("HDAUDIO", 9), (None, None))],
                         ["bt", "bt", "usb", "bocina", "cable", "hdmi", ""])

    def test_this_computer(self):
        """Aquí mismo, sea lo que sea: contesta sin fallar aunque no haya tarjeta de sonido, como en GitHub."""
        surco.OUT["at"] = 0
        o = surco.out_state()
        print("\nsalida de esta computadora:", {k: v for k, v in o.items() if k != "name"})
        self.assertTrue(o["sys"])
        if len(o) > 1:
            self.assertIn(o["kind"], ("bt", "usb", "cable", "bocina", "hdmi", "red", ""))
            self.assertTrue(o["hz"] is None or 8000 <= o["hz"] <= 768000, o)

    def test_nothing_to_ask(self):
        for boom in (FileNotFoundError("pactl"), subprocess.TimeoutExpired("pactl", 8), ValueError("json")):
            surco.OUT["at"] = 0
            with mock.patch.object(platform, "system", lambda: "Linux"), mock.patch.object(surco, "out_ask", side_effect=boom):
                self.assertEqual(surco.out_state(), {"sys": "Linux"})
        surco.OUT["at"] = 0


class Path(PageBase):
    """En la computadora."""

    def goes(self, **o):
        self.b.js(f"window.__out={json.dumps(o)};if(!window.__f){{window.__f=fetch;window.fetch=(p,x)=>p==='/api/output'?Promise.resolve(new Response(JSON.stringify(window.__out))):window.__f(p,x)}}")

    def steps(self):
        return self.b.js("[...document.querySelectorAll('#wayBody li')].map(e=>[e.className,...[...e.children].map(x=>x.textContent)])")

    def says(self, title):
        self.b.wait(f"(document.querySelector('#wayBody h3')||{{}}).textContent==={json.dumps(title)}")

    def test_bluetooth(self):
        self.goes(sys="Linux", name="Bocina azul", kind="bt", hz=48000, bits=16, codec="SBC")
        self.play()
        self.now("Uno")
        self.b.wait("document.querySelector('#bFmt').textContent==='Bluetooth · SBC'")
        self.b.tap("#bFmt")
        self.says("Comprimida por Bluetooth")
        self.assertEqual(self.steps(), [["", "Archivo", "FLAC · 16 bit · 44.1 kHz", "Sin pérdida"], ["", "Surco", "No le cambia nada"], ["cv", "Linux", "La convierte a 48 kHz", "No le agrega detalle"],
                                        ["pe", "Bluetooth", "SBC · 48 kHz", "Con pérdida"], ["", "Bocina azul", "Por Bluetooth"]])
        self.assertEqual(self.b.js("document.querySelector('#bFmt').getAttribute('aria-expanded')"), "true")
        # cambia de aparato con el panel abierto
        self.goes(sys="Linux", name="DAC", kind="usb", hz=44100, bits=24, codec=None)
        self.says("Sin pérdida")
        self.assertEqual(self.b.text("#bFmt"), "FLAC · 16 bit · 44.1 kHz")
        # el volumen de Surco también le hace algo
        self.b.js("{const v=document.querySelector('#bVol');v.value=60;v.dispatchEvent(new Event('input'))}")
        self.says("Sin comprimir")
        self.assertIn("Volumen al 60 %", self.steps()[1][2])
        self.b.js("{const v=document.querySelector('#bVol');v.value=100;v.dispatchEvent(new Event('input'))}")
        self.b.key("Escape", vk=27)
        self.assertTrue(self.b.js("document.querySelector('#way').hidden&&!document.querySelector('#rec').hidden"))
        self.assertEqual(self.b.js("document.activeElement.id"), "bFmt")

    def test_what_nobody_says(self):
        self.goes(sys="Linux")
        self.play()
        self.now("Uno")
        self.b.tap("#bFmt")
        self.says("Sin pérdida hasta donde sé")
        self.assertEqual([s[0] for s in self.steps()], ["", "", "q"])
        self.goes(sys="macOS", name="AirPods <b>", kind="bt", hz=48000, bits=None, codec=None)
        self.says("Comprimida por Bluetooth")
        self.assertEqual(self.steps()[3][2], "Códec no disponible")
        self.assertEqual(self.steps()[4][1], "AirPods <b>")
        self.assertFalse(self.b.js("!!document.querySelector('#wayCodec')"))

    def test_lossy_file(self):
        self.goes(sys="Windows", name="Bocinas", kind="bocina", hz=48000, bits=24, codec=None)
        self.play("Cortos")
        self.b.tap("#bFmt")
        self.says("Comprimida desde el archivo")
        self.assertEqual(self.steps()[0][0], "pe")


class PathInApp(PageBase):
    """En el celular."""
    init, screen = SIM, {"width": 411, "height": 910, "touch": True, "scale": 2}
    goes_to = Path.steps, Path.says

    def way(self, **o):
        self.b.js(f"app.way={json.dumps(o)};app.send({json.dumps({'ev': 'camino', 'sys': 'Android', **o})})")

    steps, says = goes_to

    def disc(self, title):
        self.b.js(f"""document.querySelector('.spine[aria-label^="{title}"]').click()""")
        self.b.wait("!document.querySelector('#rec').hidden")

    def test_linking_shows_the_codec(self):
        self.way(name="Audífonos", kind="bt", ask=True)
        self.play()
        self.now("Uno")
        self.b.wait("document.querySelector('#rWay').textContent==='Bluetooth'")
        self.b.tap("#rWay")
        self.says("Comprimida por Bluetooth")
        self.assertIn("Códec no disponible", self.steps()[3])
        self.b.js("app.paired={codec:'SSC',codecHz:96000,codecBits:24,hz:96000,ask:false}")
        self.b.tap("#wayCodec")
        self.b.wait("document.querySelector('#rWay').textContent==='Bluetooth · SSC'")
        self.assertEqual(self.steps()[2:4], [["cv", "Android", "La convierte a 96 kHz", "No le agrega detalle"], ["pe", "Bluetooth", "SSC · 24 bit · 96 kHz", "Con pérdida"]])
        self.assertFalse(self.b.js("!!document.querySelector('#wayCodec')"))
        r = self.b.js("(()=>{const w=document.querySelector('#way'),c=document.querySelector('#wayClose');return[w.offsetLeft,w.offsetWidth,w.offsetTop+w.offsetHeight,c.offsetWidth,c.offsetHeight]})()")
        self.assertEqual(r[:3], [0, 411, 910])
        self.assertGreaterEqual(min(r[3:]), 44)
        self.b.js("app.send({ev:'atras'})")  # el botón «atrás» quita primero lo de encima
        self.b.wait("document.querySelector('#way').hidden")
        self.assertFalse(self.b.js("document.querySelector('#rec').hidden"))

    def test_tapping_outside_closes_it(self):
        self.way(name="Bocina", kind="bocina", hz=48000)
        self.play()
        self.now("Uno")
        self.b.tap("#rWay")
        self.says("Convertida, sin comprimir")
        self.b.tap("#stage")
        self.b.wait("document.querySelector('#way').hidden")
        self.now("Uno")

    def test_exact_usb_and_fixes(self):
        self.way(name="KA3", kind="usb")
        self.play()
        self.now("Uno")
        self.b.tap("#rWay")
        self.says("Sin comprimir")
        self.b.js("app.send({ev:'salida',on:true,dac:'KA3',estado:'si',bits:16,hz:44100})")
        self.says("Llega sin cambios")
        self.assertEqual(self.steps()[2:], [["", "Android", "No la toca", "«USB bit-perfect» está encendido"], ["", "KA3", "16 bit · 44.1 kHz", "Recibe la canción tal cual"]])
        self.b.js("app.send({ev:'salida',on:false,dac:'KA3',estado:'lista',bits:24,hz:96000});app.send({ev:'sonido',parejo:true,mezcla:4,medidas:1,pistas:1})")
        self.b.wait("document.querySelector('#wayBody').textContent.includes('Volumen parejo · Mezcla entre canciones')")
        self.assertEqual(self.steps()[1][0], "cv")
        self.b.js("app.send({ev:'salida',on:false,dac:null,estado:'sin'})")


