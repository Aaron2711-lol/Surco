"""La página en el escritorio: reproducir, cola, listas y letra, en un Chromium sin ventana y con audio de verdad."""
import json, os, tempfile, threading, time, unittest
from unittest import mock
from http.server import ThreadingHTTPServer
from tests.base import surco, sample
from tests.brainz import Brainz
from tests.browser import CHROME, Browser
from tests.test_meta import library

LRC = "[00:00.00]Primera línea\n[00:04.00]Segunda línea\n[00:08.00]Tercera línea\n"


def demo(d):
    """Una biblioteca inventada: un disco para oír, uno que se acaba rápido y un archivo dañado."""
    for sub in ("marea", "cortos", "Roto"):
        os.mkdir(os.path.join(d, sub))
    for i, t in enumerate(("Uno", "Dos", "Tres", "Cuatro"), 1):
        sample("flac", os.path.join(d, "marea"), name=f"{i:02} {t}", seconds=12, title=t, album="Marea alta", artist="Los Faros",
               track=str(i), genre="Rock", date="2020")
    with open(os.path.join(d, "marea", "01 Uno.lrc"), "w", encoding="utf-8") as f:
        f.write(LRC)
    for i, t in enumerate("ABC", 1):
        sample("mp3", os.path.join(d, "cortos"), name=f"{i:02} {t}", title=t, album="Cortos", artist="Prisa", track=str(i), genre="Pop")
    with open(os.path.join(d, "Roto", "01 Rota.mp3"), "wb") as f:
        f.write(b"esto no es audio " * 200)


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class PageBase(unittest.TestCase):
    init, screen = "", {}

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        demo(cls.d)
        library(cls.d)
        out = mock.patch.object(surco, "out_state", lambda: {"sys": "Linux"})  # que no dependa de los audífonos de quien corre las pruebas
        out.start()
        cls.addClassCleanup(out.stop)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.b = Browser(init=cls.init, **cls.screen)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        with surco.DBLOCK:
            for t in ("plays", "playlists"):
                surco.CON.execute(f"DELETE FROM {t}")
            surco.CON.commit()
        surco.LIB["json"] = b""
        self.b.cmd("Storage.clearDataForOrigin", origin=self.base, storageTypes="local_storage")  # la página recuerda la vista
        self.b.errors.clear(); self.b.urls.clear()
        self.load()

    def tearDown(self):
        self.assertEqual(self.b.errors, [])

    def load(self):
        self.b.open(self.base + "/", ready="document.querySelectorAll('.spine[data-id]').length===3")

    def disc(self, title):
        self.b.tap(f'.spine[aria-label^="{title}"]')
        self.b.wait("!document.querySelector('#rec').hidden")

    def play(self, title="Marea alta"):
        self.disc(title)
        self.b.tap("#rPlay")

    def now(self, title, playing=True):
        self.b.wait(f"document.querySelector('#bTitle').textContent==={json.dumps(title)}"
                    f"&&document.querySelector('#bPlay').getAttribute('aria-label')==={json.dumps('Pausar' if playing else 'Reproducir')}")

    def row(self):
        """Pista marcada como la que suena en el disco abierto."""
        return self.b.js("[...document.querySelectorAll('#rTracks .now span:not(.eq)')].map(e=>e.textContent)")

    def menu(self, i, label):
        """Menú ⋯ de la pista i del disco abierto."""
        self.b.tap(f'#rTracks [data-more="{i}"]')
        self.pick(label)

    def pick(self, label):
        self.b.wait("!document.querySelector('#menu').hidden")
        self.b.js(f"[...document.querySelectorAll('#menu button')].find(b=>b.textContent==={json.dumps(label)}).click()")

    def toast(self, text):
        self.b.wait(f"document.querySelector('#toast').classList.contains('show')&&document.querySelector('#toast').textContent.includes({json.dumps(text)})")

    def cur(self):
        m, s = self.b.text("#bCur").split(":")
        return int(m) * 60 + int(s)

    def seek(self, permil):
        self.b.js(f"{{const s=document.querySelector('#bSeek');s.value={permil};s.dispatchEvent(new Event('input'));s.dispatchEvent(new Event('change'))}}")


class Desktop(PageBase):
    def test_theme(self):
        """Sigue al sistema hasta que se escoge uno a mano; lo escogido se recuerda."""
        bg, night, day = "getComputedStyle(document.body).backgroundColor", "rgb(19, 18, 16)", "rgb(242, 239, 233)"
        self.addCleanup(self.b.cmd, "Emulation.setEmulatedMedia", features=[])
        for system, auto in (("dark", night), ("light", day)):
            self.b.cmd("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": system}])
            self.assertEqual(self.b.js(bg), auto)
            for pick, color in (("dark", night), ("light", day), ("", auto)):
                self.b.tap("#setBtn")
                self.b.tap(f'#theme [data-t="{pick}"]')
                self.assertEqual(self.b.js(bg), color)
                self.load()
                self.assertEqual(self.b.js(bg), color, f"{pick} con el sistema en {system}")
                self.assertEqual(self.b.js("[...document.querySelectorAll('#theme [aria-pressed=true]')].map(b=>b.dataset.t)"), [pick])

    def test_what_is_behind_gets_darker(self):
        """El velo de los diálogos y del menú apaga lo de atrás. De noche, uno del color de la letra lo encendería."""
        for theme in ("light", "dark"):
            page, *veils = self.b.js("""(t=>{document.documentElement.dataset.theme=t;const c=document.createElement('canvas').getContext('2d'),of=e=>getComputedStyle(e).backgroundColor;
              const paint=(...all)=>{for(const x of all){c.fillStyle=x;c.fillRect(0,0,1,1)}return [...c.getImageData(0,0,1,1).data].slice(0,3).reduce((a,b)=>a+b)};
              const bg=of(document.body),all=[paint(bg),...['.cfg','.scrim'].map(s=>paint(bg,of(document.querySelector(s))))];delete document.documentElement.dataset.theme;return all})(%s)""" % json.dumps(theme))
            for veil in veils:
                self.assertLess(veil, page * .8, theme)

    def test_spines_with_any_alphabet(self):
        """El lomo se lee de abajo hacia arriba, girado: con la letra parada, el japonés y el coreano quedaban de cabeza."""
        self.assertEqual(self.b.js("[...new Set([...document.querySelectorAll('.spine[data-id] :is(span,i)')].map(e=>getComputedStyle(e).textOrientation))]"), ["sideways"])

    def view(self, name):
        """Se ve esa vista y ninguna otra."""
        self.b.wait(f"""['shelf','pile','lists','settings'].filter(v=>document.getElementById(v).checkVisibility()).join()==={json.dumps(name)}""")

    def test_settings(self):
        """Lo que no es la música vive en su propia vista, y al salir se vuelve a donde se estaba."""
        pressed = "[...document.querySelectorAll('header [aria-pressed=true]')].filter(e=>e.checkVisibility()).map(e=>e.dataset.v)"
        inside = """['#theme','#dirs','#m3u','#updOn','#relOn','#lnOn','#mtOn','#sbOn','#ver'].filter(s=>!document.querySelector('#settings '+s))"""
        self.assertEqual(self.b.js(inside), [])
        self.assertEqual(self.b.js("[...document.querySelectorAll('#side button')].filter(e=>e.checkVisibility()).map(e=>e.id)"), ["rescan"])
        self.b.tap('#view [data-v="lists"]')
        self.view("lists")
        for leave in (lambda: self.b.tap("#setBtn"), lambda: self.b.key("Escape", vk=27), lambda: self.b.tap('#view [data-v="lists"]')):
            self.b.tap("#setBtn")
            self.view("settings")
            self.assertEqual(self.b.js(pressed), ["set"])
            leave()
            self.view("lists")
            self.assertEqual(self.b.js(pressed), ["lists"])
        self.b.tap("#setBtn")
        self.assertIn(surco.VERSION, self.b.text("#ver"))
        self.load()  # no se queda guardada: Surco abre en la música
        self.view("lists")
        self.b.tap('#view [data-v="pile"]')
        self.b.tap("#setBtn")
        self.b.js("{const q=document.querySelector('#q');q.value='marea';q.dispatchEvent(new Event('input'))}")
        self.view("pile")  # buscar un disco lleva a los discos

    def test_top_bar_fits(self):
        """Con todas las vistas encendidas, la barra de arriba sigue en un renglón y el texto del buscador se lee completo."""
        self.addCleanup(self.b.cmd, "Emulation.clearDeviceMetricsOverride")
        for w in (1024, 1200, 1280, 1920):
            self.b.cmd("Emulation.setDeviceMetricsOverride", width=w, height=800, deviceScaleFactor=1, mobile=False)
            self.b.js("document.querySelector('#newsBtn').hidden=document.querySelector('#metaBtn').hidden=false")
            self.assertLess(self.b.js("document.querySelector('.top').offsetHeight"), 75, w)
        self.assertEqual(self.b.js("document.querySelector('#q').offsetWidth"), 240)

    def test_folders(self):
        """Carpetas y copia de las listas: la elección la hace el sistema, o se escribe la ruta."""
        other, dap = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(surco.save_config, surco.load_config())
        dirs = lambda *want: self.b.wait(f"JSON.stringify([...document.querySelectorAll('#dirs code')].map(e=>e.textContent))==={json.dumps(json.dumps(want, separators=(',', ':')))}")
        self.b.tap("#setBtn")
        dirs(self.d)
        with mock.patch.object(surco, "pick_folder", return_value=other):
            self.b.tap("#settings [data-pickdir]")
            dirs(self.d, other)
        self.b.tap('#dirs [data-rm="1"]')
        dirs(self.d)
        self.b.js(f"document.querySelector('#settings [data-pathform] input').value={json.dumps(other)}")
        self.b.tap("#settings [data-pathform] button")
        dirs(self.d, other)
        self.b.tap('#dirs [data-rm="1"]')
        dirs(self.d)
        with mock.patch.object(surco, "pick_folder", return_value=dap):
            self.b.tap('#m3u [data-m3u="pick"]')
            self.b.wait(f"document.querySelector('#m3u code')?.textContent==={json.dumps(dap)}")
        self.b.tap('#m3u [data-m3u="off"]')
        self.b.wait("document.querySelector('#m3u').innerText.includes('Guarda una copia')")
        self.b.tap('#view [data-v="lists"]')
        self.assertFalse(self.b.js("document.querySelector('#lists').innerText.includes('Guarda una copia')"))
        self.b.wait("document.querySelector('#prog').hidden")

    def test_add_ons_live_in_settings(self):
        """El punto rojo avisa que hay algo recomendado y se va al entrar. Desde Novedades se llega directo a escoger artistas."""
        self.assertTrue(self.b.js("document.querySelector('#setBtn').classList.contains('dot')"))
        self.b.tap("#setBtn")
        self.assertFalse(self.b.js("document.querySelector('#setBtn').classList.contains('dot')"))
        self.addCleanup(surco.rel_post, "config", {"enabled": False})
        self.b.tap("#relOn+span")
        self.b.wait("document.querySelector('#relArt').checkVisibility()")
        self.b.tap('#view [data-v="news"]')
        self.b.tap("#news [data-relcfg]")
        self.view("settings")
        self.b.wait("document.activeElement.id==='relOn'")
        self.b.key("Escape", vk=27)
        self.b.wait("document.querySelector('#news').checkVisibility()")
        self.b.tap("#setBtn")
        self.b.tap("#relOn+span")  # al apagarlo ya no hay a dónde volver
        self.b.wait("document.querySelector('#newsBtn').hidden")
        self.b.tap("#setBtn")
        self.view("shelf")

    def test_play_pause(self):
        self.play()
        self.now("Uno")
        self.assertEqual(self.row(), ["Uno"])
        self.assertTrue(self.b.js("document.querySelector('#deck').classList.contains('on')"))
        self.assertEqual(self.b.text("#bArtist"), "Los Faros — Marea alta")
        self.assertEqual(self.b.text("#bFmt"), "FLAC · 16 bit · 44.1 kHz")
        self.assertEqual(self.b.js("navigator.mediaSession.metadata.title"), "Uno")
        self.b.wait("document.querySelector('#bDur').textContent==='0:12'")
        self.b.wait("document.querySelector('#bCur').textContent!=='0:00'")
        self.b.tap("#bPlay")
        self.now("Uno", playing=False)
        self.assertFalse(self.b.js("document.querySelector('#deck').classList.contains('on')"))
        self.assertTrue(self.b.js("document.querySelector('#rTracks').classList.contains('paused')"))
        self.b.js("document.activeElement.blur()")
        self.b.key(" ", "Space", 32, " ")
        self.now("Uno")

    def test_next_and_previous(self):
        self.play()
        self.now("Uno")
        self.b.tap("#bNext"); self.now("Dos")
        self.assertEqual(self.row(), ["Dos"])
        self.b.tap("#bPrev"); self.now("Uno")
        self.seek(500)  # pasados los 3 s, «anterior» regresa al inicio de la misma
        self.b.wait("document.querySelector('#bCur').textContent==='0:06'")
        self.b.tap("#bPrev")
        self.b.wait("['0:00','0:01'].includes(document.querySelector('#bCur').textContent)")
        self.now("Uno")
        self.b.tap('#rTracks button[data-i="3"]'); self.now("Cuatro")
        self.b.tap("#bNext"); self.now("Cuatro")  # no hay más

    def test_play_later(self):
        self.play()
        self.now("Uno")
        self.menu(2, "Reproducir después")
        self.toast("Sonará después: «Tres»")
        for t in ("Tres", "Dos", "Tres", "Cuatro"):
            self.b.tap("#bNext"); self.now(t)

    def test_later_survives_going_back_and_a_new_queue(self):
        self.play()
        self.b.tap("#bNext"); self.now("Dos")
        self.menu(3, "Reproducir después")
        self.b.tap("#bPrev"); self.now("Uno")
        for t in ("Cuatro", "Dos"):
            self.b.tap("#bNext"); self.now(t)
        self.menu(0, "Reproducir después")
        self.b.tap('#rTracks button[data-i="2"]'); self.now("Tres")
        for t in ("Uno", "Cuatro"):
            self.b.tap("#bNext"); self.now(t)

    def test_ends_go_on_and_are_counted(self):
        self.play("Cortos")
        self.now("C")
        self.now("C", playing=False)
        self.b.wait("[...document.querySelectorAll('#rTracks .now')].length===1")
        with surco.DBLOCK:
            rows = {r["key"]: r["n"] for r in surco.CON.execute("SELECT key,n FROM plays")}
        self.assertEqual(rows, {"prisa|cortos|a": 1, "prisa|cortos|b": 1, "prisa|cortos|c": 1})

    def counted(self):
        with surco.DBLOCK:
            return {r["key"].split("|")[2]: r["n"] for r in surco.CON.execute("SELECT key,n FROM plays")}

    def test_skipping_is_not_listening(self):
        """Una canción cuenta cuando de verdad sonó la mitad, igual que en el teléfono y en el reloj."""
        heard = []
        with mock.patch.object(surco, "lb_heard", side_effect=lambda pk, at: heard.append((pk, at))):
            self.play()
            self.now("Uno")
            self.seek(950)
            self.now("Dos")  # la anterior se acabó, pero casi no se oyó
            began = time.time()
            self.b.wait("document.querySelector('#bCur').textContent==='0:04'")
            self.assertEqual(self.counted(), {})
            self.b.wait("document.querySelector('#bCur').textContent==='0:07'")
            self.assertEqual(self.counted(), {"dos": 1})
            self.seek(0)
            self.b.wait("document.querySelector('#bCur').textContent==='0:07'")
            self.assertEqual(self.counted(), {"dos": 1})  # la misma vuelta cuenta una vez
        self.assertEqual([pk for pk, _ in heard], ["los faros|marea alta|dos"])
        self.assertAlmostEqual(heard[0][1], began, delta=2)

    def test_the_most_played(self):
        """La caja que se arma sola: va primero, suena como cualquiera y no se puede cambiar."""
        crates, tracks = "[...document.querySelectorAll('.crate[data-pl] b')].map(e=>e.textContent)", "[...document.querySelectorAll('#pli .plt span')].map(e=>e.textContent)"
        key = {t["title"]: t["pk"] for t in surco.build_library()["tracks"].values()}
        self.make_list("Mía", "Uno")
        self.b.wait(crates + ".length===1")
        self.assertIn("1 caja de discos armada a mano", self.b.text(".lhead"))
        self.b.tap('#view [data-v="shelf"]')
        for t in ("Tres", "Dos", "Tres"):
            surco.count_play(key[t])
        self.b.tap('#view [data-v="lists"]')  # al entrar ya trae lo que se ha oído
        self.b.wait(crates + ".length===2")
        self.assertEqual(self.b.js(crates), ["Más escuchadas", "Mía"])
        self.assertIn("1 caja de discos armada a mano", self.b.text(".lhead"))
        self.b.tap('.crate[data-pl="0"]')
        self.assertEqual(self.b.js(tracks), ["Tres", "Dos"])
        self.assertIn("Se arma sola con las canciones que más has escuchado.", self.b.text("#lists"))
        self.assertEqual(self.b.js("[...document.querySelectorAll('#lists .btns .btn')].map(e=>e.textContent)"), ["Reproducir", "Aleatorio"])
        self.assertEqual(self.b.js("document.querySelectorAll('#pli [draggable],#pli [data-grip],#pli [data-plrm]').length"), 0)
        self.b.tap('#pli [data-play="1"]')
        self.now("Dos")
        self.b.tap("#bCover")
        self.b.wait("document.querySelector('#rTlh').textContent==='Lista · Más escuchadas'")
        self.menu(0, "Agregar a lista…")
        self.b.wait("[...document.querySelectorAll('#menu button')].some(b=>b.textContent==='Mía')")
        self.assertNotIn("Más escuchadas", self.b.js("[...document.querySelectorAll('#menu button')].map(b=>b.textContent)"))

    def test_listenbrainz(self):
        """Se conecta desde Configuración, y lo que ya había oído en otras apps arma su caja."""
        site, say = Brainz(), "document.querySelector('#lbSay').textContent"
        self.addCleanup(site.stop)
        self.addCleanup(lambda: surco.save_config({k: v for k, v in surco.load_config().items() if k != "listenbrainz"}))
        self.addCleanup(lambda: (surco.CON.execute("DELETE FROM history"), surco.CON.commit(), surco.lib_stale()))
        for i in range(3):
            site.heard(1_796_515_200 + i * 86400, "Los Faros", "Tres")
        self.b.tap("#setBtn")
        self.b.wait("document.querySelector('#lbOn').closest('.desk')&&document.querySelector('#lbOn+span').checkVisibility()")
        self.assertFalse(self.b.js("document.querySelector('#lbBody').checkVisibility()"))
        self.b.tap("#lbOn+span")
        self.b.wait("document.querySelector('#lbForm').checkVisibility()")
        with mock.patch.object(surco.webbrowser, "open", return_value=True) as web:  # el token está en su navegador, donde ya entró a su cuenta: esta ventana es otra
            self.b.tap("#lbForm a")
            self.b.wait("document.querySelector('#lbForm').checkVisibility()")
            for _ in range(50):
                if web.called:
                    break
                time.sleep(.1)
        web.assert_called_once_with("https://listenbrainz.org/settings/")
        self.assertEqual(self.b.js("location.origin"), self.base)
        with mock.patch.multiple(surco, LB_HOME=f"http://127.0.0.1:{site.server_address[1]}", LB_GAP=.4):
            self.b.js("document.querySelector('#lbForm [name=token]').value=' bueno '")
            self.b.tap("#lbForm button")
            self.b.wait(f"{say}==='Leyendo tu historial…'")
            self.b.wait(f"{say}==='Conectado como ana.'")
        self.assertEqual(self.b.js("document.querySelector('#lbForm [name=token]').value"), "")
        self.assertFalse(self.b.js("document.querySelector('#lbForm').checkVisibility()"))
        self.assertTrue(all(u.startswith(self.base) for _, u in self.b.urls), self.b.urls)  # a internet solo sale el servidor
        self.b.tap('#view [data-v="lists"]')
        self.b.wait("document.querySelector('.crate[data-pl=\"0\"] .cmeta')?.textContent.startsWith('1 pista')")
        self.b.tap('#view [data-v="shelf"]')
        self.disc("Marea alta")
        self.assertIn("3 reproducciones", self.b.text("#rChips"))

    def test_list_queue(self):
        self.disc("Marea alta")
        self.b.tap("#rAdd"); self.pick("Nueva lista…")
        self.b.wait("!document.querySelector('#ask').hidden")
        self.b.js("document.querySelector('#askV').value='De viaje'")
        self.b.tap("#askOk")
        self.toast("Lista «De viaje» creada con 4 pistas")
        self.b.tap("#rClose")
        self.b.tap('#view [data-v="lists"]')
        self.b.tap(".crate[data-pl]")
        self.b.tap('#pli [data-play="1"]')
        self.now("Dos")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#pli .now .plt span')].map(e=>e.textContent)"), ["Dos"])
        self.b.tap("#bCover")
        self.b.wait("document.querySelector('#rTlh').textContent==='Lista · De viaje'")
        self.b.tap('#rTracks [data-i="3"]'); self.now("Cuatro")
        self.b.tap("#bPrev"); self.now("Tres")

    def make_list(self, name, *titles):
        by = {t["title"]: t["pk"] for t in surco.build_library()["tracks"].values()}
        self.b.js("fetch('/api/playlists',{method:'POST',headers:{'Content-Type':'application/json','X-Surco':'1'},body:%s}).then(r=>r.json())"
                  % json.dumps(json.dumps({"name": name, "keys": [by[t] for t in titles]})))
        self.load()
        self.b.tap('#view [data-v="lists"]')

    def test_long_lists_count_in_hours(self):
        """Con el punto decimal de aquí: junto a «1,318 pistas», «9,7 h» se leía como otra cosa."""
        def lasting(rows):
            with surco.DBLOCK:
                surco.CON.executemany("UPDATE tracks SET duration=? WHERE id=?", rows)
                surco.CON.commit()
            with surco.LIBLOCK:
                surco.LIB["json"] = b""
        with surco.DBLOCK:
            before = [(r["duration"], r["id"]) for r in surco.CON.execute("SELECT id,duration FROM tracks")]
        self.addCleanup(lasting, before)
        lasting([(9000, i) for _, i in before])
        self.make_list("Larga", "Uno")
        self.b.wait("document.querySelector('.crate[data-pl] .cmeta')?.textContent==='1 pista · 2.5 h'")

    def test_a_row_takes_the_drop_from_the_first_moment(self):
        """Al soltar justo cuando se pasa a otro renglón, el navegador solo alcanzó a avisar que entró. Con el dedo pasaba seguido."""
        self.make_list("Orden", "Uno", "Dos", "Tres", "Cuatro")
        self.b.tap(".crate[data-pl]")
        order = "[...document.querySelectorAll('#pli .plt span')].map(e=>e.textContent)"
        self.assertEqual(self.b.js(order), ["Uno", "Dos", "Tres", "Cuatro"])
        self.b.js("""window.drag=(type,i,inside='')=>{const li=document.querySelectorAll('#pli li')[i],r=li.getBoundingClientRect();
          return !(inside?li.querySelector(inside):li).dispatchEvent(new DragEvent(type,{bubbles:true,cancelable:true,clientX:r.x+60,clientY:r.y+r.height*.8,dataTransfer:new DataTransfer()}))};1""")
        self.assertFalse(self.b.js("drag('dragenter',2)"))  # algo que no es de la lista
        self.b.js("drag('dragstart',0)")
        self.assertTrue(self.b.js("drag('dragenter',2,'.plt span')"))  # sin esto, el navegador ya no avisa que se soltó
        self.assertEqual(self.b.js("[...document.querySelectorAll('#pli .over-b')].map(e=>e.dataset.pos)"), ["2"])
        self.b.js("drag('drop',2,'.plt span')")
        self.b.wait(f"{order}.join()==='Dos,Tres,Uno,Cuatro'")

    def test_lyrics_follow_and_jump(self):
        self.play()
        self.now("Uno")
        self.b.tap("#bLyr")
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:00: Primera línea'")
        self.b.tap('.ln[data-t="8"]')
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:08: Tercera línea'")
        self.b.wait("document.querySelector('#bCur').textContent==='0:08'")
        self.b.key("Escape", vk=27)
        self.assertTrue(self.b.js("document.querySelector('#lyr').hidden&&!document.querySelector('#rec').hidden"))
        self.b.key("Escape", vk=27)
        self.assertTrue(self.b.js("document.querySelector('#rec').hidden"))

    def test_damaged_file(self):
        self.play("Roto")
        self.toast("No pude reproducir «Rota»")

    def test_rescan_while_playing(self):
        self.play()
        self.now("Uno")
        self.b.tap("#rClose")
        os.utime(os.path.join(self.d, "marea", "02 Dos.flac"), (1, 1))
        self.b.tap("#rescan")
        self.b.wait("performance.getEntriesByType('resource').filter(e=>e.name.endsWith('/api/library')).length>=2")
        self.now("Uno")
        self.b.tap("#bNext"); self.now("Dos")


if __name__ == "__main__":
    unittest.main()
