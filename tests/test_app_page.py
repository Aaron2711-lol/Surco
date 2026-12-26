"""La misma página dentro de la app de Android, con una app simulada (app_simulada.js) en lugar de Media3."""
import json, os, unittest
from tests.base import surco
from tests.test_page import PageBase

with open(os.path.join(os.path.dirname(__file__), "app_simulada.js"), encoding="utf-8") as f:
    SIM = f.read()


class App(PageBase):
    init = SIM

    def ops(self, op):
        return self.b.js(f"app.ops({json.dumps(op)})")

    def titles(self, m):
        """Los títulos de la cola que la página le mandó a la app."""
        tr = surco.build_library()["tracks"]
        return [tr[i]["title"] for i in m["ids"]]

    def tid(self, title):
        return next(t["id"] for t in surco.build_library()["tracks"].values() if t["title"] == title)

    def send(self, m):
        self.b.js(f"app.send({json.dumps(m)})")

    def test_the_app_plays(self):
        self.play()
        self.now("Uno")
        m, = self.ops("abrir")
        self.assertEqual((self.titles(m), m["i"], m["luego"]), (["Uno", "Dos", "Tres", "Cuatro"], 0, 0))
        self.b.wait("document.querySelector('#bDur').textContent==='0:12'")
        self.b.wait("document.querySelector('#bCur').textContent==='0:01'")
        self.b.tap("#bPlay")
        self.now("Uno", playing=False)
        at = self.b.text("#bCur")
        self.assertEqual(len(self.ops("pausa")), 1)
        self.seek(500)
        self.b.wait("document.querySelector('#bCur').textContent==='0:06'")
        self.assertEqual([m["t"] for m in self.ops("ir")], [6])
        self.b.tap("#bPlay")
        self.now("Uno")
        self.assertIn(at, ("0:01", "0:02"))
        # ni audio en la página, ni la conexión que mantiene vivo el servidor de escritorio
        self.assertFalse([u for _, u in self.b.urls if "/audio/" in u or "/api/alive" in u])

    def test_desktop_only_controls_are_hidden(self):
        self.play()
        self.now("Uno")
        self.b.tap("#rClose")
        self.b.tap('#view [data-v="lists"]')
        shown = "[...document.querySelectorAll({})].some(e=>e.checkVisibility())"
        for sel in (".vol", "#openCfg", "#openAddons", "#impF input", ".m3u"):
            self.assertTrue(self.b.js(f"document.querySelectorAll({json.dumps(sel)}).length>0"), sel)
            self.assertFalse(self.b.js(shown.format(json.dumps(sel))), sel)
        self.assertTrue(self.b.js(shown.format("'#rescan'")))

    def test_the_app_chooses_the_files(self):
        """En el celular no se escriben rutas: importar y exportar abren el selector de Android."""
        path = os.path.join(self.d, "del dap.m3u8")
        with open(path, "w", encoding="utf-8") as f:
            f.write("marea/01 Uno.flac\nno está.mp3\n")
        self.b.js(f"app.answer={{'/api/playlists/import':{{path:{json.dumps(path)}}}}}")  # lo que eligió el usuario
        self.b.tap('#view [data-v="lists"]')
        self.b.tap("#impF button")
        self.b.wait("document.querySelector('#plT')?.textContent==='del dap'")
        self.assertIn("Importé 1 de 2 pistas", self.b.text(".note"))
        self.assertEqual(self.ops("post")[-1]["body"], {})
        self.b.js("app.answer={'/api/playlists/import':{cancelado:true}}")  # o cerró el selector sin elegir nada
        self.b.tap("[data-back]")
        self.b.tap("#impF button")
        self.b.js("new Promise(r=>setTimeout(r,150))")
        self.assertFalse(self.b.js("document.querySelector('#toast').classList.contains('show')"))
        self.assertFalse(self.b.js("document.querySelector('#impF button').disabled"))

    def test_follows_the_app(self):
        self.play()
        self.now("Uno")
        self.b.js("app.move(1)"); self.now("Dos")
        self.b.js("app.move(3)"); self.now("Cuatro")
        self.assertEqual(self.row(), ["Cuatro"])
        self.b.js("app.move(2)"); self.now("Tres")
        self.b.tap("#bNext"); self.now("Cuatro")

    def test_later_while_the_page_was_frozen(self):
        self.play()
        self.now("Uno")
        self.menu(3, "Reproducir después"); self.menu(2, "Reproducir después")
        self.b.wait("app.ops('cola').length===2")
        m = self.ops("cola")[-1]
        self.assertEqual((self.titles(m), m["i"], m["luego"]), (["Uno", "Cuatro", "Tres", "Dos", "Tres", "Cuatro"], 0, 2))
        self.b.js("app.move(1)"); self.now("Cuatro")
        self.b.js("app.move(3)"); self.now("Dos")  # pasó dos de golpe
        self.b.tap("#bNext"); self.now("Tres")
        self.assertEqual(self.ops("abrir")[-1]["luego"], 0)

    def test_later_waits_when_the_app_goes_back(self):
        self.play()
        self.b.tap("#bNext"); self.now("Dos")
        self.menu(3, "Reproducir después")
        self.b.wait("app.ops('cola').length===1")
        self.b.js("app.move(0)"); self.now("Uno")
        self.b.wait("app.ops('cola').length===2")
        m = self.ops("cola")[-1]
        self.assertEqual((self.titles(m), m["i"], m["luego"]), (["Uno", "Cuatro", "Dos", "Tres", "Cuatro"], 0, 1))
        self.now("Uno")

    def test_page_comes_back_with_music_on(self):
        self.play()
        self.now("Uno")
        self.menu(3, "Reproducir después"); self.menu(3, "Reproducir después")
        self.b.wait("app.ops('cola').length===2")
        self.b.js("app.move(1)"); self.now("Cuatro")
        self.load()
        self.now("Cuatro")
        self.b.wait("document.querySelector('#bDur').textContent==='0:12'")
        self.b.tap("#bNext"); self.now("Cuatro")  # la otra pendiente
        self.b.tap("#bNext"); self.now("Dos")
        self.b.tap("#bCover")
        self.b.wait("!document.querySelector('#rec').hidden")
        self.assertEqual(self.row(), ["Dos"])

    def test_page_comes_back_and_a_track_is_gone(self):
        self.play()
        self.now("Uno")
        self.b.js("{const k='app-simulada',s=JSON.parse(localStorage.getItem(k));s.cola.ids.splice(1,0,'yanoexiste');s.cola.ids.unshift('estatampoco');s.i=s.cola.i=3;"
                  "localStorage.setItem(k,JSON.stringify(s))}")
        self.load()
        self.now("Dos")
        self.b.wait("app.ops('cola').length===1")
        m = self.ops("cola")[-1]
        self.assertEqual((self.titles(m), m["i"]), (["Uno", "Dos", "Tres", "Cuatro"], 1))

    def test_list_context_survives(self):
        self.b.js("""fetch('/api/playlists',{method:'POST',headers:{'X-Surco':'1'},body:JSON.stringify({name:'De viaje',keys:['los faros|marea alta|tres','los faros|marea alta|uno']})})""")
        self.load()
        self.b.tap('#view [data-v="lists"]')
        self.b.tap(".crate[data-pl]")
        self.b.tap('#pli [data-play="0"]'); self.now("Tres")
        self.load()
        self.now("Tres")
        self.b.tap("#bCover")
        self.b.wait("document.querySelector('#rTlh').textContent==='Lista · De viaje'")

    def test_posts_go_through_the_bridge(self):
        self.disc("Marea alta")
        self.b.tap("#rAdd"); self.pick("Nueva lista…")
        self.b.wait("!document.querySelector('#ask').hidden")
        self.b.tap("#askOk")
        self.toast("creada con 4 pistas")
        self.assertIn("/api/playlists", [m["path"] for m in self.ops("post")])
        self.assertEqual(len([1 for m, _ in self.b.urls if m == "POST"]), len(self.ops("post")))

    def test_the_app_counts(self):
        self.play()
        self.now("Uno")
        self.seek(400)
        thick = "document.querySelector('.spine[aria-label^=\"Marea alta\"]').style.getPropertyValue('--w')"
        self.assertEqual(self.b.js(thick), "19px")
        self.send({"ev": "contada", "id": self.tid("Uno")})
        self.b.wait(thick + "==='22px'")  # los lomos engordan con las reproducciones
        self.b.tap("#rClose")
        self.disc("Marea alta")
        self.b.wait("document.querySelector('#rChips').textContent.includes('1 reproducción')")
        self.assertNotIn("/api/play", [m["path"] for m in self.ops("post")])

    def test_failed_track(self):
        self.play()
        self.now("Uno")
        self.send({"ev": "falla", "id": self.tid("Uno")})
        self.toast("No pude reproducir «Uno»")

    def test_back_button(self):
        def back():
            self.b.js("app.send({ev:'atras'})")
        hid = "document.querySelector('{}').hidden"
        self.play()
        self.now("Uno")
        self.b.tap("#bLyr")
        self.b.wait("!" + hid.format("#lyr"))
        back(); self.b.wait(hid.format("#lyr"))
        self.b.tap('#rTracks [data-more="0"]')
        self.b.wait("!" + hid.format("#menu"))
        back(); self.b.wait(hid.format("#menu"))
        self.assertFalse(self.b.js(hid.format("#rec")))
        back(); self.b.wait(hid.format("#rec"))
        self.b.tap('#view [data-v="lists"]')
        self.b.wait("document.querySelector('#wall').classList.contains('listed')")
        back(); self.b.wait("!document.querySelector('#wall').classList.contains('listed')")
        self.assertEqual(self.ops("salir"), [])
        back(); self.b.wait("app.ops('salir').length===1")

    def test_old_news_and_garbage_are_ignored(self):
        self.play()
        self.b.tap("#bNext"); self.now("Dos")
        self.send({"ev": "estado", "v": 1, "i": 0, "suena": False, "t": 5, "d": 12})  # salió antes de la última orden
        for m in ("esto no es json", {}, {"ev": "nada"}, {"n": 999, "data": 1}):
            self.send(m)
        self.b.js("new Promise(r=>setTimeout(r,120))")
        self.now("Dos")

    def test_exact_usb(self):
        """Lo que le llega al DAC. La página no adivina: repite lo que le dice la app."""
        def says(m, *texts):
            self.send({"ev": "salida", "on": False, "dac": "KA3", **m})
            for x in texts:
                self.b.wait(f"document.querySelector('#usbSay').textContent.includes({json.dumps(x)})")
        shown = "document.querySelector('#usb').checkVisibility()"
        self.assertFalse(self.b.js(shown))  # en el escritorio y antes de Android 14 no existe
        says({"estado": "sin", "dac": None}, "Conecta un DAC USB")
        self.assertTrue(self.b.js(shown))
        says({"estado": "no"}, "Este teléfono no lo permite con «KA3»")
        says({"estado": "lista", "bits": 32, "hz": 384000}, "«KA3»", "32 bit · 384 kHz", "Baja antes el volumen")
        self.b.tap("#usb label")
        self.b.wait("app.ops('exacta').length===1")
        self.assertIs(self.ops("exacta")[0]["on"], True)
        says({"on": True, "estado": "lista", "bits": 32, "hz": 384000}, "Al reproducir")
        self.assertNotIn("Baja antes", self.b.text("#usbSay"))
        says({"on": True, "estado": "si", "bits": 16, "hz": 44100}, "16 bit · 44.1 kHz")
        says({"on": True, "estado": "pista", "bits": 24, "hz": 192000}, "Esta pista no", "24 bit · 192 kHz")
        says({"on": True, "estado": "fallo"}, "Android no lo permitió")
        for ev, text in ("apagada", "Apagué «USB bit-perfect»"), ("muda", "vuelve a conectarlo"):
            self.send({"ev": ev})
            self.b.wait(f"document.querySelector('#toast').textContent.includes({json.dumps(text)})")
        self.assertTrue(self.b.js("document.querySelector('#usbOn').checked"))
        says({"estado": "lista", "bits": 24, "hz": 96000, "dac": "<b>x</b>"}, "«<b>x</b>»")
        self.assertFalse(self.b.js("document.querySelector('#usbOn').checked"))

    def test_lists_in_files(self):
        """Un .m3u8 del teléfono es una lista más, pero manda el archivo: para editarla se le hace una copia."""
        file = {"id": -7, "name": "Ruta", "created": 1, "items": ["los faros|marea alta|tres", "los faros|marea alta|uno"], "archivo": "Ruta.m3u8", "faltan": 1}
        self.b.tap('#view [data-v="lists"]')
        self.b.js(f"app.files=[{json.dumps(file)}]")
        surco.STATE["version"] += 1
        self.send({"ev": "biblioteca"})
        self.b.tap('.crate[data-pl="-7"]')
        self.assertEqual(self.b.js("[...document.querySelectorAll('#lists .btns button')].map(e=>e.textContent)"), ["Reproducir", "Aleatorio", "Editar"])
        self.assertEqual(self.b.js("document.querySelectorAll('#pli .grip,#pli [data-plrm],#pli [draggable]').length"), 0)
        self.assertEqual(self.b.js("document.querySelector('#plHint').innerText"), "Viene del archivo «Ruta.m3u8» del teléfono y cambia con él. Falta 1 pista que no está en el teléfono.")
        self.b.tap('#pli [data-play="0"]'); self.now("Tres")
        self.b.tap("#bCover")
        self.b.wait("document.querySelector('#rTlh').textContent==='Lista · Ruta'")
        self.b.tap('#rTracks [data-more="0"]'); self.pick("Agregar a lista…")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#menu button')].map(e=>e.textContent)"), ["Nueva lista…"])
        self.b.key("Escape", vk=27)
        self.b.tap("#rClose")
        self.b.tap('#lists [data-act="edit"]')
        self.b.wait("document.querySelectorAll('#pli .grip').length===2")  # ya es propia
        self.assertIn("ya no cambia con el archivo", self.b.text(".note"))
        self.b.tap("#lists [data-back]")
        self.assertEqual(self.b.js("[...document.querySelectorAll('.crate[data-pl] b')].map(e=>e.textContent)"), ["Ruta"])
        self.b.tap(".crate[data-pl]")
        self.b.tap('#lists [data-act="delete"]')
        self.b.tap("#askOk")
        self.b.wait("!!document.querySelector('.crate[data-pl=\"-7\"]')")  # y si la borra, vuelve la del archivo

    def test_library_changed(self):
        self.play()
        self.now("Uno")
        surco.STATE["version"] += 1
        n = "performance.getEntriesByType('resource').filter(e=>e.name.endsWith('/api/library')).length"
        before = self.b.js(n)
        self.send({"ev": "biblioteca"})
        self.b.wait(f"{n}>{before}")
        self.now("Uno")


class NewPhone(PageBase):
    """El primer arranque: todavía no hay discos que mostrar."""
    init = SIM + """app.status={scanning:false,phase:'',done:0,total:0,found:0,version:0,error:'',dirs:[],ffmpeg:true,m3u_dir:'',permiso:false};"""
    ops, send = App.ops, App.send

    def load(self):
        self.b.open(self.base + "/", ready="!document.querySelector('#drop').hidden")

    def status(self, **x):
        self.b.js(f"app.status={{...app.status,...{json.dumps(x)}}};app.send({{ev:'biblioteca'}})")

    def test_asks_for_permission(self):
        self.assertIn("permiso", self.b.text("#drop p"))
        self.assertEqual(self.b.js("document.querySelectorAll('#drop button,#drop input').length"), 1)
        # Si la página se pone al día con el dedo encima del botón, sigue siendo el mismo botón y el toque no se pierde
        self.b.js("window.button=document.querySelector('#drop button')")
        self.status(scanning=True, found=9)
        self.b.wait("!document.querySelector('#prog').hidden")
        self.assertTrue(self.b.js("button.isConnected"))
        self.b.tap("#drop button")
        self.b.wait("app.ops('permiso').length===1")
        self.status(permiso=True, scanning=True, phase="Leyendo etiquetas", done=3, total=9, found=9)
        self.b.wait("document.querySelector('#drop').hidden&&!document.querySelector('#prog').hidden")
        self.b.js("app.status=null")
        self.b.wait("document.querySelectorAll('.spine[data-id]').length===3")
        self.assertTrue(self.b.js("document.querySelector('#drop').hidden&&document.querySelector('#prog').hidden"))

    def test_there_is_no_music(self):
        self.status(permiso=True)
        self.b.wait("document.querySelector('#drop h2').textContent==='No encontré música'")
        self.b.tap("#drop button")
        self.b.wait("app.ops('post').length===1")
        self.assertEqual(self.ops("post")[0]["path"], "/api/rescan")

    def test_permission_taken_away_later(self):
        """La biblioteca sigue ahí, pero nada puede sonar: hay que decirlo."""
        self.b.js("app.status=null;app.send({ev:'biblioteca'})")
        self.b.wait("document.querySelector('#drop').hidden")
        self.b.js("{const f=window.fetch;window.fetch=async(p,o)=>{const r=await f(p,o);return p==='/api/status'?new Response(JSON.stringify({...await r.json(),permiso:false})):r}}")
        self.send({"ev": "biblioteca"})
        self.b.wait("!document.querySelector('#drop').hidden")
        self.assertIn("permiso", self.b.text("#drop p"))


del PageBase  # si no, unittest la correría también desde aquí
if __name__ == "__main__":
    unittest.main()
