"""La página en un celular: dedos en vez de cursor, y el estante llenando la pantalla."""
import json, unittest
from tests.test_page import PageBase


class Phone(PageBase):
    screen = {"width": 412, "height": 915, "touch": True, "scale": 2}
    OUT = "(document.querySelector('.spine.out')||{getAttribute(){}}).getAttribute('aria-label')"

    def hidden(self, sel, yes=True):
        self.b.wait(f"document.querySelector({json.dumps(sel)}).hidden==={json.dumps(yes)}")

    def disc(self, title):
        """Dos toques: el primero muestra la portada y el segundo saca el disco."""
        self.b.tap(f'.spine[aria-label^="{title}"]')
        self.b.wait(f"{self.OUT}.startsWith({json.dumps(title)})")
        self.assertTrue(self.b.js("document.querySelector('#rec').hidden"))
        self.b.tap("#peek")
        self.hidden("#rec", False)

    def test_first_tap_shows_the_cover(self):
        self.b.tap('.spine[aria-label^="Marea alta"]')
        self.b.wait("document.querySelector('#peek').classList.contains('show')")
        self.assertEqual(self.b.text("#peek"), "Marea altaLos Faros")
        self.b.tap('.spine[aria-label^="Cortos"]')
        self.b.wait(f"{self.OUT}.startsWith('Cortos')")
        self.assertEqual(self.b.js("document.querySelectorAll('.spine.out').length"), 1)
        self.b.tap("#peek")
        self.hidden("#rec", False)
        self.assertEqual(self.b.text("#rTitle"), "Cortos")
        self.assertFalse(self.b.js("document.querySelector('#peek').classList.contains('show')"))

    def test_tapping_elsewhere_puts_it_back(self):
        self.b.tap('.spine[aria-label^="Marea alta"]')
        self.b.wait(self.OUT)
        p = {"x": 380, "y": 860}  # el hueco del estante
        self.b.cmd("Input.dispatchTouchEvent", type="touchStart", touchPoints=[p])
        self.b.cmd("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        self.b.wait(f"!{self.OUT}&&!document.querySelector('#peek').classList.contains('show')")

    def test_screen_readers_open_at_once(self):
        self.b.js("""document.querySelector('.spine[aria-label^="Marea alta"]').click()""")  # activado sin tocar: detail es 0
        self.hidden("#rec", False)

    def test_shelf_fills_the_screen(self):
        fits = "document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight"
        self.assertTrue(self.b.js(fits))
        tall = "document.querySelector('.spine[data-id]').getBoundingClientRect().height"
        self.assertGreater(self.b.js(tall), 650)
        self.play(); self.now("Uno")
        self.b.tap("#rClose")
        self.assertTrue(self.b.js(fits))
        self.b.wait(f"{tall}<650")  # le deja su lugar a la barra
        self.b.wait("document.querySelector('.spine[data-id]').getBoundingClientRect().bottom<=document.querySelector('#bar').getBoundingClientRect().top")

    def test_the_turning_disc_is_light(self):
        """Es lo que más hace trabajar al teléfono. Gira a 30 pasos por segundo aunque la pantalla dé 120, sin nada alrededor que haya que
        calcular en cada uno; y si la letra lo tapa, no gira."""
        self.play(); self.now("Uno")
        style = lambda sel, p: self.b.js(f"getComputedStyle(document.querySelector('#deck {sel}')).{p}")
        self.assertEqual((style(".disc", "animationTimingFunction"), style(".vinyl", "filter")), ("steps(54)", "none"))
        self.assertEqual(style(".disc", "animationPlayState"), "running")
        self.b.tap("#rLyr")
        self.hidden("#lyr", False)
        covered = self.b.js("""{const d=document.querySelector('#deck .disc').getBoundingClientRect(),l=document.querySelector('#lyr').getBoundingClientRect();
          l.left<=d.left&&l.right>=d.right&&l.top<=d.top}""")
        self.assertEqual(covered, self.screen["width"] < 500)  # acostado, la letra va a un lado
        self.assertEqual(style(".disc", "animationPlayState"), "paused" if covered else "running")
        self.b.tap("#lyClose")
        self.assertEqual(style(".disc", "animationPlayState"), "running")

    def test_menu(self):
        side = "getComputedStyle(document.querySelector('#side')).visibility"
        self.assertEqual(self.b.js(side), "hidden")
        self.b.tap("#sideBtn")
        self.b.wait(f"{side}==='visible'&&document.activeElement.id==='rescan'")
        self.b.key("Escape", vk=27)
        self.b.wait(f"{side}==='hidden'&&document.activeElement.id==='sideBtn'")
        self.b.tap("#sideBtn")
        self.b.tap("#rescan")
        self.b.wait(f"{side}==='hidden'")

    def test_settings(self):
        """El engrane está siempre a la vista, y su pantalla cabe a lo ancho."""
        self.b.tap("#setBtn")
        self.b.wait("document.querySelector('#settings').checkVisibility()&&!document.querySelector('#shelf').checkVisibility()")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#settings *')].filter(e=>e.checkVisibility()&&e.getBoundingClientRect().right>innerWidth).map(e=>e.id||e.tagName)"), [])
        self.assertEqual(self.b.js("""[...document.querySelectorAll('header button,#settings :is(button,label.sw)')].filter(e=>e.checkVisibility())
          .map(e=>[e.id||e.textContent,Math.round(e.getBoundingClientRect().height)]).filter(x=>x[1]<40)"""), [])
        self.b.tap("#setBtn")
        self.b.wait("document.querySelector('#shelf').checkVisibility()")

    def test_sort(self):
        self.assertEqual(self.b.text("#sortBtn"), "Género")
        self.b.tap("#sortBtn"); self.pick("A–Z")
        self.assertEqual(self.b.text("#sortBtn"), "A–Z")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#shelf h3')].map(e=>e.firstChild.data)"), ["C", "M", "R"])
        self.b.tap('#view [data-v="lists"]')
        self.assertEqual(self.b.js("getComputedStyle(document.querySelector('#sortBtn')).display"), "none")

    def test_fingers_fit(self):
        self.play(); self.now("Uno")
        small = """[...document.querySelectorAll(%s)].filter(e=>e.offsetParent).map(e=>[e.id||e.className,Math.round(e.getBoundingClientRect().height)]).filter(x=>x[1]<44)"""
        self.assertEqual(self.b.js(small % json.dumps("#bar button, #rec button, #bar input")), [])
        self.b.tap('#rTracks [data-more="0"]')
        self.assertEqual(self.b.js(small % json.dumps("#menu button")), [])

    def test_lists_are_sorted_with_a_finger(self):
        self.disc("Marea alta")
        self.b.tap("#rAdd"); self.pick("Nueva lista…")
        self.b.wait("!document.querySelector('#ask').hidden")
        self.b.js("document.querySelector('#ask input').value='Ruta'")
        self.b.tap("#askOk")
        self.toast("Lista «Ruta» creada")
        self.b.tap("#rClose")
        self.b.tap('#view [data-v="lists"]')
        self.b.tap(".crate[data-pl]")
        self.assertEqual(self.b.js("document.querySelector('#plHint').innerText"), "Mantén presionada una pista y arrástrala para cambiar el orden.")

    def test_lyrics_and_queue_work_with_fingers(self):
        self.play(); self.now("Uno")
        self.menu(2, "Reproducir después")
        self.toast("Sonará después: «Tres»")
        self.b.tap("#bLyr")
        self.b.tap('.ln[data-t="8"]')
        self.b.wait("(document.querySelector('.ln.on')||{}).textContent==='0:08: Tercera línea'")
        self.b.tap("#lyClose")
        self.b.tap("#bNext"); self.now("Tres")


class Sideways(Phone):
    """Acostado: menos alto que ancho. Nada debe quedar fuera de la pantalla."""
    screen = {"width": 915, "height": 412, "touch": True, "scale": 2}

    def test_shelf_fills_the_screen(self):
        self.assertTrue(self.b.js("document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight"))
        self.play(); self.now("Uno")
        self.b.tap("#rClose")
        self.assertGreater(self.b.js("document.querySelector('.spine[data-id]').getBoundingClientRect().height"), 180)

    def test_first_tap_shows_the_cover(self):
        self.disc("Marea alta")
        self.assertEqual(self.b.text("#rTitle"), "Marea alta")
        self.assertTrue(self.b.js("document.querySelector('.notes').getBoundingClientRect().right<=innerWidth&&document.querySelector('#rSleeve').getBoundingClientRect().bottom<=innerHeight"))

    def test_tapping_elsewhere_puts_it_back(self):
        self.skipTest("igual que en vertical")


del PageBase
if __name__ == "__main__":
    unittest.main()
