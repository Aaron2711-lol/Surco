import json, socket, threading, time, unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def get(self, path):
        return json.loads(urlopen(self.base + path, timeout=5).read())

    def post(self, path, body, header=True):
        h = {"Content-Type": "application/json"}
        if header:
            h["X-Surco"] = "1"
        return json.loads(urlopen(Request(self.base + path, json.dumps(body).encode(), h), timeout=10).read())

    def test_ping_has_version(self):
        self.assertEqual(self.get("/api/ping"), {"app": "surco", "version": surco.VERSION})

    def test_meta_routes_reject_without_header(self):
        with self.assertRaises(HTTPError) as e:
            self.post("/api/meta/config", {"enabled": True}, header=False)
        self.assertEqual(e.exception.code, 403)

    def test_update_state_and_config(self):
        r = self.post("/api/update/config", {"enabled": True, "auto": True})
        self.assertEqual((r["enabled"], r["auto"], r["version"]), (True, True, surco.VERSION))
        self.assertEqual(self.get("/api/update")["kind"], "git")  # las pruebas corren en el repositorio
        self.post("/api/update/config", {"enabled": False, "auto": False})

    def test_meta_config_and_summary(self):
        self.post("/api/meta/config", {"enabled": True})
        r = self.get("/api/meta")
        self.assertTrue(r["enabled"])
        self.assertIn("albums", r)
        self.assertIn("history", r)
        self.post("/api/meta/config", {"enabled": False})


    def test_csv_only_when_enabled(self):
        with self.assertRaises(HTTPError) as e:
            urlopen(self.base + "/api/meta/csv", timeout=5)
        self.assertEqual(e.exception.code, 404)
        self.post("/api/meta/config", {"enabled": True})
        try:
            r = urlopen(self.base + "/api/meta/csv", timeout=5)
            self.assertIn("attachment", r.headers["Content-Disposition"])
            self.assertTrue(r.read().decode("utf-8-sig").startswith("Artista,Disco,Pista"))
        finally:
            self.post("/api/meta/config", {"enabled": False})


class AfterUpdate(unittest.TestCase):
    def test_after_update_retries_port(self):
        port = free_port()
        busy = socket.socket(); busy.bind(("127.0.0.1", port)); busy.listen()
        threading.Timer(2, busy.close).start()
        for w in ("rel_worker", "upd_worker", "lb_worker", "lf_worker"):  # no terminan nunca: se quedarían trabajando durante las demás pruebas
            off = mock.patch.object(surco, w, lambda: None)
            off.start()
            self.addCleanup(off.stop)
        threading.Thread(target=surco.main, args=(["--after-update", "--no-window", "--port", str(port)],), daemon=True).start()
        deadline, ok = time.time() + 12, False
        while time.time() < deadline and not ok:
            try:
                ok = json.loads(urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1).read())["app"] == "surco"
            except Exception:
                time.sleep(0.3)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
