"""Identificadores estables (plan servidor-y-clientes, §3.3) y la migración de la base de datos."""
import hashlib, io, os, shutil, sqlite3, tempfile, unittest
from pathlib import Path
from unittest import mock
from tests.base import surco, sample
from tests.test_meta import library


def ids(lib):
    """{(disco, título): (id de pista, id de disco)}"""
    return {(t["altitle"], t["title"]): (t["id"], t["aid"]) for t in lib["tracks"].values()}


class StableIds(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.root = os.path.join(self.top, "OneDrive", "Music")
        d = os.path.join(self.root, "X", "Disco")
        os.makedirs(d)
        sample("flac", d, name="01 a", title="Uno", album="Disco", artist="X", albumartist="X", track="1", cover=True)
        sample("mp3", d, name="02 b", title="Dos", album="Disco", artist="X", albumartist="X", track="2")
        e = os.path.join(self.root, "Sin etiquetas - Carpeta")
        os.makedirs(e)
        sample("flac", e, name="03 Tres")  # sin etiquetas: todo sale de los nombres

    def test_ids_survive_moving_the_library(self):
        before = ids(library(self.root))
        self.assertEqual(len(before), 3)
        new_root = os.path.join(self.top, "servidor", "musica")
        os.makedirs(os.path.dirname(new_root))
        shutil.move(self.root, new_root)
        self.assertEqual(ids(library(new_root)), before)

    def test_ids_survive_renaming_tagged_files_and_folders(self):
        before = ids(library(self.root))
        d = os.path.join(self.root, "X", "Disco")
        os.rename(os.path.join(d, "01 a.flac"), os.path.join(d, "pista-uno.flac"))
        os.rename(d, os.path.join(self.root, "X", "Otro nombre de carpeta"))
        self.assertEqual(ids(library(self.root)), before)

    def test_ids_are_not_the_path_hash(self):
        lib = library(self.root)
        for t in lib["tracks"].values():
            self.assertNotEqual(t["id"], surco.tid(t["path"]))
            self.assertRegex(t["id"], r"^[0-9a-f]{16}$")
            self.assertRegex(t["aid"], r"^[0-9a-f]{12}$")

    def test_audio_and_cover_by_new_ids(self):
        lib = library(self.root)
        t = next(t for t in lib["tracks"].values() if t["title"] == "Uno")
        self.assertIn(t["id"], lib["tracks"])
        self.assertIn(t["aid"], lib["covers"])

    def test_duplicates_get_distinct_stable_ids(self):
        copy = os.path.join(self.root, "Copia", "Disco")
        shutil.copytree(os.path.join(self.root, "X", "Disco"), copy)
        lib = library(self.root)
        uno = sorted((t["rel"], t["id"], t["aid"]) for t in lib["tracks"].values() if t["title"] == "Uno")
        self.assertEqual(len(uno), 2)
        self.assertNotEqual(uno[0][1], uno[1][1])
        self.assertNotEqual(uno[0][2], uno[1][2])
        self.assertEqual(len(lib["tracks"]), 5)
        new_root = os.path.join(self.top, "nas")
        shutil.move(self.root, new_root)
        lib = library(new_root)
        self.assertEqual(sorted((t["rel"], t["id"], t["aid"]) for t in lib["tracks"].values() if t["title"] == "Uno"), uno)

    def test_unique_ids(self):
        out = surco.unique_ids([("a", ("2",)), ("a", ("1",)), ("b", ()), ("a", ("1", "/x"))], 16)
        self.assertEqual(len(set(out)), 4)
        self.assertEqual(out[1], surco.hid("a", 16))  # el primero por desempate se queda con el limpio
        self.assertEqual(out[2], surco.hid("b", 16))
        self.assertEqual(out, surco.unique_ids([("a", ("2",)), ("a", ("1",)), ("b", ()), ("a", ("1", "/x"))], 16))


OLD_TRACKS = """CREATE TABLE tracks(id TEXT PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER, title TEXT, artist TEXT,
 albumartist TEXT, album TEXT, genre TEXT, year TEXT, track INTEGER, disc INTEGER, duration REAL, codec TEXT, sr INTEGER,
 bits INTEGER, ch INTEGER, pic_off INTEGER, pic_len INTEGER, pic_mime TEXT)"""


def old_aid(albumdir, album):
    """Identificador de disco de Surco 1.1.1: salía de la carpeta."""
    return hashlib.sha1((albumdir + "|" + album).lower().encode()).hexdigest()[:12]


class Migration(unittest.TestCase):
    """Sobre una base sintética con el esquema de Surco 1.1.1: no toca la base real del usuario."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "library.db"
        self.root = "/musica"
        c = sqlite3.connect(self.path)
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(OLD_TRACKS + ";" + surco.SCHEMA)
        rows = []
        for alb, n, title in (("Disco A", 1, "Uno"), ("Disco A", 2, "Dos"), ("Disco B", 1, "Otra")):
            p = f"{self.root}/X/{alb}/{n:02d} {title}.flac"
            rows.append((surco.tid(p), p, 1.0, 1000, title, "X", "X", alb, "Rock", "2020", n, 1, 60.0, "FLAC", 44100,
                         16, 2, None, None, None))
        c.executemany("INSERT INTO tracks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.a_old, self.b_old = old_aid(f"{self.root}/X/Disco A", "Disco A"), old_aid(f"{self.root}/X/Disco B", "Disco B")
        c.execute("INSERT INTO colors VALUES(?,?)", (self.a_old, "#112233"))
        c.execute("INSERT INTO colors VALUES(?,?)", ("ffffffffffff", "#445566"))  # de un disco que ya no está
        c.execute("INSERT INTO meta_ignore VALUES(?)", (self.b_old,))
        c.execute("INSERT INTO plays VALUES('x|disco a|uno', 7, 123.0)")
        pid = c.execute("INSERT INTO playlists(name,created) VALUES('Viaje', 1.0)").lastrowid
        c.executemany("INSERT INTO playlist_items VALUES(?,?,?)", [(pid, 0, "x|disco a|dos"), (pid, 1, "x|disco b|otra")])
        c.commit()
        c.close()

    def open(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def dump(self, c):
        return {t: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {t}"))
                for t in ("tracks", "plays", "playlists", "playlist_items", "colors", "meta_ignore")}

    def test_migrates_keeps_data_and_backs_up(self):
        c = self.open()
        before = self.dump(c)
        self.assertEqual(surco.migrate(c, self.path, [self.root]), surco.DB_VERSION)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], surco.DB_VERSION)
        after = self.dump(c)
        for t in ("tracks", "plays", "playlists", "playlist_items"):
            self.assertEqual(after[t], before[t], t)
        albums = {a["title"]: a for a in surco.assemble(c, surco.sources(c, [self.root]))[0]}
        a_new, b_new = albums["Disco A"]["id"], albums["Disco B"]["id"]
        self.assertNotEqual(a_new, self.a_old)
        self.assertEqual(dict(after["colors"]), {a_new: "#112233", "ffffffffffff": "#445566"})
        self.assertEqual(albums["Disco A"]["color"], "#112233")
        self.assertEqual(after["meta_ignore"], [(b_new,)])
        uno = next(t for t in albums["Disco A"]["tracks"] if t["title"] == "Uno")
        self.assertEqual(uno["plays"], 7)
        # el respaldo es la base de antes, completa
        bak = self.dir / "library-respaldo-v0.db"
        b = sqlite3.connect(bak)
        self.assertEqual(b.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertEqual(self.dump(b), before)
        b.close()
        c.close()

    def test_idempotent(self):
        c = self.open()
        surco.migrate(c, self.path, [self.root])
        once = self.dump(c)
        bak = self.dir / "library-respaldo-v0.db"
        stamp = bak.stat().st_mtime_ns
        self.assertEqual(surco.migrate(c, self.path, [self.root]), surco.DB_VERSION)
        c.close()
        c = self.open()
        self.assertEqual(surco.migrate(c, self.path, [self.root]), surco.DB_VERSION)  # también al volver a abrir
        self.assertEqual(self.dump(c), once)
        self.assertEqual(bak.stat().st_mtime_ns, stamp)
        self.assertEqual(sorted(p.name for p in self.dir.glob("library-respaldo-*")), ["library-respaldo-v0.db"])
        c.close()

    def test_failure_leaves_db_untouched_and_retries(self):
        c = self.open()
        before = self.dump(c)
        with mock.patch.object(surco, "assemble", side_effect=RuntimeError("falla a propósito")), \
             mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(surco.migrate(c, self.path, [self.root]), 0)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertEqual(self.dump(c), before)
        self.assertEqual(surco.migrate(c, self.path, [self.root]), surco.DB_VERSION)
        self.assertNotIn((self.a_old, "#112233"), self.dump(c)["colors"])
        c.close()

    def test_fresh_db_has_no_backup(self):
        p = self.dir / "nueva" / "library.db"
        p.parent.mkdir()
        c = sqlite3.connect(p)
        self.assertEqual(surco.migrate(c, p, []), surco.DB_VERSION)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], surco.DB_VERSION)
        self.assertEqual(list(p.parent.glob("library-respaldo-*")), [])
        c.close()


if __name__ == "__main__":
    unittest.main()
