"""El complemento de ListenBrainz en la computadora y la lista «Más escuchadas», contra un ListenBrainz de mentiras."""
import json, os, tempfile, threading, time, unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco, sample
from tests.brainz import Brainz
from tests.test_meta import library

DAY = 86400
THEN = 1_796_515_200  # un mediodía
UNO, DOS, TRES = "los faros|marea alta|uno", "los faros|marea alta|dos", "los faros|marea alta|tres"


class Names(unittest.TestCase):
    def test_the_same_song(self):
        """Cada app la llama a su manera."""
        for artist, title in (("Los Faros", "Uno (feat. Ana)"), ("Los Faros feat. Ana", "Uno"), ("LOS FAROS, Ana", "Uno - 2011 Remaster"), ("Los Faros & Ana", "UNO [Radio Edit]"),
                              ("Los Faros; Ana", "Úno - Single Version"), ("Los  Faros", "Uno (From \"Una película\") [Remastered]"), ("Los Faros x Ana", "Uno ft. Ana")):
            self.assertEqual(surco.lb_song(artist, title), surco.lb_song("Los Faros", "Uno"), (artist, title))
        self.assertEqual(surco.lb_song("Björk", "Don’t"), surco.lb_song("bjork", "Don't"))

    def test_another_recording(self):
        """En vivo, demo o remezcla no es la misma grabación."""
        for title in ("Uno (Live)", "Uno (Demo)", "Uno - En Vivo", "Uno - Ana Remix", "Uno (Acoustic Version)", "Uno (Parte 2)", "Uno Dos"):
            self.assertNotEqual(surco.lb_song("Los Faros", title), surco.lb_song("Los Faros", "Uno"), title)
        self.assertNotEqual(surco.lb_song("Ana", "Uno"), surco.lb_song("Los Faros", "Uno"))

    def test_nothing_is_left_without_a_name(self):
        for artist, title in (("東京", "雨"), ("!!!", "???"), ("& Ana", "(feat. Ana)")):
            self.assertNotEqual(surco.lb_song(artist, title).strip("|"), "")
        self.assertNotEqual(surco.lb_song("東京", "雨"), surco.lb_song("東京", "夜"))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hurry = mock.patch.object(surco, "LB_GAP", 0)
        hurry.start()
        cls.addClassCleanup(hurry.stop)
        d = tempfile.mkdtemp()
        for i, t in enumerate(("Uno", "Dos", "Tres"), 1):
            sample("mp3", d, name=f"{i:02} {t}", title=t, album="Marea alta", artist="Los Faros", track=str(i))
        os.mkdir(os.path.join(d, "Suelta"))
        sample("mp3_notag", os.path.join(d, "Suelta"), name="07 Sin datos")
        library(d)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        self.clean()
        self.site = Brainz()
        self.addCleanup(self.clean)
        self.addCleanup(self.site.stop)

    def clean(self):
        surco.save_config({k: v for k, v in surco.load_config().items() if k != "listenbrainz"})
        with surco.DBLOCK:
            for t in ("plays", "playlists", "playlist_items", "listens", "history"):
                surco.CON.execute(f"DELETE FROM {t}")
            surco.CON.commit()
        surco.LB.update(error="", free=0, read=0, songs=None)
        surco.LIB["json"] = b""

    def get(self, path):
        return json.loads(urlopen(self.base + path, timeout=10).read())

    def post(self, path, body):
        try:
            return json.loads(urlopen(Request(self.base + path, json.dumps(body).encode(), {"X-Surco": "1"}), timeout=10).read())
        except HTTPError as e:
            return json.loads(e.read())

    def state(self):
        return self.get("/api/listenbrainz")

    def connect(self, token="bueno"):
        """Como en la página: se pega el token y se espera a que conteste."""
        self.post("/api/listenbrainz/config", {"token": token, "url": f"http://127.0.0.1:{self.site.server_address[1]}"})
        end = time.time() + 20
        while (s := self.state())["busy"] or s.get("reading"):
            self.assertLess(time.time(), end)
            time.sleep(.02)
        surco.LB["free"] = 0
        return s

    def sent(self):
        return [x for kind, some, *_ in self.site.got for x in some]

    def top(self):
        """Lo que trae «Más escuchadas», o None si no está."""
        p = next((p for p in self.get("/api/playlists") if p.get("auto")), None)
        return p and [k.split("|")[2] for k in p["items"]]

    def shown(self):
        """Las reproducciones que enseña la página."""
        return {t["title"]: t["plays"] for a in self.get("/api/library")["albums"] for t in a["tracks"] if t["plays"]}


class Account(Base):
    def test_off_until_asked(self):
        self.post("/api/play", {"pk": UNO})
        surco.lb_round()
        self.assertEqual(self.state(), {"enabled": False, "user": "", "waiting": 0, "busy": False, "error": ""})
        self.assertTrue(self.post("/api/listenbrainz/config", {"enabled": True})["enabled"])
        self.post("/api/play", {"pk": UNO})  # todavía no hay cuenta
        surco.lb_round()
        self.assertEqual((self.state()["waiting"], self.site.asked, self.site.got), (0, [], []))

    def test_connecting(self):
        self.assertEqual(self.connect(" bueno "), {"enabled": True, "user": "ana", "waiting": 0, "busy": False, "error": ""})
        self.assertNotIn("bueno", json.dumps(self.state()))
        self.assertEqual(self.site.asked[0], "/1/validate-token")

    def test_a_wrong_token(self):
        self.assertEqual(self.post("/api/listenbrainz/config", {"token": "  "}), {"error": "Falta el token."})
        self.assertEqual(self.post("/api/listenbrainz/config", {"token": "a\r\nX: y"}), {"error": "Ese token no está bien copiado."})
        self.assertEqual(self.site.asked, [])
        s = self.connect("malo")
        self.assertEqual((s["user"], s["error"]), ("", "ListenBrainz no reconoce tu token. Cópialo otra vez."))
        self.connect()
        self.assertEqual(self.connect("malo")["user"], "ana")  # no se pierde el que servía

    def test_it_stops_working(self):
        """Cambió su token en ListenBrainz: hay que pedírselo otra vez, sin perder lo que esperaba."""
        self.connect()
        self.post("/api/play", {"pk": UNO})
        self.site.codes = [401]
        surco.lb_round()
        s = self.state()
        self.assertEqual((s["user"], s["waiting"], s["error"]), ("", 1, "ListenBrainz no reconoce tu token. Cópialo otra vez."))
        self.connect()
        self.assertEqual([t for t, _ in self.sent()], ["Uno"])


class Sending(Base):
    def test_what_is_sent(self):
        self.connect()
        self.post("/api/play", {"pk": UNO, "at": THEN})
        surco.lb_round()
        (kind, some, head, (one,)), = self.site.got
        self.assertEqual((kind, some), ("single", [("Uno", THEN)]))
        self.assertEqual((head["Authorization"], head["Content-Type"]), ("Token bueno", "application/json"))
        self.assertRegex(head["User-Agent"], r"^Surco/\d\S* \( https://github\.com/\S+ \)$")
        m = one["track_metadata"]
        self.assertEqual((m["artist_name"], m["track_name"], m["release_name"]), ("Los Faros", "Uno", "Marea alta"))
        info = m["additional_info"]
        self.assertAlmostEqual(info.pop("duration_ms"), 1000, delta=100)
        self.assertEqual(info, {"media_player": "Surco", "media_player_version": surco.VERSION, "submission_client": "Surco", "submission_client_version": surco.VERSION, "tracknumber": "1"})
        self.assertEqual(self.state()["waiting"], 0)

    def test_a_time_that_makes_no_sense(self):
        self.connect()
        for at in (None, "ayer", 5, time.time() + DAY, True):
            self.post("/api/play", {"pk": UNO, "at": at})
        surco.lb_round()
        for _, at in self.sent():
            self.assertAlmostEqual(at, time.time(), delta=30)
        self.assertEqual(len(self.sent()), 5)

    def test_what_has_no_artist_is_not_sent(self):
        """Lo que Surco deduce de las carpetas no es información: allá solo ensuciaría."""
        self.connect()
        for t in surco.build_library()["tracks"].values():
            if not t["raw"]["artist"]:
                self.post("/api/play", {"pk": t["pk"]})
        self.post("/api/play", {"pk": "nadie|nada|nunca"})
        self.assertEqual(self.state()["waiting"], 0)

    def test_without_internet_they_wait(self):
        self.connect()
        self.site.codes = [500]
        for i in range(3):
            self.post("/api/play", {"pk": UNO, "at": THEN + i})
        surco.lb_round()
        self.assertEqual((self.state()["waiting"], self.state()["error"]), (3, "ListenBrainz contestó con un error (500)."))
        port = self.site.server_address[1]
        self.site.stop()
        surco.LB["free"] = 0
        surco.lb_round()
        self.assertEqual((self.state()["waiting"], self.state()["error"]), (3, "No pude conectarme a ListenBrainz."))
        self.site = Brainz(port)
        surco.LB["free"] = 0
        surco.lb_round()
        self.assertEqual([(kind, some) for kind, some, *_ in self.site.got], [("import", [("Uno", THEN), ("Uno", THEN + 1), ("Uno", THEN + 2)])])
        self.assertEqual((self.state()["waiting"], self.state()["error"]), (0, ""))
        self.site.stop()
        self.site = Brainz()

    def test_one_they_refuse_does_not_stop_the_others(self):
        self.connect()
        self.site.refuse = {"Dos"}
        for i, pk in enumerate((UNO, UNO, DOS, TRES, TRES)):
            self.post("/api/play", {"pk": pk, "at": THEN + i})
        surco.lb_round()
        self.assertEqual(sorted(at - THEN for _, at in self.sent()), [0, 1, 3, 4])
        self.assertEqual((self.state()["waiting"], self.state()["error"]), (0, ""))

    def test_when_they_ask_to_slow_down(self):
        self.connect()
        self.site.codes = [429]
        self.post("/api/play", {"pk": UNO, "at": THEN})
        with mock.patch.object(surco.time, "sleep") as rest:
            surco.lb_round()
        self.assertAlmostEqual(rest.call_args[0][0], 2.1, delta=.2)
        self.assertEqual(self.sent(), [("Uno", THEN)])

    def test_it_goes_out_on_its_own(self):
        """Al terminar una canción, sin que nadie lo pida."""
        self.connect()
        worker = threading.Thread(target=surco.lb_worker, daemon=True)
        worker.start()
        try:
            self.post("/api/play", {"pk": UNO, "at": THEN})
            limit = time.time() + 10
            while not self.sent():
                self.assertLess(time.time(), limit)
                time.sleep(.05)
            self.assertEqual(self.sent(), [("Uno", THEN)])
        finally:
            with mock.patch.object(surco, "lb_round", side_effect=SystemExit):  # da vueltas para siempre: así se acaba
                surco.LB["wake"].set()
                worker.join(5)


class History(Base):
    """Lo que ya oyó, en Surco y en cualquier otra app."""
    def test_what_was_heard_elsewhere_counts(self):
        for i, (artist, title) in enumerate((("Los Faros", "Dos"), ("Los Faros feat. Ana", "Dos - 2011 Remaster"), ("Los Faros", "Tres"), ("Nadie", "Que no está"))):
            self.site.heard(THEN + i * DAY, artist, title)
        self.post("/api/play", {"pk": UNO, "at": THEN})
        self.assertEqual((self.top(), self.shown()), (["uno"], {"Uno": 1}))
        self.connect()
        self.assertEqual((self.top(), self.shown()), (["dos", "tres", "uno"], {"Uno": 1, "Dos": 2, "Tres": 1}))
        self.assertEqual(self.sent(), [])  # lo de antes de conectarse no se manda

    def test_what_sounds_here_is_not_counted_twice(self):
        """Lo que Surco manda regresa en el historial."""
        self.connect()
        for i in range(2):
            self.post("/api/play", {"pk": UNO, "at": THEN + i * 600})
            self.site.heard(THEN + i * 600, "Los Faros", "Uno", "Surco")
        self.site.heard(THEN + DAY, "Los Faros", "Uno")
        surco.LB["read"] = 0
        surco.lb_round()
        self.assertEqual(self.shown(), {"Uno": 3})

    def test_two_apps_that_tell_the_same_thing(self):
        """Hay quien tiene dos programas apuntando lo mismo, cada uno a su hora."""
        for d in range(2):
            for i in range(3):
                self.site.heard(THEN + d * DAY + i * 300, "Los Faros", "Uno", "Una app")
                self.site.heard(THEN + d * DAY + i * 300 + 240, "Los Faros, Ana", "Uno", "Otra app")
        self.site.heard(THEN + 2 * DAY, "Los Faros", "Uno", None)
        self.connect()
        self.assertEqual(self.shown(), {"Uno": 7})

    def test_a_long_history_comes_in_pages(self):
        self.site.most = 7
        for i in range(20):
            self.site.heard(THEN + i // 2 * DAY, "Los Faros", "Uno" if i % 2 else "Dos")
        self.connect()
        self.assertEqual(self.shown(), {"Uno": 10, "Dos": 10})

    def test_only_what_is_new_is_read_again(self):
        """Lo de los últimos días se vuelve a leer entero: hay apps que mandan lo suyo tarde, y él puede borrar algo allá."""
        self.site.heard(THEN - 30 * DAY, "Los Faros", "Uno")
        self.site.heard(THEN, "Los Faros", "Dos")
        self.site.heard(THEN - 100, "Los Faros", "Tres")
        self.connect()
        self.site.asked.clear()
        surco.lb_round()
        self.assertEqual(self.site.asked, [])  # todavía no toca
        self.site.listens.pop()
        self.site.heard(THEN - DAY, "Los Faros", "Uno")
        surco.LB["read"] = 0
        surco.lb_round()
        self.assertEqual(self.shown(), {"Uno": 2, "Dos": 1})
        self.assertIn(f"min_ts={THEN - 3 * DAY}", self.site.asked[0])

    def test_another_account(self):
        self.site.heard(THEN, "Los Faros", "Uno")
        self.site.heard(THEN, "Los Faros", "Dos", user="beto & co")
        self.connect()
        self.assertEqual(self.shown(), {"Uno": 1})
        self.connect("de-beto")
        self.assertEqual((self.state()["user"], self.shown()), ("beto & co", {"Dos": 1}))

    def test_turned_off_it_does_not_count(self):
        self.site.heard(THEN, "Los Faros", "Uno")
        self.connect()
        self.assertEqual(self.top(), ["uno"])
        self.post("/api/listenbrainz/config", {"enabled": False})
        self.assertEqual((self.top(), self.shown()), (None, {}))
        self.post("/api/listenbrainz/config", {"enabled": True})
        self.assertEqual(self.top(), ["uno"])


class Top(Base):
    """«Más escuchadas»: se arma sola."""
    def play(self, *keys):
        for i, k in enumerate(keys):
            self.post("/api/play", {"pk": k, "at": THEN + i})

    def test_order(self):
        """Primero las que más; si empatan, la más reciente. Lo que ya no está en la biblioteca no sale."""
        self.assertIsNone(self.top())
        self.play("nadie|nada|nunca", "nadie|nada|nunca", "nadie|nada|nunca")
        self.assertIsNone(self.top())
        self.play(UNO, DOS, UNO, TRES)
        p, *rest = self.get("/api/playlists")
        self.assertEqual(p, {"id": 0, "name": "Más escuchadas", "created": THEN + 3, "items": [UNO, TRES, DOS], "auto": True})
        self.assertEqual(rest, [])

    def test_only_thirty(self):
        self.assertEqual(surco.PL_TOP, 30)
        self.play(UNO, DOS, UNO, TRES)
        with mock.patch.object(surco, "PL_TOP", 2):
            self.assertEqual(self.top(), ["uno", "tres"])

    def test_it_goes_first_and_cannot_be_changed(self):
        self.play(UNO)
        mine = self.post("/api/playlists", {"name": "Más escuchadas", "keys": [DOS]})["playlist"]["id"]
        self.assertEqual([p["id"] for p in self.get("/api/playlists")], [0, mine])
        for act, body in (("rename", {"name": "x"}), ("delete", {}), ("add", {"keys": [DOS]}), ("remove", {"positions": [0]}), ("move", {"from": 0, "to": 0}), ("export", {})):
            self.assertEqual(self.post(f"/api/playlists/0/{act}", body), {"error": "Esa lista ya no existe."}, act)
        self.assertEqual(self.top(), ["uno"])

    def test_it_is_not_copied_with_the_others(self):
        """La copia .m3u8 es de las listas que hizo él."""
        self.play(UNO)
        self.post("/api/playlists", {"name": "Mía", "keys": [DOS]})
        d = tempfile.mkdtemp()
        with mock.patch.object(surco, "load_config", return_value={**surco.load_config(), "m3u_dir": d}):
            surco.m3u_sync()
        self.assertEqual(os.listdir(d), ["Mía.m3u8"])


if __name__ == "__main__":
    unittest.main()
