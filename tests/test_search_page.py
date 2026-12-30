"""El buscador de canciones y «Qué cambió», en la página."""
import json, unittest
from tests.base import surco
from tests.browser import CHROME
from tests.test_page import PageBase


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Search(PageBase):
    def find(self, text):
        self.b.js(f"{{const q=document.querySelector('#q');q.value={json.dumps(text)};q.dispatchEvent(new Event('input'))}}")
        self.b.js("new Promise(r=>setTimeout(r,200))")  # espera a que se deje de escribir
        return self.b.js("[...document.querySelectorAll('#hits .plt span')].map(e=>e.textContent)")

    def test_songs(self):
        self.assertEqual(self.find("tres"), ["Tres"])
        self.assertEqual(self.find("TRÉS faros"), ["Tres"])  # sin acentos, y con el artista
        self.assertEqual(self.find("los faros"), [])         # solo el artista: para eso están sus discos
        self.assertEqual(self.b.js("document.querySelectorAll('.spine[data-id]').length"), 1)
        self.assertTrue(self.b.js("document.querySelector('#hits').hidden"))
        self.assertEqual(self.find("u"), [])                 # una letra daría media biblioteca
        self.find("tres")
        self.b.tap("#hits .plt")
        self.now("Tres")
        self.b.wait("document.querySelector('#hits li').classList.contains('now')")
        self.assertEqual(self.b.js("getComputedStyle(document.querySelector('#rec')).display"), "none")

    def test_the_menu_of_a_song(self):
        self.find("dos")
        self.b.tap("#hits .more")
        self.b.wait("[...document.querySelectorAll('[role=menuitem]')].some(e=>e.textContent==='Reproducir después')")

    def test_only_with_the_records(self):
        self.find("tres")
        self.b.tap('#view [data-v="lists"]')
        self.assertEqual(self.b.js("document.querySelector('#hits').offsetHeight"), 0)
        self.b.tap('#view [data-v="pile"]')
        self.assertGreater(self.b.js("document.querySelector('#hits').offsetHeight"), 40)


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Changes(PageBase):
    def test_this_version_is_there(self):
        self.assertEqual(self.b.js("document.querySelector('#changes h4').textContent"), surco.VERSION)

    def test_it_is_said_once(self):
        toast = "document.querySelector('#toast.show')?.textContent||''"
        self.b.wait("localStorage.getItem('surco.ver')")
        self.assertNotIn("actualizó", self.b.js(toast))  # la primera vez no hay de dónde venir
        self.b.js("localStorage.setItem('surco.ver','1.0.0')")
        self.load()
        self.b.wait(toast + f"==='Surco se actualizó a la {surco.VERSION}.Ver qué cambió'")
        self.b.tap("#toast button")
        self.b.wait("document.querySelector('#changes').open&&document.querySelector('#changes ul').offsetHeight>0")
        self.load()
        self.b.wait("document.querySelector('#ver').textContent")
        self.assertNotIn("actualizó", self.b.js(toast))


if __name__ == "__main__":
    unittest.main()
