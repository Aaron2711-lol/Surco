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


class Mp3(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def roundtrip(self, kind):
        p = sample(kind, self.d, title="viejo", artist="A")
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": UNI, "albumartist": "Fred again..", "track": 7, "disc": 2, "year": "2021", "genre": "Pop"})
        o = tags(p)
        self.assertEqual((o["title"], o["albumartist"], o["track"], o["disc"], o["year"], o["genre"], o.get("artist")),
                         (UNI, "Fred again..", 7, 2, "2021", "Pop", None if kind == "mp3_notag" else "A"))
        self.assertEqual(ffprobe_tags(p)["title"], UNI)
        self.assertEqual(audio_md5(p), md5)
        return p

    def test_mp3_roundtrip(self):
        p = self.roundtrip("mp3")
        self.assertEqual(open(p, "rb").read(4)[3], 4)

    def test_mp3_v23_roundtrip(self):
        p = self.roundtrip("mp3_v23")
        self.assertEqual(open(p, "rb").read(4)[3], 3)

    def test_mp3_notag_creates(self):
        p = self.roundtrip("mp3_notag")
        self.assertEqual(open(p, "rb").read(3), b"ID3")

    def test_mp3_keeps_unknown(self):
        p = sample("mp3", self.d, cover=True, title="x", REPLAYGAIN_TRACK_GAIN="-6.1 dB")
        surco.write_tags(p, {"title": "nuevo"})
        self.assertEqual(ffprobe_tags(p)["replaygain_track_gain"], "-6.1 dB")
        self.assertGreater(tags(p)["pic"]["len"], 0)

    def test_mp3_track_total_kept(self):
        p = sample("mp3", self.d, title="x", track="3/12")
        surco.write_tags(p, {"track": 7})
        self.assertEqual(ffprobe_tags(p)["track"], "7/12")

    def test_mp3_inplace_when_fits(self):
        p = sample("mp3", self.d, title="un titulo largo")
        surco.write_tags(p, {"title": "x"})
        size = os.path.getsize(p)
        surco.write_tags(p, {"title": "otro"})
        self.assertEqual(os.path.getsize(p), size)
        self.assertEqual(tags(p)["title"], "otro")

    def test_mp3_delete_year(self):
        p = sample("mp3_v23", self.d, title="x", date="1999")
        surco.write_tags(p, {"year": ""})
        self.assertNotIn("year", tags(p))

    def test_v22_rejected(self):
        p = os.path.join(self.d, "v22.mp3")
        open(p, "wb").write(b"ID3\x02\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 100)
        with self.assertRaisesRegex(surco.Bad, "ID3"):
            surco.write_tags(p, {"title": "x"})


def add_wav_chunk(path, cid, data):
    b = bytearray(open(path, "rb").read())
    b += cid + len(data).to_bytes(4, "little") + data + (b"\0" if len(data) & 1 else b"")
    b[4:8] = (len(b) - 8).to_bytes(4, "little")
    open(path, "wb").write(b)


class Wav(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_wav_roundtrip(self):
        p = sample("wav", self.d)
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": UNI, "artist": "A", "album": "Disco", "albumartist": "Fred again..", "track": 7,
                             "disc": 2, "year": "2021", "genre": "Pop"})
        o = tags(p)
        self.assertEqual((o["title"], o["artist"], o["album"], o["albumartist"], o["track"], o["disc"], o["year"], o["genre"]),
                         (UNI, "A", "Disco", "Fred again..", 7, 2, "2021", "Pop"))
        self.assertEqual(ffprobe_tags(p)["title"], UNI)
        self.assertEqual(audio_md5(p), md5)

    def test_wav_info_keeps_unknown(self):
        p = sample("wav_info", self.d)
        surco.write_tags(p, {"title": "nuevo"})
        t = ffprobe_tags(p)
        self.assertEqual((t["title"], t["comment"]), ("nuevo", "conservar"))

    def test_wav_new_id3_seeded_with_info(self):
        p = sample("wav_info", self.d)  # INFO con título «Info»
        surco.write_tags(p, {"albumartist": "X"})
        b = open(p, "rb").read()
        i = b.index(b"id3 ")
        o = {}
        surco.id3(__import__("io").BytesIO(b[i + 8:]), o)
        self.assertEqual((o.get("title"), o.get("albumartist")), ("Info", "X"))

    def test_wav_reads_id3_chunk(self):
        p = sample("wav_info", self.d)  # INFO: «Info»
        body = surco.id3_build(b"", 4, {"title": "Desde id3"})
        add_wav_chunk(p, b"id3 ", b"ID3\x04\x00\x00" + surco.ss_bytes(len(body)) + body)
        self.assertEqual(tags(p)["title"], "Desde id3")

    def test_rf64_rejected(self):
        p = sample("wav", self.d)
        b = bytearray(open(p, "rb").read()); b[0:4] = b"RF64"; open(p, "wb").write(b)
        with self.assertRaisesRegex(surco.Bad, "RF64"):
            surco.write_tags(p, {"title": "x"})


def strip_udta(path):
    """Quita moov/udta de un M4A cuyo moov está al final (no mueve el audio)."""
    b = bytearray(open(path, "rb").read())
    m = b.rindex(b"moov") - 4
    assert int.from_bytes(b[m:m + 4], "big") == len(b) - m
    u = b.index(b"udta", m) - 4
    n = int.from_bytes(b[u:u + 4], "big")
    del b[u:u + n]
    b[m:m + 4] = (len(b) - m).to_bytes(4, "big")
    open(path, "wb").write(b)


class M4a(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def roundtrip(self, kind, **kw):
        p = sample(kind, self.d, artist="A", **kw)
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": UNI, "albumartist": "Fred again..", "track": 7, "disc": 2, "year": "2021", "genre": "Pop"})
        o = tags(p)
        self.assertEqual((o["title"], o["albumartist"], o["track"], o["disc"], o["year"], o["genre"]),
                         (UNI, "Fred again..", 7, 2, "2021", "Pop"))
        self.assertEqual(ffprobe_tags(p)["title"], UNI)
        self.assertEqual(audio_md5(p), md5)
        return p

    def test_m4a_aac_roundtrip(self):
        self.roundtrip("aac_m4a", title="viejo")

    def test_m4a_alac_roundtrip(self):
        p = self.roundtrip("alac_m4a", title="viejo")
        self.assertEqual(tags(p)["codec"], "ALAC")

    def test_m4a_moov_end_roundtrip(self):
        self.roundtrip("m4a_moov_end", title="viejo")

    def test_m4a_long_title_twice(self):
        p = self.roundtrip("aac_m4a", title="viejo")
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": "z" * 3000})
        surco.write_tags(p, {"title": "corto"})
        self.assertEqual(tags(p)["title"], "corto")
        self.assertEqual(audio_md5(p), md5)

    def test_m4a_keeps_unknown(self):
        p = sample("aac_m4a", self.d, cover=True, title="x", comment="conservar")
        surco.write_tags(p, {"title": "nuevo"})
        self.assertGreater(tags(p)["pic"]["len"], 0)
        self.assertEqual(ffprobe_tags(p)["comment"], "conservar")

    def test_m4a_track_total_kept(self):
        p = sample("aac_m4a", self.d, title="x", track="3/12")
        surco.write_tags(p, {"track": 7})
        self.assertEqual(ffprobe_tags(p)["track"], "7/12")

    def test_m4a_creates_ilst(self):
        p = sample("m4a_moov_end", self.d)
        strip_udta(p)
        self.assertFalse(b"ilst" in open(p, "rb").read())
        self.roundtrip_existing(p)

    def roundtrip_existing(self, p):
        md5 = audio_md5(p)
        surco.write_tags(p, {"title": UNI})
        self.assertEqual(tags(p)["title"], UNI)
        self.assertEqual(audio_md5(p), md5)


if __name__ == "__main__":
    unittest.main()
