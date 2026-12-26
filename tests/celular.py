"""La app de Android de principio a fin, en un celular de pruebas conectado por adb. No corre con las demás pruebas:

    python3 -m unittest -v tests.celular

OJO: borra los datos de la app de prueba y deja música inventada en la carpeta Music. Por eso solo acepta un celular que
la tenga vacía, como uno virtual. SURCO_APK: la app a instalar. ANDROID_SERIAL: cuál celular, si hay varios.

Cubre la lista de revisión de docs/planes: permiso, escaneo, reproducir, pantalla apagada, «atrás», listas y volver a abrir."""
import base64, json, os, re, shutil, socket, subprocess, tempfile, time, unittest, urllib.request
import xml.etree.ElementTree as ET
from tests.base import surco, sample
from tests.browser import Tab
from tests.contrato import music
from tests.test_meta import library

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APK = os.environ.get("SURCO_APK") or os.path.join(REPO, "android/app/build/outputs/apk/debug/app-debug.apk")
APP, MUSIC, MARK = "io.github.aaron2711_lol.surco.prueba", "/sdcard/Music", ".musica-inventada"


def adb(*args, **kw):
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=120, **kw)


def sh(cmd):
    return adb("shell", cmd).stdout.replace("\r", "").strip()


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
    """Los textos y botones que se ven, también los del sistema: {texto: (x, y)}."""
    sh("uiautomator dump /data/local/tmp/ventana.xml")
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
    x, y = until(f"un botón {labels}", lambda: next((p for t, p in windows().items() if t.lower() in labels), None))
    sh(f"input tap {x} {y}")


def session():
    """Lo que Android cree que está sonando: (estado, título, segundo)."""
    d = sh("dumpsys media_session").split(f"package={APP}", 1)
    if len(d) < 2:
        return None, None, None
    st = re.search(r"state=PlaybackState \{state=(\w+)\(\d+\), position=(-?\d+).*?speed=([\d.]+), updated=(\d+)", d[1])
    title = re.search(r"description=([^,\n]*)", d[1])
    if not st:
        return None, title and title[1], None
    since = float(sh("cat /proc/uptime").split()[0]) - int(st[4]) / 1000  # Android guarda la posición del último aviso
    return st[1], title and title[1], int(st[2]) / 1000 + since * float(st[3])


def key(name):
    sh(f"input keyevent KEYCODE_{name}")


@unittest.skipUnless(shutil.which("adb") and adb("get-state").stdout.strip() == "device", "hace falta un celular conectado por adb")
class Phone(unittest.TestCase):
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
        music(cls.music)
        long = os.path.join(cls.music, "Los Faros", "Faro largo")
        os.mkdir(long)
        for i, t in enumerate(("Norte", "Sur", "Este", "Oeste"), 1):
            sample("flac", long, name=f"{i} {t}", seconds=40 if i < 3 else 4, cover=i == 1, title=t, artist="Los Faros", album="Faro largo", track=str(i))
        for f in ("_cover.png",):
            for d, _, names in os.walk(cls.music):
                if f in names:
                    os.remove(os.path.join(d, f))
        open(os.path.join(cls.music, MARK), "w").close()
        library(cls.music)
        cls.want = json.loads(surco.build_library()["json"])
        sh(f"rm -rf {MUSIC}/* {MUSIC}/{MARK}; settings put global window_animation_scale 0; settings put global transition_animation_scale 0; "
           "settings put global animator_duration_scale 0; svc power stayon true; wm user-rotation lock 0; cmd uimode night no")
        adb("push", cls.music + "/.", MUSIC, check=True)
        cls.scan_media()
        r = adb("install", "-r", APK)
        if "Success" not in r.stdout:
            raise RuntimeError(r.stdout + r.stderr)
        sh(f"pm clear {APP}")
        sh(f"logcat -c")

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
            if "granted=true" not in sh(f"dumpsys package {APP} | grep -A1 'android.permission.READ_MEDIA_AUDIO'"):
                sh(f"pm grant {APP} android.permission.READ_MEDIA_AUDIO")
        self.launch()
        if not self.id().endswith("permission"):
            self.page.wait(f"document.querySelectorAll('.spine[data-id]').length==={len(self.want['albums'])}", 30)
            self.page.js("{while(!document.querySelector('#rec').hidden)document.querySelector('#rClose').click();document.querySelector('#shelf').dispatchEvent(new Event('scroll'));document.querySelector('#view [data-v=shelf]').click()}")
        self.page.errors.clear()

    def tearDown(self):
        self.assertEqual(self.page.errors, [])
        crash = sh(f"logcat -d -b crash | grep -A12 'Process: {APP}'")
        sh("logcat -c -b crash")
        self.assertEqual(crash, "")

    # ---------- ayudas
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
        until(f"«{title}» {'sonando' if playing else 'en silencio'}", lambda: (s := session())[1] == title and s[0] in (("PLAYING",) if playing else ("PAUSED", "STOPPED", "NONE")), timeout)

    def seek(self, permil):
        self.page.js(f"{{const s=document.querySelector('#bSeek');s.value={permil};s.dispatchEvent(new Event('input'));s.dispatchEvent(new Event('change'))}}")

    def clock(self):
        m, s = self.page.text("#bCur").split(":")
        return int(m) * 60 + int(s)

    def tracks(self):
        """Las pistas de la biblioteca, por título."""
        return self.page.js("fetch('/api/library').then(r=>r.json()).then(d=>Object.fromEntries(d.albums.flatMap(a=>a.tracks).map(t=>[t.title,t])))")

    def track(self, i):
        self.page.tap(f'#rTracks [data-i="{i}"]')

    def menu(self, label):
        self.page.wait("!document.querySelector('#menu').hidden")
        self.page.js(f"[...document.querySelectorAll('#menu button')].find(b=>b.textContent==={json.dumps(label)}).click()")

    def has(self, title):
        return f"!!document.querySelector('.spine[aria-label^=\"{title}\"]')"

    # ---------- pruebas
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
        front = lambda: sh("dumpsys activity activities | grep -m1 -E 'topResumedActivity|ResumedActivity:'")
        self.assertIn(APP, front())
        for _ in range(3):  # la portada asomada también se cierra con «atrás»
            key("BACK")
            time.sleep(0.4)
        until("salir de la app", lambda: APP not in front())
        self.sounds("Norte")

    def test_09_lists_and_counts_survive(self):
        self.disc("Faro largo")
        self.page.tap("#rAdd")
        self.menu("Nueva lista…")
        self.page.wait("!document.querySelector('#ask').hidden")
        name = "De prueba %d" % time.time()
        self.page.js(f"document.querySelector('#ask input').value={json.dumps(name)}")
        self.page.tap("#askOk")
        self.page.wait("document.querySelector('#toast').textContent.includes('creada con 4 pistas')")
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
            sh(f"wm user-rotation lock {turn}")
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


if __name__ == "__main__":
    unittest.main()
