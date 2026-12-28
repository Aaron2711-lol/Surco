"""La página en teléfonos que se doblan: la pantalla de afuera, abierto, a medio doblar y con las cámaras en una esquina.
Las medidas son de plegables de varias marcas, sin las barras del sistema; ninguna regla depende del modelo."""
import json, os, unittest
from tests.base import surco
from tests.test_app_page import SIM
from tests.test_page import PageBase

COVERS = [(339, 352), (352, 339), (384, 376), (411, 461), (446, 493), (493, 446), (464, 379), (255, 456), (493, 300)]
NARROW = [(280, 600), (320, 780), (344, 800)]
WIDE = [(440, 696), (480, 764), (520, 832), (460, 620)]  # de una pieza, y la pantalla de afuera de los que se abren como pasaporte
OPEN = [(690, 780), (780, 690), (832, 700), (700, 832), (852, 830)]

# lo que se sale de la pantalla, es muy chico para un dedo, no le cabe su texto o se encima con otra cosa
BAD = """((sel,min)=>{const bad=[],R=[...document.querySelectorAll(sel)].filter(e=>e.checkVisibility({visibilityProperty:true})).map(e=>{const r=e.getBoundingClientRect();
  return{n:e.id||e.getAttribute('aria-label')||e.textContent.trim().slice(0,24),touch:/^(BUTTON|INPUT)$/.test(e.tagName),over:e.tagName==='BUTTON'&&e.textContent.trim()&&e.scrollWidth>e.clientWidth+1,x:r.left,y:r.top,X:r.right,Y:r.bottom}});
 for(const [i,a] of R.entries()){const w=a.X-a.x,h=a.Y-a.y;
  if(a.x<-.5||a.y<-.5||a.X>innerWidth+.5||a.Y>innerHeight+.5)bad.push(a.n+' se sale');
  if(a.touch&&(w<min-.5||h<min-.5))bad.push(`${a.n} mide ${Math.round(w)}×${Math.round(h)}`);if(a.over)bad.push(a.n+' no cabe en su botón');
  for(const b of R.slice(i+1))if(Math.min(a.X,b.X)-Math.max(a.x,b.x)>1&&Math.min(a.Y,b.Y)-Math.max(a.y,b.y)>1)bad.push(a.n+' y '+b.n+' se enciman')}
 return bad})(%s,%d)"""
BIG = "document.body.classList.contains('big')"
SPIN = "getComputedStyle(document.querySelector('#bCover .disc')).animationPlayState"


class FoldBase(PageBase):
    init = SIM
    screen = {"width": 411, "height": 910, "touch": True, "scale": 2}

    def setUp(self):
        self.screen_of(411, 910)
        super().setUp()

    def screen_of(self, w, h):
        self.b.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=2, mobile=True)

    def size(self, w, h):
        self.screen_of(w, h)
        self.b.wait(f"innerWidth==={w}&&innerHeight==={h}")
        self.b.js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")

    def send(self, m):
        self.b.js(f"app.send({json.dumps(m)})")

    def fits(self, sel, least=44):
        self.assertEqual(self.b.js(BAD % (json.dumps(sel), least)), [])
        self.assertLessEqual(self.b.js("document.documentElement.scrollWidth-innerWidth"), 0)

    def box(self, sel):
        """x, y, ancho y alto de lo que se ve."""
        return self.b.js(f"(e=>{{const r=e.getBoundingClientRect();return[r.x,r.y,r.width,r.height]}})(document.querySelector({json.dumps(sel)}))")

    def listen(self, title="Marea alta"):
        """Pone un disco en la pantalla normal y regresa al estante."""
        self.b.js(f"""document.querySelector('.spine[aria-label^="{title}"]').click()""")
        self.b.tap("#rPlay")
        self.b.wait("document.querySelector('#bPlay').getAttribute('aria-label')==='Pausar'")
        self.b.tap("#rClose")

    def fold(self, axis, at, to=None):
        """La app avisa dónde está el doblez, en píxeles de la pantalla; aquí se dice en los de la página."""
        self.send({"ev": "pantalla", "pliegue": {"eje": axis, "de": at * 2, "a": (at if to is None else to) * 2, "separa": True}, "camaras": None})
        self.b.wait(f"document.documentElement.dataset.fold==='{axis}'")

    def flat(self):
        self.send({"ev": "pantalla", "pliegue": None, "camaras": None})
        self.b.wait("!document.documentElement.dataset.fold")

    def lyrics(self):
        self.sees("#lyr")
        self.b.wait("document.querySelector('#lyr').getAnimations().every(a=>a.playState==='finished')")  # entra deslizándose

    def sees(self, sel, yes=True):
        self.b.wait(f"document.querySelector({json.dumps(sel)}).checkVisibility({{visibilityProperty:true}})==={json.dumps(yes)}")


class Cover(FoldBase):
    """Cerrado, con la pantalla de afuera de un teléfono tipo concha."""

    def test_closing_it_shows_the_player(self):
        self.listen()
        self.assertFalse(self.b.js(BIG))
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.b.wait(BIG)
                self.assertEqual(self.box("#bar"), [0, 0, w, h])
                self.fits("#bar button,#bar input,#bar .bt")
                self.assertGreater(self.box("#bSeek")[2], w * .35)
                self.assertGreater(self.box("#bCover .sleeve")[2], h * .27)
                self.assertEqual(self.b.js("document.querySelector('#bTitle').scrollWidth-document.querySelector('#bTitle').clientWidth"), 0)
        self.assertTrue(self.b.js("getComputedStyle(document.querySelector('#bCover .disc')).animationPlayState==='running'"))
        self.b.tap("#bPlay")
        self.now("Uno", playing=False)
        self.b.wait("getComputedStyle(document.querySelector('#bCover .disc')).animationPlayState==='paused'")
        self.size(411, 910)
        self.b.wait(f"!{BIG}")
        self.assertLess(self.box("#bar")[3], 140)

    def test_nothing_to_play(self):
        """Sin música puesta se ve el estante, en una fila de botones y sin nada encimado."""
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.assertFalse(self.b.js(BIG))
                self.fits(".top button,.top input", 40)
                self.assertLess(self.box(".top")[3], 65 if w > 330 else 118)
                self.assertGreater(self.box(".spine[data-id]")[3], h * .4)

    def test_the_shelf_is_one_tap_away(self):
        self.listen()
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.b.wait(BIG)
                self.b.tap("#bSmall")
                self.b.wait(f"!{BIG}")
                self.fits("#bar button,#bar .bt", 44)
                self.assertGreater(self.box("#bTitle")[2], 60)
                self.b.wait("document.querySelector('#bar').getBoundingClientRect().height<80")
                self.assertGreater(self.box("#bSeek")[2], w - 2)  # el avance es una raya arriba de la barra
                self.b.wait("document.querySelector('.spine[data-id]').getBoundingClientRect().bottom<=document.querySelector('#bar').getBoundingClientRect().top")
                self.b.tap("#bCover")
                self.b.wait(BIG)
                self.size(411, 910)

    def test_back(self):
        self.listen()
        self.size(384, 376)
        self.b.wait(BIG)
        self.send({"ev": "atras"})
        self.b.wait(f"!{BIG}")
        self.assertEqual(self.b.js("app.ops('salir')"), [])
        self.send({"ev": "atras"})
        self.b.wait("app.ops('salir').length===1")

    def test_the_title_opens_it_too(self):
        self.listen()
        self.size(384, 376)
        self.b.wait(BIG)
        self.b.tap("#bSmall")
        self.b.wait(f"!{BIG}")
        self.b.tap("#bTitle")
        self.b.wait(BIG)

    def test_the_record(self):
        """Del reproductor al disco y de regreso. En una pantalla tan chica mandan las pistas: la tornamesa no cabe."""
        self.listen()
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.b.wait(BIG)
                self.b.tap("#bCover")
                self.sees("#rec")
                self.assertFalse(self.b.js(BIG))
                self.assertEqual(self.b.js("""[...document.querySelectorAll('#rTracks button[data-i]')].filter(e=>e.getBoundingClientRect().bottom<=document.querySelector('#bar').getBoundingClientRect().top).length>=2"""), h > 330)
                self.assertGreater(self.box("#rTracks button[data-i]")[2], w * .6)
                self.assertLessEqual(self.b.js("document.querySelector('.notes').scrollWidth-document.querySelector('.notes').clientWidth"), 0)
                self.assertEqual(self.b.js("[...document.querySelectorAll('.acts>*')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.textContent)"), [])
                self.b.tap("#rClose")
                self.b.wait(BIG)
        self.b.tap("#bCover")
        self.b.tap('#rTracks [data-i="2"]')
        self.now("Tres")
        self.assertFalse(self.b.js(BIG))  # escoger otra no saca del disco
        self.b.tap("#bCover")  # la barra sí lleva al reproductor
        self.b.wait(BIG)
        self.sees("#rec", False)

    def test_the_lyrics(self):
        self.listen()
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.b.wait(BIG)
                self.b.tap("#bLyr")
                self.sees("#lyr")
                self.b.wait(f"!{BIG}")
                self.assertEqual(self.box("#lyr")[2], w)
                self.b.wait("!!document.querySelector('.ln.on')")
                self.assertGreater(self.box("#lyBody")[3], h * .4)
                self.b.tap("#lyClose")
                self.b.wait(BIG)

    def test_typing_on_a_small_phone(self):
        """El teclado deja la página del tamaño de una pantalla de afuera, y no lo es."""
        self.size(360, 640)
        self.listen()
        self.b.tap("#q")
        self.size(360, 330)
        self.b.js("new Promise(r=>setTimeout(r,120))")
        self.assertFalse(self.b.js(BIG))
        self.b.cmd("Input.insertText", text="cortos")
        self.b.wait("document.querySelectorAll('.spine[data-id]').length===1")
        self.assertGreater(self.box("#q")[2], 250)
        self.size(360, 640)
        self.assertFalse(self.b.js(BIG))

    def test_searching(self):
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                if w > 330:
                    self.sees("#q", False)
                    self.b.tap("#findBtn")
                self.b.tap("#q")
                self.b.cmd("Input.insertText", text="cortos")
                self.b.wait("document.querySelectorAll('.spine[data-id]').length===1")
                self.b.js("document.activeElement.blur()")
                self.sees("#q")  # con algo escrito no se esconde: es lo que se está viendo
                self.b.js("(q=>{q.value='';q.dispatchEvent(new Event('input'))})(document.querySelector('#q'))")
                self.b.wait("document.querySelectorAll('.spine[data-id]').length===3")

    def test_back_closes_the_search(self):
        """Ahí se abre encima del encabezado, así que «atrás» la quita aunque no se haya escrito nada."""
        self.size(384, 376)
        self.b.tap("#findBtn")
        self.sees("#q")
        self.send({"ev": "atras"})
        self.sees("#q", False)
        self.assertEqual(self.b.js("app.ops('salir')"), [])

    def test_opening_the_app_there(self):
        """Se abre desde la pantalla de afuera con música ya puesta."""
        self.listen()
        self.size(384, 376)
        self.load()
        self.b.wait(BIG)
        self.assertEqual(self.b.text("#bTitle"), "Uno")

    def test_choosing_music_there(self):
        self.size(384, 376)
        self.b.js("""document.querySelector('.spine[aria-label^="Marea alta"]').click()""")
        self.b.tap("#rPlay")
        self.now("Uno")
        self.assertFalse(self.b.js(BIG))
        self.b.tap("#rClose")
        self.b.wait(BIG)
        self.b.tap("#bSmall")
        self.b.wait(f"!{BIG}")
        self.b.js("""document.querySelector('.spine[aria-label^="Cortos"]').click()""")
        self.b.tap("#rClose")
        self.b.js("new Promise(r=>setTimeout(r,120))")
        self.assertFalse(self.b.js(BIG))  # si lo cerró para ver el estante, ahí se queda

    def test_what_is_behind_cannot_be_reached(self):
        self.listen()
        self.size(384, 376)
        self.b.wait(BIG)
        self.assertTrue(self.b.js("document.querySelector('.app').inert"))
        self.b.tap("#bSmall")
        self.b.wait("!document.querySelector('.app').inert")

    def test_closing_it_with_the_side_menu_open(self):
        self.listen()
        self.b.tap("#sideBtn")
        self.sees("#side .btn")
        self.size(384, 376)
        self.b.wait(BIG)
        self.sees("#side", False)
        self.assertTrue(self.b.js("document.querySelector('#scrim').hidden"))
        self.send({"ev": "atras"})
        self.b.wait(f"!{BIG}")

    def test_menus_and_settings(self):
        for w, h in COVERS:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.b.tap("#setBtn")
                self.sees("#settings")
                self.assertEqual(self.b.js("[...document.querySelectorAll('#settings *')].filter(e=>e.checkVisibility()&&e.getBoundingClientRect().right>innerWidth+.5).map(e=>e.id||e.tagName)"), [])
                self.b.tap("#setBtn")
                self.b.tap("#sideBtn")
                self.sees("#sleepBtn")
                self.b.tap("#sleepBtn")
                self.sees("#menu")
                self.assertLessEqual(self.b.js("document.querySelector('#menu').getBoundingClientRect().bottom"), h)
                self.b.key("Escape", vk=27)


class Narrow(FoldBase):
    """La pantalla de afuera de los que se abren como libro: alta y muy angosta."""

    def test_it_fits(self):
        self.listen()
        for w, h in NARROW:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.assertFalse(self.b.js(BIG))
                self.fits(".top button,.top input", 40)
                self.assertLess(self.box(".top")[3], 118)  # dos filas
                self.fits("#bar button,#bar input,#bar .bt")
                self.assertGreater(self.box("#bTitle")[2], 80)
                self.assertGreater(self.box("#bSeek")[2], w * .35)


class Wide(FoldBase):
    """Más anchos que un teléfono normal, y menos altos."""

    def test_the_tracks_are_in_sight(self):
        """La portada, tan ancha como la pantalla, no dejaba ver ni una."""
        self.listen()
        self.b.tap("#bCover")
        self.sees("#rec")
        self.b.js("document.querySelector('#rTitle').textContent='Un nombre tan largo que ocupa dos renglones'")
        for w, h in [*WIDE, (780, 432), (850, 390)]:  # los últimos, acostados
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                seen = self.b.js("[...document.querySelectorAll('#rec .tl li')].filter(e=>e.getBoundingClientRect().bottom<=document.querySelector('#bar').getBoundingClientRect().top).length")
                self.assertGreaterEqual(seen, 1 if h < w * 1.4 else 2)
                self.assertGreater(self.box("#rec .sleeve")[2], 150)
        self.size(411, 910)
        self.assertAlmostEqual(self.box("#rec .sleeve")[2], (411 - 48) / 1.62, delta=1)  # en uno normal, como estaba

    def test_the_lyrics_take_it_all(self):
        """Quedaba una rendija del disco a la izquierda."""
        self.listen()
        self.b.tap("#bLyr")
        self.lyrics()
        for w, h in [*WIDE, (411, 910)]:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.assertEqual(self.box("#lyr")[:3], [0, 0, w])
                self.assertEqual(self.b.js("getComputedStyle(document.querySelector('#rec .disc')).animationPlayState"), "paused")  # tapado, no gasta


class Open(FoldBase):
    """Abierto como libro: casi cuadrado. El disco de un lado y las pistas del otro."""

    def halves(self, w, h, a, b):
        """Lo de la izquierda termina en a y lo de la derecha empieza en b."""
        bar = self.box("#bar")[3]
        self.assertEqual([round(x) for x in self.box(".stage")], [0, 0, round(a), round(h - bar)])
        self.assertEqual([round(x) for x in self.box(".notes")], [round(b), 0, round(w - b), round(h - bar)])
        left, top, width, height = self.box("#deck")
        self.assertGreaterEqual(left, 0)
        self.assertGreater(width, a * .75)
        arm = self.box("#deck .arm")
        self.assertLessEqual(max(left + width, arm[0] + arm[2]), a)
        self.assertGreaterEqual(min(top, arm[1]), 0)
        self.assertGreater(self.box("#rTracks button[data-i]")[2], (w - b) * .6)

    def test_the_record_and_its_tracks(self):
        self.listen()
        for w, h in OPEN:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.sees("#rec", False)
                self.assertFalse(self.b.js(BIG))
                self.fits(".top button,.top input", 40)
                self.fits("#bar button,#bar input,#bar .bt")
                self.b.tap("#bCover")
                self.sees("#rec")
                self.halves(w, h, w / 2, w / 2)
                self.b.tap("#bLyr")  # la letra tapa las pistas y nada más
                self.lyrics()
                x, y, width, height = self.box("#lyr")
                self.assertEqual([round(x), round(y), round(width)], [round(w / 2), 0, round(w / 2)])
                self.b.tap("#lyClose")
                self.b.tap("#rClose")
                self.sees("#rec", False)

    def test_a_tablet_standing_up_stays_the_same(self):
        self.listen()
        self.size(800, 1230)
        self.b.tap("#bCover")
        self.assertEqual(self.box(".stage")[2], 800)

    def test_the_halves_meet_at_the_fold(self):
        """Doblado como libro, o dos pantallas con una bisagra en medio: nada queda partido ni debajo."""
        self.listen()
        for w, h, a, b in ((690, 780, 345, 345), (700, 832, 340, 352), (832, 700, 416, 416), (1114, 660, 540, 574), (1100, 740, 550, 550)):
            with self.subTest(f"{w}×{h} en {a}–{b}"):
                self.size(w, h)
                self.fold("v", a, b)
                self.b.tap("#bCover")
                self.sees("#rec")
                self.halves(w, h, a, b)
                self.b.tap("#bLyr")
                self.lyrics()
                x, y, width, height = self.box("#lyr")
                self.assertEqual([round(x), round(width)], [b, w - b])
                self.b.tap("#lyClose")
                self.b.tap("#rClose")
                self.sees("#rec", False)
                if a < b:
                    for what in (".top button,.top input", "#bar button,#bar input,#bar .bt"):
                        self.fits(what, 40)
                        self.assertEqual(self.b.js(f"[...document.querySelectorAll('{what}')].filter(e=>e.checkVisibility({{visibilityProperty:true}})).map(e=>[e.id||e.textContent,e.getBoundingClientRect()]).filter(([n,r])=>r.right>{a}+.5&&r.left<{b}-.5).map(x=>x[0])"), [])
                self.flat()

    def test_nothing_to_read_under_a_hinge(self):
        """El estante se desliza de lado y todo pasa; lo que se lee de arriba abajo tiene que ir de un solo lado."""
        self.listen()
        for w, h, a, b in ((1114, 660, 540, 574), (720, 832, 345, 375)):
            self.size(w, h)
            self.fold("v", a, b)
            self.b.wait("document.querySelector('.app').getAnimations().length===0&&getComputedStyle(document.documentElement).getPropertyValue('--barh')===document.querySelector('#bar').offsetHeight+'px'")
            self.assertGreaterEqual(self.box(".grp h3")[1], self.box(".top")[1] + self.box(".top")[3])
            for view in ("pile", "lists", "set"):
                with self.subTest(f"{w}×{h}, {view}"):
                    self.b.js(f"document.querySelector('.top [data-v={view}]').click()")
                    under = f"""[...document.querySelectorAll('.wall *')].filter(e=>e.checkVisibility()&&[...e.childNodes].some(n=>n.nodeType===3&&n.data.trim())).filter(e=>{{
                        const r=document.createRange();r.selectNodeContents(e);return[...r.getClientRects()].some(q=>q.right>{a}+1&&q.left<{b}-1)}}).map(e=>e.textContent.trim().slice(0,30))"""
                    self.assertEqual(self.b.js(under), [])
            self.b.js("document.querySelector('.top [data-v=shelf]').click()")
            self.flat()

    def test_a_fold_that_is_not_in_the_middle(self):
        """Con dos dobleces, o partida la pantalla entre dos apps, el doblez puede caer donde no sirve para dividir."""
        self.listen()
        self.size(780, 690)
        self.send({"ev": "pantalla", "pliegue": {"eje": "v", "de": 400, "a": 400, "separa": True}, "camaras": None})
        self.b.tap("#bCover")
        self.halves(780, 690, 390, 390)

    def test_settings(self):
        """Lo de Configuración, en dos columnas y sin dejar media pantalla vacía."""
        self.b.tap("#setBtn")
        for w, h in ((852, 830), (1230, 800), (690, 780)):
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.sees("#settings")
                x, y, width, height = self.box("#settings")
                right = self.b.js("Math.max(...[...document.querySelectorAll('#settings section')].filter(e=>e.checkVisibility()).map(e=>e.getBoundingClientRect().right))")
                self.assertGreater(right, x + width * .8)


class Half(FoldBase):
    """A medio doblar como una laptop: lo que se ve va arriba y lo que se toca abajo."""
    SIZES = ((411, 880, 452, 452), (411, 960, 470, 490), (700, 832, 416, 416), (690, 780, 380, 400), (1230, 800, 400, 400))

    def test_the_player(self):
        self.listen()
        for w, h, a, b in self.SIZES:
            with self.subTest(f"{w}×{h} en {a}–{b}"):
                self.size(w, h)
                self.assertFalse(self.b.js(BIG))
                self.fold("h", a, b)
                self.b.wait(BIG)
                self.assertEqual(self.box("#bar"), [0, 0, w, h])
                self.fits("#bar button,#bar input,#bar .bt")
                x, y, width, height = self.box("#bCover")
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y + height, a)
                self.assertGreater(height, min(a * .6, w * .5))
                self.assertGreaterEqual(self.b.js("Math.min(...[...document.querySelectorAll('#bar button:not(#bCover),#bar input,#bar .bt')].filter(e=>e.checkVisibility()).map(e=>e.getBoundingClientRect().top))"), b)
                self.flat()
                self.b.wait(f"!{BIG}")

    def test_only_when_it_is_playing(self):
        self.listen()
        self.b.tap("#bPlay")
        self.now("Uno", playing=False)
        self.fold("h", 452)
        self.assertFalse(self.b.js(BIG))
        self.b.tap("#bCover")  # y ahí, la barra lo abre
        self.b.wait(BIG)
        self.b.tap("#bSmall")
        self.b.wait(f"!{BIG}")

    def test_open_all_the_way(self):
        """Extendido del todo el doblez no estorba: no cambia nada."""
        self.listen()
        self.send({"ev": "pantalla", "pliegue": {"eje": "h", "de": 904, "a": 904, "separa": False}, "camaras": None})
        self.assertFalse(self.b.js(BIG))
        self.b.tap("#bCover")
        self.sees("#rec")
        self.assertEqual(self.box("#rec")[2], 411)

    def test_the_lyrics_go_above(self):
        self.listen()
        for w, h, a, b in self.SIZES:
            with self.subTest(f"{w}×{h} en {a}–{b}"):
                self.size(w, h)
                self.fold("h", a, b)
                self.b.wait(BIG)
                self.assertEqual(self.b.js(SPIN), "running")
                self.b.tap("#bLyr")
                self.lyrics()
                self.assertEqual(self.box("#lyr"), [0, 0, w, a])
                self.assertEqual(self.b.js(SPIN), "paused")  # la letra lo tapa: girar sería gastar batería para nadie
                self.assertTrue(self.b.js(BIG))
                self.b.wait("!!document.querySelector('.ln.on')")
                self.b.tap("#bPlay")  # los controles siguen a la mano
                self.now("Uno", playing=False)
                self.b.tap("#bPlay")
                self.now("Uno")
                self.b.tap("#bLyr")
                self.sees("#lyr", False)
                self.assertEqual(self.b.js(SPIN), "running")
                self.assertTrue(self.b.js(BIG))
                self.flat()

    def test_the_record(self):
        self.listen()
        for w, h, a, b in self.SIZES:
            with self.subTest(f"{w}×{h} en {a}–{b}"):
                self.size(w, h)
                self.fold("h", a, b)
                self.b.wait(BIG)
                self.b.tap("#bCover")
                self.sees("#rec")
                self.assertEqual([round(x) for x in self.box(".stage")], [0, 0, w, a])
                x, y, width, height = self.box("#deck")
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y + height, a)
                top = self.box(".notes")[1]
                self.assertEqual(round(top), b)
                self.b.tap("#rClose")
                self.sees("#rec", False)
                self.b.wait(BIG)
                self.flat()

    def test_back(self):
        self.listen()
        self.fold("h", 452)
        self.b.wait(BIG)
        self.b.tap("#bLyr")
        self.sees("#lyr")
        self.send({"ev": "atras"})
        self.sees("#lyr", False)
        self.assertTrue(self.b.js(BIG))
        self.send({"ev": "atras"})
        self.b.wait(f"!{BIG}")
        self.assertEqual(self.b.js("app.ops('salir')"), [])


class Cameras(FoldBase):
    """La pantalla de afuera llega hasta las cámaras, que quedan en una esquina de abajo: junto a ellas van los controles."""
    # ancho y alto; lo que ocupan las cámaras: x, y, ancho y alto
    SIZES = ((446, 493, 246, 391, 200, 102), (493, 422, 270, 300, 223, 122), (432, 480, 0, 384, 200, 96), (384, 420, 204, 350, 180, 70), (446, 493, 0, 391, 200, 102))

    def cameras(self, *box):
        self.send({"ev": "pantalla", "pliegue": None, "camaras": [n * 2 for n in box]})
        self.b.wait("!!document.documentElement.dataset.cam")

    def under(self, sel):
        """Lo que se toca y quedó debajo de las cámaras."""
        x, y, w, h = self.at
        return self.b.js(f"[...document.querySelectorAll('{sel}')].filter(e=>e.checkVisibility({{visibilityProperty:true}})).map(e=>[e.id||e.textContent,e.getBoundingClientRect()]).filter(([n,r])=>r.right>{x}+.5&&r.left<{x + w}-.5&&r.bottom>{y}+.5&&r.top<{y + h}-.5).map(x=>x[0])")

    def test_the_controls_go_next_to_them(self):
        self.listen()
        for w, h, *self.at in self.SIZES:
            with self.subTest(f"{w}×{h}, cámaras en {self.at}"):
                self.size(w, h)
                self.cameras(*self.at)
                self.b.wait(BIG)
                every = "#bar button,#bar input,#bar .bt"
                self.fits(every)
                self.assertEqual(self.under(every), [])
                x, y, width, height = self.box("#bPlay")
                self.assertGreater(y + height / 2, self.at[1])
                self.assertGreater(self.box("#bCover .sleeve")[2], h * .27)
                self.b.tap("#bSmall")
                self.b.wait(f"!{BIG}")
                self.fits("#bar button,#bar .bt")
                self.assertEqual(self.under("#bar button,#bar .bt,#bar input"), [])
                x, y, width, height = self.box("#bPlay")
                self.assertGreater(y + height / 2, self.at[1])
                self.assertGreater(self.box("#bTitle")[2], 60)
                self.b.wait(f"document.querySelector('.spine[data-id]').getBoundingClientRect().bottom<={self.at[1]}")
                self.b.tap("#bTitle")
                self.b.wait(BIG)
                self.b.tap("#bLyr")
                self.sees("#lyr")
                self.assertEqual(self.under("#lyr button"), [])
                self.b.tap("#lyClose")
                self.send({"ev": "pantalla", "pliegue": None, "camaras": None})
                self.b.wait("!document.documentElement.dataset.cam")
                self.size(411, 910)

    def test_without_music(self):
        for w, h, *self.at in self.SIZES:
            with self.subTest(f"{w}×{h}, cámaras en {self.at}"):
                self.size(w, h)
                self.cameras(*self.at)
                self.b.wait(f"document.querySelector('.spine[data-id]').getBoundingClientRect().bottom<={self.at[1]}")
                self.b.tap("#sideBtn")
                self.b.tap("#sleepBtn")
                self.sees("#menu")
                self.assertEqual(self.under("#menu"), [])
                self.b.key("Escape", vk=27)


class English(FoldBase):
    """En inglés las palabras miden otra cosa: que tampoco se salga nada."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(surco.__file__), "web", "en.json"), encoding="utf-8") as f:
            surco.EN = json.load(f)
        cls.addClassCleanup(setattr, surco, "EN", {})
        super().setUpClass()

    def test_every_small_screen(self):
        self.b.js("""document.querySelector('.spine[aria-label^="Marea alta"]').click()""")
        self.b.tap("#rPlay")
        self.b.wait("document.querySelector('#bPlay').getAttribute('aria-label')==='Pause'")
        self.b.tap("#rClose")
        for w, h in COVERS + NARROW:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                if h < 500:
                    self.b.wait(BIG)
                    self.fits("#bar button,#bar input,#bar .bt")
                    self.b.tap("#bSmall")
                self.b.wait(f"!{BIG}")
                self.fits(".top button,.top input", 40)
                self.fits("#bar button,#bar .bt", 40)
                self.size(411, 910)

    def test_open(self):
        for w, h in OPEN:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.fits(".top button,.top input", 40)


del PageBase
if __name__ == "__main__":
    unittest.main()
