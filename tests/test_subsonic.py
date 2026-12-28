"""Servidor para otras apps (plan servidor-y-clientes, §3, fases S1 a S3)."""
import hashlib, json, os, shutil, socket, stat, subprocess, tempfile, time, unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree
from tests.base import surco, sample
from tests.browser import CHROME, Browser
from tests.test_meta import library

NS = "{http://subsonic.org/restapi}"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.a = sample("flac", cls.d, name="01 a", title="Canción Uno", album="Ñandú", artist="Björk", track="1",
                       date="1999", genre="Pop", cover=True)
        sample("mp3", cls.d, name="02 b", title="Dos & <tres>", album="Ñandú", artist="Björk", track="2", date="1999", genre="Pop")
        os.mkdir(os.path.join(cls.d, "z"))
        sample("opus", os.path.join(cls.d, "z"), name="x", title="Solo", album="Zeta", artist="Ana", track="1", date="2020", genre="Rock")
        os.remove(os.path.join(cls.d, "_cover.png"))  # si no, Zeta la tomaría como portada de carpeta
        library(cls.d)
        surco.sub_set(port=free_port())
        cls.st = surco.sub_post("config", {"enabled": True})
        cls.base = f"http://127.0.0.1:{cls.st['port']}"

    @classmethod
    def tearDownClass(cls):
        surco.sub_post("config", {"enabled": False})

    def setUp(self):
        surco.SUB["fails"].clear()

    def raw(self, m, auth=None, **q):
        auth = {"u": "surco", "p": self.st["password"]} if auth is None else auth
        return urlopen(f"{self.base}/rest/{m}?" + urlencode({**auth, "c": "prueba", "v": "1.16.1", "f": "json", **q}, doseq=True),
                       timeout=20)

    def songs(self, name="Ñandú"):
        return self.call("getAlbum", id=self.album(name)["id"])["album"]["song"]

    def call(self, m, auth=None, **q):
        return json.loads(self.raw(m, auth, **q).read())["subsonic-response"]

    def album(self, name="Ñandú"):
        return next(a for a in self.call("getAlbumList2", type="alphabeticalByName")["albumList2"]["album"] if a["name"] == name)


class Auth(Base):
    def code(self, auth):
        r = self.call("ping", auth)
        return r["status"] if r["status"] == "ok" else r["error"]["code"]

    def test_all_ways_to_sign_in(self):
        k = self.st["password"]
        tok = hashlib.md5((k + "sal").encode()).hexdigest()
        self.assertEqual(self.code({"u": "surco", "p": k}), "ok")
        self.assertEqual(self.code({"u": "surco", "p": "enc:" + k.encode().hex()}), "ok")
        self.assertEqual(self.code({"u": "surco", "t": tok, "s": "sal"}), "ok")
        self.assertEqual(self.code({"apiKey": k}), "ok")

    def test_wrong_credentials(self):
        k = self.st["password"]
        for auth, code in (({"u": "surco", "p": "no"}, 40), ({"u": "otro", "p": k}, 40), ({"u": "surco", "p": "enc:zz"}, 40),
                           ({"u": "surco", "t": "0" * 32, "s": "x"}, 40), ({"apiKey": "ñ"}, 44), ({"apiKey": k, "u": "surco"}, 43),
                           ({"u": "surco"}, 10), ({"x": "1"}, 10)):
            self.assertEqual(self.code(auth), code, auth)

    def test_files_need_auth_too(self):
        i = next(iter(surco.build_library()["tracks"]))
        for m in ("stream", "download", "getCoverArt"):
            body = self.raw(m, {"u": "surco", "p": "no"}, id=i).read()
            self.assertEqual(json.loads(body)["subsonic-response"]["error"]["code"], 40)

    def test_too_many_failures_block(self):
        for _ in range(surco.SUB_FAILS):
            self.code({"u": "surco", "p": "no"})
        with self.assertRaises(HTTPError) as e:
            self.raw("ping")
        self.assertEqual(e.exception.code, 429)

    def test_only_rest_is_served(self):
        for p in ("/?x=1", "/index.html", "/api/ping", "/api/subsonic", "/api/library", "/rest/", "/rest/../api/ping", "/audio/x", "/cover/x"):
            with self.assertRaises(HTTPError) as e:
                urlopen(self.base + p, timeout=5)
            self.assertEqual(e.exception.code, 404, p)
        with self.assertRaises(HTTPError) as e:
            urlopen(Request(self.base + "/api/dirs", b"{}", {"X-Surco": "1"}), timeout=5)
        self.assertEqual(e.exception.code, 404)

    def test_new_password_replaces_old(self):
        old = self.st["password"]
        type(self).st = surco.sub_post("newkey", {})
        self.assertNotEqual(self.st["password"], old)
        self.assertEqual(self.code({"apiKey": old}), 44)
        self.assertEqual(self.code({"apiKey": self.st["password"]}), "ok")

    @unittest.skipIf(os.name == "nt", "permisos de Unix")
    def test_config_is_private(self):
        self.assertEqual(stat.S_IMODE(os.stat(surco.CONFIG).st_mode), 0o600)


class Browse(Base):
    def test_extensions_are_public(self):
        names = [x["name"] for x in self.call("getOpenSubsonicExtensions", {})["openSubsonicExtensions"]]
        self.assertIn("apiKeyAuthentication", names)

    def test_artist_album_song(self):
        ix = self.call("getArtists")["artists"]["index"]
        self.assertEqual([(i["name"], [a["name"] for a in i["artist"]]) for i in ix], [("A", ["Ana"]), ("B", ["Björk"])])
        ar = self.call("getArtist", id=ix[1]["artist"][0]["id"])["artist"]
        al = self.call("getAlbum", id=ar["album"][0]["id"])["album"]
        self.assertEqual((al["name"], al["year"], al["songCount"], al["genre"]), ("Ñandú", 1999, 2, "Pop"))
        s = al["song"][0]
        self.assertEqual((s["title"], s["track"], s["suffix"], s["contentType"], s["samplingRate"]),
                         ("Canción Uno", 1, "flac", "audio/flac", 44100))
        self.assertEqual(self.call("getSong", id=s["id"])["song"], s)
        self.assertNotIn(self.d, json.dumps(al))  # la ruta verdadera no sale

    def test_folder_browsing_for_old_apps(self):
        ar = self.call("getIndexes")["indexes"]["index"][1]["artist"][0]
        al = self.call("getMusicDirectory", id=ar["id"])["directory"]["child"][0]
        self.assertTrue(al["isDir"])
        self.assertEqual([s["title"] for s in self.call("getMusicDirectory", id=al["id"])["directory"]["child"]],
                         ["Canción Uno", "Dos & <tres>"])

    def test_album_lists(self):
        names = lambda **q: [a["name"] for a in self.call("getAlbumList2", **q)["albumList2"]["album"]]
        self.assertEqual(names(type="alphabeticalByName"), ["Ñandú", "Zeta"])
        self.assertEqual(names(type="alphabeticalByArtist"), ["Zeta", "Ñandú"])
        self.assertEqual(names(type="alphabeticalByName", size=1, offset=1), ["Zeta"])
        self.assertEqual(names(type="byYear", fromYear=2021, toYear=1990), ["Zeta", "Ñandú"])
        self.assertEqual(names(type="byGenre", genre="rock"), ["Zeta"])
        self.assertEqual(sorted(names(type="random")), ["Zeta", "Ñandú"])
        self.assertEqual(self.call("getAlbumList2", type="nada")["error"]["code"], 0)
        self.assertEqual(self.call("getAlbumList2")["error"]["code"], 10)

    def test_search(self):
        r = self.call("search3", query="cancion bjork")["searchResult3"]
        self.assertEqual([s["title"] for s in r["song"]], ["Canción Uno"])
        r = self.call("search3", query='""', songCount=2, songOffset=1)["searchResult3"]
        self.assertEqual((len(r["song"]), len(r["album"]), len(r["artist"])), (2, 2, 2))

    def test_genres_random_and_by_genre(self):
        g = {x["value"]: x["songCount"] for x in self.call("getGenres")["genres"]["genre"]}
        self.assertEqual(g, {"Pop": 2, "Rock": 1})
        self.assertEqual(len(self.call("getRandomSongs", size=2)["randomSongs"]["song"]), 2)
        self.assertEqual(self.call("getSongsByGenre", genre="Rock")["songsByGenre"]["song"][0]["title"], "Solo")

    def test_the_most_played(self):
        """«Más escuchadas» sale en todas las apps, la primera, y ninguna la puede cambiar."""
        a, b = self.songs()[:2]
        with surco.DBLOCK:
            surco.CON.execute("DELETE FROM plays")
            surco.CON.commit()
        self.addCleanup(lambda: (surco.CON.execute("DELETE FROM plays"), surco.CON.commit()))
        mine = self.call("createPlaylist", name="Otra", songId=[a["id"]])["playlist"]
        self.addCleanup(self.call, "deletePlaylist", id=mine["id"])
        self.assertFalse(mine["readonly"])
        self.assertFalse(any(p["readonly"] for p in self.call("getPlaylists")["playlists"]["playlist"]))
        self.call("scrobble", id=[a["id"], b["id"], b["id"]])
        top, *rest = self.call("getPlaylists")["playlists"]["playlist"]
        self.assertEqual((top["id"], top["name"], top["readonly"], top["songCount"]), ("0", "Más escuchadas", True, 2))
        self.assertIn(mine["id"], [p["id"] for p in rest])
        self.assertEqual([x["id"] for x in self.call("getPlaylist", id="0")["playlist"]["entry"]], [b["id"], a["id"]])
        for m, q in (("deletePlaylist", {"id": "0"}), ("updatePlaylist", {"playlistId": "0", "name": "x"}), ("createPlaylist", {"playlistId": "0", "songId": [a["id"]]})):
            self.assertEqual(self.call(m, **q)["error"]["code"], 70, m)

    def test_when_it_was_heard(self):
        """Quien lo tocó sin conexión dice después a qué hora fue."""
        a, b = self.songs()[:2]
        self.addCleanup(lambda: (surco.CON.execute("DELETE FROM plays"), surco.CON.commit()))
        with surco.DBLOCK:
            surco.CON.execute("DELETE FROM plays")
            surco.CON.commit()
        then = 1_796_515_200
        self.call("scrobble", id=[a["id"], b["id"], a["id"]], time=[then * 1000, "ayer", (then - 500) * 1000])
        last = {k: at for k, (_, at) in surco.plays_all().items()}
        self.assertEqual(last["björk|ñandú|canción uno"], then)  # la última, aunque se haya contado antes
        self.assertAlmostEqual(last["björk|ñandú|dos & <tres>"], time.time(), delta=20)
        self.assertEqual(self.call("getSong", id=a["id"])["song"]["played"], surco.sub_iso(then))
        self.assertNotIn("played", self.call("search3", query="solo")["searchResult3"]["song"][0])

    def test_what_goes_to_listenbrainz(self):
        """Lo que tocan otras apps también se apunta, a su hora. El teléfono solo iguala la cuenta: lo suyo lo manda él mismo."""
        a, then, sent = self.songs()[0], 1_796_515_200, []
        with mock.patch.object(surco, "lb_heard", side_effect=lambda *x: sent.append(x)):
            self.call("scrobble", id=a["id"], submission="false", c="Surco reloj")
            self.call("scrobble", id=a["id"], time=then * 1000, c="Surco Android")
            self.assertEqual(sent, [])
            self.call("scrobble", id=a["id"], time=then * 1000, c="Surco reloj")
        self.assertEqual(sent, [("björk|ñandú|canción uno", then)])

    def test_what_was_heard_elsewhere(self):
        """playCount es lo que se enseña; ownCount, lo que contó Surco: es lo único que se iguala con el teléfono."""
        a = self.songs()[0]
        song = lambda: {k: v for k, v in self.call("getSong", id=a["id"])["song"].items() if k in ("playCount", "ownCount")}
        self.addCleanup(lambda: (surco.CON.execute("DELETE FROM plays"), surco.CON.commit(), surco.lib_stale()))
        with surco.DBLOCK:
            surco.CON.execute("DELETE FROM plays")
            surco.CON.commit()
        self.call("scrobble", id=a["id"])
        self.assertEqual(song(), {"playCount": 1})
        with mock.patch.object(surco, "lb_songs", return_value={surco.lb_song("Björk", "Canción Uno"): (5, 1_796_515_200)}):
            surco.lib_stale()
            self.assertEqual(song(), {"playCount": 5, "ownCount": 1})

    def test_playlists_and_scrobble(self):
        s = self.call("getAlbum", id=self.album()["id"])["album"]["song"][1]
        pk = surco.build_library()["tracks"][s["id"]]["pk"]
        pid = surco.pl_create("Mi lista", [pk, "ya|no|existe"])["id"]
        self.assertIn("Mi lista", [p["name"] for p in self.call("getPlaylists")["playlists"]["playlist"]])
        self.assertEqual([x["id"] for x in self.call("getPlaylist", id=pid)["playlist"]["entry"]], [s["id"]])
        self.call("scrobble", id=s["id"], submission="false")
        self.assertEqual(self.call("getSong", id=s["id"])["song"]["playCount"], 0)
        self.call("scrobble", id=s["id"])
        self.assertEqual(self.call("getSong", id=s["id"])["song"]["playCount"], 1)
        self.assertEqual([a["name"] for a in self.call("getAlbumList2", type="recent")["albumList2"]["album"]], ["Ñandú"])

    def test_errors(self):
        self.assertEqual(self.call("getAlbum", id="nada")["error"]["code"], 70)
        self.assertEqual(self.call("getAlbum")["error"]["code"], 10)
        self.assertEqual(self.call("createShare")["error"]["code"], 0)

    def test_xml_is_the_default(self):
        root = ElementTree.fromstring(self.raw("getAlbum.view", id=self.album()["id"], f="xml").read())
        self.assertEqual((root.tag, root.get("status"), root.get("openSubsonic")), (NS + "subsonic-response", "ok", "true"))
        self.assertEqual([s.get("title") for s in root.iter(NS + "song")], ["Canción Uno", "Dos & <tres>"])
        g = ElementTree.fromstring(self.raw("getGenres", f="xml").read())
        self.assertEqual([x.text for x in g.iter(NS + "genre")], ["Pop", "Rock"])

    def test_post_form(self):
        body = urlencode({"apiKey": self.st["password"], "f": "json"}).encode()
        r = json.loads(urlopen(self.base + "/rest/ping", body, timeout=5).read())["subsonic-response"]
        self.assertEqual(r["status"], "ok")


class Files(Base):
    def test_stream_original_and_range(self):
        s = self.call("getAlbum", id=self.album()["id"])["album"]["song"][0]
        data = open(self.a, "rb").read()
        for m in ("stream", "download"):
            r = self.raw(m, id=s["id"])
            self.assertEqual((r.headers["Content-Type"], r.read()), ("audio/flac", data))
        url = f"{self.base}/rest/stream?" + urlencode({"apiKey": self.st["password"], "id": s["id"]})
        r = urlopen(Request(url, headers={"Range": "bytes=10-19"}), timeout=5)
        self.assertEqual((r.status, r.read()), (206, data[10:20]))

    def test_path_as_id_is_refused(self):
        for i in (self.a, "../../etc/passwd", "/etc/passwd"):
            for m in ("stream", "download", "getCoverArt"):
                self.assertEqual(self.call(m, id=i)["error"]["code"], 70)

    def test_a_file_that_is_not_there(self):
        """Una carpeta desconectada: la app tiene que entender que esa canción no se puede, y seguir con las demás."""
        s = self.call("getAlbum", id=self.album()["id"])["album"]["song"][0]
        os.rename(self.a, self.a + ".x")
        self.addCleanup(os.rename, self.a + ".x", self.a)
        for m, q in (("stream", {}), ("stream", {"format": "opus"}), ("stream", {"format": "raw"}), ("download", {})):
            self.assertEqual(self.call(m, id=s["id"], **q)["error"]["code"], 70, (m, q))

    def test_cover_and_thumbnail(self):
        al = self.album()
        r = self.raw("getCoverArt", id=al["coverArt"])
        self.assertTrue(r.headers["Content-Type"].startswith("image/"))
        r = self.raw("getCoverArt", id=al["coverArt"], size=300)
        self.assertEqual((r.headers["Content-Type"], r.read(2)), ("image/jpeg", b"\xff\xd8"))
        with mock.patch.object(surco, "has_ffmpeg", lambda: False):
            self.assertEqual(self.raw("getCoverArt", id=al["coverArt"], size=300).status, 200)
        self.assertEqual(self.call("getCoverArt", id=self.album("Zeta")["id"])["error"]["code"], 70)


class Write(Base):
    def titles(self, pid):
        return [x["title"] for x in self.call("getPlaylist", id=pid)["playlist"].get("entry", [])]

    def test_playlist_create_edit_delete(self):
        a, b = (s["id"] for s in self.songs())
        c = self.songs("Zeta")[0]["id"]
        pid = self.call("createPlaylist", name="Del cel", songId=[a, b])["playlist"]["id"]
        self.assertEqual(self.titles(pid), ["Canción Uno", "Dos & <tres>"])
        self.call("updatePlaylist", playlistId=pid, name="Otra", songIdToAdd=c, songIndexToRemove=0)
        self.assertEqual(self.titles(pid), ["Dos & <tres>", "Solo"])
        self.assertEqual(self.call("getPlaylist", id=pid)["playlist"]["name"], "Otra")
        self.call("createPlaylist", playlistId=pid, songId=[c, a])
        self.assertEqual(self.titles(pid), ["Solo", "Canción Uno"])
        self.call("deletePlaylist", id=pid)
        self.assertEqual(self.call("getPlaylist", id=pid)["error"]["code"], 70)

    def test_missing_songs_survive_an_edit(self):
        a, b = (s["id"] for s in self.songs())
        pk = {i: surco.build_library()["tracks"][i]["pk"] for i in (a, b)}
        pid = surco.pl_create("Con huecos", ["no|esta|hoy", pk[a], pk[b]])["id"]
        self.call("updatePlaylist", playlistId=pid, songIndexToRemove=0)  # el 0 que ve la app es «Canción Uno»
        self.assertEqual(surco.pl_get(pid)["items"], ["no|esta|hoy", pk[b]])
        self.call("createPlaylist", playlistId=pid, songId=a)
        self.assertEqual(surco.pl_get(pid)["items"], [pk[a], "no|esta|hoy"])

    def test_playlist_errors(self):
        self.assertEqual(self.call("createPlaylist")["error"]["code"], 10)
        self.assertEqual(self.call("createPlaylist", name="x", songId="nada")["error"]["code"], 70)
        self.assertNotIn("x", [p["name"] for p in surco.pl_all()])
        for m, k in (("updatePlaylist", "playlistId"), ("deletePlaylist", "id")):
            for v in ("99999", "abc", "-1"):
                self.assertEqual(self.call(m, **{k: v})["error"]["code"], 70)

    def test_favorites(self):
        s, al = self.songs()[0], self.album()
        self.call("star", id=s["id"], albumId=al["id"], artistId=al["artistId"])
        r = self.call("getStarred2")["starred2"]
        self.assertEqual([[x.get("title", x["name"] if "name" in x else "") for x in r[k]] for k in ("song", "album", "artist")],
                         [["Canción Uno"], ["Ñandú"], ["Björk"]])
        self.assertIn("starred", self.call("getSong", id=s["id"])["song"])
        fav = [p for p in surco.pl_all() if p.get("fav")]
        self.assertEqual([(p["name"], len(p["items"])) for p in fav], [("Favoritos", 1)])
        self.assertEqual([a["name"] for a in self.call("getAlbumList2", type="starred")["albumList2"]["album"]], ["Ñandú"])
        self.call("star", id=s["id"])  # dos veces no la duplica
        self.assertEqual(len(surco.pl_get(fav[0]["id"])["items"]), 1)
        self.call("unstar", id=s["id"], albumId=al["id"], artistId=al["artistId"])
        self.assertFalse(any(self.call("getStarred2")["starred2"].values()))
        self.assertNotIn("starred", self.call("getSong", id=s["id"])["song"])
        self.assertEqual(self.call("star", id="nada")["error"]["code"], 70)
        self.assertEqual(self.call("star")["error"]["code"], 10)
        surco.pl_do(fav[0]["id"], "delete", {})  # si borras la lista, la siguiente estrella la vuelve a crear
        self.call("star", id=s["id"])
        self.assertEqual(len(self.call("getStarred")["starred"]["song"]), 1)
        self.call("unstar", id=s["id"])

    def test_lyrics(self):
        s = self.songs()[0]
        lrc = os.path.splitext(self.a)[0] + ".lrc"
        self.assertEqual(self.call("getLyricsBySongId", id=s["id"])["lyricsList"]["structuredLyrics"], [])
        with open(lrc, "w", encoding="utf-8") as f:
            f.write("[00:01.50]hola\n[00:03.00]adiós\n")
        try:
            ly = self.call("getLyricsBySongId", id=s["id"])["lyricsList"]["structuredLyrics"][0]
            self.assertEqual((ly["synced"], ly["line"]), (True, [{"start": 1500, "value": "hola"}, {"start": 3000, "value": "adiós"}]))
            self.assertEqual(self.call("getLyrics", artist="bjork", title="cancion uno")["lyrics"]["value"], "hola\nadiós")
            root = ElementTree.fromstring(self.raw("getLyricsBySongId", id=s["id"], f="xml").read())
            self.assertEqual([x.text for x in root.iter(NS + "line")], ["hola", "adiós"])
        finally:
            os.remove(lrc)

    def test_play_queue(self):
        a, b = (s["id"] for s in self.songs())
        self.call("savePlayQueue", id=[b, a], current=a, position=4200)
        r = self.call("getPlayQueue")["playQueue"]
        self.assertEqual(([x["id"] for x in r["entry"]], r["current"], r["position"], r["changedBy"]), ([b, a], a, 4200, "prueba"))

    def test_app_page_can_star(self):
        pk = surco.build_library()["tracks"][self.songs()[1]["id"]]["pk"]
        self.assertTrue(surco.fav_set([pk], True)["fav"])
        self.assertIn("starred", self.songs()[1])
        self.assertEqual(surco.fav_set([pk], False)["items"], [])


class Light(Base):
    def get(self, i, **q):
        r = self.raw("stream", id=i, **q)
        return r.headers["Content-Type"], r.read()

    def test_only_when_asked(self):
        i, data = self.songs()[0]["id"], open(self.a, "rb").read()
        self.assertEqual(self.get(i)[1], data)
        self.assertEqual(self.get(i, format="raw", maxBitRate=64)[1], data)
        self.assertEqual(self.get(i, maxBitRate=9999)[1], data)

    def test_converts_and_reuses(self):
        i = self.songs()[0]["id"]
        kind, first = self.get(i, format="opus", maxBitRate=96)
        self.assertEqual((kind, first[:4]), ("audio/ogg", b"OggS"))
        with mock.patch.object(surco.subprocess, "run", side_effect=AssertionError("ya estaba en la caché")):
            self.assertEqual(self.get(i, format="opus", maxBitRate=96)[1], first)
        self.assertEqual(self.get(i, maxBitRate=64)[0], "audio/mpeg")
        self.assertFalse(list(surco.CACHE.glob("ligera-*.tmp")))
        url = f"{self.base}/rest/stream?" + urlencode({"apiKey": self.st["password"], "id": i, "format": "opus", "maxBitRate": 96})
        r = urlopen(Request(url, headers={"Range": "bytes=5-9"}), timeout=5)
        self.assertEqual((r.status, r.read()), (206, first[5:10]))

    def test_nobody_is_waiting_anymore(self):
        """Quien se cansó de esperar ya la pidió otra vez: no hay que convertirla también para el que colgó."""
        i, ran, run = self.songs()[0]["id"], [], subprocess.run
        q = urlencode({"apiKey": self.st["password"], "id": i, "format": "opus", "maxBitRate": 48})
        busy = lambda: any(k.endswith("-48.opus") and x.locked() for k, x in list(surco.SUB_CONV_LOCKS.items()))

        def wait(what):
            t = time.time() + 5
            while not what():
                self.assertLess(time.time(), t)
                time.sleep(.02)
        with mock.patch.object(surco.subprocess, "run", side_effect=lambda *a, **k: ran.append(1) or run(*a, **k)):
            with surco.SUB_CONV, surco.SUB_CONV:  # ya hay dos convirtiéndose: esta tiene que esperar
                with socket.create_connection(("127.0.0.1", self.st["port"])) as s:
                    s.sendall(f"GET /rest/stream?{q} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
                    wait(busy)
            wait(lambda: not busy())
            self.assertEqual(ran, [])
            self.assertEqual(self.get(i, format="opus", maxBitRate=48)[1][:4], b"OggS")
            self.assertEqual(ran, [1])

    def test_original_if_it_cannot_convert(self):
        i, data = self.songs()[0]["id"], open(self.a, "rb").read()
        with mock.patch.object(surco, "has_ffmpeg", lambda: False):
            self.assertEqual(self.get(i, format="mp3", maxBitRate=96)[1], data)
        with mock.patch.object(surco.subprocess, "run", side_effect=OSError):
            self.assertEqual(self.get(i, format="mp3", maxBitRate=160)[1], data)

    def test_download_is_always_the_original(self):
        i = self.songs()[0]["id"]
        self.assertEqual(self.raw("download", id=i, format="mp3", maxBitRate=64).read(), open(self.a, "rb").read())

    def test_cache_limit_drops_the_oldest(self):
        surco.CACHE.mkdir(parents=True, exist_ok=True)
        old, new = surco.CACHE / "ligera-vieja.mp3", surco.CACHE / "ligera-nueva.mp3"
        old.write_bytes(b"x" * 100), new.write_bytes(b"x" * 100)
        os.utime(old, (1, 1))
        with mock.patch.object(surco, "SUB_CACHE_MAX", new.stat().st_size):
            surco.sub_prune()
        self.assertFalse(old.exists())


def decode(text):
    """Lee nuestro código con un lector ajeno (zbar)."""
    g = surco.qr_matrix(text)
    n, k = len(g) + 8, 6
    rows = [bytes(0 if 4 <= r < n - 4 and 4 <= c < n - 4 and g[r - 4][c - 4] else 255 for c in range(n) for _ in range(k)) for r in range(n)]
    with tempfile.NamedTemporaryFile(suffix=".pgm") as f:
        f.write(b"P5 %d %d 255\n" % (n * k, n * k) + b"".join(r * k for r in rows))
        f.flush()
        return subprocess.run(["zbarimg", "-q", "--raw", "--nodbus", f.name], capture_output=True).stdout.decode().rstrip("\n")


class Qr(Base):
    def test_correction_bytes(self):  # el ejemplo «HELLO WORLD» 1-M de la norma
        data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(surco.qr_ecc(data, 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

    @unittest.skipUnless(shutil.which("zbarimg"), "necesita zbarimg")
    def test_a_real_reader_understands_every_size(self):
        for n in (1, 14, 15, 26, 27, 42, 43, 62, 63, 84, 85, 106):
            text = ("http://192.168.1.20:4533/#aZ9_-" * 4)[:n]
            self.assertEqual(decode(text), text, n)

    def test_too_long(self):
        with self.assertRaises(ValueError):
            surco.qr_matrix("x" * 107)

    def test_page_has_no_secrets(self):
        r = urlopen(self.base + "/", timeout=5)
        body = r.read().decode()
        self.assertNotIn(self.st["password"], body)
        self.assertNotIn(self.d, body)
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(self.st["qr"], surco.qr_path(f"{self.st['url']}/#{self.st['password']}"))
        surco.sub_post("config", {"enabled": False})
        try:
            self.assertNotIn("qr", surco.sub_state())
        finally:
            type(self).st = surco.sub_post("config", {"enabled": True})


@unittest.skipUnless(CHROME, "hace falta Chromium")
class PageOfTheCode(Base):
    """La que abre el celular al escanear el código QR."""

    def page(self, agent, hash="#ab%20c"):
        b = Browser(412, 915, touch=True, args=(f"--user-agent=Mozilla/5.0 ({agent}) AppleWebKit/537.36",))
        self.addCleanup(b.close)
        b.open(self.base + "/" + hash, "!!document.querySelector('#s')&&document.readyState==='complete'")
        self.assertEqual(b.errors, [])
        return b

    def test_the_data_is_ready_to_copy(self):
        b = self.page("iPhone; CPU iPhone OS 26_1 like Mac OS X")
        self.assertEqual(b.js("['a','u','k'].map(i=>document.getElementById(i).value)"), [self.base, "surco", "ab c"])
        self.assertEqual(b.js("location.href"), self.base + "/")  # la contraseña no se queda a la vista
        self.assertFalse(b.js("document.querySelector('#o').checkVisibility()"))

    def test_the_app_of_surco_opens_with_them(self):
        b = self.page("Linux; Android 16; SM-F766B")
        self.assertTrue(b.js("document.querySelector('#o').checkVisibility()"))
        self.assertEqual(b.js("document.querySelector('#o').href"), self.base.replace("http://", "surco://") + "/#ab%20c")

    def test_without_the_code_there_is_nothing_to_copy(self):
        b = self.page("Linux; Android 16; SM-F766B", "")
        self.assertIn("Escanea otra vez el código QR de Surco: está en Configuración", b.text("#t"))
        self.assertFalse(b.js("[...document.querySelectorAll('#m,#o')].some(e=>e.checkVisibility())"))


class Lifecycle(unittest.TestCase):
    def test_off_by_default_and_really_stops(self):
        self.assertFalse(surco.sub_state()["enabled"])
        self.assertNotIn("password", surco.sub_state())
        p = free_port()
        surco.sub_set(port=p)
        surco.sub_post("config", {"enabled": True})
        socket.create_connection(("127.0.0.1", p), 2).close()
        surco.sub_post("config", {"enabled": False})
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", p), 2)

    def test_starts_without_dns(self):
        surco.sub_set(port=free_port())
        with mock.patch("socket.getfqdn", side_effect=AssertionError("no debe consultar DNS")):
            self.assertTrue(surco.sub_post("config", {"enabled": True})["running"])
        surco.sub_post("config", {"enabled": False})

    def test_busy_port_is_explained(self):
        with socket.socket() as s:
            s.bind(("0.0.0.0", 0)); s.listen()
            surco.sub_set(port=s.getsockname()[1])
            st = surco.sub_post("config", {"enabled": True})
            self.assertFalse(st["running"])
            self.assertIn("ocupado", st["error"])
        surco.sub_post("config", {"enabled": False})

    def test_bad_port(self):
        for p in (80, 70000, "4533"):
            with self.assertRaises(surco.Bad):
                surco.sub_post("config", {"port": p})


if __name__ == "__main__":
    unittest.main()
