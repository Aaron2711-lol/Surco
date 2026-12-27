"""La página en tabletas: de pie, acostadas y a media pantalla.
Las medidas son de tabletas de 8, 11 y 14 pulgadas, sin las barras del sistema; ninguna regla depende del modelo."""
import base64, json, os, struct, unittest, zlib
from tests.base import surco
from tests.test_fold_page import FoldBase

STANDING = [(600, 888), (753, 1133), (800, 1208), (924, 1408)]
LYING = [(1205, 681), (1280, 728), (1480, 852)]
EN = os.path.join(os.path.dirname(surco.__file__), "web", "en.json")
GENRES = {"Jazz": 90, "Salsa": 30, "Cumbia": 4, "Bolero": 3, "Son": 2}


class TabletBase(FoldBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with surco.DBLOCK:  # un estante lleno: de estos discos solo hay el lomo
            for g, n in GENRES.items():
                for i in range(n):
                    surco.CON.execute("INSERT INTO tracks(id,path,mtime,size,title,artist,albumartist,album,genre,year,track,disc,duration,codec,sr,bits,ch)"
                                      " VALUES(?,?,0,1,'Pista',?,?,?,?,'2001',1,1,200,'FLAC',44100,16,2)",
                                      (f"{g}{i}", os.path.join(cls.d, g, str(i), "1.flac"), f"Artista {i:02}", f"Artista {i:02}", f"{g} {i:02}", g))
            surco.CON.commit()
        surco.STATE["version"] += 1

    @classmethod
    def tearDownClass(cls):
        with surco.DBLOCK:
            surco.CON.execute("DELETE FROM tracks WHERE title='Pista'")
            surco.CON.commit()
        surco.STATE["version"] += 1
        super().tearDownClass()

    def load(self):
        self.b.open(self.base + "/", ready=f"document.querySelectorAll('.spine[data-id]').length==={sum(GENRES.values()) + 3}")

    def boards(self, genre="Jazz"):
        """Las repisas de un género: a qué altura empieza cada una y cuántos discos lleva."""
        return self.b.js(f"""(g=>{{const m=new Map;for(const e of g.querySelectorAll('.spine')){{const y=Math.round(e.getBoundingClientRect().top);m.set(y,(m.get(y)||0)+1)}}
          return[...m]}})([...document.querySelectorAll('.grp')].find(g=>g.textContent.startsWith({json.dumps(genre)})))""")

    def spare(self):
        """Lo que el estante tiene fuera de la vista, a lo ancho y hacia abajo."""
        return self.b.js("(e=>[e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight])(document.querySelector('#shelf'))")

    def open_disc(self):
        self.b.tap("#bCover")
        self.sees("#rec")

    def ends(self, sel):
        """Dónde termina, a lo ancho y a lo alto."""
        x, y, w, h = self.box(sel)
        return x + w, y + h

    def pixel(self, x, y):
        png = base64.b64decode(self.b.cmd("Page.captureScreenshot", format="png", clip={"x": x, "y": y, "width": 1, "height": 1, "scale": 1})["data"])
        p, data = 8, b""
        while p < len(png):
            n, kind = struct.unpack(">I4s", png[p:p + 8])
            data, p = data + (png[p + 8:p + 8 + n] if kind == b"IDAT" else b""), p + 12 + n
        return list(zlib.decompress(data)[1:4])


class Standing(TabletBase):
    def test_the_shelf_has_several_boards(self):
        """Hay mucho alto y poco ancho: los discos siguen en la repisa de abajo, y el estante se recorre hacia abajo."""
        for w, h in STANDING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.assertEqual(self.spare()[0], 0)
                self.assertGreater(self.spare()[1], 200)
                boards, tall = self.boards(), self.box(".spine")[3]
                self.assertGreaterEqual(len(boards), 3)
                self.assertGreater(boards[0][1], 12)
                self.assertTrue(210 <= tall <= 400, tall)  # que quepa el título, sin ser postes
                self.assertGreaterEqual(sum(y + tall <= h for y, _ in boards), 2)  # y que se vean al menos dos completas
                self.assertLess(len({self.boards(g)[0][0] for g in ("Cumbia", "Bolero", "Son")}), 3)  # los géneros chicos comparten repisa

    def test_every_board_has_its_ledge(self):
        self.size(800, 1208)
        ledge = self.b.js("(e=>{e.style.color='var(--ledge)';const c=getComputedStyle(e).color;e.style.color='';return c.match(/\\d+/g).map(Number)})(document.body)")
        x, _, w, _ = self.box(".grp .row")
        self.assertGreater(w, 770)
        for y, _ in self.boards()[:3]:
            for at in (x + 6, x + w / 2, x + w - 6):  # de lado a lado, aunque el último disco no llegue a la orilla
                self.assertEqual(self.pixel(at, y + self.box(".spine")[3] + 3), ledge, (at, y))

    def test_the_genre_stays_in_sight(self):
        self.size(800, 1208)
        self.b.js("document.querySelector('#shelf').scrollTo({top:500,behavior:'instant'})")
        self.assertLess(abs(self.box(".grp h3")[1] - self.box("#shelf")[1]), 2)
        self.assertEqual(self.b.js("(r=>document.elementFromPoint(r.x+4,r.y+r.height/2).textContent.trim())(document.querySelector('.grp h3').getBoundingClientRect())"), "Jazz90")

    def test_a_disc_from_a_lower_board(self):
        """La portada sale junto al lomo, sin taparlo y completa; al mover el estante, el disco vuelve a su lugar."""
        for w, h in STANDING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                for board in (0, 1):
                    n = sum(k for _, k in self.boards()[:board]) + 5
                    self.b.tap(f'.spine[aria-label^="Jazz {n:02}"]')
                    self.b.wait(f"(e=>e&&e.getAttribute('aria-label').startsWith('Jazz {n:02}'))(document.querySelector('.spine.out'))")
                    self.b.wait("document.querySelector('#peek').getAnimations({subtree:true}).every(a=>a.playState==='finished')")
                    x, y, wide, tall = self.b.js("""(()=>{const r=[...document.querySelectorAll('#peek,#peek b')].map(e=>e.getBoundingClientRect());
                      return[r[0].x,r[0].y,r[0].width,Math.max(...r.map(q=>q.bottom))-r[0].y]})()""")
                    self.assertTrue(x >= 0 and y >= 0 and x + wide <= w and y + tall <= h, (x, y, wide, tall))
                    out = self.box(".spine.out")
                    self.assertTrue(y + tall <= out[1] or y >= out[1] + out[3], (y, y + tall, out))
                    self.b.js("document.querySelector('#shelf').scrollBy({top:120,behavior:'instant'})")
                    self.b.wait("!document.querySelector('.spine.out')&&!document.querySelector('#peek.show')")
                    self.b.js("document.querySelector('#shelf').scrollTo({top:0,behavior:'instant'})")

    def test_sorting_starts_from_the_top(self):
        self.size(800, 1208)
        self.b.js("document.querySelector('#shelf').scrollTo({top:900,behavior:'instant'})")
        self.b.tap("#sortBtn")
        self.b.js("[...document.querySelectorAll('.menu button')].find(e=>e.textContent==='A–Z').click()")
        self.b.wait("document.querySelector('.grp h3').textContent.startsWith('B')")
        self.b.wait("document.querySelector('#shelf').scrollTop===0")

    def test_the_header_and_the_player_fit(self):
        self.listen()
        for w, h in STANDING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.fits(".top button,.top input,#bar button,#bar input", 40)
                self.sees("#side", False)
                self.sees("#sideBtn")
                self.assertEqual(self.box(".top")[3] < 70, w > 720)  # si cabe, en un solo renglón

    def test_the_disc_goes_above_its_tracks(self):
        self.listen()
        for w, h in STANDING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.open_disc()
                self.assertEqual(self.box(".stage")[2], w)
                self.assertGreater(self.box("#deck")[2], w * .7)
                self.assertAlmostEqual(self.box(".notes")[1], self.ends(".stage")[1], delta=1)
                self.b.tap("#rClose")

    def test_the_lyrics_go_under_the_disc(self):
        """La letra tapaba la mitad del disco. Va debajo, donde están las pistas, y el disco sigue girando a la vista."""
        self.listen()
        for w, h in STANDING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.open_disc()
                self.b.js("document.querySelector('#rec').scrollTo({top:300,behavior:'instant'})")
                self.b.tap("#bLyr")
                self.lyrics()
                self.b.wait("document.querySelector('#rec').scrollTop===0")
                x, y, wide, tall = self.box("#lyr")
                self.assertEqual([x, wide], [0, w])
                self.assertAlmostEqual(y, self.ends(".stage")[1], delta=1)
                self.assertAlmostEqual(y + tall, self.box("#bar")[1], delta=1)
                self.assertGreater(self.box("#lyBody")[3], 250)
                self.assertEqual(self.b.js("getComputedStyle(document.querySelector('#deck .disc')).animationPlayState"), "running")
                self.b.tap("#lyClose")
                self.b.tap("#rClose")

    def test_the_lyrics_leave_the_shelf_in_sight(self):
        self.listen()
        self.size(800, 1208)
        self.b.tap("#bLyr")
        self.lyrics()
        self.assertEqual(self.box("#lyr")[2], 800)
        self.assertGreater(self.box("#lyr")[1], 400)


class Lying(TabletBase):
    def test_a_small_one(self):
        """Una de 8 pulgadas tiene poco alto: el panel es un menú y el reproductor va en un renglón, para que el estante crezca."""
        self.listen()
        self.size(960, 528)
        self.sees("#side", False)
        self.fits(".top button,.top input,#bar button,#bar input", 40)
        self.assertLess(self.box(".top")[3], 70)
        self.assertLess(self.box("#bar")[3], 80)
        self.assertGreater(self.box(".spine")[3], 300)
        self.assertEqual(len(self.boards()), 1)
        for view in ("lists", "shelf"):  # la búsqueda ocupa lo que sobra: los botones no se quedan a media pantalla
            self.b.tap(f'#view [data-v="{view}"]')
            self.assertGreater(self.ends("#setBtn")[0], 940)
        self.open_disc()
        self.b.tap("#bLyr")
        self.lyrics()
        self.assertLessEqual(self.ends("#deck .arm")[0], self.box("#lyr")[0])  # el brazo quedaba cortado

    def test_the_others_keep_the_panel(self):
        self.listen()
        for w, h in LYING:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.sees("#side")
                self.assertEqual(len(self.boards()), 1)
                self.assertGreater(self.spare()[0], 0)
                self.assertEqual(self.spare()[1], 0)
                self.fits(".top button,.top input,#bar button,#bar input", 40)

    def test_the_tracks_reach_the_player(self):
        """Entre las pistas y el reproductor se veía una franja del color del disco; o al revés, el reproductor tapaba la última pista."""
        self.listen()
        for w, h in [(960, 528), (1000, 700), *LYING]:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                self.open_disc()
                self.assertAlmostEqual(self.ends(".notes")[1], self.box("#bar")[1], delta=1)
                self.b.tap("#rClose")


class Lists(TabletBase):
    def test_the_buttons_go_together(self):
        """«Importar» quedaba suelto a media pantalla, o abajo a la izquierda."""
        self.b.tap('#view [data-v="lists"]')
        self.sees(".lhead")
        for w, h in [(753, 1133), (800, 1208), (960, 528), *LYING]:
            with self.subTest(f"{w}×{h}"):
                self.size(w, h)
                new, imp = self.box(".lhead [data-new]"), self.box("#impF button")
                self.assertAlmostEqual(new[1], imp[1], delta=1)
                self.assertTrue(4 <= imp[0] - new[0] - new[2] <= 30, (new, imp))
                self.assertAlmostEqual(imp[0] + imp[2], self.ends(".lhead")[0], delta=1)
        for w, h in [(360, 780), (411, 914), (560, 900)]:
            with self.subTest(f"celular de {w}×{h}: debajo del título y también juntos"):
                self.size(w, h)
                new, imp = self.box(".lhead [data-new]"), self.box("#impF button")
                self.assertAlmostEqual(new[1], imp[1], delta=1)
                self.assertTrue(4 <= imp[0] - new[0] - new[2] <= 30, (new, imp))


class English(TabletBase):
    """En inglés las palabras miden otra cosa: que tampoco se salga nada."""

    @classmethod
    def setUpClass(cls):
        with open(EN, encoding="utf-8") as f:
            surco.EN = json.load(f)
        cls.addClassCleanup(setattr, surco, "EN", {})
        super().setUpClass()

    def test_everything_fits(self):
        self.b.js("""document.querySelector('.spine[aria-label^="Marea alta"]').click()""")
        self.b.tap("#rPlay")
        self.b.wait("document.querySelector('#bPlay').getAttribute('aria-label')==='Pause'")
        self.b.tap("#rClose")
        for w, h in [*STANDING, (960, 528), *LYING]:
            for view in ("lists", "shelf"):
                with self.subTest(f"{w}×{h}, {view}"):
                    self.size(w, h)
                    self.b.tap(f'#view [data-v="{view}"]')
                    self.fits(".top button,.top input,#bar button,#bar input,.lhead button", 40)


class Words(unittest.TestCase):
    def test_it_is_not_always_a_phone(self):
        with open(EN, encoding="utf-8") as f:
            says = [t for t in json.load(f) if "teléfono" in t]
        # en el coche siempre es un teléfono, y el reloj habla del que se queda en casa
        self.assertEqual(says, ["Abre Surco en tu teléfono para buscarla", "Llévate tu música en el reloj, sin el teléfono."])


del FoldBase, TabletBase
if __name__ == "__main__":
    unittest.main()
