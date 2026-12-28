"""Un ListenBrainz de mentiras: contesta como dice su documentación. Lo usan las pruebas de la PC y las del celular."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from urllib.parse import parse_qs, unquote, urlparse


class Brainz(ThreadingHTTPServer):
    """got: lo que le mandan; listens: lo que ya tiene cada quien; codes: con qué contestar a lo siguiente, si no es con un 200."""
    daemon_threads = allow_reuse_address = True
    most = 1000  # cuántas escuchas da por petición

    def __init__(self, port=0):
        site, got = self, []
        self.got, self.asked, self.codes, self.refuse, self.listens = got, [], [], set(), []

        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                site.asked.append(self.path)
                if site.codes:
                    return self.say({"error": "no"}, site.codes.pop(0))
                who = {"Token bueno": "ana", "Token de-beto": "beto & co"}.get(self.headers["Authorization"])
                u = urlparse(self.path)
                if u.path == "/1/validate-token":
                    return self.say({"code": 200, "message": "Token valid.", "valid": True, "user_name": who} if who else
                                    {"code": 200, "message": "Token invalid.", "valid": False})
                q = {k: int(v[0]) for k, v in parse_qs(u.query).items()}
                new = sorted((x for x in site.listens if x["listened_at"] > q["min_ts"] and unquote(u.path) == f"/1/user/{x['user_name']}/listens"),
                             key=lambda x: x["listened_at"])[:min(q["count"], site.most)]
                self.say({"payload": {"count": len(new), "listens": new[::-1]}})

            def do_POST(self):
                m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if site.codes:
                    return self.say({"error": "no"}, site.codes.pop(0))
                names = [x["track_metadata"]["track_name"] for x in m["payload"]]
                if site.refuse & set(names):
                    return self.say({"code": 400, "error": "Invalid listen"}, 400)
                got.append((m["listen_type"], [(n, x.get("listened_at")) for n, x in zip(names, m["payload"])], dict(self.headers), m["payload"]))
                self.say({"status": "ok"})

            def say(self, o, code=200):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                if code == 429:
                    self.send_header("X-RateLimit-Remaining", "0")
                    self.send_header("X-RateLimit-Reset-In", "2")
                self.end_headers()
                self.wfile.write(json.dumps(o).encode())

            def log_message(self, *a):
                pass
        super().__init__(("0.0.0.0", port), Page)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def server_bind(self):  # la de siempre pregunta en la red cómo se llama esta computadora, y puede tardarse segundos
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def heard(self, at, artist, title, by="Otra app", user="ana"):
        """Algo que ya estaba en su historial."""
        self.listens.append({"listened_at": at, "user_name": user, "track_metadata": {"artist_name": artist, "track_name": title,
                                                                                     "additional_info": {"submission_client": by} if by else {}}})

    def stop(self):
        self.shutdown()
        self.server_close()
