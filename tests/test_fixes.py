"""Pruebas de los hallazgos de la revisión final."""
import os, struct, tempfile, unittest
from unittest import mock
from tests.base import surco, sample, ffprobe_tags
from tests.test_meta import library


def tags(p):
    return surco.read_tags(p, os.path.getsize(p))


class Restart(unittest.TestCase):
    def test_frozen_restart_resets_pyinstaller_env(self):
        calls = {}
        with mock.patch.object(surco, "FROZEN", True), \
             mock.patch.object(surco.subprocess, "Popen", lambda cmd, **kw: calls.update(cmd=cmd, kw=kw)), \
             mock.patch.object(surco.os, "_exit", lambda c: calls.update(exit=c)), \
             mock.patch.dict(surco.SERVER, {"srv": None}):
            surco.restart_after_update()
        self.assertEqual(calls["kw"]["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertEqual(calls["exit"], 0)


def id3_plain_v24(frames):
    """Etiqueta ID3v2.4 con tamaños de marco en entero simple (como la escribía iTunes viejo)."""
    body = b"".join(fid + struct.pack(">I", len(d)) + b"\0\0" + d for fid, d in frames)
    return b"ID3\x04\x00\x00" + surco.ss_bytes(len(body) + 64) + body + b"\0" * 64


class Id3Plain(unittest.TestCase):
    def test_v24_plain_int_sizes_not_truncated(self):
        d = tempfile.mkdtemp()
        p = sample("mp3_notag", d)
        audio = open(p, "rb").read()
        apic = b"\x00image/png\x00\x03\x00" + b"\x89PNG" + b"x" * 500
        txxx = b"\x03REPLAYGAIN_TRACK_GAIN\x00-6.1 dB"
        open(p, "wb").write(id3_plain_v24([(b"TIT2", b"\x03Viejo"), (b"APIC", apic), (b"TXXX", txxx)]) + audio)
        try:
            surco.write_tags(p, {"title": "Nuevo"})
        except surco.Bad:
            return  # rechazarla también es correcto: lo que no puede pasar es perder marcos
        self.assertEqual(ffprobe_tags(p).get("replaygain_track_gain"), "-6.1 dB")
        self.assertEqual(tags(p)["pic"]["len"], len(apic) - len(b"\x00image/png\x00\x03\x00"))


class BatchErrors(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.a = sample("flac", self.d, name="01 a", title="Uno", album="D", artist="X")
        self.b = sample("flac", self.d, name="02 b", title="Dos", album="D", artist="X")
        library(self.d)

    def test_unexpected_error_does_not_abort_batch(self):
        real = surco.write_tags

        def boom(path, changes):
            if path == self.a:
                raise struct.error("etiqueta dañada")
            return real(path, changes)
        with mock.patch.object(surco, "write_tags", boom):
            batch = surco.meta_apply([{"path": self.a, "changes": {"title": "x"}}, {"path": self.b, "changes": {"title": "Dos nuevo"}}])
        self.assertEqual(tags(self.b)["title"], "Dos nuevo")
        self.assertIn("1 archivo", surco.META["error"])
        self.assertEqual(surco.META["last_batch"], batch)
        self.assertEqual(surco.META["done"], 2)

    def test_undo_row_written_before_file(self):
        seen = {}
        real = surco.write_tags

        def spy(path, changes):
            with surco.DBLOCK:
                seen["rows"] = surco.CON.execute("SELECT COUNT(*) FROM meta_undo WHERE path=?", (path,)).fetchone()[0]
            return real(path, changes)
        with mock.patch.object(surco, "write_tags", spy):
            batch = surco.meta_apply([{"path": self.a, "changes": {"title": "Uno nuevo"}}])
        self.assertGreaterEqual(seen["rows"], 1)
        self.assertEqual(surco.meta_undo(batch), {"restored": 1, "skipped": 0})

    def test_failed_write_leaves_no_undo_row(self):
        with mock.patch.object(surco, "write_tags", side_effect=surco.Bad("no")):
            batch = surco.meta_apply([{"path": self.a, "changes": {"title": "x"}}])
        with surco.DBLOCK:
            self.assertEqual(surco.CON.execute("SELECT COUNT(*) FROM meta_undo WHERE batch=?", (batch,)).fetchone()[0], 0)

    def test_scan_removes_leftover_tmp(self):
        left = self.a + ".surco-tmp"
        open(left, "wb").write(b"resto")
        surco.scan()
        self.assertFalse(os.path.exists(left))

    def test_multi_value_artist_refused(self):
        p = sample("flac", self.d, name="03 c", title="Tres", album="D", ARTIST="A")
        # agrega un segundo ARTIST a mano
        surco.flac_set_comments(p, {})
        import re as _re
        b = bytearray(open(p, "rb").read())
        open(p, "wb").write(b)
        with open(p, "rb") as f:
            pass
        surco.vorbis_edit  # el escritor quita todos los ARTIST; con dos valores se perdería uno
        comments_two = [b"TITLE=Tres", b"ARTIST=A", b"ARTIST=B"]
        real_edit = surco.vorbis_edit
        surco.vorbis_edit = lambda c, ch: comments_two if not ch else real_edit(c, ch)
        try:
            surco.flac_set_comments(p, {})
        finally:
            surco.vorbis_edit = real_edit
        self.assertIn("artist", tags(p).get("_multi", set()))
        library(self.d)
        surco.meta_apply([{"path": p, "changes": {"artist": "A & B"}}])
        self.assertIn("varios valores", surco.META["error"])
        self.assertEqual(ffprobe_tags(p)["artist"], "A;B")


class AutoInstallGuard(unittest.TestCase):
    def test_apply_refused_during_meta_job(self):
        surco.upd_set(enabled=True)
        surco.UPD["state"] = "ready"
        surco.META["job"] = True
        try:
            with self.assertRaisesRegex(surco.Bad, "metadatos"):
                surco.upd_post("apply", {})
        finally:
            surco.META["job"] = False
            surco.UPD["state"] = "idle"
            surco.upd_set(enabled=False)


if __name__ == "__main__":
    unittest.main()
