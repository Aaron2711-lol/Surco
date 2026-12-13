import os, tempfile, time, unittest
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


if __name__ == "__main__":
    unittest.main()
