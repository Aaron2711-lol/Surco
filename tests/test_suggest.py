"""Las sugerencias para completar cada lista: qué propone, dónde lo pone y qué recuerda. Con una biblioteca inventada."""
import json, threading, unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco

def counts():
    return {p: x["total"] for p, x in surco.sug_all().items()}


ROCK, RAP = ("Los Faros", "Marea", "Dique", "Ancla"), ("Mc Uno", "Mc Dos", "Tinta", "Verso")


def song(artist, title, genre="Rock", year="1995", album="Disco", secs=200, by=None):
    by = by or artist
    pk = f"{by}|{album}|{title}".lower()
    return {"id": pk, "pk": pk, "title": title, "artist": artist, "albumartist": by, "alartist": by, "album": album, "genre": genre,
            "year": year, "duration": secs}


class Base(unittest.TestCase):
    def setUp(self):
        self.songs = [song(a, f"{a} {i}") for a in ROCK for i in range(8)]
        self.songs += [song(a, f"{a} {i}", "Rap", "2010") for a in RAP for i in range(8)]
        self.wipe()
        self.addCleanup(self.wipe)
        p = mock.patch.object(surco, "build_library", self.library)
        p.start(); self.addCleanup(p.stop)
        self.rock = self.mix("Rock", [f"{a} {i}" for i in range(4) for a in ROCK])
        self.rap = self.mix("Rap", [f"{a} {i}" for i in range(4) for a in RAP])

    def library(self):
        return {"tracks": {t["id"]: t for t in self.songs}, "bypk": {t["pk"]: t["id"] for t in self.songs}, "heard": {}}

    def wipe(self):
        with surco.DBLOCK:
            for t in ("playlists", "playlist_items", "stars", "plays", "sug_no", "sug_artist"):
                surco.CON.execute(f"DELETE FROM {t}")
            surco.CON.commit()

    def key(self, title):
        return next(t["pk"] for t in self.songs if t["title"] == title)

    def mix(self, name, titles):
        return surco.pl_create(name, [self.key(t) for t in titles])["id"]

    def items(self, pid):
        with surco.DBLOCK:
            return surco.pl_get(pid)["items"]

    def every(self, pid):
        """Todas las sugerencias de una lista, de 15 en 15."""
        out, r = [], surco.sug_get(pid)
        while len(out) < r["total"]:
            out += surco.sug_get(pid, len(out))["items"]
        return out

    def titles(self, pid):
        by = {t["pk"]: t["title"] for t in self.songs}
        return {by[x["pk"]] for x in self.every(pid)}


class Propose(Base):
    def test_each_song_goes_to_the_mix_of_its_artist(self):
        self.assertEqual(self.titles(self.rock), {f"{a} {i}" for a in ROCK for i in range(4, 8)})
        self.assertEqual(self.titles(self.rap), {f"{a} {i}" for a in RAP for i in range(4, 8)})
        self.assertEqual(counts(), {str(self.rock): 16, str(self.rap): 16})

    def test_says_why_and_mixes_artists(self):
        r = surco.sug_get(self.rock)
        self.assertEqual((r["total"], len(r["items"])), (16, 15))
        self.assertEqual({(x["n"], x["told"]) for x in r["items"]}, {(4, False)})
        self.assertEqual({x["artist"] for x in r["items"][:12]}, set(ROCK))
        self.assertIn(r["items"][0]["after"], self.items(self.rock))

    def test_never_repeats_other_versions_or_what_is_in_a_list(self):
        self.songs += [song("Marea", "Marea 1", album="Grandes éxitos"),  # ya está, en otro disco
                       song("Marea", "Faro (En vivo)"), song("Marea", "Intro"), song("Marea", "Corta", secs=50), song("Marea", "Larga", secs=900),
                       song("Marea", "Otra", album="Marea en vivo"), song("Marea", "Faro Norte Remix"),
                       song("Marea", "Live Forever"), song("Marea", "Take On Me")]  # se llaman así, no son otra versión
        new = self.titles(self.rock) - {f"{a} {i}" for a in ROCK for i in range(8)}
        self.assertEqual(new, {"Live Forever", "Take On Me"})
        self.assertEqual(len(self.every(self.rock)), 18)
        self.mix("Pocas", ["Marea 5"])
        self.assertNotIn("Marea 5", self.titles(self.rock))

    def test_lists_that_are_not_a_mix(self):
        """Los favoritos, un popurrí de los demás, uno de un solo artista y una lista corta no reciben sugerencias ni confunden a los otros."""
        with surco.DBLOCK:
            surco.CON.execute("INSERT INTO plays VALUES('x',1,1)")
        surco.fav_set([self.key("Marea 6")], True)
        best = self.mix("Éxitos", [f"{a} {i}" for a in ROCK[:3] + RAP[:3] for i in range(2)])
        self.songs += [song("Solo", f"Solo {i}") for i in range(20)]
        alone = self.mix("Solo", [f"Solo {i}" for i in range(12)])
        short = self.mix("Corta", ["Marea 7"])
        self.assertEqual(set(counts()), {str(self.rock), str(self.rap)})
        for pid in (best, alone, short, surco.fav_id()):
            self.assertIsNone(surco.sug_get(pid))
        self.assertIn("Marea 6", self.titles(self.rock))  # estar en favoritos no la saca

    def test_whole_names(self):
        """«Tyler, The Creator» es una persona, y el guion raro de blink‐182 es el mismo guion."""
        self.songs += [song("Bruma, La Grande", f"B{i}") for i in range(6)] + [song("Sal‐1", f"S{i}") for i in range(3)] + [song("Sal-1", f"S{i}") for i in range(3, 6)]
        items = self.items(self.rock)
        with surco.DBLOCK:
            surco.pl_save(self.rock, items + [self.key(t) for t in ("B0", "B1", "S0", "S1")])
        got = {x["pk"]: x["artist"] for x in self.every(self.rock)}
        self.assertEqual(got[self.key("B3")], "Bruma, La Grande")
        self.assertIn(self.key("S4"), got)

    def test_empty(self):
        self.wipe()
        self.assertEqual(counts(), {})
        self.assertRaises(surco.Bad, surco.sug_get, 999)
        self.songs = []
        self.assertEqual(counts(), {})


class Place(Base):
    def test_added_far_from_the_same_artist_without_moving_the_rest(self):
        before = self.items(self.rock)
        with surco.DBLOCK:  # Marea solo al principio
            before = [k for k in before if not k.startswith("marea|")]
            before = [self.key("Marea 0")] + before + [self.key("Marea 1")]
            surco.pl_save(self.rock, before)
            surco.CON.commit()
        r = surco.sug_post(f"{self.rock}/add", {"keys": [self.key("Marea 5")]})
        now = r["playlist"]["items"]
        self.assertEqual([k for k in now if k != self.key("Marea 5")], before)
        at = now.index(self.key("Marea 5"))
        self.assertEqual(r["added"], [self.key("Marea 5")])
        self.assertGreaterEqual(min(at, len(now) - 1 - at), 6)
        self.assertNotIn("Marea 5", self.titles(self.rock))

    def test_where_it_says_is_where_it_goes(self):
        x = surco.sug_get(self.rock)["items"][3]
        now = surco.sug_post(f"{self.rock}/add", {"keys": [x["pk"]]})["playlist"]["items"]
        self.assertEqual(now[now.index(x["pk"]) - 1], x["after"])

    def test_several_do_not_pile_up(self):
        ks = [x["pk"] for x in surco.sug_get(self.rock)["items"]][:5]
        first, last = self.items(self.rock)[0], self.items(self.rock)[-1]
        now = surco.sug_post(f"{self.rock}/add", {"keys": ks + ks})["playlist"]["items"]
        self.assertEqual((len(now), now[0], now[-1]), (21, first, last))
        at = sorted(now.index(k) for k in ks)
        self.assertGreaterEqual(at[-1] - at[0], 8)  # repartidas por toda la lista

    def test_only_songs_of_the_library(self):
        r = surco.sug_post(f"{self.rock}/add", {"keys": ["no|existe|esto"]})
        self.assertEqual((r["added"], len(r["playlist"]["items"])), ([], 16))


class Remember(Base):
    def test_discarded_and_back(self):
        k = self.key("Marea 5")
        surco.sug_post(f"{self.rock}/no", {"keys": [k]})
        self.assertNotIn("Marea 5", self.titles(self.rock))
        surco.sug_post(f"{self.rock}/no", {"keys": [k], "on": False})
        self.assertIn("Marea 5", self.titles(self.rock))

    def test_asks_for_a_new_artist_once(self):
        self.songs += [song("Nadie", f"Nadie {i}", "Metal") for i in range(5)] + [song("Poco", f"Poco {i}") for i in range(3)]
        q = surco.sug_get(self.rock)["asks"]
        self.assertEqual([(x["name"], x["n"], x["genre"], len(x["songs"])) for x in q], [("Nadie", 5, "Metal", 3)])
        self.assertFalse(any(t.startswith("Nadie") for t in self.titles(self.rock)))
        surco.sug_post("artist", {"artist": q[0]["key"], "list": self.rap})
        self.assertEqual(surco.sug_get(self.rock)["asks"], [])
        self.assertEqual(counts()[str(self.rap)], 21)
        self.assertEqual({x["told"] for x in self.every(self.rap) if x["artist"] == "Nadie"}, {True})
        surco.sug_post("artist", {"artist": q[0]["key"], "list": None})  # deshacer
        self.assertEqual(len(surco.sug_get(self.rock)["asks"]), 1)
        surco.sug_post("artist", {"artist": q[0]["key"], "list": 0})  # a ninguno
        self.assertEqual((surco.sug_get(self.rock)["asks"], counts()[str(self.rap)]), ([], 16))

    def test_a_new_mix_for_an_artist(self):
        """Un mix vacío ya recibe lo del artista que se le dijo; si se borra, vuelve a preguntar."""
        self.songs += [song("Nadie", f"Nadie {i}", "Metal") for i in range(5)]
        key = surco.sug_get(self.rock)["asks"][0]["key"]
        pid = surco.pl_create("Metal", [])["id"]
        surco.sug_post("artist", {"artist": key, "list": pid})
        x = surco.sug_get(pid)["items"]
        self.assertEqual((len(x), x[0]["after"], x[0]["n"]), (5, None, 0))
        r = surco.sug_post(f"{pid}/add", {"keys": [k["pk"] for k in x]})
        self.assertEqual(len(r["playlist"]["items"]), 5)
        surco.pl_do(pid, "delete", {})
        self.assertEqual(surco.sug_get(self.rock)["asks"][0]["key"], key)

    def test_what_makes_no_sense(self):
        for path, data in (("artist", {"artist": "x", "list": 999}), ("artist", {"list": self.rock}), (f"{self.rock}/no", {"keys": 3}), ("999/add", {"keys": []}),
                           (f"{self.rock}/otra", {"keys": []}), ("x/add", {}), ("", {})):
            with self.subTest(path=path, data=data):
                self.assertRaises(surco.Bad, surco.sug_post, path, data)


class Routes(Base):
    def test_routes(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)

        def ask(path, data=None):
            r = Request(f"http://127.0.0.1:{srv.server_address[1]}/api/suggest{path}", None if data is None else json.dumps(data).encode(),
                        {"Content-Type": "application/json", "X-Surco": "1"})
            with urlopen(r, timeout=10) as f:
                return json.load(f)
        self.assertEqual(ask(""), {str(p): ask(f"/{p}") for p in (self.rock, self.rap)})
        self.assertEqual(len(ask(f"/{self.rock}")["items"]), 15)
        self.assertEqual(len(ask(f"/{self.rock}?skip=15")["items"]), 1)
        self.assertEqual(ask(f"/{self.rock}/no", {"keys": [self.key("Marea 5")]}), {"ok": True})
        self.assertEqual(ask("")[str(self.rock)]["total"], 15)
        for path, data in (("/999", None), ("/x", None), (f"/{self.rock}?skip=x", None), ("/artist", {})):
            with self.subTest(path=path), self.assertRaises(HTTPError) as e:
                ask(path, data)
            self.assertEqual(e.exception.code, 400)
            e.exception.close()
