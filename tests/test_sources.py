"""Fuentes de biblioteca (plan servidor-y-clientes, §4.2, fase C0)."""
import json, os, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from tests.base import surco, sample
from tests.test_meta import library


class FakeSource(surco.Source):
    """Una fuente que no sale de carpetas, como lo será un servidor Subsonic."""
    sid = "prueba"

    def __init__(self, audio_path):
        self.audio_path, self.scans = audio_path, 0

    def scan(self):
        self.scans += 1
        return self.scans == 1

    def tracks(self):
        base = {k: None for k in ("mtime", "size", "genre", "year", "codec", "sr", "bits", "ch", "pic_off", "pic_len",
                                  "pic_mime", "albumartist")}
        out = []
        for n, title in ((1, "Uno"), (2, "Remota")):
            out.append({**base, "path": f"prueba:{n}", "title": title, "artist": "X", "album": "Disco", "track": n,
                        "disc": 1, "duration": 1.0, "size": 1000, "codec": "FLAC", "group": "srv-disco",
                        "rel": f"srv/{n}", "where": f"prueba:{n}", "group_rel": "srv", "group_where": "prueba:srv"})
        return out

    def audio(self, t):
        return (self.audio_path, "audio/flac")


class Sources(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.f = sample("flac", self.d, name="01 a", title="Uno", album="Disco", artist="X", track="1")

    def test_default_sources_are_the_configured_folders(self):
        library(self.d)
        srcs = surco.sources()
        self.assertEqual([type(s) for s in srcs], [surco.LocalSource])
        self.assertEqual(srcs[0].dirs, [self.d])
        self.assertEqual(srcs[0].sid, "local")

    def test_base_source_must_be_implemented(self):
        with self.assertRaises(NotImplementedError):
            surco.Source().scan()
        with self.assertRaises(NotImplementedError):
            surco.Source().tracks()
        self.assertIsNone(surco.Source().cover([]))

    def test_local_tracks_have_src_but_json_stays_the_same(self):
        lib = library(self.d)
        t = next(iter(lib["tracks"].values()))
        self.assertEqual(t["src"], "local")
        self.assertEqual(t["raw"]["title"], "Uno")
        self.assertNotIn("src", json.loads(lib["json"])["albums"][0]["tracks"][0])
        self.assertIsInstance(lib["sources"]["local"], surco.LocalSource)

    def test_raw_keeps_tags_before_guessing(self):
        sample("flac", self.d, name="02 Sin etiquetas")
        t = next(t for t in library(self.d)["tracks"].values() if t["path"].endswith("02 Sin etiquetas.flac"))
        self.assertEqual((t["title"], t["track"]), ("Sin etiquetas", 2))
        self.assertEqual((t["raw"]["title"], t["raw"]["track"]), (None, None))

    def test_mixed_sources_share_one_shelf(self):
        library(self.d)
        fake = FakeSource(self.f)
        srcs = [surco.LocalSource([self.d]), fake]
        albums, covers, tracks, _, by_sid = surco.assemble(srcs=srcs)
        self.assertEqual(set(by_sid), {"local", "prueba"})
        self.assertEqual(len(albums), 2)  # mismo artista y título, pero cada fuente arma su disco
        self.assertEqual(len({a["id"] for a in albums}), 2)
        self.assertEqual(len(tracks), 3)
        remote = [t for a in albums for t in a["tracks"] if t.get("src") == "prueba"]
        self.assertEqual(sorted(t["title"] for t in remote), ["Remota", "Uno"])
        local = [t for a in albums for t in a["tracks"] if "src" not in t]
        self.assertEqual(len(local), 1)
        self.assertNotIn(local[0]["id"], {t["id"] for t in remote})  # misma canción en dos fuentes: ids distintos

    def test_scan_asks_every_source(self):
        fake = FakeSource(self.f)
        surco.save_config({**surco.load_config(), "dirs": [self.d]})
        with mock.patch.object(surco, "sources", lambda con=None, dirs=None: [surco.LocalSource([self.d]), fake]):
            surco.scan()
            v = surco.STATE["version"]
            surco.scan()  # nada cambió en ninguna fuente: la versión no se mueve
            self.assertEqual(surco.STATE["version"], v)
        self.assertEqual(fake.scans, 2)

    def test_audio_is_served_by_the_tracks_source(self):
        fake = FakeSource(self.f)
        surco.save_config({**surco.load_config(), "dirs": [self.d]})
        srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(surco, "sources", lambda con=None, dirs=None: [surco.LocalSource([self.d]), fake]):
                surco.scan()
                surco.STATE["version"] += 1
                lib = surco.build_library()
                rid = next(i for i, t in lib["tracks"].items() if t["src"] == "prueba")
                base = f"http://127.0.0.1:{srv.server_address[1]}"
                r = urlopen(f"{base}/audio/{rid}", timeout=5)
                self.assertEqual(r.headers["Content-Type"], "audio/flac")
                self.assertEqual(r.read(), Path(self.f).read_bytes())
                fake.audio = lambda t: None  # la fuente ya no lo tiene (servidor apagado, archivo borrado)
                with self.assertRaises(HTTPError) as e:
                    urlopen(f"{base}/audio/{rid}", timeout=5)
                self.assertEqual(e.exception.code, 404)
                e.exception.close()
        finally:
            srv.shutdown(); srv.server_close()
            surco.STATE["version"] += 1


if __name__ == "__main__":
    unittest.main()
