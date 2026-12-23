"""Una carpeta desconectada no debe vaciar la biblioteca."""
import os, shutil, tempfile, unittest
from unittest import mock
from tests.base import surco, sample
from tests.test_meta import library


def titles():
    return sorted(t["title"] for t in surco.build_library()["tracks"].values())


class Offline(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.d = os.path.join(self.top, "musica")
        for sub, title in (("a", "Uno"), ("b", "Dos")):
            os.makedirs(os.path.join(self.d, sub))
            sample("flac", os.path.join(self.d, sub), name="x", title=title, album=sub, artist="X")
            open(os.path.join(self.d, sub, "cover.jpg"), "wb").close()
        library(self.d)

    def test_missing_root_keeps_everything(self):
        os.rename(self.d, self.d + "-off")
        surco.scan()
        self.assertEqual(titles(), ["Dos", "Uno"])
        self.assertIn(self.d, surco.STATE["error"])
        self.assertEqual(len(surco.build_library()["covers"]), 2)
        os.rename(self.d + "-off", self.d)
        surco.scan()
        self.assertEqual((titles(), surco.STATE["error"]), (["Dos", "Uno"], ""))

    def test_empty_mountpoint_keeps_everything(self):
        os.rename(self.d, self.d + "-off")
        os.mkdir(self.d)
        surco.scan()
        self.assertEqual(titles(), ["Dos", "Uno"])

    def test_unreadable_subfolder_keeps_its_tracks(self):
        real, bad = os.scandir, os.path.join(self.d, "a")

        def scandir(p):
            if p == bad:
                raise OSError(5, "Input/output error")
            return real(p)
        with mock.patch.object(surco.os, "scandir", scandir):
            surco.scan()
        self.assertEqual(titles(), ["Dos", "Uno"])

    def test_really_deleted_folder_goes_away(self):
        shutil.rmtree(os.path.join(self.d, "a"))
        surco.scan()
        self.assertEqual((titles(), surco.STATE["error"]), (["Dos"], ""))
        self.assertEqual(len(surco.build_library()["covers"]), 1)

    def test_folder_removed_from_settings_goes_away(self):
        surco.save_config({**surco.load_config(), "dirs": []})
        surco.scan()
        self.assertEqual(titles(), [])


if __name__ == "__main__":
    unittest.main()
