import os, re, tempfile, unittest
from tests.base import surco, sample, KINDS, UNI, ffprobe_tags, audio_md5, file_sha


def tags(p):
    return surco.read_tags(p, os.path.getsize(p))


class Base(unittest.TestCase):
    def test_version_format(self):
        self.assertRegex(surco.VERSION, r"^\d+\.\d+\.\d+$")

    def test_samples_exist(self):
        d = tempfile.mkdtemp()
        for k in KINDS:
            p = sample(k, d, title="t")
            o = surco.read_tags(p, os.path.getsize(p))
            self.assertGreater(o.get("duration", 0), 0.5, k)


class Flac(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_flac_roundtrip(self):
        p = sample("flac", self.d, title="viejo", artist="A")
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": UNI, "albumartist": "Fred again..", "track": 7, "year": "2021"})
        o = tags(p)
        self.assertEqual((o["title"], o["albumartist"], o["track"], o["year"], o["artist"]), (UNI, "Fred again..", 7, "2021", "A"))
        self.assertEqual(ffprobe_tags(p)["title"], UNI)
        self.assertEqual(audio_md5(p), md5)

    def test_flac_keeps_unknown(self):
        p = sample("flac", self.d, title="x", REPLAYGAIN_TRACK_GAIN="-6.1 dB", LYRICS="hola")
        surco.write_tags(p, {"title": "nuevo"})
        t = ffprobe_tags(p)
        self.assertEqual((t["title"], t["replaygain_track_gain"], t["lyrics"]), ("nuevo", "-6.1 dB", "hola"))

    def test_flac_nopad_grows(self):
        p = sample("flac_nopad", self.d, title="x")
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": "y" * 5000})
        self.assertEqual(tags(p)["title"], "y" * 5000)
        self.assertEqual(audio_md5(p), md5)
        self.assertFalse(os.path.exists(p + ".surco-tmp"))

    def test_flac_delete_field(self):
        p = sample("flac", self.d, title="x", genre="Rock")
        surco.write_tags(p, {"genre": ""})
        self.assertNotIn("genre", tags(p))

    def test_flac_track_total_kept(self):
        p = sample("flac", self.d, title="x", TRACKNUMBER="3/12")
        surco.write_tags(p, {"track": 7})
        self.assertEqual(ffprobe_tags(p)["track"], "7/12")

    def test_lyrics_still_work(self):
        p = sample("flac", self.d, title="x")
        surco.lyr_save({"path": p}, "[00:01.00]hola")
        self.assertEqual(ffprobe_tags(p)["lyrics"], "[00:01.00]hola")
        self.assertEqual(tags(p)["title"], "x")

    def test_safe_rewrite_failure_keeps_original(self):
        p = sample("flac", self.d, title="x")
        sha = file_sha(p)

        def build(tmp):
            with open(tmp, "wb") as f:
                f.write(open(p, "rb").read()[:1000])
            raise OSError("se cayó la nube")
        with self.assertRaises(OSError):
            surco.safe_rewrite(p, build)
        self.assertEqual(file_sha(p), sha)
        self.assertFalse(os.path.exists(p + ".surco-tmp"))

    def test_digest_mismatch_aborts(self):
        p = sample("flac", self.d, title="x")
        sha = file_sha(p)

        def build(tmp):
            b = bytearray(open(p, "rb").read())
            b[-10] ^= 0xFF
            open(tmp, "wb").write(b)
        with self.assertRaises(surco.Bad):
            surco.safe_rewrite(p, build)
        self.assertEqual(file_sha(p), sha)
        self.assertFalse(os.path.exists(p + ".surco-tmp"))


if __name__ == "__main__":
    unittest.main()
