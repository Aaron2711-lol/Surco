"""El inglés: sale solo cuando el sistema no está en español, no le falta ningún texto y no sobra ninguno en web/en.json."""
import ast, glob, json, os, re, socket, subprocess, sys, tempfile, time, unittest
from html.parser import HTMLParser
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco, sample
from tests.browser import CHROME, Browser
from tests.test_app_page import SIM

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPANISH = re.compile(r"[áéíóúñ¿¡«»]|\b(el|la|los|las|una?|en|con|para|que|se|lo|es|su|sus|tu|tus|ya|sin|de|del|al|y|o|por|muy|hay|este|esta|ese|esa|varios|"
                     r"pistas?|discos?|listas?|carpetas?|archivos?|etiquetas?|buscar|agregar|quitar|cerrar|guardar|reproducir|pausar|letra|estante|cambiar)\b", re.I)


def read(*path):
    with open(os.path.join(REPO, *path), encoding="utf-8") as f:
        return f.read()


def english():
    return json.loads(read("web", "en.json"))


def tagged(src):
    """Los tr`…` de la página: cada dato, ${…}, queda como {0}, {1}…"""
    for m in re.finditer(r"\btr`", src):
        i, key, n = m.end(), "", 0
        while src[i] != "`":
            if src.startswith("${", i):
                depth, i = 1, i + 2
                while depth:
                    depth += {"{": 1, "}": -1}.get(src[i], 0)
                    i += 1
                key, n = key + "{%d}" % n, n + 1
            else:
                key, i = key + src[i], i + 1
        yield key


class Fixed(HTMLParser):
    """Los textos que ya vienen escritos en la página: lo que se lee, lo que oye un lector de pantalla y lo que sugiere un campo."""

    def __init__(self, src):
        super().__init__()
        self.found, self.mute = set(), False
        self.feed(src)

    def handle_starttag(self, tag, attrs):
        self.mute = tag in ("script", "style")
        self.found |= {v for k, v in attrs if k in ("aria-label", "placeholder", "title")}

    def handle_endtag(self, tag):
        self.mute = False

    def handle_data(self, text):
        if not self.mute and re.search(r"[^\W\d_]{2}", text):
            self.found.add(" ".join(text.split()))


def page_texts():
    src = read("web", "index.html")
    js = src[src.rindex("<script>"):]
    plain = {m[2] for m in re.finditer(r"\btr\((['\"])((?:(?!\1).)*)\1", js)}
    pairs = re.findall(r"\bmany\([^']*?'([^']*)','([^']*)'", js)
    return set(tagged(js)) | plain | {x for p in pairs for x in p} | (Fixed(src[:src.rindex("<script>")]).found - {"Surco", "USB bit-perfect", "Auto", "ListenBrainz", "Last.fm", "Token"})


def server_texts():
    src = read("surco.py")
    calls = {n.args[0].value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr"
             and isinstance(n.args[0], ast.Constant)}
    return calls | set(re.findall(r"\{\{(.+?)\}\}", surco.SUB_PAGE)) | set(surco.UNNAMED)


def app_code():
    """El código de la app, sin comentarios. Un texto como "*/*" no empieza ninguno."""
    skip = re.compile(r"""(/\*.*?\*/|//[^\n]*|@Deprecated\([^\n]*)|"{3}.*?"{3}|"(?:\\.|[^"\\\n])*"|'(?:\\.[^']*|[^'\\])'""", re.S)
    return {f: skip.sub(lambda m: "" if m[1] else m[0], read(f))
            for part in ("core", "app", "reloj") for f in glob.glob(f"{REPO}/android/{part}/src/main/kotlin/**/*.kt", recursive=True)}


APP_TEXT = re.compile(r'\btr\(\s*"((?:[^"\\]|\\.)*)"|\bmany\([^"]*"([^"]*)", "([^"]*)"')


def app_texts():
    return {x.replace('\\"', '"') for src in app_code().values() for m in APP_TEXT.findall(src) for x in m if x}


class Texts(unittest.TestCase):
    """El código contra web/en.json, sin correr nada."""

    def test_every_text_has_its_english(self):
        used = page_texts() | server_texts() | app_texts()
        self.assertEqual(sorted(used - english().keys()), [], "falta en web/en.json")
        self.assertEqual(sorted(english().keys() - used), [], "sobra en web/en.json")

    def test_the_same_data_in_both(self):
        data = lambda s: sorted(re.findall(r"\{\d\}", s))
        for es, en in english().items():
            self.assertEqual(data(es), data(en), es)
            self.assertIsNone(SPANISH.search(en), en)
            self.assertNotRegex(en, r"</script|<!--")  # va dentro de la página

    def test_no_message_forgets_its_english(self):
        """Un texto nuevo de surco.py que no pase por tr() saldría en español en todas partes."""
        tree = ast.parse(read("surco.py"))
        skip = {id(x) for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" for x in ast.walk(n)}
        skip |= {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                 and n.body and isinstance(n.body[0], ast.Expr)}
        left = [f"{n.lineno}: {n.value}" for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in skip and SPANISH.search(n.value) and " " in n.value.strip() and n.value not in surco.UNNAMED
                and not re.search(r"SELECT|INSERT|UPDATE |DELETE|CREATE|[\\^]s|^#|<|^Surco/1\.0|^Blues,", n.value)]
        self.assertEqual(left, [])

    def test_the_app_does_not_forget_either(self):
        """Lo mismo para Kotlin: un texto entre comillas con palabras en español tiene que ir en tr() o en many()."""
        inside = {"Una etiqueta no mide $len bytes", "Sin portada", "varios artistas", "Contestó demasiado",
                  "No se pudo dibujar el widget", "Android no dejó empezar la música"}  # nadie los lee, o solo quien revise el registro
        left = [f"{os.path.basename(f)}: {s}" for f, src in app_code().items() for s in re.findall(r'"((?:[^"\\\n]|\\.)*)"', APP_TEXT.sub("", src))
                if SPANISH.search(s) and " " in s.strip() and s not in surco.UNNAMED and s not in inside
                and not re.search(r"SELECT|INSERT|DELETE|UPDATE |CREATE|^# |^<|\bTEXT\b|^Blues,|^Psychedelic,", s)]
        self.assertEqual(left, [])


class System(unittest.TestCase):
    """De dónde sale el idioma del sistema."""

    def spanish(self, system="Linux", **env):
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("platform.system", return_value=system):
            return surco.in_spanish()

    def test_linux(self):
        self.assertTrue(self.spanish(LANG="es_MX.UTF-8"))
        self.assertTrue(self.spanish(LANG="en_US.UTF-8", LC_ALL="es_ES.UTF-8"))
        self.assertTrue(self.spanish(LANG="en_US.UTF-8", LANGUAGE="es:en"))
        for env in ({"LANG": "en_US.UTF-8"}, {"LANG": "fr_FR.UTF-8"}, {"LANG": "es_MX.UTF-8", "LC_MESSAGES": "en_US.UTF-8"},
                    {"LANG": "es_MX.UTF-8", "LANGUAGE": "en:es"}, {"LANG": "C"}, {"LANG": "est"}, {}):
            self.assertFalse(self.spanish(**env), env)

    def test_mac(self):
        """Abierta desde Finder, una app no recibe LANG."""
        for said, es in (('(\n    "es-MX",\n    "en-MX"\n)\n', True), ('(\n    "en-MX",\n    "es-MX"\n)\n', False), ("", False)):
            with mock.patch("subprocess.run", return_value=mock.Mock(stdout=said)):
                self.assertEqual(self.spanish("Darwin"), es, said)

    def test_windows(self):
        for code, es in ((0x080A, True), (0x580A, True), (0x0C0A, True), (0x0409, False), (0x0403, False)):
            with mock.patch("ctypes.windll", create=True) as w:
                w.kernel32.GetUserDefaultUILanguage.return_value = code
                self.assertEqual(self.spanish("Windows"), es, hex(code))


def songs(d):
    """Música inventada sin una palabra en español, para que cualquier palabra en español sea de Surco."""
    for sub in ("tide", "mix", "loose"):
        os.mkdir(os.path.join(d, sub))
    for i, t in enumerate(("One", "Two", "Three"), 1):
        sample("flac", os.path.join(d, "tide"), name=f"{i:02} {t}", seconds=3, title=t, album="High Tide", artist="The Lanterns",
               track=str(i), genre="Rock", date="2020")
    for i in range(1, 5):
        sample("mp3", os.path.join(d, "mix"), name=f"{i:02}", title=f"Song {i}", album="Mixtape", artist=f"Band {i}", track=str(i % 3 or 3))
    sample("mp3_notag", os.path.join(d, "loose"), name="noise")


@unittest.skipUnless(sys.platform == "linux", "el instalador es para Linux")
class Installer(unittest.TestCase):
    def test_it_speaks_the_language_of_the_system(self):
        for lang, done, comment in (("en_US.UTF-8", "Done. Open Surco", "Comment=Your music, filed like a record collection\n"),
                                    ("es_MX.UTF-8", "Listo. Abre Surco", "Comment[es]=Tu música, archivada como una colección de discos\n")):
            home = tempfile.mkdtemp()
            said = subprocess.run(["bash", os.path.join(REPO, "install.sh")], capture_output=True, text=True, check=True,
                                  env={"PATH": os.environ["PATH"], "HOME": home, "XDG_DATA_HOME": home + "/share", "LANG": lang}).stdout
            self.assertTrue(said.startswith(done), said)
            if lang.startswith("en"):
                self.assertIsNone(SPANISH.search(said), said)
            with open(home + "/share/applications/surco.desktop", encoding="utf-8") as f:
                self.assertIn(comment, f.read())
            self.assertTrue(os.path.isfile(home + "/share/surco/app/web/en.json"))


class Running(unittest.TestCase):
    """Surco de verdad, abierto en una computadora que está en inglés."""

    @classmethod
    def setUpClass(cls):
        cls.d, cls.data = tempfile.mkdtemp(), tempfile.mkdtemp()
        songs(cls.d)
        with socket.socket() as a, socket.socket() as b:
            a.bind(("127.0.0.1", 0)); b.bind(("127.0.0.1", 0))
            cls.port, cls.other = a.getsockname()[1], b.getsockname()[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.env = {k: v for k, v in os.environ.items() if k not in ("LC_ALL", "LC_MESSAGES", "LANGUAGE")}
        cls.env.update(LANG="en_US.UTF-8", XDG_DATA_HOME=cls.data, SURCO_MB_BASE="http://127.0.0.1:9", SURCO_GH_API="http://127.0.0.1:9")
        cls.p = subprocess.Popen([sys.executable, "-W", "ignore", os.path.join(REPO, "surco.py"), "--no-window", "--port", str(cls.port), "--music", cls.d],
                                 env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 30
        while True:
            try:
                if len(cls.get("/api/library")["albums"]) == 3:
                    return
            except OSError:
                pass
            if time.time() > end:
                raise AssertionError("Surco no abrió la biblioteca")
            time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.p.terminate(); cls.p.wait(10)

    @classmethod
    def get(cls, path, base=None):
        b = urlopen((base or cls.base) + path, timeout=10).read().decode()
        return json.loads(b) if path.startswith("/api/") else b

    def post(self, path, body):
        try:
            r = urlopen(Request(self.base + path, json.dumps(body).encode(), {"X-Surco": "1", "Content-Type": "application/json"}), timeout=10)
        except HTTPError as e:
            r = e
        return json.loads(r.read())


class Server(Running):
    def test_the_page_says_its_language(self):
        html = self.get("/")
        self.assertIn('<html lang="en">', html)
        self.assertEqual(json.loads(re.search(r'<script id="en" type="application/json">(.*?)</script>', html, re.S)[1]), english())

    def test_names_that_surco_makes_up(self):
        """Se ven en inglés, pero los identificadores son los de siempre: si cambias el idioma no pierdes nada."""
        al = {a["title"]: a for a in self.get("/api/library")["albums"]}
        self.assertEqual((al["Mixtape"]["artist"], al["Mixtape"]["genre"]), ("Various artists", "Uncategorized"))
        self.assertEqual(al["Mixtape"]["id"], surco.unique_ids([(surco.id_key("Varios artistas", "Mixtape"), ("", ""))], 12)[0])
        self.assertTrue(al["Mixtape"]["tracks"][0]["pk"].startswith("varios artistas|"))
        self.assertEqual(self.post("/api/playlists/star", {"keys": [al["High Tide"]["tracks"][0]["pk"]], "on": True})["playlist"]["name"], "Favorites")

    def test_messages(self):
        self.assertEqual(self.post("/api/dirs", {"dirs": ["/nowhere"]})["error"], "That folder doesn’t exist: /nowhere")
        self.post("/api/meta/config", {"enabled": True})
        said = json.dumps(self.get("/api/meta"), ensure_ascii=False) + urlopen(self.base + "/api/meta/csv", timeout=10).read().decode()
        self.assertIn("repeated track numbers", said)
        self.assertIsNone(SPANISH.search(said), said)

    def test_the_page_for_the_phone(self):
        self.post("/api/subsonic/config", {"enabled": True, "port": self.other})
        html = self.get("/", f"http://127.0.0.1:{self.other}")
        self.assertIn('<html lang="en">', html)
        self.assertIn("Connect to Surco", html)
        text = Fixed(html).found | set(re.findall(r"'([^']{12,})'", html))
        self.assertEqual([t for t in text if SPANISH.search(t)], [])
        self.assertNotIn("{{", html)

    def test_the_command_line(self):
        said = subprocess.run([sys.executable, os.path.join(REPO, "surco.py"), "--help"], env=self.env, capture_output=True, text=True).stdout
        self.assertIn("Music folder", said)
        self.assertIsNone(SPANISH.search(said), said)


# todo lo que hay en la página: lo que se lee, lo que oye un lector de pantalla y lo que sugieren los campos, a la vista o no
READ = """(()=>{const W=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT),out=new Set([document.title]);
for(let n;n=W.nextNode();)if(n.nodeType===3){if(!/^(SCRIPT|STYLE)$/.test(n.parentNode.tagName))out.add(n.data.trim())}
 else for(const a of['aria-label','placeholder','title'])if(n.getAttribute(a))out.add(n.getAttribute(a));
return[...out]})()"""


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Page(Running):
    """La página en inglés: ni una palabra en español en ningún rincón."""
    init = ""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.b = Browser(init=cls.init)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        super().tearDownClass()

    def setUp(self):
        self.b.cmd("Storage.clearDataForOrigin", origin=self.base, storageTypes="local_storage")
        self.b.errors.clear()
        self.b.open(self.base + "/", ready="document.querySelectorAll('.spine[data-id]').length===3")
        news = json.dumps(self.get("/api/releases")["enabled"])  # test_add_ons lo deja encendido: al salir, el botón de Novedades mueve a los de junto
        self.b.wait(f"document.querySelector('#newsBtn').hidden!=={news}")

    def tearDown(self):
        self.assertEqual(self.b.errors, [])

    def clean(self, where):
        self.assertEqual([x for x in self.b.js(READ) if SPANISH.search(x) and not x.startswith("/")], [], where)

    def go(self, *steps):
        """Cada paso: algo que tocar y algo que debe leerse después; tras cada uno, nada en español."""
        for sel, text in steps:
            self.b.tap(sel)
            self.b.wait(f"document.body.innerText.toLowerCase().includes({json.dumps(text.lower())})")
            self.clean(sel)

    def test_shelf(self):
        self.assertEqual(self.b.js("document.documentElement.lang"), "en")
        self.assertRegex(self.b.text("#stats"), r"^3 albums · 8 tracks · 0 min · \d+% lossless$")
        self.assertIn("Where does your music live?", self.b.js(READ))
        self.clean("estante")
        self.go(('#sort [data-s="artist"]', "Various artists"), ('#sort [data-s="plays"]', "Yet to discover"), ('#view [data-v="pile"]', "The Lanterns"),
                ('#view [data-v="shelf"]', "Mixtape"), ('#sort [data-s="genre"]', "Uncategorized"), ("#setBtn", "Music folders"), ("#setBtn", "Mixtape"))
        self.b.js("const q=document.querySelector('#q');q.value='zzz';q.dispatchEvent(new Event('input'))")
        self.b.wait("document.body.innerText.includes('No album matches your search.')")
        self.clean("búsqueda")

    def test_a_record(self):
        self.go(('.spine[aria-label^="High Tide, by"]', "Track list"), ('[data-more="0"]', "Play next"), ('#menu [role=menuitem]', "0:03"),
                ("#rLyr", "This track has no lyrics"), ("#lyClose", "Track list"), ("#rAdd", "Add 3 tracks to"))
        self.b.key("Escape")
        self.go(("#rLater", "3 tracks will play after this one."))

    def test_playlists(self):
        self.go(('#view [data-v="lists"]', "Gather tracks"), ("#lists .btn[data-new]", "Give the crate a name."))
        self.b.js("document.querySelector('#askV').value='Night drive'")
        self.go(("#askOk", "This crate is empty"), ("[data-back]", "1 crate of records"))
        keys = [t["pk"] for a in self.get("/api/library")["albums"] if a["title"] == "High Tide" for t in a["tracks"]]
        pl = self.post("/api/playlists", {"name": "Late", "keys": keys + ["x|y|gone"]})["playlist"]
        self.b.open(self.base + "/", ready=f"!!document.querySelector('[data-pl=\"{pl['id']}\"]')")
        self.b.wait(f"document.querySelector('#newsBtn').hidden!=={json.dumps(self.get('/api/releases')['enabled'])}")
        self.go((f'[data-pl="{pl["id"]}"]', "1 isn’t in your library"), ('[data-act="rename"]', "Rename playlist"), ("#askNo", "run-out groove"),
                ('[data-plrm="0"]', "3 tracks"), ('[data-act="export"]', "Exported to"), ('[data-act="delete"]', "your music files aren’t touched"), ("#askOk", "Playlist “Late” deleted."))

    def test_add_ons(self):
        self.post("/api/subsonic/config", {"port": self.other})
        self.go(("#setBtn", "Online lyrics"), ("#updOn+span", "I couldn’t reach GitHub"), ("#lnOn+span", "Online lyrics are on."),
                ("#mtOn+span", "The metadata check is on"), ("#sbOn+span", "Connect your phone"), ("#relOn+span", "Pick my 30 most played"),
                ("#relTop", "artists chosen."), ("#relForget", "Your music and playlists aren’t touched."), ("#askNo", "Online lyrics"))
        self.go(('#view [data-v="news"]', "Choose artists"), ('#view [data-v="meta"]', "Find duplicates"), ('.mlist [data-ma]', "Ignore this album"),
                ("[data-mback]", "Warnings only"), ("[data-mdups]", "duplicate"))


class PageInTheApp(Page):
    """La misma página, dentro de la app de Android (simulada)."""
    init = SIM
    test_shelf = test_add_ons = test_playlists = None

    def send(self, **m):
        self.b.js(f"app.send({json.dumps(m)})")

    def test_sound(self):
        self.go(("#setBtn", "About Surco"))
        for on in (False, True):
            self.send(ev="sonido", parejo=on, mezcla=5 * on, medidas=2 + on, pistas=8)
            for how in ("sin", "no", "lista", "si", "pista", "fallo"):
                self.send(ev="salida", dac="Desk DAC", on=on, hz=96000, bits=24, estado=how)
                self.b.wait("document.querySelector('#usbSay').textContent.length>9")
                self.clean(how)
        self.b.wait("document.querySelector('#blendSay').textContent==='5 seconds of one over the other. Songs from the same album, in order, are left alone.'")
        self.clean("sonido")
        self.send(ev="salida", dac="Desk DAC", on=False, hz=96000, bits=24, estado="lista")
        self.b.wait("!document.querySelector('#usbOn').checked")
        self.b.tap("#usbOn+span")
        self.b.wait("document.querySelector('#toast').textContent.startsWith('I turned “Even volume” and “Crossfade” off:')")
        self.send(ev="apagada"); self.send(ev="muda")
        self.go(("#sleepBtn", "An hour and a half"))
        self.b.key("Escape")

    def test_a_phone_without_music(self):
        for status, text in (({"permiso": False}, "Give permission"), ({"permiso": True}, "I found no music")):
            self.b.js("app.status=" + json.dumps({"scanning": False, "version": 0, "dirs": [], "ffmpeg": True, **status}) + ";app.send({ev:'biblioteca'})")
            self.b.wait(f"document.querySelector('#drop').textContent.includes({json.dumps(text)})")
            self.clean(text)
