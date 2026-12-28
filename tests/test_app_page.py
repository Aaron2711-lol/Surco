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

    def test_draws_only_what_changes(self):
        """Cada dibujo gasta batería: la hora va de segundo en segundo, y la letra, de línea en línea."""
        self.b.js("{const f=requestAnimationFrame;window.loops=0;window.requestAnimationFrame=c=>{loops++;return f(c)}}")
        self.play()
        self.now("Uno")
        self.b.tap("#bLyr")
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:00: Primera línea'")
        self.b.js("""window.loops=0;window.drawn=[];new MutationObserver(()=>drawn.push([performance.now(),document.querySelector('#bCur').textContent]))
          .observe(document.querySelector('#bSeek'),{attributes:true,attributeFilter:['style']})""")
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:04: Segunda línea'")
        self.b.wait("document.querySelector('#bCur').textContent==='0:07'")
        drawn = self.b.js("drawn")
        self.assertEqual([t for _, t in drawn], [f"0:0{i}" for i in range(8 - len(drawn), 8)])  # ni uno repetido ni uno que falte
        self.assertLess(abs((drawn[-1][0] - drawn[0][0]) / (len(drawn) - 1) - 1000), 60)
        self.assertEqual(self.b.js("loops"), 0)
        self.seek(0)  # hacia atrás no espera a la línea que seguía
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:00: Primera línea'", 1)

    def test_battery_saver_stops_the_disc(self):
        """Con el ahorro de batería de Android, lo que se mueve todo el tiempo se queda quieto."""
        self.play()
        self.now("Uno")
        spin = "getComputedStyle(document.querySelector('#deck .disc')).animationPlayState"
        self.assertEqual(self.b.js(spin), "running")
        self.send({"ev": "ahorro", "on": True})
        self.b.wait(f"{spin}==='paused'")
        self.send({"ev": "ahorro", "on": False})
        self.b.wait(f"{spin}==='running'")

    def test_desktop_only_controls_are_hidden(self):
        self.play()
        self.now("Uno")
        self.b.tap("#rClose")
        self.b.tap('#view [data-v="lists"]')
        shown = "[...document.querySelectorAll({})].some(e=>e.checkVisibility())"
        def check(*gone):
            for sel in gone:
                self.assertTrue(self.b.js(f"document.querySelectorAll({json.dumps(sel)}).length>0"), sel)
                self.assertFalse(self.b.js(shown.format(json.dumps(sel))), sel)
        check(".vol", "#impF input")
        self.assertTrue(self.b.js(shown.format("'#rescan'")))
        self.assertTrue(self.b.js(shown.format("'#sleepBtn'")))
        self.tuned()
        check("#theme", "#dirs", "#m3u", "#updOn", "#relOn", "#lnOn", "#mtOn", "#sbOn", "#settings [data-pickdir]")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#settings h3')].filter(e=>e.checkVisibility()).map(e=>e.textContent)"), ["Sonido", "Complementos", "Acerca de Surco"])  # sin música en el teléfono no hay carpetas que escoger

    def test_no_needles_nor_wave(self):
        """La forma de la canción y las agujas son de la computadora: aquí leer la canción otra vez gastaría batería."""
        self.assertFalse(self.b.js("!!document.querySelector('.trk,#bWave,#vu')"))

    def test_licenses(self):
        """La app lleva adentro código de otros, y sus licencias piden que quien la recibe las pueda leer."""
        texts = {}
        for p in ("/licencias.txt", "/fonts/OFL-Archivo.txt", "/fonts/OFL-CourierPrime.txt"):
            with open(str(surco.WEB) + p, encoding="utf-8") as f:
                texts[p] = f.read()
        self.b.js(f"app.texts={json.dumps(texts)}")
        self.tuned()
        self.assertFalse(self.b.js("document.querySelector('#appLic pre').checkVisibility()"))
        self.assertNotIn("/licencias.txt", self.b.js("app.read"))  # no se carga hasta que se pide
        self.b.tap("#appLic summary")
        self.b.wait("document.querySelector('#appLic pre').textContent.includes('Apache License')")
        text = self.b.text("#appLic pre")
        self.assertEqual([x in text for x in ("Apple Inc.", "Media3", "TERMS AND CONDITIONS", "The Archivo Project", "The Courier Prime Project", "SIL OPEN FONT LICENSE")], [True] * 6)
        self.b.tap("#appLic summary")
        self.b.tap("#appLic summary")
        self.assertEqual(self.b.js("app.read.filter(p=>p==='/licencias.txt').length"), 1)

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

    def test_music_chosen_in_the_car(self):
        """La cola cambia sin que la página lo pida: la toma completa, y lo que se agregue va sobre la nueva."""
        self.play()
        self.now("Uno")
        self.menu(3, "Reproducir después")
        al = next(a["id"] for a in json.loads(surco.build_library()["json"])["albums"] if a["title"] == "Marea alta")
        self.b.js(f"app.put({json.dumps([self.tid(t) for t in ('Cuatro', 'Tres')])},1,{{album:{json.dumps(al)}}})")
        self.now("Tres")
        self.menu(0, "Reproducir después")
        self.b.wait("app.ops('cola').length===2")
        m = self.ops("cola")[-1]
        self.assertEqual((self.titles(m), m["i"], m["luego"], m["ctx"]), (["Cuatro", "Tres", "Uno"], 1, 1, {"album": al}))
        self.b.tap("#bPrev")
        self.now("Cuatro")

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
        self.b.tap('#view [data-v="lists"]')
        self.b.tap("#setBtn")
        self.b.wait("document.querySelector('#settings').checkVisibility()")
        back(); self.b.wait("document.querySelector('#lists').checkVisibility()")  # de la configuración, a donde se estaba
        back(); self.b.wait("document.querySelector('#shelf').checkVisibility()")
        back(); self.b.wait("app.ops('salir').length===1")

    def test_old_news_and_garbage_are_ignored(self):
        self.play()
        self.b.tap("#bNext"); self.now("Dos")
        self.send({"ev": "estado", "v": 1, "i": 0, "suena": False, "t": 5, "d": 12})  # salió antes de la última orden
        for m in ("esto no es json", {}, {"ev": "nada"}, {"n": 999, "data": 1}):
            self.send(m)
        self.b.js("new Promise(r=>setTimeout(r,120))")
        self.now("Dos")

    def tuned(self, **m):
        """Cómo quiere el sonido el usuario, según la app. Se ve en la configuración."""
        if not self.b.js("document.querySelector('#settings').checkVisibility()"):
            self.b.tap("#setBtn")
        self.send({"ev": "sonido", "parejo": False, "mezcla": 0, "medidas": 4, "pistas": 4, **m})
        self.b.js("new Promise(r=>setTimeout(r,60))")
        self.assertEqual(self.b.js("[document.querySelector('#sound').checkVisibility(),document.querySelector('#evenOn').checked]"), [True, m.get("parejo", False)])

    def test_even_volume(self):
        """Volumen parejo o «USB bit-perfect»: una cosa o la otra. Quien lleva la cuenta es la app."""
        says = lambda x: self.b.wait(f"document.querySelector('#evenSay').textContent.includes({json.dumps(x)})")
        self.b.tap("#setBtn")
        self.assertFalse(self.b.js("document.querySelector('#sound').checkVisibility()"))  # en el escritorio no existe
        self.tuned()
        says("igual de fuerte")
        self.b.tap("#even label")
        self.b.wait("app.ops('sonido').length===1")
        self.assertEqual(self.ops("sonido"), [{"op": "sonido", "parejo": True}])
        self.assertFalse(self.b.js("document.querySelector('#toast').classList.contains('show')"))
        self.tuned(parejo=True, medidas=3)
        says("3 de 4 pistas")
        self.tuned(medidas=0)
        says("no traen su volumen medido")
        self.tuned(medidas=0, pistas=0)  # todavía no hay música: no hay nada que advertir
        says("igual de fuerte")
        # al encender una se apaga la otra, y se dice
        for mine, other, op, text in (("#even", "#usbOn", "parejo", "Apagué «USB bit-perfect»"), ("#usb", "#evenOn", "exacta", "Apagué «Volumen parejo»")):
            self.send({"ev": "salida", "on": other == "#usbOn", "dac": None, "estado": "sin"})
            self.tuned(parejo=other == "#evenOn")
            self.assertEqual(self.b.js(f"[document.querySelector('{mine} input').checked,document.querySelector('{other}').checked]"), [False, True])
            self.b.tap(f"{mine} label")
            self.b.wait(f"document.querySelector('#toast').textContent.includes({json.dumps(text)})")
            self.assertEqual(self.ops("sonido")[-1], {"op": "sonido", op: True})

    def test_blend(self):
        """Mezclar el final de una canción con el principio de la otra: cuántos segundos."""
        last = lambda: self.ops("sonido")[-1]
        self.tuned()
        self.assertFalse(self.b.js("document.querySelector('#blendN').checkVisibility()"))
        self.b.tap("#blend label")
        self.assertEqual(last(), {"op": "sonido", "mezcla": 6})
        self.tuned(mezcla=6)
        self.assertEqual(self.b.text("#blendSay"), "6 segundos de una sobre la otra. Las de un mismo disco, en su orden, no se tocan.")
        self.b.js("{const s=document.querySelector('#blendN');s.value=1;s.dispatchEvent(new Event('input'))}")
        self.assertTrue(self.b.text("#blendSay").startswith("1 segundo de"))
        self.assertEqual(last()["mezcla"], 6)  # mientras arrastra no se pide nada
        self.b.js("document.querySelector('#blendN').dispatchEvent(new Event('change'))")
        self.assertEqual(last(), {"op": "sonido", "mezcla": 1})
        self.tuned(mezcla=1)
        self.b.tap("#blend label")
        self.assertEqual(last(), {"op": "sonido", "mezcla": 0})
        self.tuned()
        self.b.tap("#blend label")  # y se acuerda de cuántos eran
        self.assertEqual(last(), {"op": "sonido", "mezcla": 1})
        self.tuned(mezcla=1, parejo=True)
        self.send({"ev": "salida", "on": False, "dac": None, "estado": "sin"})
        self.b.wait("document.querySelector('#usb').checkVisibility()")
        self.b.tap("#usb label")
        self.b.wait("document.querySelector('#toast').textContent.includes('Apagué «Volumen parejo» y «Mezclar canciones»')")

    def test_sleep_timer(self):
        """El temporizador lo lleva la app, que sigue despierta con la pantalla apagada. La página solo cuenta cuánto falta."""
        say = lambda x: self.b.wait(f"document.querySelector('#sleepSay').textContent==={json.dumps(x)}")
        state = lambda **x: self.send({"ev": "estado", "v": self.ops("dormir")[-1]["v"], "i": 0, "suena": True, "t": 1, "d": 12, **x})
        self.play()
        self.now("Uno")
        self.b.tap("#rClose")
        self.tuned()
        say("Baja el volumen de a poco y pausa la música.")
        self.b.tap("#sleepBtn")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#menu button')].map(e=>e.textContent)"),
                         ["15 minutos", "30 minutos", "45 minutos", "1 hora", "Hora y media", "Al terminar la canción"])
        self.pick("1 hora")
        self.assertEqual({k: v for k, v in self.ops("dormir")[-1].items() if k != "v"}, {"op": "dormir", "min": 60})
        state(duerme=3600)
        say("La música se pausa en 60 min.")
        state(duerme=3599)
        say("La música se pausa en 60 min.")
        state(duerme=45)
        say("La música se pausa en 1 min.")
        self.b.tap("#sleepBtn")
        self.pick("Al terminar la canción")
        self.assertIs(self.ops("dormir")[-1]["fin"], True)
        state(duerme="fin")
        say("La música se pausa al terminar esta canción.")
        self.b.tap("#sleepBtn")
        self.pick("No pausar")
        self.assertEqual(set(self.ops("dormir")[-1]), {"op", "v"})
        state()
        say("Baja el volumen de a poco y pausa la música.")

    def test_exact_usb(self):
        """Lo que le llega al DAC. La página no adivina: repite lo que le dice la app."""
        def says(m, *texts):
            self.send({"ev": "salida", "on": False, "dac": "KA3", **m})
            for x in texts:
                self.b.wait(f"document.querySelector('#usbSay').textContent.includes({json.dumps(x)})")
        shown = "document.querySelector('#usb').checkVisibility()"
        self.tuned()
        self.assertFalse(self.b.js(shown))  # antes de Android 14 no existe
        says({"estado": "sin", "dac": None}, "Conecta un DAC USB")
        self.assertTrue(self.b.js(shown))
        says({"estado": "no"}, "Este dispositivo no lo permite con «KA3»")
        says({"estado": "lista", "bits": 32, "hz": 384000}, "«KA3»", "32 bit · 384 kHz", "Baja antes el volumen")
        self.b.tap("#usb label")
        self.b.wait("app.ops('sonido').length===1")
        self.assertEqual(self.ops("sonido"), [{"op": "sonido", "exacta": True}])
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

    # lo que se ve de cada carpeta, y si está prendida
    TREE = "[...document.querySelectorAll('#tree li>div')].map(e=>(e.querySelector('input').checked?'':'✗ ')+e.innerText.replace(/\\s+/g,' ').trim())"

    def tree(self, *want):
        self.b.wait(f"{self.TREE}.join('|')==={json.dumps('|'.join(want))}")

    def test_folders(self):
        """Qué carpetas del teléfono cuentan como música: un nivel a la vez, y con un interruptor cada una."""
        self.b.js("app.dirs={'/storage/emulated/0/Music/Rock/Uno':8,'/storage/emulated/0/Music/Rock/<i>Dos & más #1?':1002,'/storage/emulated/0/Download':1}")
        self.b.tap("#setBtn")
        self.tree("Music 1,010 canciones", "Download 1 canción")
        self.assertEqual(self.b.js("document.querySelectorAll('#tree [data-in]').length"), 1)  # Download no tiene nada más adentro
        self.b.tap('#tree [data-in$="/Music"]')
        self.tree("Music 1,010 canciones", "Rock 1,010 canciones", "Download 1 canción")
        self.b.tap('#tree [data-in$="/Rock"]')
        self.tree("Music 1,010 canciones", "Rock 1,010 canciones", "Uno 8 canciones", "<i>Dos & más #1? 1,002 canciones", "Download 1 canción")
        self.b.tap('#tree [data-dir$="más #1?"]+span')
        self.tree("Music 8 de 1,010 canciones", "Rock 8 de 1,010 canciones", "Uno 8 canciones", "✗ <i>Dos & más #1? 1,002 canciones", "Download 1 canción")
        self.assertEqual([m["body"] for m in self.ops("post") if m["path"] == "/api/folders"], [{"path": "/storage/emulated/0/Music/Rock/<i>Dos & más #1?", "on": False}])
        self.b.tap('#tree [data-in$="/Music"]')  # se cierra, y lo de adentro se recuerda
        self.tree("Music 8 de 1,010 canciones", "Download 1 canción")
        self.b.tap('#tree [data-dir$="/Music"]+span')  # una a medias se apaga completa, y luego se prende completa
        self.tree("✗ Music 1,010 canciones", "Download 1 canción")
        self.b.tap('#tree [data-dir$="/Music"]+span')
        self.tree("Music 1,010 canciones", "Download 1 canción")
        self.b.js("app.dirs['/storage/emulated/0/Nueva']=3")
        self.send({"ev": "biblioteca"})
        self.tree("Music 1,010 canciones", "Download 1 canción", "Nueva 3 canciones")

    def test_folders_with_a_keyboard(self):
        """La lista se vuelve a dibujar, pero no se pierde dónde iba uno."""
        self.b.js("app.dirs={'/storage/emulated/0/Music/Rock':8,'/storage/emulated/0/Download':1}")
        self.b.tap("#setBtn")
        self.tree("Music 8 canciones", "Download 1 canción")
        self.b.js("document.querySelector('#tree [data-in]').focus()")
        self.b.key("Enter", vk=13, text="\r")
        self.tree("Music 8 canciones", "Rock 8 canciones", "Download 1 canción")
        self.assertEqual(self.b.js("[document.activeElement.dataset.in,document.activeElement.getAttribute('aria-expanded'),document.activeElement.getAttribute('aria-label')]"),
                         ["/storage/emulated/0/Music", "true", "Carpetas dentro de Music"])
        self.b.js("document.querySelector('#tree [data-dir$=\"/Rock\"]').focus()")
        self.b.key(" ", vk=32, text=" ")
        self.tree("✗ Music 8 canciones", "✗ Rock 8 canciones", "Download 1 canción")
        self.assertEqual(self.b.js("document.activeElement.dataset.dir"), "/storage/emulated/0/Music/Rock")

    def test_a_folder_that_is_gone(self):
        self.b.js("app.dirs={'/storage/emulated/0/Music':8}")
        self.b.tap("#setBtn")
        self.tree("Music 8 canciones")
        self.b.js("document.querySelector('#tree input').dataset.dir='/no/está'")
        self.b.tap("#tree .sw span")
        self.b.wait("document.querySelector('#toast').textContent==='No existe la carpeta: /no/está'")
        self.tree("Music 8 canciones")  # el interruptor dice cómo quedó, no lo que se quiso

    def test_connecting_with_the_computer(self):
        say, body = "document.querySelector('#pcSay').textContent", "document.querySelector('#pcBody').checkVisibility()"
        shown = lambda sel: self.b.js(f"document.querySelector('{sel}').checkVisibility()")
        self.tuned()
        self.assertFalse(self.b.js(body))
        self.b.js("document.querySelector('#pcOn').click()")
        self.b.wait(body)
        self.assertEqual(self.ops("post")[-1]["body"], {"enabled": True})
        self.assertTrue(shown("#pcForm") and not shown("#pcNow"))
        # lo que no se entiende se dice, y lo escrito se queda para corregirlo
        self.b.js("app.answer={'/api/sync/config':{error:'Esa dirección no está bien escrita.'}}")
        self.b.js("document.querySelector('#pcForm [name=url]').value='hola mundo';document.querySelector('#pcForm [name=key]').value='abc'")
        self.b.tap("#pcForm button")
        self.b.wait("document.querySelector('#toast').textContent==='Esa dirección no está bien escrita.'")
        self.assertEqual(self.b.js("document.querySelector('#pcForm [name=key]').value"), "abc")
        self.b.js("app.answer={'/api/sync/config':{busy:true}};document.querySelector('#pcForm [name=url]').value='192.168.1.71'")
        self.b.tap("#pcForm button")
        self.b.wait(f"{say}==='Conectando…'")
        self.assertEqual(self.ops("post")[-1]["body"], {"url": "192.168.1.71", "key": "abc"})
        self.assertTrue(self.b.js("document.querySelector('#pcForm button').disabled"))
        # la contraseña estaba mal: el formulario sigue ahí
        self.b.js("Object.assign(app.addons['/api/sync'],{url:'http://192.168.1.71:4533',busy:false,error:'La contraseña no es la que dice tu computadora.'});app.send({ev:'complementos'})")
        self.b.wait(f"{say}==='La contraseña no es la que dice tu computadora.'")
        self.assertTrue(shown("#pcForm") and not self.b.js("document.querySelector('#pcForm button').disabled"))
        self.b.js("app.answer={'/api/sync/config':{busy:true,error:''}}")
        self.b.tap("#pcForm button")
        self.b.wait(f"{say}==='Conectando…'")
        self.b.js("Object.assign(app.addons['/api/sync'],{url:'http://192.168.1.71:4533',busy:false,last:1767200000});app.send({ev:'complementos'})")
        self.b.wait("document.querySelector('#toast').textContent.startsWith('Listo:')")
        self.assertTrue(shown("#pcNow") and not shown("#pcForm"))
        self.assertRegex(self.b.js(say), r"^Con 192\.168\.1\.71:4533\. Última vez: 31 dic 2025, 10:53\sa\.\s?m\.$")
        self.assertEqual(self.b.js("document.querySelector('#pcForm [name=key]').value"), "")
        # de ahí en adelante
        self.b.js("app.answer={'/api/sync/now':{busy:true}}")
        self.b.tap("#pcNow")
        self.b.wait(f"{say}==='Sincronizando…'&&document.querySelector('#pcNow').disabled")
        self.b.js("Object.assign(app.addons['/api/sync'],{busy:false,error:'No encontré tu computadora.'});app.send({ev:'complementos'})")
        self.b.wait(f"{say}.startsWith('No encontré tu computadora. Última vez: ')")
        self.b.tap("#pcEdit")
        self.assertTrue(shown("#pcForm"))
        self.assertEqual(self.b.js("document.querySelector('#pcForm [name=url]').value"), "192.168.1.71:4533")
        self.b.js("document.querySelector('#pcOn').click()")
        self.b.wait("!" + body)
        self.assertEqual(self.ops("post")[-1]["body"], {"enabled": False})

    def test_a_late_answer_does_not_undo_a_switch(self):
        """Al abrir la configuración se pregunta cómo están los complementos. Si se mueve uno antes de que contesten, esa respuesta ya es vieja."""
        on = "['pc','lb'].map(x=>document.querySelector(`#${x}On`).checked&&document.querySelector(`#${x}Body`).checkVisibility()).join()"
        self.tuned()
        self.b.js("""{const f=window.fetch;window.late=[];window.fetch=(p,o)=>/sync|listenbrainz/.test(p)&&!o
          ?f(p).then(r=>r.text()).then(t=>new Promise(r=>late.push(()=>r(new Response(t))))):f(p,o)}""")
        self.send({"ev": "complementos"})
        self.b.wait("late.length===2")
        self.b.js("document.querySelector('#pcOn').click();document.querySelector('#lbOn').click()")
        self.b.wait(f"{on}==='true,true'")
        self.b.js("late.splice(0).forEach(go=>go());new Promise(r=>setTimeout(r,80))")
        self.assertEqual(self.b.js(on), "true,true")
        # lo que contesten después sí vale
        self.b.js("Object.values(app.addons).forEach(a=>a.enabled=false)")
        self.send({"ev": "complementos"})
        self.b.wait("late.length===2")
        self.b.js("late.splice(0).forEach(go=>go())")
        self.b.wait(f"{on}==='false,false'")

    def test_listenbrainz(self):
        say, body = "document.querySelector('#lbSay').textContent", "document.querySelector('#lbBody').checkVisibility()"
        shown = lambda sel: self.b.js(f"document.querySelector('{sel}').checkVisibility()")
        state = lambda **m: self.b.js(f"Object.assign(app.addons['/api/listenbrainz'],{json.dumps(m)});app.send({{ev:'complementos'}})")
        self.tuned()
        self.assertFalse(self.b.js(body))
        self.b.js("document.querySelector('#lbOn').click()")
        self.b.wait(body)
        self.assertEqual(self.ops("post")[-1], {"op": "post", "n": self.ops("post")[-1]["n"], "path": "/api/listenbrainz/config", "body": {"enabled": True}})
        self.assertEqual(self.b.js("document.querySelector('#lbForm a').href"), "https://listenbrainz.org/settings/")
        self.assertTrue(shown("#lbForm") and not shown("#lbEdit"))
        self.b.js("app.answer={'/api/listenbrainz/config':{busy:true}};document.querySelector('#lbForm [name=token]').value=' abc '")
        self.b.tap("#lbForm button")
        self.b.wait(f"{say}==='Conectando…'")
        self.assertEqual(self.ops("post")[-1]["body"], {"token": "abc"})
        state(busy=False, error="ListenBrainz no reconoce tu token. Cópialo otra vez.")
        self.b.wait(f"{say}==='ListenBrainz no reconoce tu token. Cópialo otra vez.'")
        self.assertEqual(self.b.js("document.querySelector('#lbForm [name=token]').value"), " abc ")
        state(user="ana", error="")
        self.b.wait(f"{say}==='Conectado como ana.'")
        self.assertTrue(shown("#lbEdit") and not shown("#lbForm"))
        self.assertEqual(self.b.js("document.querySelector('#lbForm [name=token]').value"), "")
        state(waiting=1, error="No pude conectarme a ListenBrainz.")
        self.b.wait(f"{say}==='Conectado como ana. No pude conectarme a ListenBrainz. 1 canción espera a que se pueda mandar.'")
        state(waiting=12, error="")
        self.b.wait(f"{say}==='Conectado como ana. 12 canciones esperan a que se puedan mandar.'")
        self.b.tap("#lbEdit")
        self.assertTrue(shown("#lbForm"))
        # el token dejó de servir: vuelve a pedirlo
        state(user="", error="ListenBrainz no reconoce tu token. Cópialo otra vez.")
        self.b.wait(f"{say}==='ListenBrainz no reconoce tu token. Cópialo otra vez. 12 canciones esperan a que se puedan mandar.'")
        self.b.js("document.querySelector('#lbOn').click()")
        self.b.wait("!" + body)
        self.assertEqual(self.ops("post")[-1]["body"], {"enabled": False})
        self.assertFalse(shown("#pcBody"))  # cada uno por su lado

    def test_next_to_the_clock(self):
        """La canción en la barra de estado: el interruptor sale solo si ese Android puede, y dice qué falta."""
        shown = lambda sel: self.b.js(f"document.querySelector('{sel}').checkVisibility()")
        says = lambda text: self.b.wait(f"document.querySelector('#isleSay').textContent==={json.dumps(text)}")
        self.tuned()
        self.assertFalse(shown("#isle"))
        self.send({"ev": "isla", "on": False, "estado": "lista"})
        self.b.wait("document.querySelector('#isle').checkVisibility()")
        self.assertFalse(self.b.js("document.querySelector('#isleOn').checked") or shown("#isleBody"))
        self.b.js("document.querySelector('#isleOn').click()")
        self.assertEqual(self.ops("isla"), [{"op": "isla", "on": True}])
        self.send({"ev": "isla", "on": True, "estado": "permiso"})
        says("Falta que le permitas a Surco mandar notificaciones.")
        self.b.tap("#isleSet")
        self.assertEqual(self.ops("isla")[1:], [{"op": "isla", "ajustes": True}])
        self.send({"ev": "isla", "on": True, "estado": "ajustes"})
        says("Quizá solo la veas entre tus notificaciones: Android no deja que Surco la suba junto a la hora. Si este dispositivo puede, la opción está en sus ajustes.")
        self.assertTrue(shown("#isleSet"))
        self.send({"ev": "isla", "on": True, "estado": "lista"})
        self.b.wait("!document.querySelector('#isleBody').checkVisibility()")
        self.assertTrue(self.b.js("document.querySelector('#isleOn').checked"))
        self.b.js("document.querySelector('#isleOn').click()")
        self.assertEqual(self.ops("isla")[-1], {"op": "isla", "on": False})

    def test_a_link_only_fills_the_form(self):
        """El botón de la página del código QR abre la app con los datos puestos. Conectarse lo decide el usuario."""
        self.send({"ev": "conectar", "url": "http://192.168.1.71:4533/#ab%20c"})
        self.b.wait("document.querySelector('#pcForm').checkVisibility()")
        self.assertEqual(self.b.js("['url','key'].map(n=>document.querySelector('#pcForm').elements[n].value)"), ["192.168.1.71:4533", "ab c"])
        self.assertFalse([m for m in self.ops("post") if m["path"].startswith("/api/sync")])
        self.b.tap("#pcForm button")
        self.b.wait("app.ops('post').some(m=>m.path==='/api/sync/config')")
        self.assertEqual(self.ops("post")[-1]["body"], {"url": "192.168.1.71:4533", "key": "ab c"})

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
        self.assertEqual(self.b.js("document.querySelector('#plHint').innerText"), "Viene del archivo «Ruta.m3u8» y cambia con él. Falta 1 pista que no está aquí.")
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
    ops, send, tree, TREE = App.ops, App.send, App.tree, App.TREE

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

    def test_every_folder_is_off(self):
        self.b.js("app.dirs={'/storage/emulated/0/Music':8}")
        self.status(permiso=True, apagadas=8)
        self.b.wait("document.querySelector('#drop').innerText.includes('Tu música está apagada')")
        self.b.tap("#drop [data-dirs]")
        self.tree("Music 8 canciones")
        self.assertTrue(self.b.js("document.querySelector('#appDirs').checkVisibility()"))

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
