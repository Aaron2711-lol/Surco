"""Un Last.fm de mentiras: revisa la firma y contesta como el de verdad, según lo que hacen pylast y Navidrome."""
import hashlib, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

KEY, SECRET = "a1" * 16, "b2" * 16


class LastFm(ThreadingHTTPServer):
    """got: lo apuntado; allowed: si el usuario ya aceptó; codes: con qué error contestar a lo siguiente («500» es sin explicación)."""
    daemon_threads = True

    def __init__(self):
        site = self
        self.got, self.asked, self.codes, self.refuse, self.allowed = [], [], [], set(), False

        class Page(BaseHTTPRequestHandler):
            def do_POST(self):
                q = dict(parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True))
                site.asked.append(q["method"])
                sig = q.pop("api_sig")
                if q.pop("format") != "json":
                    return self.no(5)
                if site.codes:
                    return self.no(site.codes.pop(0))
                if q["api_key"] != KEY:
                    return self.no(10)
                if sig != hashlib.md5(("".join(k + q[k] for k in sorted(q)) + SECRET).encode()).hexdigest():
                    return self.no(13)
                if q["method"] == "auth.getToken":
                    return self.say({"token": "permiso"})
                if q["method"] == "auth.getSession":
                    return self.say({"session": {"name": "ana", "key": "sesion", "subscriber": 0}}) if site.allowed and q["token"] == "permiso" else self.no(14)
                if q["sk"] != "sesion":
                    return self.no(9)
                n = sum(k.startswith("track[") for k in q)
                some = [{k[:-len(f"[{i}]")]: v for k, v in q.items() if k.endswith(f"[{i}]")} for i in range(n)]
                if n > 50 or site.refuse & {x["track"] for x in some}:
                    return self.no(6)
                site.got.append(some)
                self.say({"scrobbles": {"@attr": {"accepted": n, "ignored": 0}}})

            def no(self, code):
                if code == 500:
                    self.send_response(500)
                    self.end_headers()
                    return self.wfile.write(b"<html>")
                self.say({"error": code, "message": "No"}, 403)

            def say(self, o, code=200):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(o).encode())

            def log_message(self, *a):
                pass
        super().__init__(("127.0.0.1", 0), Page)
        self.url = f"http://127.0.0.1:{self.server_address[1]}/2.0/"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self):
        self.shutdown()
        self.server_close()
