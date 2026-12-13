import json, os, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from tests.base import surco, sample


def tags(p):
    return surco.read_tags(p, os.path.getsize(p))


def library(d):
    """Apunta Surco a la carpeta d y la escanea."""
    surco.save_config({**surco.load_config(), "dirs": [d]})
    surco.scan()
    return surco.build_library()


class Apply(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.a = sample("flac", self.d, name="01 a", title="Uno", album="D", artist="X")
        self.b = sample("mp3", self.d, name="02 b", title="Dos", album="D", artist="X")
        library(self.d)

    def test_apply_and_undo(self):
        batch = surco.meta_apply([{"path": self.a, "changes": {"title": "Uno nuevo"}},
                                  {"path": self.b, "changes": {"title": "Dos nuevo", "track": 2}}])
        self.assertEqual((tags(self.a)["title"], tags(self.b)["title"], tags(self.b)["track"]), ("Uno nuevo", "Dos nuevo", 2))
        r = surco.meta_undo(batch)
        self.assertEqual(r, {"restored": 2, "skipped": 0})
        self.assertEqual((tags(self.a)["title"], tags(self.b)["title"]), ("Uno", "Dos"))
        self.assertNotIn("track", tags(self.b))

    def test_undo_skips_changed(self):
        batch = surco.meta_apply([{"path": self.a, "changes": {"title": "Uno nuevo"}}])
        surco.write_tags(self.a, {"title": "Lo cambió otro programa"})
        self.assertEqual(surco.meta_undo(batch), {"restored": 0, "skipped": 1})
        self.assertEqual(tags(self.a)["title"], "Lo cambió otro programa")

    def test_apply_rejects_unknown_path(self):
        out = sample("flac", tempfile.mkdtemp(), title="fuera")
        surco.meta_apply([{"path": out, "changes": {"title": "no"}}])
        self.assertEqual(tags(out)["title"], "fuera")
        self.assertIn("1 archivo", surco.META["error"])

    def test_history_lists_and_prunes_old(self):
        batch = surco.meta_apply([{"path": self.a, "changes": {"title": "Uno nuevo"}}])
        with surco.DBLOCK:
            surco.CON.execute("INSERT INTO meta_undo VALUES('viejo',?,?,?,?)", (self.a, "{}", "{}", time.time() - 31 * 86400))
            surco.CON.commit()
        h = surco.meta_history()
        self.assertIn(batch, [x["batch"] for x in h])
        self.assertNotIn("viejo", [x["batch"] for x in h])
        with surco.DBLOCK:
            self.assertEqual(surco.CON.execute("SELECT COUNT(*) FROM meta_undo WHERE batch='viejo'").fetchone()[0], 0)


def album_of(review, title):
    return next((a for a in review["albums"] if a["title"] == title), None)


def props(aid, path=None):
    out = []
    for t in surco.META["results"][aid]:
        if path is None or t["path"] == path:
            out += [(p["field"], p["new"]) for p in t["proposals"]]
    return out


class Review(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def mk(self, name, **tags):
        base = dict(album="Disco", artist="X", albumartist="X", date="2020", cover=True)
        base.update(tags)
        return sample("flac", self.d, name=name, **base)

    def test_review_clean_album_has_no_issues(self):
        self.mk("01 a", title="Uno", track="1"); self.mk("02 b", title="Dos", track="2")
        library(self.d)
        r = surco.meta_review()
        self.assertIsNone(album_of(r, "Disco"))
        self.assertGreaterEqual(r["ok"], 1)

    def test_review_explicit_and_prefix(self):
        p = self.mk("01 a", title="01 - Hola [Explicit]", track="1")
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        self.assertIn(("title", "Hola"), props(a["id"], p))

    def test_review_missing_track_from_filename(self):
        p = self.mk("05 Algo", title="Algo")
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        self.assertIn(("track", "5"), props(a["id"], p))
        self.assertIn("notrack", [i["code"] for i in a["issues"]])

    def test_review_albumartist_majority(self):
        for i in range(3):
            self.mk(f"0{i + 1} t", title=f"T{i}", track=str(i + 1))
        odd = self.mk("04 t", title="T3", track="4", albumartist="Y")
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        self.assertEqual(props(a["id"]), [("albumartist", "X")])
        self.assertEqual(props(a["id"], odd), [("albumartist", "X")])

    def test_review_duplicate_track_is_warning(self):
        self.mk("01 a", title="Uno", track="1"); self.mk("01 b", title="Dos", track="1")
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        self.assertIn("duptrack", [i["code"] for i in a["issues"]])
        self.assertEqual(a["fixes"], 0)

    def test_review_missing_cover_is_warning(self):
        self.mk("01 a", title="Uno", track="1", cover=False)
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        self.assertEqual([i["code"] for i in a["issues"]], ["nocover"])

    def test_review_ignored_album_skipped(self):
        self.mk("01 a", title="01 - Hola", track="1")
        library(self.d)
        a = album_of(surco.meta_review(), "Disco")
        surco.meta_ignore(a["id"], True)
        self.assertIsNone(album_of(surco.meta_review(), "Disco"))
        surco.meta_ignore(a["id"], False)
        self.assertIsNotNone(album_of(surco.meta_review(), "Disco"))


def mb_release(rid, titles, date="2020", artist="X", album="Disco"):
    credit = [{"name": artist, "joinphrase": ""}]
    return {"id": rid, "title": album, "date": date, "artist-credit": credit,
            "media": [{"position": 1, "tracks": [{"position": i + 1, "title": t, "length": 1000, "artist-credit": credit}
                                                 for i, t in enumerate(titles)]}]}


class FakeMB:
    """Servidor que imita la API de MusicBrainz: search = lista de releases, releases = {id: release}."""
    def __init__(self, search, releases):
        hits = self.hits = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hits.append(self.path)
                u = urlparse(self.path)
                if u.path == "/ws/2/release/":
                    body = {"releases": [{"id": r["id"], "title": r["title"], "score": 100,
                                          "track-count": sum(len(m["tracks"]) for m in r["media"])} for r in search]}
                else:
                    body = releases[u.path.rsplit("/", 1)[1]]
                b = json.dumps(body).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


class MusicBrainz(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.a = sample("flac", self.d, name="01 a", title="Uno", track="1", album="Disco", artist="X", albumartist="X", date="2020", cover=True)
        self.b = sample("flac", self.d, name="02 b", title="Dos", track="2", album="Disco", artist="X", albumartist="X", date="2020", cover=True)
        lib = library(self.d)
        self.aid = next(t["aid"] for t in lib["tracks"].values() if t["path"] == self.a)
        surco.meta_set(enabled=True, mb=True)
        surco.MB_GAP = 0

    def serve(self, search, releases):
        self.fake = FakeMB(search, releases)
        self.addCleanup(self.fake.close)
        surco.MB_BASE = self.fake.base

    def test_mb_off_no_network(self):
        r = mb_release("r1", ["Uno", "Dos"])
        self.serve([r], {"r1": r})
        surco.meta_set(mb=False)
        with self.assertRaises(surco.Bad):
            surco.meta_mb(self.aid)
        self.assertEqual(self.fake.hits, [])

    def test_mb_proposes_differences(self):
        r = mb_release("r1", ["Uno", "Dos (Remix)"])
        self.serve([r], {"r1": r})
        out = surco.meta_mb(self.aid)
        self.assertEqual(out["match"]["score"], "alta")
        self.assertEqual(props(self.aid), [("title", "Dos (Remix)")])
        self.assertTrue(all(p["source"] == "mb" for t in surco.META["results"][self.aid] for p in t["proposals"]))

    def test_mb_skip_next_candidate(self):
        r1, r2 = mb_release("r1", ["Uno", "Dos"]), mb_release("r2", ["Uno", "Dos"], date="2001")
        self.serve([r1, r2], {"r1": r1, "r2": r2})
        surco.meta_mb(self.aid, skip=1)
        self.assertTrue(any(h.startswith("/ws/2/release/r2") for h in self.fake.hits))
        self.assertIn(("year", "2001"), props(self.aid))

    def test_mb_track_count_mismatch_matches_by_title(self):
        r = mb_release("r1", ["Uno", "Extra", "Dos"])
        self.serve([r], {"r1": r})
        surco.meta_mb(self.aid)
        self.assertEqual(props(self.aid, self.b), [("track", "3")])
        self.assertEqual(props(self.aid, self.a), [])

    def test_mb_proposal_dropped_after_apply(self):
        r = mb_release("r1", ["Uno", "Dos (Remix)"])
        self.serve([r], {"r1": r})
        surco.meta_mb(self.aid)
        surco.meta_apply([{"path": self.b, "changes": {"title": "Dos (Remix)"}}])
        surco.meta_review()
        surco.meta_detail(self.aid)
        self.assertEqual(props(self.aid), [])

    def test_mb_proposals_survive_rescan_on_clean_album(self):
        r = mb_release("r1", ["Uno", "Dos (Remix)"])
        self.serve([r], {"r1": r})
        surco.meta_mb(self.aid)
        surco.STATE["version"] += 1  # como tras un escaneo
        a = album_of(surco.meta_review(), "Disco")
        self.assertEqual([i["code"] for i in a["issues"]], ["mb"])
        self.assertEqual(props(self.aid), [("title", "Dos (Remix)")])


if __name__ == "__main__":
    unittest.main()
