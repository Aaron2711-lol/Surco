"""La forma de la canción en la barra de avance y las agujas del tocadiscos: solo en la computadora."""
import os, subprocess, time, unittest
from unittest import mock
from tests import test_page
from tests.base import surco
from tests.test_page import PageBase

demo = test_page.demo
# la altura de la barra (0 a 1) en un punto de la canción
HIGH = """(at=>{const p=getComputedStyle(document.querySelector('#bWave')).clipPath.match(/[\\d.]+% [\\d.]+%/g).map(x=>x.split(' ').map(parseFloat));
 const top=p.slice(0,p.length/2),q=top.reduce((a,b)=>Math.abs(b[0]-at)<Math.abs(a[0]-at)?b:a);return 1-q[1]/50})"""
# qué tan arriba está cada aguja: 0 en reposo, 1 hasta el tope
NEEDLES = "[...document.querySelectorAll('#vu .needle')].map(n=>(parseFloat(n.style.transform.slice(7))+45)/90)"
WAVE = "document.querySelector('.trk').classList.contains('on')"


def uneven(d):
    """La primera canción: seis segundos quedito y seis fuerte, solo del lado izquierdo."""
    demo(d)
    p = os.path.join(d, "marea", "01 Uno.flac")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", p, "-f", "lavfi", "-i",
                    "aevalsrc='if(lt(t,6),0.03,0.5)*sin(880*t)|0':s=44100:d=12", "-map", "1:a", "-map_metadata", "0", "-c:a", "flac", p + ".flac"], check=True)
    os.replace(p + ".flac", p)


class Meters(PageBase):
    @classmethod
    def setUpClass(cls):
        with mock.patch.object(test_page, "demo", uneven):
            super().setUpClass()

    def test_the_bar_has_the_shape_of_the_song(self):
        self.play()
        self.b.wait(WAVE)
        self.assertLess(self.b.js(HIGH + "(25)"), .25)
        self.assertGreater(self.b.js(HIGH + "(75)"), .8)

    def test_the_bar_still_seeks(self):
        self.play()
        self.b.wait(WAVE)
        x, y = self.b.js("(r=>[r.x+7+(r.width-14)*.75,r.y+r.height/2])(document.querySelector('#bSeek').getBoundingClientRect())")
        for t in ("mousePressed", "mouseReleased"):
            self.b.cmd("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)
        self.b.wait("document.querySelector('#bCur').textContent==='0:09'")
        self.assertGreater(self.b.js("parseFloat(document.querySelector('#bWave').style.getPropertyValue('--p'))"), 70)

    def test_each_song_has_its_own(self):
        self.play()
        self.b.wait(WAVE)
        self.b.tap("#bNext")
        self.now("Dos")
        self.b.wait(WAVE + "&&" + HIGH + "(25)>.8")

    def reads(self):
        """Cuántas veces se leyó una canción aparte de la que suena."""
        return self.b.js("performance.getEntriesByType('resource').filter(e=>e.name.includes('/audio/')&&e.initiatorType==='fetch').length")

    def test_the_shape_is_kept(self):
        """La música puede estar en la red: cada canción se lee aparte una sola vez."""
        for f in surco.CACHE.glob("forma-*"):
            f.unlink()
        self.play()
        self.b.wait(WAVE)
        self.assertEqual(self.reads(), 1)
        end = time.time() + 5
        while not list(surco.CACHE.glob("forma-*.bin")) and time.time() < end:
            time.sleep(.05)
        self.load()
        self.play()
        self.b.wait(WAVE)
        self.assertEqual(self.reads(), 0)
        self.assertLess(self.b.js(HIGH + "(25)"), .25)
        self.assertGreater(self.b.js(HIGH + "(75)"), .8)

    def test_a_changed_file_is_read_again(self):
        t = next(t for t in surco.build_library()["tracks"].values() if t["title"] == "Tres")
        self.assertTrue(surco.shape_save(t, b"\1\2" * 50))
        self.assertEqual(surco.shape_load(t), b"\1\2" * 50)
        self.assertIsNone(surco.shape_load({**t, "mtime": time.time() + 60}))
        for bad in (b"", b"123", b"12" * surco.SHAPE_BYTES):
            self.assertFalse(surco.shape_save(t, bad))

    def test_needles_follow_each_side(self):
        self.play()
        self.b.wait(WAVE)
        self.b.js("(s=>{s.value=700;for(const e of['input','change'])s.dispatchEvent(new Event(e))})(document.querySelector('#bSeek'))")
        self.b.wait(f"{NEEDLES}[0]>.6")
        self.assertLess(self.b.js(NEEDLES)[1], .02)
        self.b.tap("#bPlay")
        self.b.wait(f"{NEEDLES}[0]===0")

    def test_needles_rest_when_nobody_sees_them(self):
        self.play()
        self.b.wait(WAVE)
        self.b.js("window.raf=requestAnimationFrame;window.frames=0;requestAnimationFrame=f=>raf(t=>{frames++;f(t)})")
        self.b.wait("frames>5")
        self.b.tap("#rClose")
        self.b.wait("document.querySelector('#rec').hidden")
        self.b.js("new Promise(r=>setTimeout(r,300))")
        n = self.b.js("frames")
        self.b.js("new Promise(r=>setTimeout(r,400))")
        self.assertEqual(self.b.js("frames"), n)

    def test_needles_can_be_turned_off(self):
        shown = "document.querySelector('#vu').offsetWidth>0"
        self.disc("Marea alta")
        self.assertTrue(self.b.js(shown))
        self.b.tap("#rClose")
        self.b.tap("#setBtn")
        self.b.tap("label:has(#vuOn)")
        self.load()
        self.disc("Marea alta")
        self.assertFalse(self.b.js(shown))

    def test_needles_respect_less_motion(self):
        self.b.cmd("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        try:
            self.disc("Marea alta")
            self.assertEqual(self.b.js("document.querySelector('#vu').offsetWidth"), 0)
        finally:
            self.b.cmd("Emulation.setEmulatedMedia", features=[])

    def test_a_small_window_keeps_the_disc_whole(self):
        for w, h in ((1280, 820), (1280, 640), (1000, 600), (900, 700), (700, 900)):
            self.b.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
            try:
                self.load()
                self.play()
                self.b.wait(WAVE)
                self.assertTrue(self.b.js("""(()=>{const r=s=>document.querySelector(s).getBoundingClientRect(),d=r('#deck'),v=r('#vu'),b=r('#bar');
                  return d.top>=0&&(!v.width||v.top>=d.bottom&&v.bottom<=b.top)})()"""), (w, h))
            finally:
                self.b.cmd("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)


class Long(PageBase):
    """Una canción larguísima no se abre entera en la memoria: se queda la barra de siempre."""
    init = """{const f=fetch;window.fetch=async(u,o)=>{const r=await f(u,o);if(u!=='/api/library')return r;
      return new Response((await r.text()).replace(/"duration": ?12[.\\d]*/g,'"duration":7200'))}}"""

    def test_long_songs_keep_the_plain_bar(self):
        self.play()
        self.now("Uno")
        self.b.wait("document.querySelector('#bCur').textContent>='0:01'")
        self.assertFalse(self.b.js(WAVE))
        self.assertEqual(self.b.js("performance.getEntriesByType('resource').filter(e=>e.name.includes('/audio/')&&e.initiatorType==='fetch').length"), 0)


if __name__ == "__main__":
    unittest.main()
