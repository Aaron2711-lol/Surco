import csv, io, os, shutil, tempfile, unittest
from tests.base import surco, sample, file_sha
from tests.test_meta import library


class Dups(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.a = sample("flac", self.d, name="01 a", title="Uno", album="D", artist="X")
        self.b = os.path.join(self.d, "copia.flac")
        shutil.copy(self.a, self.b)

    def test_finds_identical_and_leaves_files_alone(self):
        sample("mp3", self.d, name="02 b", title="Dos", album="D", artist="X")
        library(self.d)
        before = file_sha(self.a)
        surco.meta_dups()
        self.assertEqual([[f["path"] for f in g["files"]] for g in surco.META["dups"]], [[self.a, self.b]])
        self.assertEqual((file_sha(self.a), file_sha(self.b)), (before, before))

    def test_same_size_different_content(self):
        with open(self.b, "r+b") as f:
            f.seek(-1, os.SEEK_END)
            last = f.read(1)
            f.seek(-1, os.SEEK_END)
            f.write(bytes([last[0] ^ 1]))
        library(self.d)
        surco.meta_dups()
        self.assertEqual((surco.META["total"], surco.META["dups"]), (2, []))

    def test_unreadable_file_is_reported(self):
        library(self.d)
        os.remove(self.b)
        surco.meta_dups()
        self.assertEqual(surco.META["dups"], [])
        self.assertIn("1 archivo", surco.META["error"])


class Csv(unittest.TestCase):
    def test_rows_and_formula_guard(self):
        d = tempfile.mkdtemp()
        sample("flac", d, name="a", title="=1+1 [Explicit]", album="Ñandú", artist="X", track="1")
        library(d)
        raw = surco.meta_csv()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        fix = next(r for r in rows if r["Campo"] == "title")
        self.assertEqual((fix["Disco"], fix["Ahora"], fix["Propuesto"]), ("Ñandú", "'=1+1 [Explicit]", "'=1+1"))
        self.assertTrue(any(r["Motivo"] == surco.WARN_TEXT["nocover"] for r in rows))


if __name__ == "__main__":
    unittest.main()
