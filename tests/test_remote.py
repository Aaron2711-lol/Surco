"""Música de otro servidor (plan servidor-y-clientes, §4, fase C1): contra otro Surco de verdad y contra servidores de mentira que contestan distinto."""
import json, os, stat, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen
from tests.base import surco, sample
from tests.browser import CHROME, Browser
from tests.test_meta import library
from tests.test_subsonic import free_port

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JPG = b"\xff\xd8\xff\xe0" + b"portada" * 20


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def settle():
    end = time.time() + 20
    while surco.REM["busy"] or surco.STATE["scanning"]:
        if time.time() > end:
            raise AssertionError("El catálogo no terminó de leerse")
        time.sleep(0.02)


def connect(url, user="ana", password="clave"):
    r = surco.rem_post("connect", {"url": url, "user": user, "password": password})
    settle()
    return r


class Fake(BaseHTTPRequestHandler):
    """Un servidor Subsonic con 3 discos. Cada prueba cambia lo que haga distinto."""
    search, plain, sick, page = True, False, False, 2

    def log_message(self, *a):
        pass

    def say(self, status="ok", **kw):
        self.blob(json.dumps({"subsonic-response": {"status": status, "version": "1.16.1", **kw}}).encode(), "application/json")

    def blob(self, b, ctype, code=200, **head):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        for k, v in head.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        q = {k: v[-1] for k, v in parse_qs(urlparse(self.path).query, keep_blank_values=True).items()}
        m = urlparse(self.path).path.rsplit("/", 1)[1]
        self.server.asked.append((m, q, self.headers.get("Range")))
        if self.sick:
            return self.send_error(503)
        if self.plain and "t" in q:
            return self.say("failed", error={"code": 41, "message": "Token authentication not supported"})
        if q.get("p") != "enc:" + b"clave".hex() if self.plain else q.get("t") != surco.hashlib.md5(("clave" + q["s"]).encode()).hexdigest():
            return self.say("failed", error={"code": 40, "message": "Wrong username or password"})
        song = lambda a, n: {"id": f"s{a}-{n}", "albumId": f"a{a}", "title": f"Tema {n}", "album": f"Disco {a}", "artist": "Eva feat. Leo", "track": n,
                             "duration": 200, "suffix": "m4a" if a == 2 else "flac", "bitDepth": 24, "samplingRate": 96000, "size": 1000,
                             "created": "2024-05-06T07:08:09.123Z", "genre": "Rock"}
        if m == "getAlbumList2":
            o = int(q["offset"])
            return self.say(albumList2={"album": [{"id": f"a{a}", "name": f"Disco {a}", "artist": "Eva", "songCount": 2, "year": 2001, "coverArt": f"al-{a}"}
                                                  for a in range(3)][o:o + self.page]})
        if m == "search3":
            if not self.search:
                return self.say(searchResult3={})
            o = int(q["songOffset"])
            return self.say(searchResult3={"song": [song(a, n) for a in range(3) for n in (1, 2)][o:o + self.page]})
        if m == "getAlbum":
            return self.say(album={"id": q["id"], "song": [song(int(q["id"][1:]), n) for n in (1, 2)]})
        if m == "getCoverArt":
            return self.blob(JPG if q["id"] != "al-1" else b"<script>alert(1)</script>", "text/html")
        if m == "stream":
            if q["id"] == "s1-1":
                return self.say("failed", error={"code": 70, "message": "no existe"})
            return self.blob(b"abc", "audio/flac", 206, Content_Range="bytes 0-2/9") if self.headers.get("Range") else self.blob(b"abcdefghi", "audio/flac")
        self.say("failed", error={"code": 0, "message": "no lo conozco"}) if m != "ping" else self.say()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        library(self.d)
        self.addCleanup(surco.rem_post, "forget", {})

    def fake(self, **kw):
        srv, url = serve(type("H", (Fake,), kw))
        srv.asked = []
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv, url

    def page(self):
        srv, url = serve(surco.H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return url


class Catalog(Base):
    def shelf(self):
        return [(a["title"], a["artist"], len(a["tracks"])) for a in json.loads(surco.build_library()["json"])["albums"]]

    def test_the_whole_catalog_comes_page_by_page(self):
        srv, url = self.fake()
        connect(url)
        self.assertEqual(self.shelf(), [(f"Disco {i}", "Eva", 2) for i in range(3)])
        self.assertNotIn("getAlbum", {m for m, *_ in srv.asked})  # con search3 basta
        t = json.loads(surco.build_library()["json"])["albums"][0]["tracks"][0]
        self.assertEqual((t["src"], t["codec"], t["bits"], t["sr"], t["artist"]), ("remoto", "FLAC", 24, 96000, "Eva feat. Leo"))
        v = surco.STATE["version"]
        surco.scan()
        self.assertEqual(surco.STATE["version"], v)  # nada cambió: la ventana no vuelve a pedir todo

    def test_servers_without_empty_search_are_read_album_by_album(self):
        srv, url = self.fake(search=False)
        connect(url)
        self.assertEqual(len(self.shelf()), 3)
        self.assertEqual(sum(m == "getAlbum" for m, *_ in srv.asked), 3)

    def test_servers_without_token(self):
        srv, url = self.fake(plain=True)
        connect(url)
        self.assertEqual(len(self.shelf()), 3)

    def test_when_the_server_is_off_its_albums_stay(self):
        srv, url = self.fake()
        connect(url)
        srv.RequestHandlerClass.sick = True
        surco.scan()
        self.assertEqual(len(self.shelf()), 3)
        self.assertIn("503", surco.rem_state()["error"])
        srv.RequestHandlerClass.sick = False
        surco.scan()
        self.assertEqual(surco.rem_state()["error"], "")

    def test_an_album_in_both_places_shows_once(self):
        srv, url = self.fake()
        for n in (1, 2):
            sample("flac", self.d, name=str(n), title=f"Tema {n}", album="Disco 0", artist="Eva", track=str(n))
        sample("flac", os.path.join(self.d), name="x", title="Tema 1", album="Disco 2", artist="Eva", track="1")  # aquí le falta una
        connect(url)
        L = surco.build_library()
        srcs = sorted((a["title"], a["tracks"][0].get("src", "local")) for a in json.loads(L["json"])["albums"])
        self.assertEqual(srcs, [("Disco 0", "local"), ("Disco 1", "remoto"), ("Disco 2", "local"), ("Disco 2", "remoto")])
        self.assertEqual(L["tracks"][L["bypk"]["eva|disco 2|tema 1"]]["src"], "local")  # las listas prefieren la de la computadora

    def test_only_local_files_are_reviewed_exported_or_shared(self):
        srv, url = self.fake()
        sample("flac", self.d, name="1", title="Mía", album="Local", artist="Yo", track="1")
        connect(url)
        self.assertEqual({a["name"] for a in surco.sub_index()["albums"].values()}, {"Local"})
        self.assertEqual({t["title"] for t in surco.here_only()}, {"Mía"})
        surco.meta_dups()
        self.assertEqual(surco.META["dups"], [])
        far = next(t for t in surco.build_library()["tracks"].values() if t["src"] == "remoto")
        with self.assertRaises(surco.Bad):
            surco.meta_detail(far["aid"])
        pl = surco.pl_create("Mixta", [far["pk"], "yo|local|mía"])
        try:
            with open(surco.export_m3u(pl, self.d), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("# No está en la biblioteca", text)
            self.assertNotIn("remoto:", text)
        finally:
            surco.pl_do(pl["id"], "delete", {})

    def test_forget_leaves_nothing(self):
        srv, url = self.fake()
        connect(url)
        surco.rem_cover("al-0")
        surco.rem_post("forget", {})
        self.assertEqual(self.shelf(), [])
        self.assertNotIn("remote", surco.load_config())
        self.assertEqual(list(surco.CACHE.glob("portada-*")), [])

    def test_strange_answers_do_not_break_the_shelf(self):
        r = surco.rem_row({"id": 7, "title": None, "duration": "x", "track": -3, "size": 1e400, "suffix": "../..", "year": "nada", "created": "9999-99-99T99:99:99",
                           "genre": 5, "bitRate": None, "artist": ["x"]}, {})
        self.assertEqual((r["rid"], r["title"], r["duration"], r["track"], r["size"], r["codec"], r["mtime"]), ("7", "?", 0, 0, 0, "", 0))


class Connect(Base):
    def test_addresses(self):
        for given, want in (("192.168.1.20:4533", "http://192.168.1.20:4533"), (" https://casa.net/musica/ ", "https://casa.net/musica"),
                            ("http://x:4533/app/", "http://x:4533"), ("http://x/rest", "http://x")):
            self.assertEqual(surco.rem_url(given), want)
        for bad in ("", "ftp://x", "file:///etc/passwd", "http://", "http://a:b@x", "http://x:99999", "http://a b"):
            with self.assertRaises(surco.Bad, msg=bad):
                surco.rem_url(bad)

    def test_a_failed_connection_changes_nothing(self):
        srv, url = self.fake()
        connect(url)
        for bad, why in (({"password": "otra"}, "Usuario o contraseña"), ({"url": f"http://127.0.0.1:{free_port()}"}, "No pude conectar")):
            with self.assertRaises(surco.Bad) as e:
                surco.rem_post("connect", {"url": url, "user": "ana", "password": "clave", **bad})
            self.assertIn(why, str(e.exception))
        self.assertEqual(surco.rem_cfg()["password"], "clave")
        self.assertEqual(surco.rem_state()["n"], 6)

    def test_a_page_that_is_not_subsonic(self):
        class Web(Fake):
            def do_GET(self):
                self.blob(b"<html>hola", "text/html")
        srv, url = serve(Web)
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        with self.assertRaises(surco.Bad) as e:
            connect(url)
        self.assertIn("no es un servidor Subsonic", str(e.exception))

    def test_the_key_does_not_follow_a_redirect_elsewhere(self):
        got = []

        class Away(Fake):
            def do_GET(self):
                got.append(self.headers["Host"])
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/rest/ping?robado=1")
                self.end_headers()
        srv, url = serve(Away)
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        with self.assertRaises(surco.Bad):
            connect(url)
        self.assertEqual([h.split(":")[0] for h in got], ["127.0.0.1"])

    def test_the_password_stays_in_the_computer(self):
        srv, url = self.fake()
        connect(url)
        self.assertNotIn("clave", json.dumps(surco.rem_state()))
        self.assertNotIn("clave", json.dumps([q for _, q, _ in srv.asked]))  # ni viaja tal cual
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(surco.CONFIG).st_mode), 0o600)


class Play(Base):
    def test_audio_covers_and_range(self):
        srv, url = self.fake()
        connect(url)
        base, L = self.page(), surco.build_library()
        ids = {t["rid"]: t for t in L["tracks"].values()}
        r = urlopen(f"{base}/audio/{ids['s0-1']['id']}")
        self.assertEqual((r.status, r.read(), r.headers["Content-Type"]), (200, b"abcdefghi", "audio/flac"))
        r = urlopen(Request(f"{base}/audio/{ids['s0-1']['id']}", headers={"Range": "bytes=0-2"}))
        self.assertEqual((r.status, r.read(), r.headers["Content-Range"]), (206, b"abc", "bytes 0-2/9"))
        self.assertEqual(srv.asked[-1][2], "bytes=0-2")
        with self.assertRaises(HTTPError) as e:  # un error de Subsonic llega con estado 200: no es audio
            urlopen(f"{base}/audio/{ids['s1-1']['id']}")
        self.assertEqual(e.exception.code, 502)
        r = urlopen(f"{base}/cover/{ids['s0-1']['aid']}")
        self.assertEqual((r.read(), r.headers["Content-Type"]), (JPG, "image/jpeg"))
        with self.assertRaises(HTTPError) as e:  # lo que no es una imagen no llega a la ventana
            urlopen(f"{base}/cover/{ids['s1-1']['aid']}")
        self.assertEqual(e.exception.code, 502)
        n = len(srv.asked)
        urlopen(f"{base}/cover/{ids['s0-1']['aid']}").read()
        self.assertEqual(len(srv.asked), n)  # la portada ya estaba guardada

    def test_the_server_goes_away_while_open(self):
        srv, url = self.fake()
        connect(url)
        base, t = self.page(), next(iter(surco.build_library()["tracks"].values()))
        srv.RequestHandlerClass.sick = True
        for p in (f"/audio/{t['id']}", f"/cover/{t['aid']}"):
            with self.assertRaises(HTTPError) as e:
                urlopen(base + p)
            self.assertEqual(e.exception.code, 502)
        self.assertEqual(surco.find_lyrics(t)["plain"], "")


class RoundTrip(Base):
    """Contra otro Surco, con sus propios datos y en otro proceso."""
    @classmethod
    def setUpClass(cls):
        cls.home, cls.music = tempfile.mkdtemp(), tempfile.mkdtemp()
        sample("flac", cls.music, name="01", title="Lejos", album="Allá", artist="Mar", track="1", seconds=8, cover=True)
        sample("alac_m4a", cls.music, name="02", title="Manzana", album="Allá", artist="Mar", track="2", seconds=2)
        os.remove(os.path.join(cls.music, "_cover.png"))
        with open(os.path.join(cls.music, "01.lrc"), "w", encoding="utf-8") as f:
            f.write("[00:00.00]Primera\n[00:03.00]Segunda\n")
        port, cls.url = free_port(), None
        code = (f"import surco,threading,time\nsurco.save_config({{'dirs':[{cls.music!r}],'subsonic':{{'enabled':True,'key':'secreta','port':{port}}}}})\n"
                "surco.scan();surco.sub_apply();print('listo',flush=True)\ntime.sleep(600)")
        cls.p = subprocess.Popen([sys.executable, "-c", code], cwd=REPO, stdout=subprocess.PIPE, text=True,
                                 env={**os.environ, "XDG_DATA_HOME": cls.home, "APPDATA": cls.home, **({"HOME": cls.home} if sys.platform == "darwin" else {})})
        cls.p.stdout.readline()
        cls.url = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls):
        cls.p.kill(); cls.p.wait(); cls.p.stdout.close()

    def test_everything_arrives(self):
        connect(self.url, "surco", "secreta")
        T = {t["title"]: t for t in surco.build_library()["tracks"].values()}
        self.assertEqual(set(T), {"Lejos", "Manzana"})
        self.assertEqual((T["Lejos"]["codec"], T["Lejos"]["sr"], T["Manzana"]["codec"]), ("FLAC", 44100, "ALAC"))
        self.assertEqual([x["line"] for x in surco.find_lyrics(T["Lejos"])["synced"]], ["Primera", "Segunda"])
        base = self.page()
        with open(os.path.join(self.music, "01.flac"), "rb") as f:
            self.assertEqual(urlopen(f"{base}/audio/{T['Lejos']['id']}").read(), f.read())
        r = urlopen(f"{base}/audio/{T['Manzana']['id']}")
        self.assertEqual((r.headers["Content-Type"], r.read(4)), ("audio/flac", b"fLaC"))
        self.assertEqual(urlopen(f"{base}/cover/{T['Lejos']['aid']}").headers["Content-Type"].split("/")[0], "image")

    @unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
    def test_from_the_window(self):
        b = Browser()
        self.addCleanup(b.close)
        b.open(self.page() + "/", ready="!!document.querySelector('.ghost')")
        b.tap("#setBtn")
        b.js("document.querySelector('#rmOn').closest('label').scrollIntoView();document.querySelector('#rmOn').click()")
        b.js(f"(()=>{{const f=document.querySelector('#rmForm');f.url.value={json.dumps(self.url)};f.user.value='surco';f.password.value='mala';f.requestSubmit()}})()")
        b.wait("document.querySelector('#rmSay').textContent.includes('incorrectos')")
        b.js("(()=>{const f=document.querySelector('#rmForm');f.password.value='secreta';f.requestSubmit()})()")
        b.wait("document.querySelector('#rmSay').textContent.startsWith('2 pistas en')")
        self.assertEqual(b.js("document.querySelector('#rmForm').password.value"), "")
        b.tap("#setBtn")
        b.tap('.spine[aria-label^="Allá"]')
        b.tap("#rPlay")
        b.wait("document.querySelector('#bTitle').textContent==='Lejos'&&document.querySelector('#bCur').textContent>='0:01'")
        self.assertFalse([u for _, u in b.urls if self.url in u or "/api/shape/" in u])  # la ventana solo habla con Surco
        self.assertTrue(b.js("document.querySelector('#rMeta').hidden"))
        b.js("document.querySelector('#rClose').click();document.querySelector('#setBtn').click();document.querySelector('#rmOn').click()")
        b.tap("#askOk")
        b.wait("!document.querySelector('.spine[data-id]')&&document.querySelector('#rmBody').hidden")
        self.assertEqual(b.errors, [])


if __name__ == "__main__":
    unittest.main()
