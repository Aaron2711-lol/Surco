"""Las sugerencias en la página de escritorio: escuchar, agregar, descartar, deshacer y decir a qué lista va un artista."""
import os, tempfile, threading, unittest
from unittest import mock
from http.server import ThreadingHTTPServer
from tests.base import surco, sample
from tests.browser import CHROME, Browser
from tests.test_meta import library

ROCK, RAP = ("Los Faros", "Marea Alta"), ("Mc Uno", "Tinta")


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Suggest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        for a, g, n in [(a, "Rock", 7) for a in ROCK] + [(a, "Rap", 7) for a in RAP] + [("Nadie", "Metal", 4)]:
            os.mkdir(os.path.join(cls.d, a))
            for i in range(n):
                sample("mp3", os.path.join(cls.d, a), name=f"{i}", title=f"{a} {i}", album="Disco", artist=a, track=str(i + 1), genre=g, date="2001", cover=i == 0)
        library(cls.d)
        with surco.DBLOCK:  # tonos de un segundo que dicen durar como una canción
            surco.CON.execute("UPDATE tracks SET duration=200")
            surco.CON.commit()
        surco.lib_stale()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.b = Browser()

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        with surco.DBLOCK:
            for t in ("plays", "playlists", "playlist_items", "stars", "sug_no", "sug_artist"):
                surco.CON.execute(f"DELETE FROM {t}")
            surco.CON.commit()
        surco.lib_stale()
        self.key = {t["title"]: t["pk"] for t in surco.build_library()["tracks"].values()}
        self.assertEqual(len(self.key), 32)
        self.rock, self.rap = (surco.pl_create(n, [self.key[f"{a} {i}"] for i in range(5) for a in A])["id"] for n, A in (("Rock", ROCK), ("Rap", RAP)))
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.b.cmd("Storage.clearDataForOrigin", origin=self.base, storageTypes="local_storage")
        self.b.errors.clear()
        self.b.open(self.base + "/", "document.querySelectorAll('.spine[data-id]').length===5")
        self.b.tap('#view [data-v="lists"]')
        self.b.wait(f"document.querySelector('[data-sugn=\"{self.rock}\"]')?.textContent==='4 sugerencias'")

    def tearDown(self):
        self.assertEqual(self.b.errors, [])

    def open(self, pid=None):
        self.b.tap(f'.crate[data-pl="{pid or self.rock}"]')
        self.b.wait("!!document.querySelector('#sug')")

    def items(self, pid=None):
        with surco.DBLOCK:
            return surco.pl_get(pid or self.rock)["items"]

    def rows(self):
        return self.b.js("[...document.querySelectorAll('#sug li b')].map(e=>e.textContent)")

    def said(self, text):
        self.b.wait(f"document.querySelector('#sug .done span')?.textContent.includes('{text}')")

    def test_late_suggestions_wait_for_the_hand(self):
        """Llegan un momento después que la lista. Si redibujan a media pulsación o a medio arrastre, el gesto se pierde."""
        real, go = surco.sug_get, threading.Event()
        self.addCleanup(go.set)

        def late(*a):
            go.wait(8)
            return real(*a)
        with mock.patch.object(surco, "sug_get", late), mock.patch.object(surco, "sug_all", dict):
            pid = self.rock
            self.b.open(self.base + "/", ready="document.querySelectorAll('.spine[data-id]').length>0")
            self.b.js("document.querySelector('#view [data-v=lists]').click()")
            for start, end in (("new PointerEvent('pointerdown',{bubbles:true})", "new PointerEvent('pointerup',{bubbles:true})"),
                               ("new DragEvent('dragstart',{bubbles:true,dataTransfer:new DataTransfer()})", "new DragEvent('dragend',{bubbles:true})")):
                go.clear()
                self.b.wait(f"!!document.querySelector('.crate[data-pl=\"{pid}\"]')")
                self.b.wait(f"document.querySelector('[data-sugn=\"{pid}\"]').textContent===''")  # ya sin las de la vuelta anterior, que se enseñan al instante
                self.b.js(f"document.querySelector('.crate[data-pl=\"{pid}\"]').click();window.row=document.querySelector('#pli li');row.dispatchEvent({start})")
                go.set()
                self.b.wait("performance.getEntriesByType('resource').some(e=>e.name.includes('/api/suggest/')&&e.responseEnd>0)")
                self.assertTrue(self.b.js("new Promise(r=>setTimeout(()=>r(row.isConnected),400))"))
                self.assertFalse(self.b.js("!!document.querySelector('#sug')"))
                self.b.js(f"row.dispatchEvent({end})")
                self.b.wait("!!document.querySelector('#sug')")  # al soltar, salen
                self.b.js("performance.clearResourceTimings();document.querySelector('[data-back]').click()")
        self.assertEqual(self.b.errors, [])

    def test_add_and_undo(self):
        before = self.items()
        self.open()
        first = self.rows()[0]
        self.assertEqual(sorted(self.rows()), ["Los Faros 5", "Los Faros 6", "Marea Alta 5", "Marea Alta 6"])
        self.assertIn("Ya hay 5 de", self.b.text("#sug li"))
        self.b.tap('[data-sug="yes"][data-i="0"]')
        self.said(f"«{first}» quedó en el lugar")
        self.assertEqual([k for k in self.items() if k != self.key[first]], before)
        self.assertIn(first, self.b.text("#pli .neu"))
        self.assertEqual(self.b.js("document.activeElement.dataset.sug"), "yes")
        self.assertEqual(len(self.rows()), 3)
        self.b.tap('[data-sug="undo"]')
        self.b.wait("document.querySelectorAll('#sug li').length===4")
        self.assertEqual(self.items(), before)
        self.assertEqual(self.b.js("document.querySelectorAll('#pli .neu').length"), 0)

    def test_add_all(self):
        self.open()
        self.b.tap('[data-sug="all"]')
        self.said("4 pistas agregadas.")
        self.assertEqual(len(self.items()), 14)
        self.assertIn("Por ahora no hay sugerencias", self.b.text("#sug"))
        self.b.tap("[data-back]")
        self.b.wait(f"document.querySelector('[data-sugn=\"{self.rock}\"]')?.textContent===''")

    def test_discard_and_undo(self):
        self.open()
        first = self.rows()[0]
        self.b.tap('[data-sug="no"][data-i="0"]')
        self.said(f"«{first}» no se volverá a sugerir.")
        self.assertNotIn(first, self.rows())
        self.assertEqual(len(self.items()), 10)
        self.b.tap('[data-sug="undo"]')
        self.b.wait("document.querySelectorAll('#sug li').length===4")
        self.assertIn(first, self.rows())

    def test_listen(self):
        self.open()
        first = self.rows()[0]
        self.b.tap('[data-sug="play"][data-i="0"]')
        self.b.wait(f"document.querySelector('#bTitle').textContent==='{first}'")
        self.assertEqual(len(self.items()), 10)

    def test_new_artist_to_a_new_list(self):
        self.open()
        self.assertIn("¿A qué lista va Nadie?", self.b.text(".askb"))
        self.b.tap('[data-sug="fresh"]')
        self.b.wait("!document.querySelector('#ask').hidden")
        self.assertEqual(self.b.js("document.querySelector('#askV').value"), "Metal")
        self.b.tap("#askOk")
        self.said("Nadie va en «Metal».")
        self.assertFalse(self.b.js("!!document.querySelector('.askb')"))
        self.b.tap("[data-back]")
        self.b.wait("[...document.querySelectorAll('[data-sugn]')].filter(e=>e.textContent==='4 sugerencias').length===3")
        pid = max(int(k) for k in surco.sug_all())
        self.open(pid)
        self.assertIn("Dijiste que Nadie va aquí.", self.b.text("#sug li"))
        self.b.tap('[data-sug="all"]')
        self.said("4 pistas agregadas.")
        self.assertEqual(len(self.items(pid)), 4)

    def test_answer_undone(self):
        self.open()
        self.b.tap(f'[data-to="{self.rap}"]')
        self.said("Nadie va en «Rap».")
        self.b.tap('[data-sug="undo"]')
        self.b.wait("!!document.querySelector('.askb')")
        self.b.tap('[data-to="0"]')
        self.said("No se sugerirá nada de Nadie.")

    def test_opens_even_if_covers_are_slow(self):
        """Con la música en la nube, las portadas ocupan todas las conexiones del navegador: el panel no las espera."""
        free = threading.Event()
        self.addCleanup(free.set)
        with mock.patch.object(surco, "sug_get", side_effect=lambda *a: free.wait(20) and None):
            self.open()
            self.assertEqual(len(self.rows()), 4)
            free.set()

    def test_covers_do_not_hold_the_buttons(self):
        """Las portadas de las listas se piden a «localhost»: otra fila de conexiones, la misma computadora, y la página las deja pasar."""
        self.open()
        url = self.b.js("document.querySelector('#pli .mc').style.backgroundImage.slice(5,-2)")
        self.assertTrue(url.startswith(self.base.replace("127.0.0.1", "localhost") + "/cover/"), url)
        self.assertEqual(self.b.js("new Promise(r=>{const i=new Image;i.onload=()=>r(i.naturalWidth);i.onerror=()=>r('no');i.src=%r})" % url), 16)

    def test_hide(self):
        self.open()
        self.b.tap('[data-sug="toggle"]')
        self.assertFalse(self.b.js("!!document.querySelector('#sug')"))
        self.b.tap("[data-back]")
        self.b.tap(f'.crate[data-pl="{self.rap}"]')
        self.b.wait("document.querySelector('[data-sug=\"toggle\"]')?.textContent==='Ver sugerencias'")
        self.assertFalse(self.b.js("!!document.querySelector('#sug')"))
        self.b.tap('[data-sug="toggle"]')
        self.b.wait("!!document.querySelector('#sug')")
