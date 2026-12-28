"""La app del reloj de principio a fin, contra el Surco de verdad, en un reloj de pruebas conectado por adb. No corre con las demás pruebas:

    python3 -m unittest -v tests.reloj

OJO: borra los datos de la app de prueba. Necesita que el reloj acepte «adb root», como uno virtual, y ver a esta computadora por la red con el
puerto 4533 libre. SURCO_APK: la app a instalar. ANDROID_SERIAL: cuál reloj, si hay varios."""
import json, os, re, shutil, socket, struct, subprocess, tempfile, time, unittest
from tests.base import surco, sample
from tests import celular
from tests.celular import adb, front, key, sdk, session, sh, until, windows
from tests.test_english import SPANISH
from tests.test_meta import library

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APK = os.environ.get("SURCO_APK") or os.path.join(REPO, "android/reloj/build/outputs/apk/debug/reloj-debug.apk")
APP = celular.APP = "io.github.aaron2711_lol.surco.reloj.prueba"
DATA = f"/data/data/{APP}"
DISCS = {  # artista, disco: (color de la portada, segundos, canciones)
    ("Los Faros", "Marea alta"): ("0xb03a2e", 4, ("Uno", "Dos", "Tres")),
    ("Los Faros", "Faro largo"): ("0x2e6db0", 40, ("Norte", "Sur")),
    ("Ana", "Verano"): ("0xe0b040", 4, ("Sol", "Sal", "Arena")),
}


def screen():
    """La pantalla: una función que da el color de un punto, y su tamaño."""
    raw = subprocess.run(["adb", "exec-out", "screencap"], stdout=subprocess.PIPE).stdout
    w, h = struct.unpack("<2I", raw[:8])
    top = len(raw) - w * h * 4
    return lambda x, y: tuple(raw[top + (y * w + x) * 4:][:3]), w, h


def near(a, b, by=12):
    return all(abs(x - y) <= by for x, y in zip(a, b))


class Base(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        adb("root")
        until("ser administrador", lambda: sh("id -u") == "0")
        cls.d = tempfile.mkdtemp()
        for (artist, title), (color, seconds, songs) in DISCS.items():
            d = os.path.join(cls.d, artist, title)
            os.makedirs(d)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=300x300", "-frames:v", "1", os.path.join(d, "cover.png")], check=True)
            for i, t in enumerate(songs, 1):
                sample("flac", d, name=f"{i} {t}", seconds=seconds, title=t, artist=artist, album=title, track=str(i))
        cls.more()
        library(cls.d)
        cls.lib = json.loads(surco.build_library()["json"])
        cls.key = {t["title"]: t["pk"] for t in surco.build_library()["tracks"].values()}
        cls.discs = {a["title"]: a["id"] for a in cls.lib["albums"]}
        for p in surco.pl_all():  # las de otro grupo de pruebas: con dos del mismo nombre no se sabe cuál tocó
            surco.pl_action(p["id"], "delete", {})
        cls.jog = surco.pl_create("Para correr", [cls.key[t] for t in ("Norte", "Sol", "Uno")])["id"]
        surco.pl_create("Vacía", [])
        cls.serve(True)
        r = adb("install", "-r", "-g", APK)
        if "Success" not in r.stdout:
            raise RuntimeError(r.stdout + r.stderr)
        sh("settings put global window_animation_scale 0; settings put global transition_animation_scale 0; settings put global animator_duration_scale 0; svc power stayon true")

    @classmethod
    def more(cls):
        pass

    @classmethod
    def tearDownClass(cls):
        cls.serve(False)
        shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def serve(cls, on):
        st = surco.sub_post("config", {"enabled": on})
        if on and (st["error"] or not surco.SUB["hello"]):
            raise RuntimeError(f"El servidor no arrancó: {st['error'] or 'el puerto 4533 de UDP está ocupado'}")
        cls.pc = st

    linked = True

    def setUp(self):
        key("WAKEUP")
        sh("wm dismiss-keyguard; logcat -c; logcat -c -b crash")
        surco.sub_post("meet", {"open": False})
        self.fresh(self.linked)

    def tearDown(self):
        crash = sh(f"logcat -d -b crash | grep -A12 'Process: {APP}'")
        self.assertEqual(crash, "")

    # ---------- ayudas
    def fresh(self, linked):
        """La app recién instalada, y si se pide ya conectada a esta computadora."""
        sh(f"am force-stop {APP}; pm clear {APP}")
        if sdk() >= 33:
            sh(f"cmd locale set-app-locales {APP} --locales es-MX")
        if linked:
            self.put("no_backup/pc.json", {"pc": {"name": socket.gethostname(), "url": self.url(), "key": self.pc["password"]}})
        self.open("Home")

    @staticmethod
    def url():
        return f"http://{re.search(r'default via (\S+)', sh('ip route show table all'))[1]}:4533"

    @staticmethod
    def put(name, o):
        """Escribe un archivo de la app, con la app apagada."""
        text = json.dumps(o, ensure_ascii=False).replace("'", "'\\''")
        sh(f"d=$(dirname {DATA}/{name}); mkdir -p $d; echo '{text}' > {DATA}/{name}; chown -R $(stat -c %u:%g {DATA}) $d")

    @staticmethod
    def open(name):
        sh(f"am start -W --activity-clear-top -n {APP}/surco.reloj.{name}")

    @staticmethod
    def crate():
        """Lo que la app dice que lleva, y los archivos que hay."""
        text = sh(f"cat {DATA}/files/caja/caja.json")
        files = sh(f"ls {DATA}/files/caja/musica 2>/dev/null").split()
        return json.loads(text) if text else {}, files

    def songs(self):
        return [f for f in self.crate()[1] if not f.endswith(".parte")]

    def turn(self, steps):
        """Gira el bisel; con números negativos, como las manecillas. Antes de Android 15 no se puede simular: arrastra."""
        if sdk() >= 35:
            sh(f"input rotaryencoder scroll --axis SCROLL,{steps}")
        else:
            w = int(re.search(r"(\d+)x\d+$", sh("wm size"))[1])
            sh(f"input swipe {w // 2} {w // 2} {w // 2} {w // 2 + steps * w // 8} 300")
        time.sleep(.3)

    def see(self, *labels, timeout=50):
        """Espera a que se vea un texto en esta pantalla, sin moverla: su lugar. El virtual tarda en dar red a una app recién borrada."""
        seen = []
        try:
            return until(f"ver {labels}", lambda: next((p for t, p in seen.append(windows()) or seen[-1].items() if any(t == x or isinstance(x, re.Pattern) and x.search(t) for x in labels)), None), timeout)
        except AssertionError as e:
            raise AssertionError(f"{e}\nSe veía: {list(seen[-1])}") from None

    def find(self, label, far=12):
        """Busca un texto bajando por la pantalla."""
        seen = set()
        for _ in range(far):
            w = windows()
            if label in w:
                return w[label]
            seen |= set(w)
            self.turn(-3)
        raise AssertionError(f"No está «{label}». Se vio: {seen}")

    def tap(self, label, far=12):
        x, y = self.find(label, far)
        sh(f"input tap {x} {y}")

    def type(self, text):
        until("el campo", lambda: "Ask" in front())
        until("que acepte letras", lambda: sh(f"input text {text}") or text in windows())
        key("ENTER")

    def bring(self, *titles):
        """Baja estos discos como lo haría alguien, y espera a que estén completos."""
        self.open("Home")
        self.tap("Agregar música")
        self.tap("Todos los discos")
        for t in titles:
            self.tap(t)
        n = sum(len(v[2]) for k, v in DISCS.items() if k[1] in titles)
        until(f"tener las {n} canciones", lambda: len(self.songs()) == n, 60)
        until("que termine", lambda: "Loader" not in sh(f"dumpsys activity services {APP} | grep ServiceRecord"))
        self.open("Home")


class Meet(Base):
    linked = False

    def setUp(self):
        with surco.DBLOCK:
            surco.CON.execute("DELETE FROM plays")
            surco.CON.commit()
        super().setUp()

    def number(self):
        return until("que pida entrar", lambda: next(iter(surco.sub_state()["meet"]["asks"]), None))

    def test_connecting(self):
        self.tap("Conectar mi computadora")
        self.see("Ya la encontré")
        self.assertIn(socket.gethostname(), windows())
        surco.sub_post("meet", {"open": True})
        a = self.number()
        self.see(a["code"])
        surco.sub_post("answer", {"id": a["id"], "ok": True})
        self.see("Listas")
        self.see(f"de {socket.gethostname()}")
        self.assertEqual(json.loads(sh(f"cat {DATA}/no_backup/pc.json"))["pc"], {"name": socket.gethostname(), "url": self.url(), "key": self.pc["password"]})
        key("BACK")
        self.see("Agregar música")  # ya no enseña la pantalla de conectar

    def test_it_takes_the_most_played_along(self):
        """Recién conectado se lleva solo la lista que se arma sola: nadie tiene que escoger nada."""
        for t, n in (("Sol", 3), ("Dos", 2), ("Norte", 1)):
            for _ in range(n):
                surco.count_play(self.key[t])
        self.tap("Conectar mi computadora")
        self.see("Ya la encontré")
        surco.sub_post("meet", {"open": True})
        surco.sub_post("answer", {"id": self.number()["id"], "ok": True})
        self.see("Más escuchadas")
        until("las tres canciones", lambda: len(self.songs()) == 3, 60)
        c = self.crate()[0]
        self.assertEqual([(p["title"], [c["songs"][i][0] for i in p["songs"]]) for p in c["packs"]], [("Más escuchadas", ["Sol", "Dos", "Norte"])])
        self.tap("Más escuchadas")
        self.tap("Reproducir")
        until("que suene", lambda: session()[:2] == ("PLAYING", "Sol"))

    def test_long_words_on_a_small_screen(self):
        """El párrafo no cabe completo: que se lea lo que se alcanza a ver."""
        self.addCleanup(sh, "wm size reset; settings put system font_scale 1.0")
        sh("wm size 384x384; settings put system font_scale 1.3")
        self.open("Meet")
        self.see("Ya la encontré")
        time.sleep(1)
        at, w, h = screen()
        light = sum(min(at(x, y)) > 150 for y in range(h * 6 // 10, h * 9 // 10, 2) for x in range(w // 5, w * 4 // 5, 2))
        self.assertGreater(light, 100)

    def test_someone_said_no(self):
        self.tap("Conectar mi computadora")
        self.see("Ya la encontré")
        surco.sub_post("meet", {"open": True})
        a = self.number()
        surco.sub_post("answer", {"id": a["id"], "ok": False})
        self.see(re.compile("dijeron que no|no la dejaron|no lo aceptaron|que no", re.I))
        self.find("Buscar otra vez")

    def test_not_found_and_typing_the_address(self):
        hello, surco.SUB["hello"] = surco.SUB["hello"], None
        hello.shutdown()
        hello.server_close()
        try:
            self.tap("Conectar mi computadora")
            self.see("No la encontré")
            self.tap("Escribir la dirección")
            self.type(self.url().split("//")[1].split(":")[0])
            self.see("Ya la encontré")
        finally:
            self.serve(False)
            self.serve(True)

    def test_the_computer_is_off_while_waiting(self):
        self.tap("Conectar mi computadora")
        self.see("Ya la encontré")
        self.serve(False)
        try:
            self.find("Buscar otra vez")
        finally:
            self.serve(True)
        self.tap("Buscar otra vez")
        self.see("Ya la encontré")


class Music(Base):
    def test_a_list_by_wifi_and_out_to_run(self):
        self.see("Todavía no llevas música.")
        self.tap("Agregar música")
        self.tap("Listas")
        self.see("Vacía")
        self.tap("Para correr")
        until("las tres canciones", lambda: len(self.songs()) == 3, 60)
        self.see("3 canciones")  # ya no dice cuánto pesa: ya está aquí
        self.tap("Para correr")
        self.see("Reproducir")
        self.tap("Reproducir")
        until("que suene", lambda: session()[:2] == ("PLAYING", "Norte"))
        self.see("Norte, Los Faros")
        w = windows()
        x, y = w["Siguiente"]
        sh(f"input tap {x} {y}")
        until("la siguiente", lambda: session()[1] == "Sol")
        x, y = w["Pausar"]
        sh(f"input tap {x} {y}")
        until("la pausa", lambda: session()[0] == "PAUSED")

    def test_a_disc_gets_its_color(self):
        self.bring("Marea alta")
        x, y = self.find("Marea alta")
        at, w, _ = screen()
        got, want = at(w // 2, y - 34), (0xb0, 0x3a, 0x2e)
        self.assertTrue(near(got, want, 40), got)
        c = self.crate()[0]["colors"].popitem()[1]
        self.assertTrue(near((c >> 16 & 255, c >> 8 & 255, c & 255), want), hex(c & 0xFFFFFF))

    def test_the_screen_can_turn_off(self):
        self.tap("Agregar música")
        self.tap("Todos los discos")
        self.tap("Faro largo")
        key("SLEEP")
        until("las dos canciones", lambda: len(self.songs()) == 2, 60)
        key("WAKEUP")

    def test_volume_with_the_bezel(self):
        if sdk() < 35:
            self.skipTest("este Android no sabe simular el bisel")
        self.bring("Faro largo")
        self.tap("Faro largo")
        self.tap("Reproducir")
        until("que suene", lambda: session()[0] == "PLAYING")
        level = lambda: int(re.search(r"\d+", sh("cmd media_session volume --stream 3 --get | grep -o 'volume is [0-9]*'"))[0])
        was = level()
        for _ in range(3):
            self.turn(-1)  # como las manecillas
        self.assertEqual(level(), was + 3)
        for _ in range(3):
            self.turn(1)
        self.assertEqual(level(), was)
        x, y = windows()["Volumen"]
        sh(f"input tap {x} {y}")
        x, y = self.see("Subir el volumen")
        sh(f"input tap {x} {y}")
        until("un paso más", lambda: level() == was + 1)
        self.see("Siguiente")  # al rato vuelven a cambiar de canción

    def test_it_remembers_where_it_was(self):
        self.bring("Faro largo")
        self.tap("Faro largo")
        self.tap("Sur")
        until("que lleve un rato", lambda: session()[0] == "PLAYING" and session()[2] > 5)
        key("MEDIA_PAUSE")
        until("la pausa", lambda: session()[0] == "PAUSED")
        at = session()[2]
        time.sleep(1)
        sh(f"am force-stop {APP}")
        self.open("Home")
        self.see("En pausa")
        self.tap("Sur")
        self.see("Sur, Los Faros")
        x, y = windows()["Reproducir"]
        sh(f"input tap {x} {y}")
        until("que siga", lambda: session()[0] == "PLAYING")
        self.assertEqual(session()[1], "Sur")
        self.assertTrue(at - 1 <= session()[2] <= at + 6, (at, session()))

    def test_what_was_heard_reaches_the_computer(self):
        self.bring("Marea alta")
        plays = lambda: surco.sub_plays().get(self.key["Uno"], (0,))[0]
        was = plays()
        self.tap("Marea alta")
        self.tap("Uno")
        until("que suene", lambda: session()[:2] == ("PLAYING", "Uno"))
        began = time.time()
        until("que termine", lambda: session()[1] == "Tres", 30)
        key("MEDIA_PAUSE")
        self.open("Settings")
        self.tap("Actualizar ahora")
        until("que se cuente", lambda: plays() == was + 1)
        self.assertAlmostEqual(surco.plays_all()[self.key["Uno"]][1], began, delta=3)  # cuándo sonó, no cuándo lo contó

    def test_removing(self):
        self.bring("Marea alta", "Faro largo")
        self.tap("Marea alta")
        self.tap("Uno")
        until("que suene", lambda: session()[0] == "PLAYING")
        key("BACK")
        self.tap("Quitar del reloj")
        self.assertEqual(len(self.songs()), 5)  # todavía no
        self.tap("¿Seguro? Toca otra vez")
        until("que se vaya", lambda: len(self.songs()) == 2)
        self.see("Faro largo")
        self.assertNotIn("Marea alta", windows())
        until("que deje de sonar", lambda: session()[0] != "PLAYING")

    def test_a_damaged_file_is_skipped(self):
        self.bring("Marea alta")
        sh(f"am force-stop {APP}; for f in {DATA}/files/caja/musica/{self.song('Uno')}*; do echo nada > $f; done")
        self.open("Home")
        self.tap("Marea alta")
        self.tap("Uno")
        until("la que sigue", lambda: session()[:2] == ("PLAYING", "Dos"))

    def song(self, title):
        return next(i for i, t in self.crate()[0]["songs"].items() if t[0] == title)

    def test_new_songs_of_a_list(self):
        self.tap("Agregar música")
        self.tap("Listas")
        self.tap("Para correr")
        until("las tres", lambda: len(self.songs()) == 3, 60)
        surco.pl_action(self.jog, "add", {"keys": [self.key["Dos"]]})
        try:
            until("que termine", lambda: "Loader" not in sh(f"dumpsys activity services {APP} | grep ServiceRecord"))
            sh(f"cmd jobscheduler run -f {APP} 1")  # la vuelta de cada día, sin que nadie la pida
            until("la nueva", lambda: len(self.songs()) == 4, 60)
        finally:
            surco.pl_action(self.jog, "remove", {"positions": [3]})

    def test_the_computer_is_off(self):
        self.bring("Marea alta")
        self.serve(False)
        try:
            self.open("Settings")
            self.tap("Actualizar ahora")
            self.see(re.compile("encendida"), timeout=30)
        finally:
            self.serve(True)
        self.open("Home")
        self.tap("Intentar otra vez")
        until("que se quite el aviso", lambda: not any("encendida" in t for t in windows()))

    def test_they_changed_the_password(self):
        self.bring("Marea alta")
        self.pc = surco.sub_post("newkey", {})
        type(self).pc = self.pc
        self.open("Settings")
        self.tap("Actualizar ahora")
        self.see("La contraseña no es la que dice tu computadora.")
        self.open("Home")
        self.tap("Conectar mi computadora")
        surco.sub_post("meet", {"open": True})
        a = until("que pida entrar", lambda: next(iter(surco.sub_state()["meet"]["asks"]), None), 60)
        surco.sub_post("answer", {"id": a["id"], "ok": True})
        self.see("Listas")
        self.assertEqual(len(self.songs()), 3)  # lo que llevaba ahí sigue

    def test_headphones_wake_the_closed_app(self):
        self.bring("Faro largo")
        self.tap("Faro largo")
        self.tap("Sur")
        until("que lleve un rato", lambda: session()[0] == "PLAYING" and session()[2] > 5)
        key("MEDIA_PAUSE")
        until("la pausa", lambda: session()[0] == "PAUSED")
        at = session()[2]
        key("HOME")
        sh(f"am stop-app {APP} >/dev/null 2>&1 || kill $(pidof {APP})")
        until("que Android cierre la app", lambda: not sh(f"pidof {APP}"))
        time.sleep(1.5)  # Android tarda un momento en saber que ya no está
        key("MEDIA_PLAY")
        until("que siga", lambda: session()[:2] == ("PLAYING", "Sur"))
        self.assertTrue(at - 1 <= session()[2] <= at + 6, (at, session()))

    def test_the_computer_has_another_address(self):
        sh(f"am force-stop {APP}")
        self.put("no_backup/pc.json", {"pc": {"name": "Mi PC", "url": self.url().replace("4533", "9"), "key": self.pc["password"]}})
        self.open("Home")
        self.bring("Marea alta")
        self.assertEqual(json.loads(sh(f"cat {DATA}/no_backup/pc.json"))["pc"]["url"], self.url())


class Shop(Base):
    @classmethod
    def more(cls):
        d = os.path.join(cls.d, "Zeta")
        os.mkdir(d)
        for i in range(101):
            sample("mp3", d, name=f"{i:03}", title=f"Canción {i:03}", artist="Zeta", album=f"Disco {i:03}")

    def test_more_than_a_page(self):
        self.tap("Agregar música")
        self.tap("Todos los discos")
        self.see("Verano")
        for _ in range(60):
            self.turn(-20)
            w = windows()
            if "Ver más" in w:
                break
        x, y = w["Ver más"]
        sh(f"input tap {x} {y}")
        self.find("Disco 100")

    def test_search(self):
        self.tap("Agregar música")
        self.tap("Buscar un disco")
        self.type("marea")
        self.see("Marea alta")
        self.assertNotIn("Verano", windows())
        self.tap("Marea alta")
        until("las tres", lambda: len(self.songs()) == 3, 60)

    def test_nothing_found(self):
        self.tap("Agregar música")
        self.tap("Buscar un disco")
        self.type("xyzxyz")
        self.see("No encontré ningún disco.")


class English(Base):
    def setUp(self):
        if sdk() < 33:
            self.skipTest("antes de Android 13 una app no puede tener su propio idioma")
        super().setUp()

    def fresh(self, linked):
        super().fresh(linked)
        sh(f"cmd locale set-app-locales {APP} --locales en-US")
        sh(f"am force-stop {APP}")
        self.open("Home")

    def test_every_screen(self):
        self.see("Add music")
        seen = set()
        for name in ("Home", "Settings", "Shop"):
            self.open(name)
            for _ in range(3):
                seen |= set(windows())
                self.turn(-3)
        self.assertEqual([t for t in seen if SPANISH.search(t)], [])


if __name__ == "__main__":
    unittest.main()
