import hashlib, io, json, os, shutil, tempfile, threading, unittest, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tests.base import surco

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def code_zip(version="9.9.9", extra=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Surco/surco.py", f'VERSION = "{version}"\n')
        z.writestr("Surco/web/index.html", f"<title>Surco {version}</title>")
        z.writestr("Surco/README.md", "nuevo")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return b.getvalue()


class FakeGH:
    def __init__(self, tag="v9.9.9", asset=b"", name="Surco-codigo.zip", digest="ok", truncate=False):
        hits = self.hits = []
        sha = "sha256:" + hashlib.sha256(asset).hexdigest() if digest == "ok" else digest

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hits.append(self.path)
                if self.path == "/releases/latest":
                    a = {"name": name, "size": len(asset), "browser_download_url": f"{base}/dl/{name}"}
                    if sha:
                        a["digest"] = sha
                    b = json.dumps({"tag_name": tag, "body": "Novedades de prueba", "assets": [a]}).encode()
                else:
                    b = asset
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b[:len(b) // 2] if truncate and self.path.startswith("/dl/") else b)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = base

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


class Update(unittest.TestCase):
    def setUp(self):
        self.app = tempfile.mkdtemp()
        shutil.copy(os.path.join(REPO, "surco.py"), self.app)
        shutil.copytree(os.path.join(REPO, "web"), os.path.join(self.app, "web"))
        open(os.path.join(self.app, "README.md"), "w").write("viejo")
        self._app, surco.APP_DIR = surco.APP_DIR, __import__("pathlib").Path(self.app)
        surco.upd_set(enabled=True, auto=False, last=0)
        surco.UPD.update(latest=None, asset=None, state="idle", error="", staged="")

    def tearDown(self):
        surco.APP_DIR = self._app

    def serve(self, **kw):
        self.gh = FakeGH(**kw)
        self.addCleanup(self.gh.close)
        surco.GH_API = self.gh.base

    def test_vtuple_order(self):
        self.assertGreater(surco.vtuple("v1.10.0"), surco.vtuple("1.9.9"))
        self.assertEqual(surco.vtuple("raro"), (0,))

    def test_off_no_network(self):
        self.serve(asset=code_zip())
        surco.upd_set(enabled=False)
        with self.assertRaises(surco.Bad):
            surco.upd_check()
        self.assertEqual(self.gh.hits, [])

    def test_newer_version_detected(self):
        self.serve(asset=code_zip())
        surco.upd_check()
        self.assertEqual((surco.UPD["latest"], surco.UPD["notes"]), ("9.9.9", "Novedades de prueba"))
        self.assertEqual(surco.UPD["asset"]["url"], self.gh.base + "/dl/Surco-codigo.zip")

    def test_same_version_nothing(self):
        self.serve(tag="v" + surco.VERSION, asset=code_zip())
        surco.upd_check()
        self.assertIsNone(surco.UPD["latest"])

    def download(self):
        surco.upd_check()
        surco.upd_download()

    def test_bad_digest_rejected(self):
        self.serve(asset=code_zip(), digest="sha256:" + "0" * 64)
        self.download()
        self.assertEqual(surco.UPD["state"], "error")
        self.assertFalse(os.path.exists(os.path.join(self.app, ".surco-nuevo.zip")))

    def test_missing_digest_rejected(self):
        self.serve(asset=code_zip(), digest=None)
        self.download()
        self.assertEqual(surco.UPD["state"], "error")
        self.assertIn("huella", surco.UPD["error"])

    def test_download_truncated(self):
        self.serve(asset=code_zip(), truncate=True)
        self.download()
        self.assertEqual(surco.UPD["state"], "error")
        self.assertFalse(os.path.exists(os.path.join(self.app, ".surco-nuevo.zip")))

    def test_install_source_replaces_files(self):
        self.serve(asset=code_zip())
        self.download()
        self.assertEqual(surco.UPD["state"], "ready")
        surco.upd_install()
        self.assertIn('VERSION = "9.9.9"', open(os.path.join(self.app, "surco.py")).read())
        self.assertEqual(open(os.path.join(self.app, "web", "index.html")).read(), "<title>Surco 9.9.9</title>")
        self.assertEqual(open(os.path.join(self.app, "README.md")).read(), "nuevo")
        self.assertEqual(sorted(os.listdir(self.app)), ["README.md", "surco.py", "web"])

    def test_zip_with_dotdot_rejected(self):
        self.serve(asset=code_zip(extra={"Surco/../../malo.txt": "x"}))
        self.download()
        with self.assertRaises(surco.Bad):
            surco.upd_install()
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.app), "malo.txt")))
        self.assertIn(f'VERSION = "{surco.VERSION}"', open(os.path.join(self.app, "surco.py")).read())

    def test_git_checkout_not_installed(self):
        os.mkdir(os.path.join(self.app, ".git"))
        self.serve(asset=code_zip())
        surco.upd_check()
        self.assertEqual(surco.install_kind(), "git")
        with self.assertRaises(surco.Bad):
            surco.upd_download()


if __name__ == "__main__":
    unittest.main()
