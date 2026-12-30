"""El complemento de Last.fm, contra un Last.fm de mentiras."""
import json, tempfile, threading, time, unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco, sample
from tests.browser import CHROME
from tests.lastfm import KEY, SECRET, LastFm
from tests.test_meta import library
from tests.test_page import PageBase

THEN = 1_796_515_200
UNO, DOS, CORTA = "los faros|marea alta|uno", "los faros|marea alta|dos", "los faros|marea alta|corta"


def clean():
    surco.save_config({k: v for k, v in surco.load_config().items() if k != "lastfm"})
    with surco.DBLOCK:
        surco.CON.execute("DELETE FROM scrobbles")
        surco.CON.commit()
    surco.LF.update(error="", token="", busy=False)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp()
        for i, (t, s) in enumerate((("Uno", 40), ("Dos", 40), ("Corta", 5)), 1):
            sample("mp3", d, name=f"{i:02} {t}", title=t, album="Marea alta", artist="Los Faros", track=str(i), seconds=s)
        library(d)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        clean()
        self.addCleanup(clean)
        self.site = LastFm()
        self.addCleanup(self.site.stop)
        web = mock.patch.object(surco.webbrowser, "open", return_value=True)
        self.web = web.start()
        self.addCleanup(web.stop)

    def state(self):
        return json.loads(urlopen(self.base + "/api/lastfm", timeout=10).read())

    def post(self, path, body):
        try:
            return json.loads(urlopen(Request(self.base + path, json.dumps(body).encode(), {"X-Surco": "1"}), timeout=10).read())
        except HTTPError as e:
            return json.loads(e.read())

    def done(self):
        end = time.time() + 10
        while (s := self.state())["busy"]:
            self.assertLess(time.time(), end)
            time.sleep(.02)
        return s

    def ask(self, key=KEY, secret=SECRET):
        self.post("/api/lastfm/config", {"key": key, "secret": secret, "url": self.site.url})
        return self.done()

    def connect(self):
        self.ask()
        self.site.allowed = True
        self.post("/api/lastfm/allowed", {})
        return self.done()

    def play(self, pk=UNO, at=THEN):
        self.post("/api/play", {"pk": pk, "at": at})

    def sent(self):
        return [(x["track"], int(x["timestamp"])) for some in self.site.got for x in some]


class Account(Base):
    def test_off_until_asked(self):
        self.play()
        surco.lf_round()
        self.assertEqual(self.state(), {"enabled": False, "user": "", "waiting": 0, "busy": False, "error": "", "allow": False})
        self.assertEqual(self.site.asked, [])

    def test_connecting(self):
        self.assertTrue(self.ask()["allow"])
        self.assertEqual(self.web.call_args[0][0], f"https://www.last.fm/api/auth/?api_key={KEY}&token=permiso")
        self.post("/api/lastfm/allowed", {})
        s = self.done()
        self.assertEqual((s["user"], s["allow"], s["error"]), ("", True, "Todavía no le das permiso en la página de Last.fm."))
        self.site.allowed = True
        self.post("/api/lastfm/allowed", {})
        s = self.done()
        self.assertEqual((s["user"], s["allow"], s["error"]), ("ana", False, ""))
        for hidden in (KEY, SECRET, "sesion"):
            self.assertNotIn(hidden, json.dumps(s))

    def test_a_wrong_key(self):
        self.connect()
        self.assertIn("32", self.post("/api/lastfm/config", {"key": "abc", "secret": SECRET})["error"])
        self.assertEqual(self.ask(key="c3" * 16)["error"], "Last.fm no reconoce esa clave. Cópiala otra vez.")
        s = self.ask(secret="c3" * 16)
        self.assertEqual((s["user"], s["error"]), ("ana", "Ese secreto no es el de esa clave. Cópialo otra vez."))  # sigue la de antes

    def test_the_permission_expires(self):
        self.ask()
        self.site.codes = [15]
        self.post("/api/lastfm/allowed", {})
        self.assertFalse(self.done()["allow"])

    def test_it_stops_working(self):
        """Le quitó el permiso en Last.fm: se le pide otra vez, sin perder lo que esperaba."""
        self.connect()
        self.play()
        self.site.codes = [9]
        surco.lf_round()
        s = self.state()
        self.assertEqual((s["user"], s["waiting"], s["error"]), ("", 1, "Last.fm ya no le da permiso a Surco. Conéctalo otra vez."))
        self.connect()
        self.assertEqual(self.sent(), [("Uno", THEN)])


class Sending(Base):
    def test_what_is_sent(self):
        self.connect()
        self.play()
        surco.lf_round()
        one = self.site.got[0][0]
        self.assertAlmostEqual(int(one.pop("duration")), 40, delta=1)
        self.assertEqual(one, {"artist": "Los Faros", "track": "Uno", "album": "Marea alta", "trackNumber": "1", "timestamp": str(THEN)})

    def test_the_short_ones_do_not_count(self):
        self.connect()
        self.play(CORTA)
        self.assertEqual(self.state()["waiting"], 0)

    def test_what_the_phone_played(self):
        """El teléfono se lo cuenta a la computadora, y ella a Last.fm."""
        self.connect()
        t = next(t for t in surco.build_library()["tracks"].values() if t["pk"] == UNO)
        with mock.patch.object(surco, "sub_get", return_value=t):
            surco.sub_call("scrobble", surco.SubQuery([("id", "x"), ("time", str(THEN * 1000)), ("c", "Surco Android")]))
        self.assertEqual(self.state()["waiting"], 1)

    def test_they_wait(self):
        self.connect()
        for i in range(120):
            self.play(at=THEN + i)
        for code in (500, 11, 16, 29, 33):
            self.site.codes = [code]
            surco.lf_round()
            s = self.state()
            self.assertEqual(s["waiting"], 120, code)
            self.assertTrue(s["error"], code)
        surco.lf_round()
        self.assertEqual([len(x) for x in self.site.got], [50, 50, 20])
        self.assertEqual([at - THEN for _, at in self.sent()], list(range(120)))
        self.assertEqual((self.state()["waiting"], self.state()["error"]), (0, ""))

    def test_one_they_refuse_does_not_stop_the_others(self):
        self.connect()
        self.site.refuse = {"Dos"}
        for i, pk in enumerate((UNO, UNO, DOS, UNO)):
            self.play(pk, THEN + i)
        surco.lf_round()
        self.assertEqual(sorted(at - THEN for _, at in self.sent()), [0, 1, 3])
        self.assertEqual(self.state()["waiting"], 0)


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Page(PageBase):
    def test_from_the_page(self):
        clean()
        self.addCleanup(clean)
        site = LastFm()
        self.addCleanup(site.stop)
        with mock.patch.object(surco, "LF_HOME", site.url), mock.patch.object(surco.webbrowser, "open", return_value=True):
            self.b.tap("#setBtn")
            self.b.tap("#lfAdd .sw")
            self.b.wait("!document.querySelector('#lfForm').hidden&&!document.querySelector('#lfBody').hidden")
            self.b.js(f"(()=>{{const f=document.querySelector('#lfForm');f.key.value='{KEY}';f.secret.value='{SECRET}'}})()")
            self.b.tap("#lfForm button")
            self.b.wait("!document.querySelector('#lfWait').hidden&&!document.querySelector('#lfDone').disabled")
            self.assertTrue(self.b.js("document.querySelector('#lfForm').hidden"))
            site.allowed = True
            self.b.tap("#lfDone")
            self.b.wait("document.querySelector('#lfSay').textContent==='Conectado como ana.'")
            self.assertEqual(self.b.js("document.querySelector('#lfForm').secret.value"), "")
            self.load()  # al volver a abrir Surco sigue ahí
            self.b.tap("#setBtn")
            self.b.wait("document.querySelector('#lfSay').textContent==='Conectado como ana.'&&document.querySelector('#lfOn').checked")


if __name__ == "__main__":
    unittest.main()
