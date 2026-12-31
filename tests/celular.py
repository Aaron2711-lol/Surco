"""La app de Android de principio a fin, en un celular de pruebas conectado por adb. No corre con las demás pruebas:

    python3 -m unittest -v tests.celular

OJO: borra los datos de la app de prueba y deja música inventada en la carpeta Music. Por eso solo acepta un celular que
la tenga vacía, como uno virtual. SURCO_APK: la app a instalar. ANDROID_SERIAL: cuál celular, si hay varios.
SURCO_SONIDO: con qué arreglos correr todas, por ejemplo {"parejo":true}; deben salir igual.

Cubre la lista de revisión de docs/planes: permiso, escaneo, reproducir, pantalla apagada, «atrás», listas y volver a abrir."""
import base64, functools, glob, json, math, os, random, re, shlex, shutil, socket, struct, subprocess, tempfile, threading, time, unittest, urllib.request
import xml.etree.ElementTree as ET
from array import array
from tests.base import surco, sample
from tests.brainz import Brainz
from tests.browser import Tab
from tests.contrato import music
from tests.test_english import READ, SPANISH
from tests.test_meta import library

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APK = os.environ.get("SURCO_APK") or os.path.join(REPO, "android/app/build/outputs/apk/debug/app-debug.apk")
TASTE = os.environ.get("SURCO_SONIDO")
CAR = os.path.join(REPO, "android/coche/build/outputs/apk/debug/coche-debug.apk")
HOME = os.path.join(REPO, "android/inicio/build/outputs/apk/debug/inicio-debug.apk")
APP, MUSIC, MARK = "io.github.aaron2711_lol.surco.prueba", "/storage/emulated/0/Music", ".musica-inventada"


def adb(*args, **kw):
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=120, **kw)


def sh(cmd):
    return adb("shell", cmd).stdout.replace("\r", "").strip()


@functools.cache
def sdk():
    """La versión de Android, como la cuenta Android: 30 es el 11, y 35 el 15."""
    return int(sh("getprop ro.build.version.sdk"))


def permission():
    """El de leer la música, que cambió de nombre en Android 13."""
    return "android.permission.READ_" + ("MEDIA_AUDIO" if sdk() >= 33 else "EXTERNAL_STORAGE")


def rotate(n):
    """Deja el celular de pie (0), de lado (1, 3) o de cabeza (2)."""
    sh(f"wm {'' if sdk() >= 31 else 'set-'}user-rotation lock {n}")


def until(what, fn, timeout=15):
    end = time.time() + timeout
    while True:
        v = fn()
        if v:
            return v
        if time.time() > end:
            raise AssertionError(f"No pasó en {timeout} s: {what} (quedó en {v!r})")
        time.sleep(0.15)


class WebView(Tab):
    """La página dentro de la app. WebSocket mínimo: solo lo que usa DevTools."""
    touch = True

    def __init__(self, pid):
        port = adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}").stdout.strip()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as r:
            url = next(t["webSocketDebuggerUrl"] for t in json.load(r) if t["type"] == "page")
        self.port = port
        self.s = socket.create_connection(("127.0.0.1", int(port)))
        self.s.sendall(f"GET {url.split(port, 1)[1]} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.f = self.s.makefile("rb")
        while self.f.readline().strip():
            pass
        self.start()
        self.cmd("Runtime.enable")

    def _send(self, data):
        n, mask = len(data), os.urandom(4)
        size = bytes([n | 128]) if n < 126 else b"\xfe" + n.to_bytes(2, "big") if n < 65536 else b"\xff" + n.to_bytes(8, "big")
        self.s.sendall(b"\x81" + size + mask + bytes(c ^ mask[i & 3] for i, c in enumerate(data)))

    def _recv(self):
        msg = b""
        try:
            while True:
                a, b = self.f.read(2)
                n = b & 127
                n = int.from_bytes(self.f.read({126: 2, 127: 8}[n]), "big") if n > 125 else n
                data = self.f.read(n)
                if a & 15 == 8:
                    return
                if a & 15 < 3:
                    msg += data
                    if a & 128:
                        yield msg
                        msg = b""
        except (ValueError, OSError):  # la app se cerró
            return

    def close(self):
        self.s.close()
        adb("forward", "--remove", f"tcp:{self.port}")


def windows():
    """Los textos y botones que se ven, también los del sistema: {texto: (x, y)}. Si algo no deja de moverse (la cortina, con música), nada."""
    sh("rm -f /data/local/tmp/ventana.xml; uiautomator dump /data/local/tmp/ventana.xml")
    try:
        root = ET.fromstring(sh("cat /data/local/tmp/ventana.xml"))
    except ET.ParseError:
        return {}
    out = {}
    for e in root.iter("node"):
        x1, y1, x2, y2 = map(int, re.findall(r"-?\d+", e.get("bounds")))
        for t in (e.get("text"), e.get("content-desc")):
            if t:
                out[t] = ((x1 + x2) // 2, (y1 + y2) // 2)
    return out


def press(*labels):
    """Toca el botón del sistema que diga alguna de estas cosas, en minúsculas."""
    seen = []
    try:
        x, y = until(f"un botón {labels}", lambda: next((p for t, p in seen.append(windows()) or seen[-1].items() if t.lower() in labels), None))
    except AssertionError as e:
        raise AssertionError(f"{e}\nSe veía, en {len(seen)} intentos: {[list(w)[:30] for w in seen[-2:]]}") from None
    sh(f"input tap {x} {y}")


def red(blue=False):
    """Dónde está la portada de mentiras, que es toda roja: (x, y). Con blue, una marca morada."""
    raw = subprocess.run(["adb", "exec-out", "screencap"], stdout=subprocess.PIPE).stdout
    w, h = struct.unpack("<2I", raw[:8])
    row = lambda y: raw[len(raw) - (h - y) * w * 4:][:w * 4]
    seen = [(x, y) for y in range(0, h, 16) for x in range(0, w, 16) for r, g, b in [row(y)[x * 4:x * 4 + 3]] if r > 240 and g < 20 and (b > 240 if blue else b < 20)]
    return seen[len(seen) // 2] if seen else None


def drag(x, y, to):
    """Un dedo que arrastra de lado. «input swipe» va tan rápido que la cortina no lo nota."""
    sh(";".join([f"input motionevent DOWN {x} {y}", *(f"input motionevent MOVE {x + (to - x) * i // 9} {y}" for i in range(1, 10)), f"input motionevent UP {to} {y}"]))


def pick(name):
    """Escoge un archivo en el selector de Android. El de redroid 11 no hace caso de los toques, con ninguna app, pero sí del teclado."""
    press(name.lower())
    time.sleep(1)
    if sdk() < 31 and "documentsui" in front():
        key("DPAD_DOWN")
        key("ENTER")


def session():
    """Lo que Android cree que está sonando: (estado, título, segundo)."""
    d = sh("dumpsys media_session").split(f"package={APP}", 1)
    if len(d) < 2:
        return None, None, None
    st = re.search(r"state=PlaybackState \{state=(?:\w+\()?(\d+)\)?, position=(-?\d+).*?speed=([\d.]+), updated=(\d+)", d[1])
    title = re.search(r"description=([^,\n]*)", d[1])
    if not st:
        return None, title and title[1], None
    since = float(sh("cat /proc/uptime").split()[0]) - int(st[4]) / 1000  # Android guarda la posición del último aviso
    return {"0": "NONE", "1": "STOPPED", "2": "PAUSED", "3": "PLAYING"}.get(st[1], st[1]), title and title[1], int(st[2]) / 1000 + since * float(st[3])


def key(name):
    sh(f"input keyevent KEYCODE_{name}")


def bar(kind):
    """Lo que mide una barra de Android, en píxeles: statusBars (la hora) o navigationBars (los botones)."""
    old = {"statusBars": "ITYPE_STATUS_BAR", "navigationBars": "ITYPE_NAVIGATION_BAR"}[kind]  # como se llamaban antes de Android 14
    m = re.search(rf"type=(?:{kind}|{old}) frame=\[\d+,(\d+)\]\[\d+,(\d+)\] visible=true", sh("dumpsys window displays"))
    return int(m[2]) - int(m[1]) if m else 0


def front():
    """La ventana que está al frente."""
    return sh("dumpsys activity activities | grep -m1 -E 'topResumedActivity|ResumedActivity:'")


def here():
    """Con qué dirección ve el celular a esta computadora."""
    return re.search(r"default via (\S+)", sh("ip route show table all"))[1]


class Base(unittest.TestCase):
    """La app recién instalada, con música inventada."""
    page = None
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        found = set(sh(f"ls -A {MUSIC}").split("\n")) - {"", ".thumbnails"}
        if found and MARK not in found:
            raise unittest.SkipTest(f"{MUSIC} tiene música de alguien: esta prueba es para un celular virtual")
        cls.d = tempfile.mkdtemp()
        cls.music = os.path.join(cls.d, "Music")
        os.mkdir(cls.music)
        cls.make_music()
        for f in ("_cover.png",):
            for d, _, names in os.walk(cls.music):
                if f in names:
                    os.remove(os.path.join(d, f))
        open(os.path.join(cls.music, MARK), "w").close()
        library(cls.music)
        cls.want = json.loads(surco.build_library()["json"])
        sh(f"rm -rf {MUSIC}/* {MUSIC}/{MARK}; settings put global window_animation_scale 0; settings put global transition_animation_scale 0; "
           "settings put global animator_duration_scale 0; svc power stayon true; cmd uimode night no")
        rotate(0)
        adb("push", cls.music + "/.", MUSIC, check=True)
        cls.scan_media()
        r = adb("install", "-r", APK)
        if "Success" not in r.stdout:
            raise RuntimeError(r.stdout + r.stderr)
        sh(f"pm clear {APP}")
        cls.speak("es-MX")
        sh(f"logcat -c")

    @classmethod
    def make_music(cls):
        music(cls.music)
        long = os.path.join(cls.music, "Los Faros", "Faro largo")
        os.mkdir(long)
        for i, t in enumerate(("Norte", "Sur", "Este", "Oeste"), 1):
            sample("flac", long, name=f"{i} {t}", seconds=40 if i < 3 else 4, cover=i == 1, title=t, artist="Los Faros", album="Faro largo", track=str(i))

    @classmethod
    def tearDownClass(cls):
        if cls.page:
            cls.page.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    @staticmethod
    def scan_media():
        sh("content call --uri content://media --method scan_volume --arg external_primary")

    def setUp(self):
        key("WAKEUP")
        sh("wm dismiss-keyguard")
        if not self.id().endswith("permission"):
            if "granted=true" not in sh(f"dumpsys package {APP} | grep -A1 '{permission()}'"):
                sh(f"pm grant {APP} {permission()}")
        self.launch()
        if not self.id().endswith("permission"):
            self.page.wait(f"document.querySelectorAll('.spine[data-id]').length==={len(self.want['albums'])}", 30)
            self.page.js("{while(!document.querySelector('#rec').hidden)document.querySelector('#rClose').click();if(document.body.classList.contains('big'))document.querySelector('#bSmall').click();document.querySelector('#shelf').dispatchEvent(new Event('scroll'));document.querySelector('#view [data-v=shelf]').click()}")
        if TASTE:
            want = json.loads(TASTE)
            self.page.js(f"SurcoNative.postMessage(JSON.stringify({{op:'sonido',...{TASTE}}}))")
            self.page.wait(f"['even','blend'].map(n=>document.querySelector('#'+n+'On').checked).join()==='{bool(want.get('parejo'))},{bool(want.get('mezcla'))}'.toLowerCase()")
        self.page.errors.clear()

    def tearDown(self):
        self.assertEqual(self.page.errors, [])
        crash = sh(f"logcat -d -b crash | grep -A12 'Process: {APP}'")
        sh("logcat -c -b crash")
        self.assertEqual(crash, "")
        self.assertEqual([x for x in sh("logcat -d -v raw -s Surco:E").split("\n") if x and not x.startswith("---")], [])  # los que la app se guardó
        sh("logcat -c")

    # ---------- ayudas
    @staticmethod
    def speak(lang):
        """El idioma del teléfono, solo para la app. Antes de Android 13 no se podía: el teléfono entero tiene que estar ya en español."""
        if sdk() >= 33:
            sh(f"cmd locale set-app-locales {APP} --locales {lang}")
        elif sh("getprop persist.sys.locale") != lang:
            raise unittest.SkipTest(f"antes de Android 13 una app no puede tener su propio idioma, y el teléfono no está en {lang}")

    def again(self, expr):
        """Android rehízo la ventana, y la página vuelve a cargar: espera a que la nueva lo cumpla."""
        def now():
            try:
                self.attach()
                return self.page.js(expr)
            except (OSError, RuntimeError, TimeoutError, ValueError):
                return False
        until("en la página nueva, " + expr, now, 40)

    def lang(self, want):
        self.again(f"document.documentElement.lang==='{want}'&&document.querySelectorAll('.spine[data-id]').length>={len(self.want['albums'])}")

    @classmethod
    def launch(cls):
        sh(f"am start -W -n {APP}/surco.app.MainActivity")
        cls.attach()

    @classmethod
    def attach(cls):
        """Se conecta a la página de la app, si no lo estaba ya."""
        pid = until("que la app corra", lambda: sh(f"pidof {APP}"))
        if cls.page and cls.page.pid == pid and None not in cls.page.got:
            return
        if cls.page:
            cls.page.close()

        def connect():
            try:
                p = WebView(pid)
                if p.js("!!window.SurcoNative&&document.readyState==='complete'"):
                    return p
                p.close()
            except (OSError, StopIteration, ValueError, AssertionError, RuntimeError, TimeoutError):
                return None
        cls.page = until("que la página cargue", connect, 25)
        cls.page.pid = pid

    def disc(self, title):
        """Dos toques: el primero muestra la portada y el segundo saca el disco."""
        self.page.tap(f'.spine[aria-label^="{title}"]')
        self.page.wait("document.querySelector('#peek').classList.contains('show')")
        self.page.tap("#peek")
        self.page.wait("!document.querySelector('#rec').hidden")

    def play(self, title="Faro largo"):
        """Desde la primera pista. «Reproducir» no sirve: si el disco ya estaba sonando, lo pausa."""
        self.disc(title)
        self.track(0)

    def now(self, title, playing=True, timeout=10):
        """La barra de la página y la sesión de Android dicen lo mismo."""
        self.page.wait(f"document.querySelector('#bTitle').textContent==={json.dumps(title)}"
                       f"&&document.querySelector('#bPlay').getAttribute('aria-label')==={json.dumps('Pausar' if playing else 'Reproducir')}", timeout)
        self.sounds(title, playing, timeout)

    def sounds(self, title, playing=True, timeout=10):
        seen = []

        def there():
            seen[:] = session()
            return seen[1] == title and seen[0] in (("PLAYING",) if playing else ("PAUSED", "STOPPED", "NONE"))
        try:
            until(f"«{title}» {'sonando' if playing else 'en silencio'}", there, timeout)
        except AssertionError as e:
            raise AssertionError(f"{e}. Android dice {seen}") from None

    def seek(self, permil):
        self.page.js(f"{{const s=document.querySelector('#bSeek');s.value={permil};s.dispatchEvent(new Event('input'));s.dispatchEvent(new Event('change'))}}")

    def clock(self):
        m, s = self.page.text("#bCur").split(":")
        return int(m) * 60 + int(s)

    def tracks(self):
        """Las pistas de la biblioteca, por título."""
        return self.page.js("fetch('/api/library').then(r=>r.json()).then(d=>Object.fromEntries(d.albums.flatMap(a=>a.tracks).map(t=>[t.title,t])))")

    def switch(self, sel, on):
        if self.page.js(f"document.querySelector('{sel}').checked") != on:
            self.page.js(f"document.querySelector('{sel}').click()")

    def track(self, i):
        self.page.tap(f'#rTracks [data-i="{i}"]')

    def menu(self, label):
        self.page.wait("!document.querySelector('#menu').hidden")
        self.page.js(f"[...document.querySelectorAll('#menu button')].find(b=>b.textContent==={json.dumps(label)}).click()")

    @staticmethod
    def kill():
        """Android cierra la app, como cuando le falta memoria. No debe estar a la vista."""
        sh(f"am stop-app {APP} >/dev/null 2>&1 || su 0 kill $(pidof {APP})")  # los Android de antes no tienen esa orden
        until("que Android cierre la app", lambda: not sh(f"pidof {APP}"))
        time.sleep(1.5)  # Android tarda un momento en saber que ya no está

    @staticmethod
    def remove():
        """La quita de las apps recientes."""
        task = until("la tarea", lambda: re.search(r"taskId=(\d+): " + re.escape(APP), sh("am stack list")))[1]
        sh(f"am stack remove {task}")
        until("que se quite", lambda: f"{APP}/" not in sh("am stack list"))

    def new_list(self, name, title="Faro largo"):
        """Una lista con todo el disco, y lo deja abierto."""
        self.disc(title)
        self.page.tap("#rAdd")
        self.menu("Nueva lista…")
        self.page.wait("!document.querySelector('#ask').hidden")
        self.page.wait("innerHeight<700")  # sube el teclado y mueve los botones
        time.sleep(0.3)
        self.page.js(f"document.querySelector('#ask input').value={json.dumps(name)}")
        self.page.tap("#askOk")
        self.page.wait("document.querySelector('#toast').textContent.includes('creada con 4 pistas')")

    def open_list(self, name):
        """De un disco abierto a una lista."""
        self.page.js("document.querySelector('#rClose').click()")
        self.page.tap('#view [data-v="lists"]')
        self.page.js(f"[...document.querySelectorAll('.crate')].find(b=>b.textContent.includes({json.dumps(name)})).click()")

    def has(self, title):
        return f"!!document.querySelector('.spine[aria-label^=\"{title}\"]')"


CONNECTED = shutil.which("adb") and adb("get-state").stdout.strip() == "device"


@unittest.skipUnless(CONNECTED, "hace falta un celular conectado por adb")
class Phone(Base):
    def test_01_asks_for_permission(self):
        self.page.wait("!document.querySelector('#drop').hidden")
        self.assertIn("permiso", self.page.text("#drop p"))
        self.page.tap("#drop button")
        press("allow", "permitir")
        self.page.wait(f"document.querySelectorAll('.spine[data-id]').length==={len(self.want['albums'])}", 40)
        self.assertTrue(self.page.js("document.querySelector('#drop').hidden"))

    def test_02_same_library_as_the_computer(self):
        got = self.page.js("fetch('/api/library').then(r=>r.json())")
        def flat(lib):
            for a in lib["albums"]:
                for k, v in a.items():
                    if k not in ("tracks", "color"):
                        yield f"{a['title']} [{a['id']}] {k}: {v}"
                for i, t in enumerate(a["tracks"]):
                    for k, v in t.items():
                        if k != "plays":
                            yield f"{a['title']} [{a['id']}] {i} {k}: {float(v) if k == 'duration' else v}"
        # Una canción suelta en la raíz toma de artista el nombre de la carpeta de arriba, y en el teléfono esa no tiene: es «0»
        loose = [next(a for a in lib["albums"] if a["title"] == "Music") for lib in (self.want, got)]
        self.assertEqual([a["artist"] for a in loose], [os.path.basename(self.d), "Artista desconocido"])
        want, got = ({x for x in flat(lib) if not x.startswith("Music [")} for lib in (self.want, got))
        self.assertEqual((sorted(want - got), sorted(got - want)), ([], []))

    def test_03_covers(self):
        aid = next(a["id"] for a in self.want["albums"] if a["title"] == "Faro largo")
        load = "new Promise(r=>{const i=new Image;i.onload=()=>r([i.naturalWidth,i.naturalHeight]);i.onerror=()=>r(null);i.src='/cover/%s'})"
        self.assertEqual(self.page.js(load % aid), [16, 16])
        self.assertIsNone(self.page.js(load % "noexiste1234"))

    def test_04_play_pause_seek(self):
        self.play()
        self.now("Norte")
        self.page.wait("document.querySelector('#bDur').textContent==='0:40'")
        self.page.wait("document.querySelector('#bCur').textContent==='0:02'")
        self.assertLess(abs(session()[2] - self.clock()), 2)
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        self.seek(500)
        until("saltar a la mitad", lambda: abs(session()[2] - 20) < 1)
        self.page.tap("#bPlay")
        self.now("Norte")
        self.page.tap("#bNext")
        self.now("Sur")

    def test_05_headphone_buttons(self):
        """También con la app a la vista: el WebView los repite, y «siguiente» saltaba dos."""
        self.play()
        self.now("Norte")
        for k, title, playing in (("MEDIA_PLAY_PAUSE", "Norte", False), ("MEDIA_PLAY_PAUSE", "Norte", True), ("MEDIA_NEXT", "Sur", True), ("MEDIA_PREVIOUS", "Norte", True),
                                  ("HEADSETHOOK", "Norte", False), ("MEDIA_PLAY", "Norte", True)):
            key(k)
            time.sleep(0.8)  # que alcance a llegar el segundo, si lo hubiera
            self.now(title, playing)

    def test_06_screen_off(self):
        """Lo que justifica la app: con la pantalla apagada pasa de pista sola, y la página se pone al día al volver."""
        self.play()
        self.now("Norte")
        self.track(2)
        self.now("Este")
        self.page.tap('#rTracks [data-more="0"]')
        self.menu("Reproducir después")
        key("HOME")
        key("SLEEP")
        until("la pantalla apagada", lambda: "mWakefulness=Asleep" in sh("dumpsys power | grep mWakefulness="))
        self.sounds("Norte", timeout=15)  # «Este» dura 4 s
        self.assertIn(APP, sh("dumpsys activity services | grep -B3 -A25 PlayerService | grep -E 'isForeground=true' -B25"))
        time.sleep(3)
        key("WAKEUP")
        sh("wm dismiss-keyguard")
        self.launch()
        self.now("Norte")
        self.page.tap("#bNext")  # y después de la que se coló sigue el disco donde iba
        self.now("Oeste")

    def test_07_notification(self):
        self.play()
        self.now("Norte")
        n = until("la notificación", lambda: sh(f"dumpsys notification --noredact | grep -A60 'pkg={APP}'"))
        self.assertIn("MediaStyle", n)
        self.assertIn("Norte", n)

    def test_08_back(self):
        self.play()
        self.now("Norte")
        key("BACK")
        self.page.wait("document.querySelector('#rec').hidden")
        self.assertIn(APP, front())
        for _ in range(3):  # la portada asomada también se cierra con «atrás»
            key("BACK")
            time.sleep(0.4)
        until("salir de la app", lambda: APP not in front())
        self.sounds("Norte")

    def test_09_lists_and_counts_survive(self):
        name = "De prueba %d" % time.time()
        self.new_list(name)
        plays = self.tracks()["Oeste"]["plays"]
        self.track(3)  # dura 4 s: cuenta al terminar
        self.now("Oeste")
        self.now("Oeste", playing=False, timeout=12)
        self.assertEqual(self.tracks()["Oeste"]["plays"], plays + 1)
        sh(f"am force-stop {APP}")
        self.launch()
        self.page.wait("fetch('/api/playlists').then(r=>r.json()).then(l=>l.length>0)")
        lists = {x["name"]: x["items"] for x in self.page.js("fetch('/api/playlists').then(r=>r.json())")}
        self.assertEqual(len(lists[name]), 4)
        self.assertEqual(self.tracks()["Oeste"]["plays"], plays + 1)

    def test_10_comes_back_where_it_was(self):
        """Android mata la app, o el usuario la cierra: al abrirla sigue ahí lo que sonaba, en pausa."""
        self.play()
        self.now("Norte")
        self.page.tap("#bNext")
        self.now("Sur")
        self.seek(375)
        time.sleep(1.5)
        self.page.tap("#bPlay")
        self.now("Sur", playing=False)
        sh(f"am force-stop {APP}")
        self.launch()
        self.now("Sur", playing=False)
        self.assertLess(abs(self.clock() - 16.5), 3)
        self.page.tap("#bPlay")
        self.now("Sur")
        self.assertLess(abs(session()[2] - 17), 4)

    def test_11_new_music_appears_by_itself(self):
        d = os.path.join(self.d, "nueva")
        os.makedirs(d, exist_ok=True)
        sample("mp3", d, name="1 Nueva", title="Nueva", artist="Recién llegados", album="Recién", track="1")
        sh(f"mkdir -p {MUSIC}/Recien")
        adb("push", os.path.join(d, "1 Nueva.mp3"), f"{MUSIC}/Recien/1 Nueva.mp3", check=True)
        self.scan_media()
        self.page.wait(self.has("Recién"), 20)
        sh(f"rm -rf {MUSIC}/Recien")
        self.scan_media()
        self.page.wait("!" + self.has("Recién"), 20)

    def test_12_turning_the_phone_keeps_the_page(self):
        self.play()
        self.now("Norte")
        self.page.js("window.misma=1")
        for turn, wide in ((1, True), (0, False)):
            rotate(turn)
            self.page.wait(f"(innerWidth>innerHeight)==={json.dumps(wide)}")
        self.assertEqual(self.page.js("window.misma"), 1)
        self.now("Norte")

    def test_13_dark_theme(self):
        bg = "getComputedStyle(document.body).backgroundColor"
        self.assertEqual(self.page.js(bg), "rgb(242, 239, 233)")
        sh("cmd uimode night yes")
        try:
            until("el tema oscuro", lambda: self.attach() or self.page.js(bg) == "rgb(19, 18, 16)")
        finally:
            sh("cmd uimode night no")
        until("el tema claro", lambda: self.attach() or self.page.js(bg) == "rgb(242, 239, 233)")

    def test_14_the_page_dies_and_the_music_does_not(self):
        self.play()
        self.now("Norte")
        pid = sh(f"pidof {APP}")
        try:
            self.page.cmd("Page.crash")
        except (TimeoutError, RuntimeError, OSError):
            pass
        self.sounds("Norte")
        self.page.close()
        type(self).page = None
        self.launch()
        self.assertEqual(sh(f"pidof {APP}"), pid)
        self.now("Norte")

    def test_50_where_the_sound_goes(self):
        """Recorrido del sonido, por la bocina. Un celular virtual no tiene Bluetooth: el códec se comprueba a mano, con audífonos."""
        self.play()
        self.now("Norte")
        self.page.tap("#rWay")
        read = "[...document.querySelectorAll('#wayBody li')].map(e=>e.textContent)"
        self.page.wait(f"{read}.length===4")
        steps = self.page.js(read)
        self.assertTrue(re.search(r"Android(La convierte a|La deja en) (44\.1|48) kHz", steps[2]), steps)
        self.assertIn("Bocina integrada", steps[3])
        self.assertNotIn("Con pérdida", "".join(steps))
        key("BACK")
        self.page.wait("document.querySelector('#way').hidden&&!document.querySelector('#rec').hidden")
        # el permiso de dispositivos cercanos no se pide al abrir: solo si alguien quiere ver el códec
        self.assertNotIn("BLUETOOTH_CONNECT: granted=true", sh(f"dumpsys package {APP}"))

    def test_44_the_hidden_page_gives_up_its_memory(self):
        """Fuera de la vista, si a Android le falta memoria suelta la página antes que la música, y la app no la abre hasta que se vuelve a ver."""
        page = lambda: sh("ps -A -o PID,NAME | grep 'webview:sandboxed'").strip().split(" ")[0]
        self.play()
        self.now("Norte")
        app, was = sh(f"pidof {APP}"), page()
        key("HOME")
        until("que Android pueda prescindir de la página", lambda: int(sh(f"su 0 cat /proc/{was}/oom_score_adj")) >= 900)
        self.assertLess(int(sh(f"su 0 cat /proc/{app}/oom_score_adj")), 300)
        sh(f"su 0 kill -9 {was}")
        time.sleep(3)
        self.assertEqual(page(), "")
        self.sounds("Norte")
        sh("cmd uimode night yes")  # y mientras no está, el teléfono puede cambiar
        try:
            type(self).page = self.page.close()
            self.launch()
            self.assertEqual(sh(f"pidof {APP}"), app)
            self.now("Norte")
            self.assertEqual(self.page.js("getComputedStyle(document.body).backgroundColor"), "rgb(19, 18, 16)")
        finally:
            sh("cmd uimode night no")
        self.page.wait("getComputedStyle(document.body).backgroundColor==='rgb(242, 239, 233)'")

    def test_45_saving_battery(self):
        """Con el ahorro de batería de Android el disco no gira: es lo que más hace trabajar al teléfono."""
        spin = "getComputedStyle(document.querySelector('#deck .disc')).animationPlayState"
        self.play()
        self.now("Norte")
        self.assertEqual(self.page.js(spin), "running")
        self.addCleanup(lambda: sh("cmd power set-mode 0; cmd battery reset"))
        sh("cmd battery unplug; cmd battery set level 50; cmd battery set status 3")  # el celular virtual no tiene, y sin batería no hay ahorro
        sh("cmd power set-mode 1")
        self.page.wait(f"{spin}==='paused'")
        sh("cmd power set-mode 0")
        self.page.wait(f"{spin}==='running'")
        key("HOME")
        sh("cmd power set-mode 1")  # o cambió mientras no se veía
        self.launch()
        self.page.wait(f"{spin}==='paused'")

    def test_46_a_tablet(self):
        """De pie, los discos siguen en la repisa de abajo; acostada, sale el panel de la izquierda. Al girarla no vuelve a empezar, y la música sigue."""
        panel = "document.querySelector('#side').checkVisibility({visibilityProperty:true})"
        self.page.js("window.same=1")
        self.play()
        self.now("Norte")
        self.page.tap("#rClose")
        size = "[innerWidth,innerHeight].join()"
        before = self.page.js(size)
        self.addCleanup(lambda: (rotate(0), sh("wm size reset; wm density reset"), self.page.wait(f"{size}==='{before}'"), self.settle()))
        sh("wm size 1600x2560; wm density 320")
        self.page.wait(f"innerWidth===800&&innerHeight>1100&&!{panel}")
        self.addCleanup(self.page.js, "document.querySelectorAll('[data-copy]').forEach(e=>e.remove())")  # la página es la misma en la prueba que sigue
        self.page.js("""{const r=document.querySelector('.spine[aria-label^="Faro largo"]').parentNode,s=r.firstChild;
          for(let i=0;i<140;i++){const c=s.cloneNode(true);c.dataset.copy=1;r.append(c)}}""")
        self.settle()
        self.assertGreater(self.page.js("new Set([...document.querySelectorAll('.spine')].map(e=>e.offsetTop)).size"), 3)
        self.assertEqual(self.page.js("(e=>e.scrollWidth-e.clientWidth)(document.querySelector('#shelf'))"), 0)
        sh("input swipe 1500 1700 1500 900 400")
        self.page.wait("document.querySelector('#shelf').scrollTop>200")
        rotate(1)
        self.page.wait(f"innerWidth===1280&&{panel}")
        self.settle()
        self.assertLessEqual(self.page.js("document.documentElement.scrollWidth-innerWidth"), 0)
        self.page.tap("#bCover")
        self.page.wait("!document.querySelector('#rec').hidden")
        self.assertAlmostEqual(self.box(".notes")[3], self.box("#bar")[1], delta=1)
        self.assertGreater(self.box(".stage")[2], 700)
        self.assertEqual(self.page.js("window.same"), 1)
        self.now("Norte")

    def test_48_the_page_fills_the_window(self):
        """Las dos pantallas de un plegable no siempre tienen la misma densidad. En Android 11 y 12 la página a veces se quedaba con el ancho de antes."""
        self.addCleanup(lambda: (sh("wm size reset; wm density reset"), self.settle()))
        wide = lambda: int(re.search(r"cur=(\d+)x", sh("dumpsys window displays | grep -m1 'init='"))[1])
        for how in ("wm density 320", "wm size 1600x2560", "wm density reset", "wm size reset") * 5:
            sh(how)
            time.sleep(.5)
            until(f"que llene la ventana tras «{how}»", lambda: abs(self.page.js("innerWidth*devicePixelRatio") - wide()) < 5)

    def test_49_to_the_other_screen_and_back(self):
        """Las dos pantallas de un plegable: la página llena la de donde está, y todo sigue como iba. En un Flip7 de verdad el WebView se quedaba
        pintando con la densidad de la otra; los de los teléfonos virtuales, no."""
        self.play()
        self.now("Norte")
        self.page.tap("#rClose")
        self.page.js("""window.same=1;document.body.insertAdjacentHTML('beforeend','<i id="mark" style="position:fixed;z-index:99;right:0;top:40%;width:40px;height:40px;background:#f0f"></i>')""")
        wide = lambda: self.page.js("innerWidth*devicePixelRatio")
        here = wide()
        self.addCleanup(lambda: (self.page.js("document.querySelector('#mark')?.remove();document.activeElement.blur()"), self.launch(), self.settle()))
        self.addCleanup(sh, "settings delete global overlay_display_devices")
        sh("settings put global overlay_display_devices 1000x2200/380")
        other = until("la otra pantalla", lambda: re.search(r'"Overlay #1", displayId (\d+)', sh("dumpsys display")))[1]
        self.page.tap("#q")
        for screen, width in (other, 1000), ("0", here):
            sh(f"am start --display {screen} -n {APP}/surco.app.MainActivity")
            until("que llene la otra pantalla", lambda: abs(wide() - width) < 5)
            self.settle()
            self.assertEqual(self.page.js("[window.same,document.activeElement.id,document.hasFocus()]"), [1, "q", True])
        dpr = self.page.js("devicePixelRatio")
        self.assertAlmostEqual(until("la marca", lambda: red(blue=True))[0], here - 20 * dpr, delta=20 * dpr)  # pegada a la orilla
        self.now("Norte")

    @staticmethod
    def live():
        """La notificación en vivo, como la tiene Android: título, artista, lo que va junto a la hora, y si la subió ahí. None si no está."""
        for r in sh("dumpsys notification --noredact").split("NotificationRecord(")[1:]:
            if f"pkg={APP}" in r.split("\n")[0] and "channel=isla" in r.split("\n")[0]:
                text = [re.search(rf"android\.{k}=\w+ \((.*)\)", r) for k in ("title", "text", "shortCriticalText")]
                return *(m and m[1] for m in text), "PROMOTED_ONGOING" in r.split("\n")[0]

    def test_47_next_to_the_clock(self):
        """La canción en la barra de estado, desde Android 16: hay que encenderla, y solo está mientras suena."""
        self.page.tap("#setBtn")
        if sdk() < 36:
            time.sleep(.5)
            self.assertFalse(self.page.js("document.querySelector('#isle').checkVisibility()"))
            self.skipTest("las notificaciones en vivo son desde Android 16")
        self.page.wait("document.querySelector('#isle').checkVisibility()")
        self.assertFalse(self.page.js("document.querySelector('#isleOn').checked"))
        self.page.tap("#view [data-v=shelf]")
        self.play()
        self.now("Norte")
        self.assertIsNone(self.live())  # viene apagada
        self.page.js("document.querySelector('#rClose').click()")
        self.page.tap("#setBtn")
        # sin permiso para notificaciones no se puede: lo dice, y lleva a donde se da
        self.addCleanup(self.switch, "#isleOn", False)
        self.switch("#isleOn", True)
        press("don’t allow", "don't allow", "no permitir")
        self.page.wait("document.querySelector('#isleSay').textContent.includes('Falta que le permitas')")
        self.assertIsNone(self.live())
        self.page.tap("#isleSet")
        until("los ajustes", lambda: "com.android.settings" in front())
        sh(f"pm grant {APP} android.permission.POST_NOTIFICATIONS")
        # el primer Android 16 no deja subir ninguna; los que siguen, sí, y el usuario lo cambia en los ajustes. Aquí, por la consola
        uid = re.search(r"\bappId=(\d+)", sh(f"dumpsys package {APP}"))[1]
        up = lambda yes: sh(f"service call notification 161 s16 {APP} i32 {uid} i32 {int(yes)} i32 1")  # setCanBePromoted
        up(False)
        self.launch()
        self.page.wait("document.querySelector('#isleSay').textContent.includes('Quizá solo la veas entre tus notificaciones')")
        self.assertEqual(until("la notificación", self.live), ("Norte", "Los Faros", "Norte", False))
        self.page.tap("#isleSet")
        until("los ajustes", lambda: "com.android.settings" in front())
        up(True)
        self.assertEqual(self.live(), ("Norte", "Los Faros", "Norte", True))
        self.launch()
        self.page.wait("!document.querySelector('#isleBody').checkVisibility()")
        self.assertEqual(self.live(), ("Norte", "Los Faros", "Norte", True))
        # sus botones son los de la música
        adb("install", "-r", CAR, check=True)
        Car.trust(True)
        self.addCleanup(Car.trust, False)
        tap = lambda name: self.assertEqual(Car.ask(["oprime", name, {"canal": "isla"}]), [None])
        tap("Siguiente")
        self.sounds("Sur")
        until("la que sigue", lambda: self.live() == ("Sur", "Los Faros", "Sur", True))
        self.seek(700)
        until("que avance", lambda: session()[2] > 27)
        tap("Anterior")
        until("que empiece otra vez", lambda: session()[2] < 15)
        tap("Pausar")
        self.sounds("Sur", playing=False)
        until("que se quite", lambda: self.live() is None)
        # y vuelve con la música
        self.seek(0)
        sh("cmd media_session dispatch play")
        until("que vuelva", lambda: self.live() == ("Sur", "Los Faros", "Sur", True))
        # Android tira los avisos que pasan de cinco por segundo: al saltar rápido, que no se quede con otro título
        sh("for i in 1 2 3 4 5 6; do cmd media_session dispatch previous; cmd media_session dispatch next; done; cmd media_session dispatch previous")
        self.sounds("Norte")
        until("lo que suena", lambda: self.live() == ("Norte", "Los Faros", "Norte", True))
        # si la quitan con el dedo, no vuelve con cada canción: hasta que la música empiece otra vez
        sh("cmd statusbar expand-notifications")
        self.addCleanup(sh, "cmd statusbar collapse")
        until("la cortina", lambda: "NotificationShade" in sh("dumpsys window | grep mCurrentFocus"))
        time.sleep(1)
        drag(200, until("la portada", red)[1], 1070)
        until("que se quite", lambda: self.live() is None)
        sh("cmd statusbar collapse; cmd media_session dispatch next")
        self.sounds("Sur")
        time.sleep(3)
        self.assertIsNone(self.live())
        sh("cmd media_session dispatch pause")
        self.sounds("Sur", playing=False)
        sh("cmd media_session dispatch play")
        until("que vuelva", lambda: self.live() == ("Sur", "Los Faros", "Sur", True))
        self.switch("#isleOn", False)
        until("que se quite", lambda: self.live() is None)
        self.sounds("Sur")
        # al cerrarse la app no se queda ahí, y al abrirla sigue encendida
        self.switch("#isleOn", True)
        until("que vuelva", self.live)
        sh(f"am force-stop {APP}")
        until("que se quite", lambda: self.live() is None)
        self.launch()
        self.page.wait("document.querySelector('#isleOn').checked")

    def test_15_damaged_file_is_skipped(self):
        """Un archivo que no suena se avisa y la música sigue con la que viene."""
        bad = os.path.join(self.d, "mala.mp3")
        with open(bad, "wb") as f:
            f.write(b"esto no es audio " * 500)
        good = sample("mp3", self.d, name="buena", seconds=20, title="Buena", artist="Roto", album="Disco roto", track="2")
        sh(f"mkdir -p '{MUSIC}/Disco roto'")
        adb("push", bad, f"{MUSIC}/Disco roto/1 Mala.mp3", check=True)
        adb("push", good, f"{MUSIC}/Disco roto/2 Buena.mp3", check=True)
        self.scan_media()
        try:
            self.page.wait(self.has("Disco roto"), 20)
            self.play("Disco roto")
            self.page.wait("document.querySelector('#toast').textContent.includes('No pude reproducir «Mala»')")
            self.now("Buena")
        finally:
            sh(f"rm -rf '{MUSIC}/Disco roto'")
            self.scan_media()
            self.page.wait("!" + self.has("Disco roto"), 20)

    def test_39_a_format_the_phone_does_not_know(self):
        """Media3 no avisa: toca la pista en silencio, como si nada."""
        d = os.path.join(self.d, "Ajeno")
        os.makedirs(d)
        for i, (title, codec) in enumerate((("Muda", "ac3"), ("Muda también", "ac3"), ("Con sonido", "aac")), 1):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=20", "-ac", "2", "-c:a", codec, "-metadata", f"title={title}",
                            "-metadata", "artist=Nadie", "-metadata", "album=Ajeno", "-metadata", f"track={i}", f"{d}/{i}.m4a"], check=True)
        adb("push", d, MUSIC, check=True)
        self.addCleanup(lambda: (sh(f"rm -rf '{MUSIC}/Ajeno'"), self.scan_media(), self.page.wait("!" + self.has("Ajeno"), 20)))
        self.scan_media()
        self.page.wait(self.has("Ajeno"), 20)
        self.play("Ajeno")
        self.page.wait("document.querySelector('#toast').textContent.includes('No pude reproducir «Muda')")
        self.now("Con sonido")

    def test_16_headphones_wake_the_closed_app(self):
        self.play()
        self.now("Norte")
        self.seek(375)
        time.sleep(1)
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        key("HOME")
        self.kill()
        key("MEDIA_PLAY")
        self.sounds("Norte")
        self.assertLess(abs(session()[2] - 16), 4)
        key("MEDIA_PAUSE")
        self.sounds("Norte", playing=False)
        self.launch()
        self.now("Norte", playing=False)

    def test_17_removed_from_recents(self):
        """Quitarla de las apps recientes no corta la música, pero en pausa sí la cierra."""
        self.play()
        self.now("Norte")
        self.remove()
        time.sleep(1)
        self.sounds("Norte")
        self.launch()
        self.now("Norte")
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        self.remove()
        until("que se quite la notificación", lambda: f"pkg={APP}" not in sh("dumpsys notification --noredact | sed '/Archive/,$d'"))

    def test_18_permission_taken_away(self):
        """Android la retira sola si la app pasa meses sin abrirse."""
        sh(f"pm revoke {APP} {permission()}")
        self.launch()
        self.page.wait("!document.querySelector('#drop').hidden")
        self.assertIn("permiso", self.page.text("#drop p"))
        time.sleep(1.5)  # al abrir aparece la barra y empuja el botón, y una prueba toca antes que una persona
        self.page.tap("#drop button")
        press("allow", "permitir")
        self.page.wait("document.querySelector('#drop').hidden")
        self.play()
        self.now("Norte")

    def test_19_lists_go_out_and_come_back(self):
        """Exportar e importar un .m3u8 con el selector de Android."""
        name = "Viaje %d" % time.time()
        self.new_list(name)
        self.page.js("document.querySelector('#rClose').click()")
        self.page.tap('#view [data-v="lists"]')
        box = self.page.js("['.crate','.crate .front','.crate .recs i'].map(q=>[...document.querySelectorAll(q)].at(-1).offsetWidth)")
        self.assertEqual(box[0], box[1])  # la caja llena su lugar, y las portadas se asoman
        self.assertGreater(box[2], box[0] / 3)
        self.page.js(f"[...document.querySelectorAll('#lists button')].find(b=>b.textContent.includes({json.dumps(name)})).click()")
        self.page.tap('#lists [data-act="export"]')
        press("save", "guardar")
        self.page.wait("document.querySelector('#toast').textContent.includes('Lista exportada')")
        f = until("el archivo", lambda: sh(f"find /storage/emulated/0/ -name '{name}*.m3u8'"))
        try:
            text = sh(f"cat '{f}'")
            self.assertIn(f"#PLAYLIST:{name}", text)
            self.assertIn("/storage/emulated/0/Music/Los Faros/Faro largo/1 Norte.flac", text)
            self.page.tap("#lists [data-back]")
            self.page.tap("#impF button")
            pick(os.path.basename(f))
            self.page.wait(f"fetch('/api/playlists').then(r=>r.json()).then(l=>l.filter(x=>x.name==={json.dumps(name)}&&x.items.length===4).length===2)")
            self.page.wait("document.querySelector('#lists .note')?.textContent.includes('4 de 4 pistas')")
            self.page.tap("#lists [data-back]")
            self.page.tap("#impF button")  # y arrepentirse no deja nada colgado
            until("el selector", lambda: {"files in downloads", "archivos en descargas"} & {t.lower() for t in windows()})
            key("BACK")
            self.page.wait("document.querySelector('#impF button')?.disabled===false")
        finally:
            sh(f"rm -f '{f}'")

    def test_20_others_only_carry_the_music(self):
        """El coche o el reloj pueden pausar, adelantar o poner algo de la biblioteca. Pero repetir y revolver son cosa de la página, que no se enteraría."""
        self.play()
        self.now("Norte")
        can = int(re.search(r"actions=(\d+)", sh("dumpsys media_session").split(f"package={APP}", 1)[1])[1])
        self.assertEqual(can & (2 | 16 | 32 | 256 | 512), 2 | 16 | 32 | 256 | 512)  # pausa, anterior, siguiente, ir a
        for what, bits in {"repetir": 1 << 18, "aleatorio": 1 << 19 | 1 << 21, "velocidad": 1 << 22}.items():
            self.assertFalse(can & bits, what)

    def test_21_a_finger_sorts_a_list(self):
        name = "Orden %d" % time.time()
        self.new_list(name)
        self.open_list(name)
        self.page.js("document.querySelector('#pli').scrollIntoView({block:'center'})")
        time.sleep(1)
        order = "[...document.querySelectorAll('#pli .plt span')].map(e=>e.textContent)"
        self.assertEqual(self.page.js(order), ["Norte", "Sur", "Este", "Oeste"])
        top = int(re.search(r"WebView\{.* 0,(\d+)-", sh(f"dumpsys activity {APP}"))[1])  # la página empieza debajo de la hora
        def at(i, down=0.5):
            x, y = self.page.js(f"(r=>[r.x+15,r.y+r.height*{down}])(document.querySelectorAll('#pli li')[{i}].getBoundingClientRect())")
            dpr = self.page.js("devicePixelRatio")
            return f"{x * dpr:.0f} {y * dpr + top:.0f}"
        a, b, c, d = at(0), at(1), at(2, 0.7), at(2, 0.8)
        sh(f"input motionevent DOWN {a}; sleep 1; for p in '{b}' '{c}' '{d}'; do input motionevent MOVE $p; sleep .2; done; input motionevent UP {d}")
        self.page.wait(f"{order}.join()==='Sur,Este,Norte,Oeste'")
        self.page.wait(f"fetch('/api/playlists').then(r=>r.json()).then(l=>l.find(x=>x.name==={json.dumps(name)}).items[2].includes('norte'))")
        # y si se suelta en cuanto se toca otro renglón: ahí el WebView no alcanza a avisar más que una vez
        a, d = at(0), at(3, 0.8)
        sh(f"input motionevent DOWN {a}; sleep 1; input motionevent MOVE {at(1)}; sleep .3; input motionevent MOVE {d}; input motionevent UP {d}")
        self.page.wait(f"{order}.join()==='Este,Norte,Oeste,Sur'")

    def test_22_letter_size_changes_at_once(self):
        """El tamaño de letra de Android vale también aquí, y sin tener que cerrar la app."""
        wide = "document.querySelector('#view button').getBoundingClientRect().width"
        before = self.page.js(wide)
        try:
            sh("settings put system font_scale 1.3")
            self.page.wait(f"{wide}>{before}*1.1")
        finally:
            sh("settings put system font_scale 1.0")
        self.page.wait(f"{wide}==={before}")

    def test_23_lyrics_next_to_the_song(self):
        """El permiso de música alcanza también para los .lrc que están junto a las pistas."""
        got = self.page.js("""fetch('/api/library').then(r=>r.json()).then(l=>l.albums.find(a=>a.title==='Verano').tracks[0].id)
            .then(id=>fetch('/api/lyrics/'+id)).then(r=>r.json())""")
        self.assertEqual((got["source"], got["plain"]), ("lrc", "uno\ndos"))

    def test_24_lists_already_on_the_phone(self):
        """Un .m3u8 que llega al teléfono aparece solo, sigue a su archivo y no se puede tocar hasta hacerle una copia."""
        here = f"{MUSIC}/Listas/Del teléfono.m3u8"
        lists = "[...document.querySelectorAll('.crate[data-pl]')].filter(e=>e.textContent.includes('Del teléfono')).map(e=>e.querySelector('.cmeta').textContent.split(' · ')[0])"
        rows = ["#EXTM3U", "../Los Faros/Faro largo/2 Sur.flac", "../Los Faros/Faro largo/1 Norte.flac", "../Nadie/Nada/1 No está.flac"]
        def send(text):
            with tempfile.NamedTemporaryFile("w", suffix=".m3u8", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                adb("push", f.name, here, check=True)
            sh(f"content call --uri content://media --method scan_file --arg '{here}'")  # como cuando llega un solo archivo
        self.page.tap('#view [data-v="lists"]')
        self.page.js("document.querySelector('#lists [data-back]')?.click()")
        sh(f"mkdir -p {MUSIC}/Listas")
        try:
            send("\n".join(rows[:2]))
            self.page.wait(f"{lists}.join()==='1 pista'")
            send("\n".join(rows))
            self.page.wait(f"{lists}.join()==='2 pistas'")
            self.page.js("[...document.querySelectorAll('.crate[data-pl]')].find(e=>e.textContent.includes('Del teléfono')).click()")
            self.page.tap('#lists [data-act="play"]')
            self.now("Sur")
            sh(f"am force-stop {APP}")
            self.launch()
            self.page.wait("document.querySelector('#bTitle').textContent==='Sur'")
            self.page.tap("#bCover")
            self.page.wait("document.querySelector('#rTlh').textContent==='Lista · Del teléfono'")  # la cola todavía sabe de dónde salió
        finally:
            sh(f"rm -rf {MUSIC}/Listas")
            self.scan_media()
        self.page.tap("#rClose")
        self.page.tap('#view [data-v="lists"]')
        self.page.wait(f"{lists}.length===0")

    def test_25_a_huge_file_that_is_not_a_list(self):
        """En el selector es fácil tocar un video: se rechaza sin leerlo entero, que no cabe en la memoria."""
        f = "/storage/emulated/0/Download/Video enorme.mp4"
        # con 2 GB o más se cae el servicio de archivos del Android 11 de redroid, que hace la memoria compartida de otro modo
        sh(f"mkdir -p /storage/emulated/0/Download; truncate -s 1900M '{f}'; content call --uri content://media --method scan_file --arg '{f}'")
        try:
            self.page.tap('#view [data-v="lists"]')
            self.page.js("document.querySelector('#lists [data-back]')?.click()")
            self.page.tap("#impF button")
            pick("Video enorme.mp4")
            self.page.wait("document.querySelector('#toast').textContent.includes('Solo puedo importar')")
        finally:
            sh(f"rm -f '{f}'")

    def test_26_folding_the_phone(self):
        """Al doblarlo cambian el tamaño y la densidad de la pantalla: la página se acomoda, sin volver a empezar."""
        size = "[innerWidth,devicePixelRatio,window.same].join()"
        before = self.page.js(f"window.same=1;{size}")
        try:
            sh("wm size 1048x948; wm density 340")
            self.page.wait(f"{size}==='494,2.125,1'")
        finally:
            sh("wm size reset; wm density reset")
        self.page.wait(f"{size}==={json.dumps(before)}")

    def settle(self):
        """Android cambia el tamaño de la ventana en varios pasos: espera al último."""
        self.page.js("new Promise(r=>{let t=setTimeout(r,500);addEventListener('resize',()=>{clearTimeout(t);t=setTimeout(r,500)})})")

    def bend(self, *how):
        """Dobla el celular. Sin nada, lo deja como siempre."""
        if how and not sh("cmd overlay lookup android android:array/config_device_state_postures"):
            self.skipTest("este Android no sabe en qué postura está, y no avisa de ningún doblez")
        kind, area, state = how or (0, 0, 0)
        sh(f"settings put global display_features '{kind}-[{area}]-{state}'" if how else "settings delete global display_features")

    def box(self, sel):
        return self.page.js(f"(r=>[r.left,r.top,r.right,r.bottom])(document.querySelector({json.dumps(sel)}).getBoundingClientRect())")

    def test_34_half_folded_like_a_laptop(self):
        """Android dice por dónde se dobla: lo que se ve queda arriba del doblez y lo que se toca, abajo. La música ni se entera."""
        self.play()
        self.now("Norte")
        self.page.tap("#rClose")
        big = "document.body.classList.contains('big')"
        try:
            self.bend("fold", "0,1260,1080,1260", "half-opened")
            self.page.wait(big)
            line = (1260 - bar("statusBars")) / self.page.js("devicePixelRatio")
            self.assertLessEqual(self.box("#bCover")[3], line)
            self.assertGreater(self.box("#bCover")[3], line * .6)
            self.assertGreaterEqual(self.box("#bTitle")[1], line)
            self.page.tap("#bLyr")
            self.page.wait("!document.querySelector('#lyr').hidden")
            self.assertAlmostEqual(self.box("#lyr")[3], line, delta=1)
            self.page.tap("#bPlay")
            self.now("Norte", playing=False)
            self.page.tap("#bPlay")
            self.now("Norte")
            self.page.tap("#bLyr")
            self.bend("fold", "0,1260,1080,1260", "flat")
            self.page.wait(f"!{big}")
        finally:
            self.bend()
        self.now("Norte")

    def test_35_open_like_a_book(self):
        """El disco de un lado del doblez y las pistas del otro. Con una bisagra que tapa, nada queda debajo."""
        self.page.js("window.same=1")
        self.play()
        self.now("Norte")
        try:
            sh("wm size 1812x2176")
            self.bend("fold", "906,0,906,2176", "half-opened")
            self.page.wait("innerWidth>600&&document.documentElement.dataset.fold==='v'")
            line = 906 / self.page.js("devicePixelRatio")
            self.assertAlmostEqual(self.box(".stage")[2], line, delta=1)
            self.assertAlmostEqual(self.box(".notes")[0], line, delta=1)
            self.bend("hinge", "870,0,942,2176", "flat")
            self.page.wait("document.documentElement.dataset.hinge==='1'")
            self.assertAlmostEqual(self.box(".stage")[2], 870 / 2.625, delta=1)
            self.assertAlmostEqual(self.box(".notes")[0], 942 / 2.625, delta=1)
            self.assertGreaterEqual(self.box("#bCover")[0], 942 / 2.625)
        finally:
            self.bend()
            sh("wm size reset")
        self.page.wait("innerWidth<600&&!document.documentElement.dataset.fold")
        self.assertEqual(self.page.js("window.same"), 1)
        self.now("Norte")

    def test_36_folders_that_count(self):
        """Apagar una carpeta quita sus discos y nada más: lo que suena sigue, y al prenderla todo vuelve como estaba."""
        ids = "[...document.querySelectorAll('.spine[data-id]')].map(e=>e.dataset.id).sort().join()"
        rows = "Object.fromEntries([...document.querySelectorAll('#tree li>div')].map(e=>[e.querySelector('input').dataset.dir.split('/0/')[1],[e.querySelector('input').checked,e.querySelector('small').textContent]]))"
        every, left = self.page.js(ids), len(self.want["albums"]) - 3
        n = sum(len(a["tracks"]) for a in self.want["albums"])
        self.play()
        self.now("Norte")
        self.page.tap("#rClose")
        self.page.tap("#setBtn")
        self.page.tap('#tree [data-in$="/Music"]')
        self.page.wait("!!document.querySelector('#tree [data-dir$=\"/Los Faros\"]')")
        self.assertEqual(self.page.js(rows)["Music"], [True, f"{n} canciones"])
        try:
            self.page.tap('#tree [data-dir$="/Los Faros"]+span')
            self.page.wait(f"{ids}.split(',').length==={left}")
            self.page.wait(f"{rows}['Music/Los Faros'][0]===false")
            self.assertEqual(self.page.js(rows)["Music/Los Faros"], [False, "11 canciones"])
            self.assertEqual(self.page.js(rows)["Music"], [True, f"{n - 11} de {n} canciones"])
            self.now("Norte")
            self.page.tap("#bNext")
            self.now("Sur")
            sh(f"am force-stop {APP}")
            self.launch()
            self.page.wait(f"{ids}.split(',').length==={left}", 30)
            self.page.tap("#setBtn")
            self.page.tap('#tree [data-in$="/Music"]')
        finally:
            self.page.js("SurcoNative.postMessage(JSON.stringify({op:'post',n:1e6,path:'/api/folders',body:{path:document.querySelector('#tree input').dataset.dir,on:true}}))")
        self.page.wait(f"{ids}==={json.dumps(every)}")
        self.page.wait(f"{rows}['Music/Los Faros'][0]")
        self.page.tap('#view [data-v="shelf"]')
        self.play()
        self.now("Norte")

    def test_37_the_image_of_the_folder(self):
        """Un disco sin portada adentro usa la imagen de su carpeta, aunque la app solo tenga permiso de leer música."""
        d = os.path.join(self.d, "Con imagen")
        os.makedirs(d)
        for i in (1, 2):
            sample("mp3", d, name=f"{i} Azul", title=f"Azul {i}", artist="Nadie", album="Con imagen", track=str(i), seconds=20)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x2040c0:s=900x900", "-frames:v", "1", os.path.join(d, "Cover.jpg")], check=True)
        disc = '.spine[aria-label^="Con imagen"]'
        self.addCleanup(lambda: (sh(f"rm -rf '{MUSIC}/Con imagen'"), self.scan_media(), self.page.wait(f"!document.querySelector('{disc}')", 20)))
        adb("push", d, MUSIC, check=True)
        self.scan_media()
        album = lambda title, what: f"fetch('/api/library').then(r=>r.json()).then(d=>d.albums.find(a=>a.title==='{title}')?.{what})"
        self.page.wait(album("Con imagen", "cover"), 25)
        blue = """(async()=>{const i=new Image;i.src='/cover/'+await ID;await i.decode();const c=document.createElement('canvas');c.width=c.height=8;
            const x=c.getContext('2d');x.drawImage(i,0,0,8,8);const [r,g,b]=x.getImageData(4,4,1,1).data;return[i.naturalWidth,b>150&&r<80&&g<110]})()""".replace("ID", album("Con imagen", "id"))
        size, right = self.page.js(blue)
        self.assertTrue(right)
        self.assertEqual(size, 800)
        self.assertFalse(self.page.js(album("Verano", "cover")))  # en su carpeta no hay ninguna
        self.page.wait(album("Con imagen", "color"), 20)  # y de ahí sale el color del lomo
        self.play("Con imagen")
        self.now("Azul 1")
        self.page.tap("#rClose")

    def test_38_apple_lossless(self):
        """ALAC: Android no trae con qué leerlo, y Surco sí. Que cada muestra salga igual lo comprueban AlacTest.kt y la salida exacta (Usb)."""
        d = os.path.join(self.d, "De Apple")
        os.makedirs(d)
        titles = ("Larga", "Rota", "Cuatro canales", "Ocho canales", "Final")
        for i, (title, layout) in enumerate(zip(titles, ("stereo", "stereo", "4.0", "7.1(wide)", "mono")), 1):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=300:sample_rate=96000:duration={60 if i == 1 else 3}", "-af", f"aformat=channel_layouts={layout}",
                            "-c:a", "alac", "-sample_fmt", "s32p", "-movflags", "+faststart", "-metadata", f"title={title}", "-metadata", "artist=Nadie", "-metadata", "album=De Apple",
                            "-metadata", f"track={i}", f"{d}/{i}.m4a"], check=True)
        with open(f"{d}/2.m4a", "r+b") as f:
            b = f.read()
            at = b.index(b"mdat") + 4
            f.seek(at)
            f.write(random.Random(1).randbytes(len(b) - at))
        adb("push", d, MUSIC, check=True)
        self.addCleanup(lambda: (sh(f"rm -rf '{MUSIC}/De Apple'"), self.scan_media(), self.page.wait("!" + self.has("De Apple"), 20)))
        self.scan_media()
        self.page.wait(self.has("De Apple"), 20)
        self.play("De Apple")
        self.now("Larga")
        self.assertIn("ALAC · 24 bit · 96 kHz", self.page.text("#rChips"))
        self.seek(500)
        until("la mitad", lambda: 30 <= self.clock() <= 34)
        self.seek(100)
        until("el principio", lambda: 6 <= self.clock() <= 10)
        self.seek(970)
        self.page.wait("document.querySelector('#toast').textContent.includes('No pude reproducir «Rota»')")
        for title in titles[2:]:
            self.now(title)
        self.sounds("Final", playing=False)

    def test_41_android_restarts_its_file_service(self):
        """Pasa cuando le falta memoria y al encender el teléfono: mientras vuelve no sabe qué música hay. La app espera, sin cerrarse ni perder nada."""
        self.new_list("Para siempre")
        for _ in range(5):
            sh(f"am force-stop {APP}; su 0 pkill -9 -f 'providers[.]media[.]module'")  # se lleva también a esta consola
            sh(f"am start -n {APP}/surco.app.MainActivity")
            self.again("fetch('/api/playlists').then(r=>r.json()).then(l=>l.some(x=>x.name==='Para siempre'))")
            self.page.wait(f"document.querySelectorAll('.spine[data-id]').length==={len(self.want['albums'])}", 30)
            self.assertEqual(sh(f"logcat -d -b crash | grep 'Process: {APP}'"), "")
        self.page.wait("fetch('/api/status').then(r=>r.json()).then(s=>!s.scanning&&!s.error)", 30)  # cuando Android vuelve, se escanea otra vez solo

    def test_42_a_file_that_does_not_open(self):
        """El selector lo enseña, pero ya no está, o es de la nube y no hay internet. El texto de Android sería «open failed: ENOENT»."""
        name = "Ya no está.m3u8"
        sh(f"mkdir -p /storage/emulated/0/Download; echo '#EXTM3U' > '/storage/emulated/0/Download/{name}'; "
           f"content call --uri content://media --method scan_file --arg '/storage/emulated/0/Download/{name}'")
        try:
            self.page.tap('#view [data-v="lists"]')
            self.page.js("document.querySelector('#lists [data-back]')?.click()")
            self.page.tap("#impF button")
            until("el archivo en el selector", lambda: name in windows())
            sh(f"su 0 rm '/data/media/0/Download/{name}'")  # por debajo, para que Android no se entere
            pick(name)
            self.page.wait("document.querySelector('#toast').textContent==='No pude abrir el archivo.'")
        finally:
            self.scan_media()

    def test_43_android_empties_the_cache(self):
        """Lo hace cuando falta espacio, o si el usuario lo pide en los ajustes, y sin cerrar la app. Las portadas se vuelven a hacer."""
        cover = "fetch('/api/library').then(r=>r.json()).then(d=>fetch('/cover/'+d.albums.find(a=>a.title==='Marea alta'&&a.cover).id+'?'+Math.random())).then(r=>r.status)"
        pid = sh(f"pidof {APP}")
        self.assertEqual(self.page.js(cover), 200)
        sh(f"su 0 rm -rf /data/data/{APP}/cache/portadas")
        self.play("Marea alta")  # la pide la notificación
        self.now("Uno")
        until("la portada otra vez", lambda: sh(f"su 0 ls /data/data/{APP}/cache/portadas").endswith(".jpg"))
        self.assertEqual(self.page.js(cover), 200)
        self.assertEqual(sh(f"pidof {APP}"), pid)

    def test_40_licenses(self):
        self.page.tap("#setBtn")
        self.page.js("document.querySelector('#appLic summary').click()")
        self.page.wait("['Apple Inc.','Media3','TERMS AND CONDITIONS','The Archivo Project','The Courier Prime Project'].every(x=>document.querySelector('#appLic pre').textContent.includes(x))")

    def test_29_speaks_the_language_of_the_phone(self):
        """Si no está en español, todo sale en inglés, también los nombres que Surco inventa. Cambiarlo no toca la música."""
        self.play()
        self.now("Norte")
        pid = sh(f"pidof {APP}")
        names = lambda: {x for a in self.page.js("fetch('/api/library').then(r=>r.json())")["albums"] for x in (a["artist"], a["genre"])}
        self.assertLess({"Varios artistas", "Sin clasificar"}, names())
        try:
            self.speak("fr-FR")
            self.lang("en")
            self.sounds("Norte")
            until("los nombres en inglés", lambda: {"Various artists", "Uncategorized"} < names())
            self.page.tap("#setBtn")
            self.page.wait("document.querySelector('#evenSay').textContent.length>20")
            mine = {x for a in self.want["albums"] for t in a["tracks"] for x in (a["title"], a["artist"], a["genre"], t["title"], t["artist"])}
            self.assertEqual([x for x in self.page.js(READ) if SPANISH.search(x) and not any(m in x for m in mine if m)], [])
        finally:
            self.speak("es-MX")
        self.lang("es")
        until("los nombres en español", lambda: {"Varios artistas", "Sin clasificar"} < names())
        self.assertEqual(sh(f"pidof {APP}"), pid)
        self.now("Norte")

    def test_30_in_step_with_the_computer(self):
        """El Surco de este proceso hace de computadora: las listas, los favoritos y las reproducciones quedan iguales en los dos lados."""
        name = lambda ps: {p["name"]: [k.rsplit("|", 1)[1] for k in p["items"]] for p in ps if not p.get("auto")}
        ours = lambda: self.page.js("fetch('/api/playlists').then(r=>r.json())")
        pc, phone = lambda: name(surco.pl_all()), lambda: name(ours())
        plays = lambda: {t: x["plays"] for t, x in self.tracks().items() if x["plays"]}
        say, song = "document.querySelector('#pcSay').textContent", {t["title"]: t["pk"] for a in self.want["albums"] for t in a["tracks"]}
        home = here()
        with socket.socket() as s:
            s.bind(("0.0.0.0", 0))
            port = s.getsockname()[1]
        password = surco.sub_post("config", {"enabled": True, "port": port})["password"]
        self.addCleanup(surco.sub_post, "config", {"enabled": False})
        there = surco.pl_create("De la computadora", [song["Norte"], song["Este"]])["id"]
        surco.fav_set([song["Oeste"]], True)
        for _ in range(3):
            surco.count_play(song["Norte"])
        self.new_list("Del teléfono")
        before = plays()

        def connect(key):
            self.page.js(f"{{const f=document.querySelector('#pcForm');f.url.value='{home}:{port}';f.key.value={json.dumps(key)}}}")
            self.page.tap("#pcForm button")
        self.page.js("document.querySelector('#rClose').click()")
        self.page.tap("#setBtn")
        self.switch("#pcOn", True)
        self.page.wait("document.querySelector('#pcForm').checkVisibility()")
        connect("no es esta")
        self.page.wait(f"{say}==='La contraseña no es la que dice tu computadora.'")
        connect(password)
        self.page.wait("document.querySelector('#toast').textContent.startsWith('Listo:')", 20)
        self.assertEqual(phone(), pc())
        self.assertLessEqual({"Del teléfono", "De la computadora", "Favoritos"}, phone().keys())
        self.assertEqual(plays(), {**before, "Norte": before.get("Norte", 0) + 3})
        self.assertEqual(plays(), {t["title"]: t["plays"] for a in json.loads(surco.build_library()["json"])["albums"] for t in a["tracks"] if t["plays"]})
        self.assertEqual([p["items"] for p in ours()[:1]], [surco.pl_top()["items"]])  # «Más escuchadas» se arma igual en los dos
        # la contraseña no sale de la app, y la página no puede salir a la red
        self.assertNotIn(password, self.page.js("fetch('/api/sync').then(r=>r.text())"))
        self.assertEqual(self.page.js(f"fetch('http://{home}:{port}/',{{mode:'no-cors'}}).then(()=>'salió',()=>'no')"), "no")
        # lo que cambia allá llega con el botón, y la vista abierta se pone al día
        surco.pl_action(there, "add", {"keys": [song["Sur"]]})
        self.page.tap("#pcNow")
        until("la canción nueva", lambda: phone()["De la computadora"] == ["norte", "este", "sur"])
        self.page.tap('#view [data-v="lists"]')
        self.page.wait("[...document.querySelectorAll('.crate')].some(b=>/De la computadora.*3 pistas/s.test(b.textContent))")
        # lo que cambia aquí se manda solo
        mine = next(p["id"] for p in self.page.js("fetch('/api/playlists').then(r=>r.json())") if p["name"] == "Del teléfono")
        self.page.js(f"SurcoNative.postMessage(JSON.stringify({{op:'post',n:1e6,path:'/api/playlists/{mine}/remove',body:{{positions:[0]}}}}))")
        until("la computadora", lambda: pc()["Del teléfono"] == ["sur", "este", "oeste"], 25)
        # la computadora se apaga y vuelve; mientras tanto se cerró la app
        surco.sub_post("config", {"enabled": False})
        self.page.tap("#setBtn")
        self.page.tap("#pcNow")
        self.page.wait(f"{say}.startsWith('No encontré tu computadora.')")
        surco.sub_post("config", {"enabled": True})
        surco.pl_action(there, "delete", {})
        sh(f"am force-stop {APP}")
        self.launch()
        until("que se quite la que borraron allá", lambda: "De la computadora" not in phone())
        self.assertEqual(phone(), pc())
        self.page.tap("#setBtn")
        self.page.wait("document.querySelector('#pcOn').checked")  # acaba de abrirse: el estado llega un momento después
        self.switch("#pcOn", False)
        self.page.wait("!document.querySelector('#pcBody').checkVisibility()")

    def test_32_listenbrainz(self):
        """Contra un ListenBrainz de mentiras: qué se manda, cuándo, y qué pasa sin conexión."""
        site = Brainz()
        port, say = site.server_address[1], "document.querySelector('#lbSay').textContent"
        listens = lambda s: [x for kind, some, *_ in s.got if kind != "playing_now" for x in some]
        now = lambda s: [some[0][0] for kind, some, *_ in s.got if kind == "playing_now"]
        self.page.js(f"SurcoNative.postMessage(JSON.stringify({{op:'post',n:1e6,path:'/api/listenbrainz/config',body:{{token:'bueno',url:'http://{here()}:{port}'}}}}))")
        try:
            self.page.tap("#setBtn")
            self.page.wait(f"{say}==='Conectado como ana.'")
            self.page.tap("#setBtn")
            self.disc("Faro largo")
            self.track(0)
            self.now("Norte")
            until("«Norte» en «escuchando ahora»", lambda: now(site) == ["Norte"])
            self.seek(970)  # brincarla no es oírla
            self.now("Sur")
            self.assertEqual(listens(site), [])
            start = time.time()
            self.track(2)  # dura 4 s: cuenta a los 2
            self.now("Este")
            key("SLEEP")
            until("«Este»", lambda: [x[0] for x in listens(site)] == ["Este"])
            self.assertAlmostEqual(listens(site)[0][1], start, delta=3)
            until("«Oeste», con la pantalla apagada", lambda: [x[0] for x in listens(site)] == ["Este", "Oeste"])
            self.assertEqual([x for x in now(site) if x != "Sur"], ["Norte", "Este", "Oeste"])  # «Sur» sonó un instante
            head = site.got[-1][2]
            self.assertEqual((head["Authorization"], head["Content-Type"]), ("Token bueno", "application/json"))
            self.assertRegex(head["User-Agent"], r"^Surco/\d\S* \( https://github\.com/\S+ \)$")
            # sin conexión se guardan, y se van al volver a abrir la app
            site.stop()
            key("WAKEUP")
            sh("wm dismiss-keyguard")
            start = time.time()
            self.track(2)
            self.now("Oeste", timeout=15)
            self.now("Oeste", playing=False, timeout=15)
            self.page.js("document.querySelector('#rClose').click()")
            self.page.tap("#setBtn")
            self.page.wait(f"{say}==='Conectado como ana. No pude conectarme a ListenBrainz. 2 canciones esperan a que se puedan mandar.'")
            site = Brainz(port)
            key("HOME")
            time.sleep(1)
            self.launch()
            until("las que esperaban", lambda: [x[0] for x in listens(site)] == ["Este", "Oeste"])
            self.assertEqual([kind for kind, *_ in site.got], ["import"])
            self.assertAlmostEqual(listens(site)[0][1], start, delta=3)
            self.assertAlmostEqual(listens(site)[1][1] - listens(site)[0][1], 4, delta=1.1)
            self.page.wait(f"{say}==='Conectado como ana.'")
            self.assertNotIn("bueno", self.page.js("fetch('/api/listenbrainz').then(r=>r.text())"))
        finally:
            key("WAKEUP")
            sh("wm dismiss-keyguard")
            self.page.js("document.querySelector('#rClose').click();if(document.querySelector('#settings').checkVisibility())document.querySelector('#setBtn').click()")
            self.page.tap("#setBtn")
            self.switch("#lbOn", False)
            self.page.wait("!document.querySelector('#lbBody').checkVisibility()")
            site.stop()

    def test_31_the_link_of_the_code(self):
        """El botón de la página que abre el código QR trae los datos. Conectarse lo decide el usuario."""
        for closed in (False, True):
            if closed:
                sh(f"am force-stop {APP}")
            sh(f"am start -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d 'surco://192.168.1.{closed:d}:4533/#ab%20c' {APP}")
            self.attach()
            self.page.wait("document.querySelector('#pcForm').checkVisibility()")
            self.assertEqual(self.page.js("['url','key'].map(n=>document.querySelector('#pcForm').elements[n].value)"), [f"192.168.1.{closed:d}:4533", "ab c"])
        time.sleep(1)
        got = self.page.js("fetch('/api/sync').then(r=>r.json())")
        self.assertFalse(got["enabled"])
        self.assertNotIn("192.168.1.", got["url"])

    def test_33_a_full_phone(self):
        """Sin nada de espacio, SQLite no guarda y a veces ni abre: hay que decirlo, no cerrarse. Lo que suena sigue."""
        if "redroid" not in sh("getprop ro.product.model"):
            self.skipTest("llena la memoria: solo en el celular virtual")
        said = "Ya no hay espacio"
        self.play("Faro largo")
        self.addCleanup(sh, "rm -f /data/local/tmp/lleno*")
        for i in range(4):  # al verse sin espacio, Android tira lo que no necesita: hay que insistir
            sh(f"fallocate -l {int(sh('df -k /data/local/tmp | tail -1').split()[3]) * 1024} /data/local/tmp/lleno{i}")
        made, why = self.page.js("""(async()=>{const made=[];
          for(let n=9001;n<9010;n++){ // las primeras todavía caben en lo que la base ya tenía apartado
            const d=await new Promise(r=>{SurcoNative.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.n===n)r(m.data)});
              SurcoNative.postMessage(JSON.stringify({op:'post',n,path:'/api/playlists',body:{name:'Grande '+n,keys:Array.from({length:5000},(_,i)=>(i+'|').padEnd(600,'x'))}}))});
            if(d.error)return[made,d.error];made.push(d.playlist.name)}
          return[made,'']})()""")
        self.assertIn(said, why)
        self.sounds("Norte")
        sh(f"rm -f /data/local/tmp/lleno*; am force-stop {APP}")
        self.launch()
        self.page.wait(self.has("Faro largo"), 20)
        self.assertEqual(self.page.js("fetch('/api/playlists').then(r=>r.json()).then(p=>p.filter(x=>x.name.startsWith('Grande ')).map(x=>[x.name,x.items.length]))"),
                         [[n, 5000] for n in made])  # enteras o nada
        # que ni siquiera abra depende de en qué momento libera algo Android: se provoca quitándole la carpeta
        base = f"/data/data/{APP}/databases"
        self.addCleanup(sh, f"su 0 chmod 771 {base}")
        sh(f"am force-stop {APP}; su 0 chmod 0 {base}; am start -n {APP}/surco.app.MainActivity")
        until("que lo diga", lambda: said in sh("dumpsys notification | grep -A3 'Toast Queue'"))
        sh(f"su 0 chmod 771 {base}")
        time.sleep(1)
        self.launch()
        self.page.wait(self.has("Faro largo"), 20)

    def test_28_sleeping_when_the_song_ends(self):
        self.disc("Faro largo")
        for blend in (False, True):
            self.switch("#blendOn", blend)
            self.track(2)  # dura 4 s
            self.now("Este")
            self.page.js("SurcoNative.postMessage(JSON.stringify({op:'dormir',fin:true}))")
            self.page.wait("document.querySelector('#sleepSay').textContent.includes('al terminar esta canción')")
            self.now("Este", playing=False, timeout=8)
            self.assertAlmostEqual(session()[2], 4, delta=0.3)  # completa
            self.page.wait("!document.querySelector('#sleepSay').textContent.includes('al terminar')")
            self.page.tap("#bPlay")  # y sigue con la que iba
            self.now("Oeste")
        self.switch("#blendOn", False)

    def test_27_the_next_one_is_damaged(self):
        """Media3 abre la siguiente antes de que acabe la que suena, y si no puede, se detiene. La que suena no tiene la culpa ni debe cortarse."""
        folder = os.path.join(self.d, "medio roto")
        os.makedirs(folder)
        for i, t in enumerate(("Primera", "Dañada", "Tercera"), 1):
            sample("flac", folder, name=f"{i} {t}", seconds=8, title=t, artist="Roto", album="Medio roto", track=str(i))
        with open(os.path.join(folder, "2 Dañada.flac"), "r+b") as f:
            f.write(b"nada")  # la biblioteca ya la conoce; se daña después
        sh(f"mkdir -p '{MUSIC}/Medio roto'")
        adb("push", folder + "/.", f"{MUSIC}/Medio roto", check=True)
        self.scan_media()
        try:
            self.page.wait(self.has("Medio roto"), 20)
            self.disc("Medio roto")
            for blend in (False, True):  # para mezclarla se guarda el final de la que suena, y nadie viene por él
                self.switch("#blendOn", blend)
                self.track(0)
                self.now("Primera")
                start = time.time()
                self.now("Tercera", timeout=15)
                self.assertGreater(time.time() - start, 7)
                self.assertIn("No pude reproducir «Dañada»", self.page.text("#toast"))
            got = self.tracks()
            self.assertEqual([got[t]["plays"] for t in ("Primera", "Dañada", "Tercera")], [2, 0, 0])
        finally:
            self.switch("#blendOn", False)
            sh(f"rm -rf '{MUSIC}/Medio roto'")
            self.scan_media()
            self.page.wait("!" + self.has("Medio roto"), 20)


@unittest.skipUnless(CONNECTED and os.path.exists(CAR), "hace falta un celular conectado por adb y construir android/coche")
class Outside(Base):
    """La pantalla de afuera de un teléfono que se dobla, que llega hasta las cámaras. Se omite si el celular no es así."""
    BIG = "document.body.classList.contains('big')"

    @classmethod
    def setUpClass(cls):
        size = re.search(r"Physical size: (\d+)x(\d+)", sh("wm size"))
        cut = re.search(r"Bounds=\[.*Rect\((\d+), (\d+) - (\d+), (\d+)\)\]", sh("dumpsys window displays | grep mDisplayCutout="))
        cls.w, cls.h = int(size[1]), int(size[2])
        cls.cut = [int(x) for x in cut.groups()] if cut else [0] * 4
        if max(cls.w, cls.h) > 1300 or not cls.cut[2]:
            raise unittest.SkipTest("hace falta un celular con la pantalla chica y las cámaras en una esquina de abajo")
        cls.free = not bar("navigationBars")  # si Android no pone ahí su barra de abajo, la franja junto a las cámaras es de la app
        super().setUpClass()

    def player(self):
        """El reproductor a pantalla completa. Se abre solo, salvo si antes alguien lo cerró."""
        self.play()
        self.now("Norte")
        self.page.tap("#rClose")
        if not self.page.js(self.BIG):
            self.page.tap("#bTitle")
        self.page.wait(self.BIG)

    def under(self):
        """Lo que se puede tocar y quedó debajo de las cámaras, o fuera de la pantalla."""
        k, top = self.page.js("devicePixelRatio"), bar("statusBars")
        x, y, X, Y = self.cut
        return self.page.js(f"""[...document.querySelectorAll('button,input')].filter(e=>e.checkVisibility({{visibilityProperty:true}})&&!e.closest('[inert]')).map(e=>[e.id||e.textContent,e.getBoundingClientRect()])
            .filter(([n,r])=>r.right>{x / k}+.5&&r.left<{X / k}-.5&&r.bottom>{(y - top) / k}+.5&&r.top<{(Y - top) / k}-.5).map(x=>x[0])""")

    def test_01_the_controls_go_next_to_the_cameras(self):
        if not self.free:
            self.skipTest("aquí Android pone su barra junto a las cámaras")
        self.player()
        self.assertEqual(self.page.js("document.documentElement.dataset.cam"), "r tight")
        k, top = self.page.js("devicePixelRatio"), bar("statusBars")
        self.assertAlmostEqual(self.page.js("innerHeight"), (self.h - top) / k, delta=1)  # llega hasta abajo
        middle = "(r=>(r.top+r.bottom)/2)(document.querySelector('#bPlay').getBoundingClientRect())"
        self.assertGreater(self.page.js(middle), (self.cut[1] - top) / k)
        self.assertEqual(self.under(), [])
        self.page.tap("#bNext")
        self.now("Sur")
        self.page.tap("#bSmall")
        self.page.wait(f"!{self.BIG}")
        self.assertGreater(self.page.js(middle), (self.cut[1] - top) / k)
        self.assertEqual(self.under(), [])
        key("BACK")  # ya no hay nada que cerrar
        until("salir de la app", lambda: APP not in front())
        self.launch()
        self.now("Sur")

    def test_02_the_page_ends_where_the_bar_of_android_begins(self):
        """Con la barra de Android en esa franja, de gestos o de botones, la página termina arriba de ella."""
        if self.free:
            self.skipTest("aquí Android no tiene barra de abajo")
        self.player()
        k = self.page.js("devicePixelRatio")
        try:
            for mode, more in ("threebutton", 48), ("gestural", 24):
                sh("cmd overlay enable-exclusive --category com.android.internal.systemui.navbar." + mode)
                until("la barra " + mode, lambda: abs(bar("navigationBars") - (self.h - self.cut[1]) - more * k) < 3)
                for _ in range(2):  # recién encendido, Android puede rehacer la ventana dos veces
                    time.sleep(1)
                    self.again(f"Math.abs(innerHeight-{(self.h - bar('statusBars') - bar('navigationBars')) / k})<1.5&&{self.BIG}")
                self.assertIsNone(self.page.js("document.documentElement.dataset.cam||null"))
                self.assertEqual(self.under(), [])
        finally:
            sh("cmd overlay enable-exclusive --category com.android.internal.systemui.navbar.gestural")

    def test_03_searching(self):
        """Con el teclado abierto se ve lo que se escribe, y al cerrarlo todo vuelve a su lugar."""
        before = self.page.js("innerHeight")
        self.page.tap("#findBtn")
        self.page.tap("#q")
        self.page.wait("document.activeElement.id==='q'")
        sh("input text verano")
        self.page.wait("document.querySelectorAll('.spine[data-id]').length===1")
        self.page.wait(f"innerHeight<{before}")  # el teclado
        self.assertGreater(self.page.js("document.querySelector('#q').getBoundingClientRect().height"), 40)
        self.page.js("{const q=document.querySelector('#q');q.value='';q.dispatchEvent(new Event('input'));q.blur()}")
        key("BACK")
        self.page.wait(f"innerHeight==={before}")
        self.assertEqual(self.page.js("document.documentElement.dataset.cam||''"), "r tight" if self.free else "")

    def test_04_turned(self):
        """De lado o de cabeza, las cámaras quedan en otra orilla: se les deja su franja."""
        self.player()
        try:
            for turn, side in (1, self.h), (3, self.h), (2, self.w):
                rotate(turn)
                wide = (side - (self.h - self.cut[1] if turn % 2 else 0)) / self.page.js("devicePixelRatio")
                self.page.wait(f"Math.abs(innerWidth-{wide})<1.5&&{self.BIG}&&!document.documentElement.dataset.cam")
        finally:
            rotate(0)
        self.page.wait("(document.documentElement.dataset.cam||'')===" + ("'r tight'" if self.free else "''"))


class Car(Base):
    """Lo que ve y puede hacer un coche con Android Auto. Este es android/coche, que habla igual; el de verdad lo pone Google."""
    MANY = 230

    @classmethod
    def make_music(cls):
        super().make_music()
        folder = os.path.join(cls.music, "Alguien", "Largo")
        os.makedirs(folder)
        title = "Una canción con un título de los que no caben en ninguna parte, en vivo en el Auditorio, segunda noche, bis número 000"
        path = sample("flac", folder, name="modelo", seconds=.2, title=title, artist="Alguien", album="Largo")
        with open(path, "rb") as f:
            one = f.read()
        os.remove(path)
        for i in range(1, cls.MANY + 1):
            with open(os.path.join(folder, f"{i:03}.flac"), "wb") as f:
                f.write(one.replace(b"mero 000", b"mero %03d" % i))

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        adb("install", "-r", CAR, check=True)

    @staticmethod
    def trust(on):
        sh(f"cmd notification {'allow' if on else 'disallow'}_listener surco.coche/surco.coche.Oidos")
        until("que Android lo anote", lambda: ("surco.coche" in sh("settings get secure enabled_notification_listeners")) == on)

    def setUp(self):
        super().setUp()
        self.trust(True)

    @staticmethod
    def ask(*todo):
        r = sh(f"am instrument -w -e app {APP} -e haz {shlex.quote(json.dumps(todo))} surco.coche/.Coche")
        got = re.search(r"INSTRUMENTATION_RESULT: r=(.*)", r)
        if not got:
            raise AssertionError(r)
        return json.loads(got[1])

    def car(self, *todo):
        """Se conecta, hace eso en orden, y devuelve lo que le contestaron a cada cosa."""
        entered, *out = self.ask(["entra"], *todo)
        self.assertIsNone(entered)
        return out

    def row(self, id, title):
        rows, = self.car(["abre", id])
        return next(r for r in rows if r["title"] == title)

    def test_01_who_gets_in(self):
        """La biblioteca y las portadas, solo para quien Android considera de confianza."""
        self.trust(False)
        cover = f"content://{APP}.portadas/" + next(a["id"] for a in self.page.js("fetch('/api/library').then(r=>r.json())")["albums"] if a["title"] == "Faro largo")
        out, art = self.ask(["entra"], ["portada", cover])
        self.assertEqual(out, "No me dejó entrar")
        self.assertIn("SecurityException", art)
        self.trust(True)
        root, uses, art = self.car(["raiz"], ["auto"], ["portada", cover])
        self.assertTrue(root["extras"]["android.media.browse.SEARCH_SUPPORTED"])
        self.assertEqual(uses, ["media"])  # sin esto, Android Auto no enseña la app
        self.assertEqual(len(art), 2)

    def test_02_looking_around(self):
        root, = self.car(["raiz"])
        tabs, discs = self.car(["abre", root["id"]], ["abre", "discos"])
        self.assertEqual([(t["title"], t["opens"], t["plays"]) for t in tabs], [(t, True, False) for t in ("Listas", "Discos", "Artistas", "Géneros")])
        style = "android.media.browse.CONTENT_STYLE_BROWSABLE_HINT"
        self.assertEqual([t["extras"].get(style, 1) for t in tabs], [1, 2, 1, 1])  # los discos, por su portada
        lib = self.page.js("fetch('/api/library').then(r=>r.json())")["albums"]
        self.assertEqual(sorted(d["title"] for d in discs), sorted(a["title"] for a in lib))
        faro = next(d for d in discs if d["title"] == "Faro largo")
        songs, art = self.car(["abre", faro["id"]], ["portada", faro["icon"]])
        self.assertEqual((faro["sub"], [(s["title"], s["opens"], s["plays"]) for s in songs]), ("Los Faros", [(t, False, True) for t in ("Norte", "Sur", "Este", "Oeste")]))
        self.assertGreater(min(art), 0)
        self.assertEqual(self.car(["abre", "disco:nada"]), ["No existe"])

    def test_03_choosing_a_song(self):
        """Suena dentro de su disco, y la página enseña la misma cola."""
        self.play("Suelta")
        self.car(["toca", next(s["id"] for s in self.car(["abre", self.row("discos", "Faro largo")["id"]])[0] if s["title"] == "Sur")])
        self.now("Sur")
        self.page.tap("#bPrev")
        self.now("Norte")
        self.page.tap("#rClose")
        self.disc("Faro largo")
        self.page.tap('#rTracks [data-more="3"]')
        self.menu("Reproducir después")
        self.page.tap("#bNext")
        self.now("Oeste")
        self.page.tap("#bNext")
        self.now("Sur")

    def test_04_with_the_app_closed(self):
        """El coche la abre, y al volver al teléfono está todo como en el coche."""
        id = self.row("discos", "Faro largo")["id"]
        song = self.car(["abre", id])[0][1]["id"]
        sh(f"am force-stop {APP}")
        self.car(["toca", song], ["espera", "1500"])
        time.sleep(2)
        self.sounds("Sur")
        self.launch()
        self.now("Sur")
        self.page.tap("#bNext")
        self.now("Este")

    def test_05_by_voice(self):
        faros = {t["title"] for a in self.want["albums"] if a["artist"] == "Los Faros" for t in a["tracks"]}
        self.car(["di", "pon a los faros"], ["espera", "500"])
        until("algo de Los Faros", lambda: (s := session())[0] == "PLAYING" and s[1] in faros)
        self.car(["di", "x", {"android.intent.extra.album": "Faro largo"}], ["espera", "500"])
        self.now("Norte")
        *_, said = self.car(["di", "una canción que no existe"], ["espera", "1500"], ["quejas"])
        self.assertEqual(said, ["No encontré «una canción que no existe» en tu música."])
        self.now("Norte")
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        at = session()[2]
        self.car(["di", ""], ["espera", "500"])  # «pon música»: sigue donde iba
        self.now("Norte")
        self.assertAlmostEqual(session()[2], at, delta=2.5)

    def test_06_asking_the_phone(self):
        """Lo que hace Android cuando se le pide al teléfono, sin coche."""
        self.play("Suelta")
        ask = f"am start -W -a android.media.action.MEDIA_PLAY_FROM_SEARCH -p {APP} --es query "
        sh(ask + "'el disco faro largo'")
        self.now("Norte")
        sh(ask + "'una que no tengo'")
        time.sleep(1)
        self.now("Norte")
        sh(f"am force-stop {APP}")
        sh(ask + "'sur'")
        self.attach()
        self.now("Sur")
        key("HOME")
        self.launch()  # volver a la app no lo pide otra vez
        self.page.tap("#bNext")
        self.now("Este")

    def test_07_searching(self):
        found, song = self.car(["busca", "FARO"], ["busca", "sur"])
        self.assertEqual([(r["extras"]["android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT"], r["title"]) for r in found], [("Artistas", "Los Faros"), ("Discos", "Faro largo")])
        self.car(["toca", song[-1]["id"]])
        self.now("Sur")

    def test_08_a_lot_of_songs(self):
        """Los mensajes entre apps tienen un tope, y Media3 corta sin avisar lo que no quepa."""
        id = self.row("discos", "Largo")["id"]
        parts, = self.car(["abre", id])
        rows = [r for part in self.car(*(["abre", p["id"]] for p in parts)) for r in part]
        self.assertEqual([r["title"][-3:] for r in rows], [f"{i:03}" for i in range(1, self.MANY + 1)])
        self.car(["toca", rows[-1]["id"]], ["espera", "500"])
        self.page.wait(f"document.querySelector('#bTitle').textContent.endsWith('{self.MANY}')")

    def test_11_in_english(self):
        """Las pestañas y la voz, con el teléfono en otro idioma."""
        try:
            self.speak("en-US")
            until("las pestañas en inglés", lambda: [t["title"] for t in self.car(["abre", "surco"])[0]] == ["Playlists", "Albums", "Artists", "Genres"])
            self.car(["di", "play the album faro largo by los faros"], ["espera", "500"])
            self.sounds("Norte")
        finally:
            self.speak("es-MX")
        until("las pestañas en español", lambda: self.car(["abre", "surco"])[0][0]["title"] == "Listas")

    def test_12_the_language_does_not_leave_with_the_window(self):
        """Android olvida el idioma que la app tiene para ella sola en cuanto no le queda una ventana, y le avisa que cambió al del teléfono."""
        if sdk() < 33:
            self.skipTest("antes de Android 13 una app no puede tener su propio idioma")
        self.assertNotIn("es", sh("settings get system system_locales; getprop persist.sys.locale; getprop ro.product.locale"))
        self.play("Faro largo")
        self.now("Norte")
        self.remove()
        time.sleep(2)
        self.sounds("Norte")
        self.assertEqual([t["title"] for t in self.car(["abre", "surco"])[0]], ["Listas", "Discos", "Artistas", "Géneros"])

    def test_10_new_music_while_in_the_car(self):
        got = []
        car = threading.Thread(target=lambda: got.extend(self.car(["cambia", "discos"])[0]))
        car.start()
        time.sleep(2)
        sample("flac", self.d, name="nueva", title="Nueva", artist="Alguien", album="Recién llegado")
        self.addCleanup(lambda: (sh(f"rm -rf {MUSIC}/Nuevo"), self.scan_media(), self.page.wait(f"document.querySelectorAll('.spine[data-id]').length==={len(self.want['albums'])}", 20)))
        adb("push", os.path.join(self.d, "nueva.flac"), f"{MUSIC}/Nuevo/nueva.flac", check=True)
        self.scan_media()
        car.join()
        self.assertIn("Recién llegado", [r["title"] for r in got])

    def test_09_closed_while_in_the_car(self):
        """Quitarla de las recientes en pausa no debe dejar al coche con una app que Android calla a los pocos segundos."""
        id = self.car(["abre", self.row("discos", "Faro largo")["id"]])[0][0]["id"]
        self.disc("Faro largo")
        self.track(1)
        self.page.tap("#bPlay")
        self.now("Sur", playing=False)
        car = threading.Thread(target=self.car, args=(["espera", "4000"], ["toca", id], ["espera", "3000"]))
        car.start()
        time.sleep(2)
        self.remove()
        self.sounds("Norte")
        self.assertIn("isForeground=true", sh(f"dumpsys activity services {APP}/surco.app.PlayerService"))
        car.join()
        time.sleep(3)
        self.sounds("Norte")


DAC, HEARD = "/data/local/tmp/conectar.jar", "/data/local/tmp/dac"


@unittest.skipUnless(CONNECTED and os.path.exists(HOME), "hacen falta un celular conectado por adb y android/inicio construida")
class Home(Base):
    """El widget, en una pantalla de inicio de mentiras."""
    USUAL = 345, 200  # cuatro por dos

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        adb("install", "-r", HOME, check=True)
        sh("appwidget grantbind --package surco.inicio --user 0")

    def setUp(self):
        super().setUp()
        self.page.js("{const b=document.querySelector('#bPlay');if(b.getAttribute('aria-label')==='Pausar')b.click()}")

    def put(self, *sizes, kind="Widget", quiet=False):
        """Pone widgets de estos tamaños, en dp. quiet: sin decirle a la app cuánto miden."""
        sh(f"am start -W -n surco.inicio/.Inicio -e de {APP}/surco.app.{kind} -e medidas '{json.dumps(sizes or [self.USUAL])}'{' -e calla si' if quiet else ''}")

    def back(self):
        """Regresa a la pantalla de inicio, con lo que ya tenía."""
        sh("am start -W -n surco.inicio/.Inicio")

    def reads(self, *want, no=(), timeout=12):
        """El widget dice todo esto."""
        seen = [{}]

        def there():
            seen.append(windows())
            return all(t in seen[-1] for t in want) and not any(t in seen[-1] for t in no)
        try:
            until(f"el widget con {want} y sin {no}", there, timeout)
        except AssertionError as e:
            raise AssertionError(f"{e}. Decía {[*seen[-1]]}") from None
        return seen[-1]

    def poke(self, name):
        x, y = self.reads(name)[name]
        sh(f"input tap {x} {y}")

    def test_01_nothing_was_playing(self):
        """Recién instalada: la repisa trae lo más nuevo, y el botón pone todo en aleatorio, con la app cerrada."""
        self.put()
        self.reads("Todo en aleatorio", "Reproducir", "Faro largo, de Los Faros", no=("Siguiente", "Anterior"))
        self.kill()
        self.poke("Reproducir")
        until("que suene algo", lambda: session()[0] == "PLAYING")
        until("que diga lo que suena", lambda: {session()[1], "Pausar", "Siguiente"} <= {*windows()})  # casi todas duran un segundo

    def test_02_a_spine_with_the_app_closed(self):
        self.put()
        self.kill()
        self.poke("Faro largo, de Los Faros")
        self.sounds("Norte")
        self.reads("Norte", "Los Faros", "Pausar")
        self.assertIsNotNone(red())  # su portada
        self.poke("Faro largo, de Los Faros")  # el mismo lomo: pausa, y luego sigue donde iba
        self.sounds("Norte", playing=False)
        self.reads("Reproducir", no=("Pausar",))
        at = session()[2]
        self.assertGreater(at, 1)
        self.kill()
        self.reads("Norte", "Reproducir")
        self.poke("Faro largo, de Los Faros")
        self.sounds("Norte")
        self.assertLess(abs(session()[2] - at), 4)
        self.assertNotIn("MainActivity", sh(f"dumpsys activity activities | grep {APP}"))  # todo eso, sin abrir la ventana

    def test_03_the_buttons(self):
        self.play()
        self.now("Norte")
        self.put()
        self.poke("Siguiente")
        self.sounds("Sur")
        self.reads("Sur")
        time.sleep(3)
        x, y = self.reads("Anterior")["Anterior"]
        sh(f"input tap {x} {y}")  # ya avanzada, la empieza otra vez
        until("que «Sur» empiece otra vez", lambda: session()[2] < 2)
        sh(f"input tap {x} {y}")
        self.sounds("Norte")
        self.poke("Pausar")
        self.sounds("Norte", playing=False)
        self.kill()
        self.poke("Siguiente")  # cerrada también, y empieza a sonar
        self.sounds("Sur")
        self.launch()
        self.now("Sur")
        self.disc("Faro largo")
        self.track(3)
        self.now("Oeste")
        self.page.tap("#bPlay")
        self.now("Oeste", playing=False)
        self.back()
        self.poke("Siguiente")  # ya no hay más
        time.sleep(2)
        self.sounds("Oeste", playing=False)

    def test_04_a_list(self):
        """Su caja queda al frente de la repisa, y al borrarla se va."""
        self.new_list("Paseo")
        self.open_list("Paseo")
        self.page.tap('#lists [data-act="play"]')
        self.now("Norte")
        self.put()
        self.reads("Norte", "Lista · Paseo")
        self.poke("Faro largo, de Los Faros")  # el disco, aunque suene la misma canción
        self.reads("Norte", "Lista · Paseo", "Pausar")
        self.kill()
        self.poke("Lista · Paseo")
        self.sounds("Norte")
        self.launch()
        id = self.page.js("fetch('/api/playlists').then(r=>r.json()).then(l=>l.find(p=>p.name==='Paseo').id)")
        self.page.js(f"SurcoNative.postMessage(JSON.stringify({{op:'post',n:9001,path:'/api/playlists/{id}/delete',body:{{}}}}))")
        self.back()
        self.reads("Norte", no=("Lista · Paseo",))

    def test_05_without_permission(self):
        self.put()
        self.reads("Faro largo, de Los Faros")
        sh(f"pm revoke {APP} {permission()}")
        self.kill()
        self.launch()  # Android avisa hasta que la app vuelve a correr
        self.back()
        self.poke("Toca para buscar tu música")
        until("que se abra la app", lambda: "MainActivity" in front())
        self.attach()
        self.page.wait("!document.querySelector('#drop').hidden")
        sh(f"pm grant {APP} {permission()}")
        self.back()
        self.launch()
        self.back()
        self.reads("Faro largo, de Los Faros", no=("Toca para buscar tu música",))

    def test_06_in_english(self):
        self.play()
        self.now("Norte")
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        self.put()
        self.speak("en-US")
        self.addCleanup(self.speak, "es-MX")
        self.reads("Norte", "Play", "Next", "Previous", "Faro largo, by Los Faros", no=("Reproducir",))

    def test_07_every_size(self):
        """Siempre está el botón. Lo demás, según quepa."""
        self.play()
        self.now("Norte")
        for size, want, no in (((110, 40), ["Pausar", "Norte"], ["Los Faros", "Siguiente"]), ((250, 58), ["Pausar", "Norte"], ["Faro largo, de Los Faros"]),
                               ((345, 77), ["Pausar", "Norte", "Siguiente"], ["Faro largo, de Los Faros"]), ((130, 130), ["Pausar", "Norte"], ["Siguiente"]),
                               ((165, 300), ["Pausar", "Norte", "Faro largo, de Los Faros"], ["Anterior"]), ((352, 339), ["Pausar", "Norte", "Siguiente", "Anterior", "Faro largo, de Los Faros"], []),
                               ((380, 700), ["Pausar", "Norte", "Siguiente", "Anterior", "Faro largo, de Los Faros"], [])):
            with self.subTest(size):
                self.put(size)
                self.reads(*want, no=no)
                self.assertIsNotNone(red())

    def test_08_an_enormous_one(self):
        """Android no acepta imágenes que pesen más que pantalla y media: en una tableta se puede llegar."""
        self.play()
        self.now("Norte")
        self.put((1000, 1300))
        until("que se vea la portada", red)

    def test_09_outside(self):
        """El de la pantalla de afuera de un Galaxy Z Flip es el mismo."""
        self.put((352, 339), kind="WidgetOutside", quiet=True)
        self.poke("Faro largo, de Los Faros")
        self.sounds("Norte")
        self.poke("Norte")
        until("que se abra la app", lambda: "MainActivity" in front())

    def test_10_a_disc_leaves_the_library(self):
        """También de la repisa, sin abrir la app."""
        self.put()
        self.reads("Faro largo, de Los Faros")
        sh(f"su 0 mv '{MUSIC}/Los Faros/Faro largo' /data/local/tmp/largo")
        self.addCleanup(self.scan_media)
        self.addCleanup(sh, f"su 0 mv /data/local/tmp/largo '{MUSIC}/Los Faros/Faro largo'")
        self.scan_media()
        self.reads("Reproducir", no=("Faro largo, de Los Faros",), timeout=30)

    def test_11_the_songs_are_gone(self):
        """Se borraron, o estaban en una memoria que ya no está. Tocar el widget no debe cerrar la app con un error."""
        self.play()
        self.now("Norte")
        self.page.tap("#bPlay")
        self.now("Norte", playing=False)
        self.put()
        self.reads("Norte", "Reproducir")
        self.kill()
        sh(f"su 0 mv '{MUSIC}/Los Faros' /data/local/tmp/faros")
        self.addCleanup(self.scan_media)
        self.addCleanup(sh, f"su 0 mv /data/local/tmp/faros '{MUSIC}/Los Faros'")
        self.poke("Reproducir")
        time.sleep(35)  # lo que Android espera antes de cerrarla
        self.assertNotEqual(session()[0], "PLAYING")
        self.assertTrue(sh(f"pidof {APP}"))


class Listening(Base):
    """Un DAC USB de mentiras que guarda lo que Android le manda: así se sabe qué se oiría."""

    @staticmethod
    def plug(on):
        if on:
            sh(f"rm -f {HEARD}/*.pcm")
        sh(f"CLASSPATH={DAC} app_process /system/bin Conectar {on:d}")

    def setUp(self):
        self.plug(False)
        super().setUp()
        self.addCleanup(self.plug, False)

    def exact(self, on):
        self.switch("#usbOn", on)

    def says(self, *texts, timeout=10):
        for t in texts:
            self.page.wait(f"document.querySelector('#usbSay').textContent.includes({json.dumps(t)})", timeout)

    def heard(self):
        """Lo que recibió el DAC: [(bits, hz, muestras)]."""
        d = os.path.join(self.d, "oido")
        shutil.rmtree(d, ignore_errors=True)
        adb("pull", HEARD, d, check=True)
        out = []
        for f in sorted(glob.glob(d + "/*.pcm")):
            _, rate, bits, _ = os.path.basename(f).split("-")
            with open(f, "rb") as x:
                out.append((int(bits), int(rate), x.read()))
        return out

    @staticmethod
    def playing():
        return session()[0] == "PLAYING"


@unittest.skipUnless(CONNECTED and sh(f"ls {DAC}") == DAC, "hace falta un celular virtual con el DAC de mentiras")
class Usb(Listening):
    """La salida USB exacta. La música es ruido al azar: cada bit importa, y cualquier mezcla, volumen o conversión lo cambia.
    Los primeros 20 ms después de cada play no cuentan: Media3 los sube de a poco para que no truene."""
    FADE = 50  # partes de segundo
    RATES = {"16-44": (16, 44100, 2), "24-44": (24, 44100, 2), "24-96": (24, 96000, 2), "24-48 wav": (24, 48000, 2), "16-48 mono": (16, 48000, 1),
             "16-44 alac": (16, 44100, 2), "24-96 alac": (24, 96000, 2), "24-192": (24, 192000, 2)}

    @classmethod
    def make_music(cls):
        cls.pcm = {}
        folder = os.path.join(cls.music, "Prueba", "Ruido")
        os.makedirs(folder)
        for i, (name, (bits, rate, channels)) in enumerate(cls.RATES.items(), 1):
            pcm = cls.pcm[name] = random.Random(i).randbytes(rate * 3 * channels * bits // 8)
            codec, ext = ("pcm_s24le", "wav") if "wav" in name else ("alac", "m4a") if "alac" in name else ("flac", "flac")
            subprocess.run(["ffmpeg", "-v", "error", "-f", f"s{bits}le", "-ar", str(rate), "-ac", str(channels), "-i", "pipe:0", "-metadata", f"title={name}", "-metadata",
                            "artist=Prueba", "-metadata", "album=Ruido", "-metadata", f"track={i}", "-c:a", codec, f"{folder}/{i}.{ext}"], input=pcm, check=True)

    def setUp(self):
        super().setUp()
        self.exact(False)

    def test_01_every_bit_arrives(self):
        self.says("Conecta un DAC USB")
        self.plug(True)
        self.says("«DAC de prueba»", "32 bit · 96 kHz", "Baja antes el volumen")
        self.exact(True)
        self.says("Al reproducir")
        self.play("Ruido")
        for name, (bits, rate, _) in self.RATES.items():
            self.now(name, timeout=12)
            self.says("Esta pista no" if rate > 96000 else "tal cual", f"{bits} bit · {rate / 1000:g} kHz")
        self.sounds("24-192", playing=False, timeout=12)
        time.sleep(1)
        got = self.heard()
        for name, (bits, rate, channels) in self.RATES.items():
            want = self.pcm[name]
            if channels == 1:
                want = b"".join(want[i:i + 2] * 2 for i in range(0, len(want), 2))
            want = want[rate // self.FADE * 2 * bits // 8:]
            same = any(b == bits and r == rate and want in x for b, r, x in got)
            self.assertEqual(same, rate <= 96000, f"{name}; el DAC recibió {[(b, r, len(x)) for b, r, x in got]}")

    def test_02_without_it_android_changes_the_music(self):
        """El control: si esto saliera igual, la prueba de arriba no probaría nada."""
        self.plug(True)
        self.says("«DAC de prueba»")
        self.play("Ruido")
        self.now("24-44", timeout=12)
        self.page.tap("#bPlay")
        time.sleep(4)
        got = self.heard()
        self.assertTrue(any(len(x) > 100000 for _, _, x in got), "el DAC no recibió nada")
        self.assertFalse(any(self.pcm["16-44"][200000:200400] in x for _, _, x in got))

    def test_03_nothing_suddenly_at_full_volume(self):
        """El volumen del teléfono no manda en lo exacto: la música se pausa al encenderlo y al conectar el DAC."""
        self.play("Ruido")
        self.now("16-44")
        self.plug(True)
        self.says("«DAC de prueba»")
        self.assertTrue(self.playing())
        self.exact(True)
        until("la pausa", lambda: not self.playing())
        self.page.tap("#bPlay")
        self.says("tal cual")
        self.plug(False)  # al quitarlo, Android ya la pausa
        self.says("Conecta un DAC USB")
        until("la pausa", lambda: not self.playing())
        self.page.tap("#bPlay")
        self.assertTrue(until("que siga por la bocina", self.playing))
        self.plug(True)
        self.says("tal cual")
        self.assertFalse(self.playing())

    def test_04_a_pause_loses_nothing(self):
        """Al pausar, Android cierra la salida exacta, y al abrirla otra vez tira lo que ya le habían escrito."""
        self.plug(True)
        self.says("«DAC de prueba»")
        self.exact(True)
        self.disc("Ruido")
        self.track(2)
        for _ in range(2):
            time.sleep(1)
            self.page.tap("#bPlay")
            until("la pausa", lambda: not self.playing())
            time.sleep(1)
            self.page.tap("#bPlay")
        self.now("24-48 wav")
        want, second = self.pcm["24-96"], 96000 * 6
        fade, at = second // self.FADE, None
        for bits, rate, x in self.heard():
            x = x.lstrip(b"\0")
            if (bits, rate) != (24, 96000) or len(x) < fade * 2:
                continue
            here = x.find(want[(at or 0) + fade:][:600]) if at is None else next((i for i in range(fade, len(x), 6) if x[i:i + 600] == want[at - 600:at]), -1)
            self.assertGreaterEqual(here, 0, f"faltó un pedazo en el segundo {(at or 0) / second:.2f}")
            start = fade if at is None else at - 600
            n = next((i for i in range(0, len(want) - start, 6) if want[start + i:start + i + 6] != x[here + i:here + i + 6]), len(want) - start)
            self.assertLess(here, second * 0.6, "repite demasiado")
            at = start + n
        self.assertEqual(at, len(want), "no llegó hasta el final")

    def test_05_refused_it_turns_off(self):
        """El DAC dice que sí, y a la hora de abrirlo no puede. Después de eso Android no saca nada por él hasta que lo reconectan."""
        sh(f"touch {HEARD}/negarse")
        self.addCleanup(sh, f"rm -f {HEARD}/negarse")
        self.plug(True)
        self.says("«DAC de prueba»")
        self.exact(True)
        self.play("Ruido")
        self.page.wait("!document.querySelector('#usbOn').checked", 15)
        self.page.wait("document.querySelector('#toast').textContent.includes('vuelve a conectarlo')")
        self.page.wait("document.querySelector('#bPlay').getAttribute('aria-label')==='Reproducir'")
        self.assertEqual(self.page.text("#bTitle"), "16-44")  # no se la saltó
        self.plug(False)
        self.plug(True)
        self.page.tap("#bPlay")
        self.now("16-44", timeout=1)
        self.now("24-44")


@unittest.skipUnless(CONNECTED and sh(f"ls {DAC}") == DAC, "hace falta un celular virtual con el DAC de mentiras")
class Arranged(Listening):
    """El sonido con arreglos. «Nivel» es ruido, siempre igual de fuerte en el archivo; «Tono» sube 40 Hz cada segundo, y así se sabe por dónde iba."""
    LEVELS = (("fuerte", 48000, 2, 16, -12), ("quieta", 48000, 2, 24, 3), ("normal", 44100, 2, 16, -6), ("sin medir", 44100, 1, 16, None))
    LONG = 2  # segundos

    @classmethod
    def make_music(cls):
        def disc(name, i, title, rate, source, *args, gain=None, album=None):
            folder = os.path.join(cls.music, "Arreglos", name)
            os.makedirs(folder, exist_ok=True)
            tags = {"title": title, "artist": "Arreglos", "album": name, "track": i, "REPLAYGAIN_TRACK_GAIN": gain, "REPLAYGAIN_ALBUM_GAIN": album,
                    "REPLAYGAIN_TRACK_PEAK": gain and 0.25, "REPLAYGAIN_ALBUM_PEAK": album and 0.25}
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{source}:s={rate}", *args, *(x for k, v in tags.items() if v is not None for x in ("-metadata", f"{k}={v}")),
                            "-c:a", "flac", f"{folder}/{i} {title}.flac"], check=True)
        for i, (title, rate, channels, bits, gain) in enumerate(cls.LEVELS, 1):
            disc("Nivel", i, title, rate, "|".join(f"aevalsrc=random({c})/2-0.25" if c == 0 else f"random({c})/2-0.25" for c in range(channels)) + f":d={cls.LONG}",
                 "-sample_fmt", "s16" if bits == 16 else "s32", gain=gain, album=gain and -6)
        for i, title in enumerate(("sube", "baja"), 1):
            disc("Tono", i, title, 48000, f"aevalsrc=0.25*sin(2*PI*({'400*t+20' if i == 1 else '2000*t-20'}*t*t)):d=20", "-ac", "2", gain=-6, album=-6)

    def setUp(self):
        super().setUp()
        for sel in ("#usbOn", "#evenOn", "#blendOn"):
            self.switch(sel, False)

    def pieces(self):
        """Lo que se oyó por la izquierda, en pedazos de 50 ms: [(decibeles, Hz, muestras por segundo, muestras)]. El silencio no cuenta."""
        out = []
        for bits, rate, x in self.heard():
            if bits == 24:  # a 32: un byte vacío antes de cada muestra
                y = bytearray(len(x) // 3 * 4)
                y[1::4], y[2::4], y[3::4] = x[::3], x[1::3], x[2::3]
                x, bits = bytes(y), 32
            all = array("h" if bits == 16 else "i", x)
            left, n = all[::2], rate // 20
            for i in range(0, len(left) - n + 1, n):
                some = left[i:i + n]
                power = math.sumprod(some, some) / n / 4 ** (bits - 1)
                if power > 1e-8:
                    out.append((10 * math.log10(power), sum((a < 0) != (b < 0) for a, b in zip(some, some[1:])) * 10, rate, some))
        return out

    def listen(self):
        return [x[:2] for x in self.pieces()]

    def loudness(self):
        """Las partes que sonaron igual de fuerte y cuánto duró cada una: [(decibeles, segundos)]. No cuenta lo que dura menos de 0.2 s: al
        cambiar de frecuencia, Android cierra la salida y abre otra."""
        def join(runs):
            out = []
            for db, s in runs:
                if out and abs(out[-1][0] - db) < 1:
                    out[-1][1] += s
                else:
                    out.append([db, s])
            return out
        return join((db, s) for db, s in join((db, 0.05) for db, _ in self.listen()) if s > 0.2)

    def test_01_the_same_loudness(self):
        def play(start):
            self.plug(True)
            self.says("«DAC de prueba»")
            start()
            self.now("sin medir", timeout=20)
            self.now("sin medir", playing=False)
            time.sleep(0.5)
            got = self.loudness()
            self.plug(False)
            return got
        n = len(self.LEVELS)
        name = "Nivel %d" % time.time()
        self.new_list(name, "Nivel")
        off = play(lambda: self.track(0))
        self.assertEqual((len(off), round(off[0][1] / self.LONG)), (1, n), off)
        self.switch("#evenOn", True)
        disc = play(lambda: self.track(0))
        self.assertEqual(len(disc), 1, disc)
        self.assertAlmostEqual(disc[0][0] - off[0][0], -6, delta=0.5)  # el disco se mueve completo
        self.assertAlmostEqual(disc[0][1], self.LONG * n, delta=0.4)
        self.open_list(name)
        songs = play(lambda: self.page.tap('#lists [data-act="play"]'))
        self.assertEqual([round(db - off[0][0]) for db, _ in songs], [-12, 3, -6], songs)  # la que no lo trae, como la mayoría
        for (_, s), k in zip(songs, (1, 1, 2)):
            self.assertAlmostEqual(s, self.LONG * k, delta=0.2)

    def seconds(self):
        """Por qué segundo iba «sube» en cada pedazo que se oyó completo, con un cuarto de segundo de error."""
        got = self.listen()
        t = [(hz - 400) / 40 for (before, _), (db, hz) in zip(got, got[1:]) if abs(before - db) < 0.5]
        return [sorted(x)[1] for x in zip(t, t[1:], t[2:])]  # donde Android cierra la salida y abre otra, un pedazo no dice nada

    def test_02_the_clock_tells_the_truth(self):
        """Con arreglos, la salida lleva su propia cuenta: la barra, la pausa y los saltos deben seguir diciendo por dónde va."""
        self.switch("#evenOn", True)
        self.plug(True)
        self.says("«DAC de prueba»")
        self.play("Tono")
        for at in (None, 500, 250):
            if at:
                self.seek(at)
            time.sleep(2)
            self.page.tap("#bPlay")
            self.now("sube", playing=False)
            time.sleep(0.5)
            self.assertAlmostEqual(session()[2], self.seconds()[-1], delta=0.4)
            self.page.tap("#bPlay")
            self.now("sube")
        self.page.tap("#bNext")
        self.now("baja")
        time.sleep(1.5)
        self.assertAlmostEqual(session()[2], 40 - self.seconds()[-1], delta=0.4)  # empieza en 2000 Hz y baja al mismo paso

    def test_03_changing_it_does_not_restart_the_song(self):
        """Encenderlo a media canción se oye pronto, y la canción sigue donde iba, sin repetir ni saltarse nada que se note. Y suena hasta el final."""
        self.plug(True)
        self.says("«DAC de prueba»")
        self.play("Tono")
        self.now("sube")
        for on in (True, False, True):
            time.sleep(2)
            self.switch("#evenOn", on)
        time.sleep(1)
        self.seek(850)
        self.now("baja", timeout=8)
        self.page.tap("#bPlay")
        self.now("baja", playing=False)
        time.sleep(0.5)
        loud = self.loudness()
        self.assertEqual([round(db - loud[0][0]) for db, _ in loud], [0, -6, 0, -6], loud)
        t = [s for s in self.seconds() if s < 21]
        steps = [b - a for a, b in zip(t, t[1:])]
        cut = max(range(len(steps)), key=steps.__getitem__)  # el salto a mano
        self.assertAlmostEqual(t[cut + 2], 17, delta=0.4)
        self.assertLess(max(map(abs, steps[:cut - 1] + steps[cut + 2:])), 0.6, [round(x, 1) for x in t])
        self.assertGreater(max(t), 19.6)

    def blend(self, seconds):
        self.switch("#blendOn", True)
        self.page.js(f"{{const s=document.querySelector('#blendN');s.value={seconds};s.dispatchEvent(new Event('input'));s.dispatchEvent(new Event('change'))}}")

    @staticmethod
    def share(piece, hz):
        """Qué parte de lo que suena en un pedazo es ese tono."""
        _, _, rate, x = piece
        turn = 2 * math.pi * hz / rate
        c, s = (sum(v * f(turn * i) for i, v in enumerate(x)) for f in (math.cos, math.sin))
        return 2 * (c * c + s * s) / len(x) / math.sumprod(x, x)

    def test_04_one_song_fades_into_the_next(self):
        self.blend(4)
        self.plug(True)
        self.says("«DAC de prueba»")
        self.disc("Tono")
        self.track(1)
        self.now("baja")
        self.page.tap('#rTracks [data-more="0"]')
        self.menu("Reproducir después")
        self.seek(575)  # segundo 11.5 de 20
        self.now("sube", timeout=6)  # cambia cuando empieza a oírse, 4 segundos antes de que acabe la otra
        self.page.wait("document.querySelector('#bCur').textContent==='0:06'")
        self.page.tap("#bPlay")
        self.now("sube", playing=False)
        time.sleep(0.5)
        self.assertAlmostEqual(session()[2], self.seconds()[-1], delta=0.4)
        got = self.pieces()
        start = max(range(len(got)), key=lambda i: self.share(got[i], 2000 - 40 * 15))  # cuándo se oyó el segundo 15 de «baja»
        for t, a, b in ((0.5, 1, 0), (2, 0.85, 0.15), (3, 0.5, 0.5), (4, 0.15, 0.85), (6, 0, 1)):  # del 16 al 20 se mezclan; a la mitad van parejas
            here = got[start + round(t * 20)]
            self.assertAlmostEqual(self.share(here, 2000 - 40 * (15 + t)), a, delta=0.1, msg=f"baja, {t}")
            self.assertAlmostEqual(self.share(here, 400 + 40 * (t - 1)), b, delta=0.1, msg=f"sube, {t}")
        whole = [db for db, *_ in got[start:]]
        self.assertLess(max(whole) - min(whole[:-3]), 1.5)

    def test_05_a_disc_is_not_mixed(self):
        """Las canciones de un disco van como las hicieron, y sin hueco aunque cambie la frecuencia. Y la última se oye completa."""
        self.blend(6)
        self.plug(True)
        self.says("«DAC de prueba»")
        self.play("Nivel")
        self.now("sin medir", timeout=20)
        self.now("sin medir", playing=False)
        time.sleep(0.5)
        loud = self.loudness()
        self.assertEqual(len(loud), 1, loud)
        self.assertAlmostEqual(loud[0][1], self.LONG * len(self.LEVELS), delta=0.12)

    def test_06_falling_asleep(self):
        """A la hora, el volumen baja de a poco y la música se pausa. Y al día siguiente suena como siempre."""
        self.plug(True)
        self.says("«DAC de prueba»")
        self.play("Tono")
        self.now("sube")
        self.page.js("SurcoNative.postMessage(JSON.stringify({op:'dormir',min:0.2}))")  # 12 segundos
        self.page.wait("document.querySelector('#sleepSay').textContent.includes('en 1 min')")
        key("SLEEP")
        self.sounds("sube", timeout=1)
        time.sleep(8)
        self.sounds("sube", timeout=1)
        self.sounds("sube", playing=False, timeout=6)
        time.sleep(1)
        down = [db for db, *_ in self.pieces()]
        whole = down[10]
        self.assertGreater(sum(abs(db - whole) < 0.5 for db in down), 30)  # dos segundos completos antes de empezar a bajar
        half = next(i for i, db in enumerate(down) if db < whole - 6)
        self.assertAlmostEqual((len(down) - half) / 20, 5, delta=1)  # baja durante 10 segundos: a los 5 va a la mitad
        self.assertLess(max(b - a for a, b in zip(down[half:], down[half + 1:])), 1)
        self.plug(False)
        self.plug(True)
        key("WAKEUP")
        self.page.tap("#bPlay")
        self.now("sube")
        time.sleep(1.5)
        self.assertAlmostEqual(max(db for db, *_ in self.pieces()), whole, delta=0.5)


del Base, Listening
if __name__ == "__main__":
    unittest.main()
