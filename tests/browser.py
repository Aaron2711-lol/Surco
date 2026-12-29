"""Un navegador sin ventana para probar la página. Habla con Chromium por --remote-debugging-pipe: no necesita dependencias.
Tab sirve también para la página dentro de la app de Android (tests/celular.py): su WebView entiende las mismas órdenes."""
import base64, json, os, shutil, subprocess, tempfile, threading, time

CHROME = next((p for p in map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")) if p), None)


class Tab:
    """Una página que se maneja por el protocolo de DevTools. Quien la hereda pone _send(bytes) y _recv(), que entrega mensajes completos."""
    touch = False

    def start(self):
        self.n, self.got, self.cv, self.sid = 0, {}, threading.Condition(), None
        self.errors, self.urls, self.flying = [], [], {}
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for m in map(json.loads, self._recv()):
            with self.cv:
                if "id" in m:
                    self.got[m["id"]] = m
                elif m["method"] == "Runtime.exceptionThrown":
                    d = m["params"]["exceptionDetails"]
                    self.errors.append((d.get("exception") or {}).get("description") or d["text"])
                elif m["method"] == "Network.requestWillBeSent":
                    q = m["params"]["request"]
                    self.urls.append((q["method"], q["url"]))
                    if "/api/" in q["url"] and not q["url"].endswith("/api/alive"):
                        self.flying[m["params"]["requestId"]] = q["url"]
                elif m["method"] in ("Network.responseReceived", "Network.loadingFinished", "Network.loadingFailed"):
                    self.flying.pop(m["params"]["requestId"], None)
                self.cv.notify_all()
        with self.cv:
            self.got[None] = True  # se cerró: nadie más va a contestar
            self.cv.notify_all()

    def cmd(self, method, **params):
        with self.cv:
            self.n += 1
            n = self.n
        m = {"id": n, "method": method, "params": params}
        if self.sid:
            m["sessionId"] = self.sid
        self._send(json.dumps(m).encode())
        with self.cv:
            if not self.cv.wait_for(lambda: n in self.got or None in self.got, 60) or n not in self.got:
                raise TimeoutError(f"La página no contestó a {method}")
            r = self.got.pop(n)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]

    def open(self, url, ready="document.readyState==='complete'"):
        with self.cv:
            self.flying.clear()
        self.cmd("Page.navigate", url=url)
        self.wait(ready)

    def js(self, expr):
        r = self.cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in r:
            raise AssertionError(f"{expr}\n→ {r['result'].get('description')}")
        return r["result"].get("value")

    def wait(self, expr, timeout=10):
        end = time.time() + timeout
        while True:
            try:
                v = self.js(expr)
            except (AssertionError, RuntimeError) as e:  # la página puede estar a media carga
                v, last = None, e
            else:
                last = v
            if v:
                return v
            if time.time() > end:
                raise AssertionError(f"No se cumplió en {timeout} s: {expr}\n→ {last!r}\nErrores de la página: {self.errors}")
            time.sleep(0.03)

    def tap(self, sel):
        """Toca el centro del elemento como lo haría una persona: si otra cosa lo tapa, falla."""
        q = json.dumps(sel)
        with self.cv:  # lo que está por llegar puede mover el elemento entre que se mide y se toca
            self.cv.wait_for(lambda: not self.flying, 3)
        p = self.wait(f"""(()=>{{const e=document.querySelector({q});if(!e)return null;e.scrollIntoView({{block:'nearest',inline:'nearest',behavior:'instant'}});
          const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2,h=document.elementFromPoint(x,y);
          return r.width&&h&&(e===h||e.contains(h))?{{x,y}}:null}})()""")
        if self.touch:
            self.cmd("Input.dispatchTouchEvent", type="touchStart", touchPoints=[p])
            self.cmd("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        else:
            for t in ("mouseMoved", "mousePressed", "mouseReleased"):
                self.cmd("Input.dispatchMouseEvent", type=t, **p, **({} if t == "mouseMoved" else {"button": "left", "clickCount": 1}))

    def key(self, key, code=None, vk=0, text=""):
        for t in ("keyDown", "keyUp"):
            self.cmd("Input.dispatchKeyEvent", type=t, key=key, code=code or key, windowsVirtualKeyCode=vk,
                     **({"text": text} if text and t == "keyDown" else {}))

    def text(self, sel):
        return self.js(f"document.querySelector({json.dumps(sel)}).textContent.trim()")

    def shot(self, path):
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.cmd("Page.captureScreenshot", format="png")["data"]))


class Browser(Tab):
    """Una pestaña con perfil propio y temporal. init: código que corre antes que el de la página."""

    def __init__(self, width=1280, height=820, touch=False, scale=1, init="", args=()):
        self.dir = tempfile.mkdtemp(prefix="surco-chromium-")
        r1, w1 = os.pipe()
        r2, w2 = os.pipe()
        cmd = [CHROME, "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={self.dir}", "--no-first-run",
               "--no-default-browser-check", "--disable-extensions", "--mute-audio",
               "--autoplay-policy=no-user-gesture-required", *(["--no-sandbox"] if os.environ.get("CI") else []), *args,
               # sin ventana, Chromium cree que no hay ratón: (hover:hover) y (pointer:fine)
               *([] if touch else ["--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4"]),
               "about:blank"]
        # Chromium lee órdenes del descriptor 3 y contesta por el 4
        self.p = subprocess.Popen(["bash", "-c", f'exec "$@" 3<&{r1} 4>&{w2}', "bash", *cmd], pass_fds=(r1, w2),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r1); os.close(w2)
        self.w, self.r = w1, r2
        self.start()
        page = next(t for t in self.cmd("Target.getTargets")["targetInfos"] if t["type"] == "page")
        self.sid = self.cmd("Target.attachToTarget", targetId=page["targetId"], flatten=True)["sessionId"]
        for dom in ("Page", "Runtime", "Network"):
            self.cmd(dom + ".enable")
        self.touch = touch
        self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=touch)
        self.cmd("Emulation.setTimezoneOverride", timezoneId="America/Mexico_City")  # las horas que se esperan no dependen de dónde corra
        if touch:
            self.cmd("Emulation.setTouchEmulationEnabled", enabled=True)
            self.cmd("Emulation.setEmitTouchEventsForMouse", enabled=False)
            self.cmd("Emulation.setScrollbarsHidden", hidden=True)
        if init:
            self.cmd("Page.addScriptToEvaluateOnNewDocument", source=init)

    def _recv(self):
        buf = b""
        while True:
            try:
                b = os.read(self.r, 1 << 16)
            except OSError:
                b = b""
            if not b:
                return
            *msgs, buf = (buf + b).split(b"\0")
            yield from msgs

    def _send(self, data):
        data += b"\0"
        while data:
            data = data[os.write(self.w, data):]

    def close(self):
        try:
            os.close(self.w)
        except OSError:
            pass
        try:
            self.p.wait(8)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        os.close(self.r)
        shutil.rmtree(self.dir, ignore_errors=True)
