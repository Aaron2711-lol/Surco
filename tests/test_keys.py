"""Si a una canción le cambian las etiquetas, sus listas y sus reproducciones se van con ella."""
import os, tempfile, unittest
from tests.base import surco, sample
from tests.test_meta import library

UNO, DOS = "los faros|marea alta|uno", "los faros|marea alta|dos"


class Keys(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.uno = sample("flac", self.d, name="01", title="Uno", album="Marea alta", artist="Los Faros", track="1")
        self.dos = sample("flac", self.d, name="02", title="Dos", album="Marea alta", artist="Los Faros", track="2")
        self.addCleanup(self.clean)
        self.clean()
        library(self.d)
        with surco.DBLOCK:
            surco.CON.execute("INSERT INTO playlists(id,name,created) VALUES(1,'L',0)")
            surco.pl_save(1, [DOS, UNO, "otra|que|no está"])
            surco.CON.commit()
        for _ in range(3):
            surco.count_play(UNO, 1_796_515_200)

    def clean(self):
        with surco.DBLOCK:
            for t in ("plays", "playlists", "playlist_items", "meta_undo"):
                surco.CON.execute(f"DELETE FROM {t}")
            surco.CON.commit()

    def state(self):
        return surco.pl_get(1)["items"], {r["key"]: r["n"] for r in surco.CON.execute("SELECT key,n FROM plays")}

    def test_changed_by_another_program(self):
        surco.write_tags(self.uno, {"title": "Uno (feat. Ana)"})
        os.utime(self.uno, (1, 1))
        surco.scan()
        new = UNO + " (feat. ana)"
        self.assertEqual(self.state(), ([DOS, new, "otra|que|no está"], {new: 3}))

    def test_changed_here_and_back(self):
        batch = surco.meta_apply([{"path": p, "changes": {"album": "Marea baja"}} for p in (self.uno, self.dos)])
        a, b = (k.replace("alta", "baja") for k in (DOS, UNO))
        self.assertEqual(self.state(), ([a, b, "otra|que|no está"], {b: 3}))
        surco.meta_undo(batch)
        self.assertEqual(self.state(), ([DOS, UNO, "otra|que|no está"], {UNO: 3}))

    def test_two_that_become_one(self):
        surco.meta_apply([{"path": self.uno, "changes": {"title": "Dos"}}])
        self.assertEqual(self.state(), ([DOS, "otra|que|no está"], {DOS: 3}))

    def test_another_one_still_has_that_name(self):
        copy = sample("flac", self.d, name="03", title="Uno", album="Marea alta", artist="Los Faros", track="3")
        surco.scan()
        surco.meta_apply([{"path": copy, "changes": {"title": "Tres"}}])
        self.assertEqual(self.state()[1], {UNO: 3})


if __name__ == "__main__":
    unittest.main()
