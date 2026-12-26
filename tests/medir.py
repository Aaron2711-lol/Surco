"""Mide la página con 1,100 discos inventados en una pantalla de celular y con el procesador frenado:  python -m tests.medir [freno] [carpeta para capturas]

No es una prueba: solo orienta. Un celular de gama media equivale, más o menos, a frenar una PC de 4 a 6 veces, y aquí
no se mide su tarjeta gráfica. La medida que vale es la del teléfono."""
import json, os, sys, threading, time
from http.server import ThreadingHTTPServer
from tests.base import surco
from tests.browser import Browser
from tests import muchos

FPS = """window.medir=(ms,fn)=>new Promise(ok=>{const d=[];let a=performance.now(),end=a+ms;fn&&fn();
 requestAnimationFrame(function f(t){const n=performance.now();d.push(n-a);a=n;n<end?requestAnimationFrame(f):(d.shift(),d.sort((x,y)=>x-y),ok({cuadros:d.length,mediana:+d[d.length>>1].toFixed(1),p95:+d[d.length*.95|0].toFixed(1),peor:+d.at(-1).toFixed(1)}))})})"""


class Fake(surco.H):
    def cover(self, aid):
        b = muchos.cover(aid.split("?")[0])
        self.send_response(200)
        for k, v in (("Content-Type", "image/png"), ("Content-Length", str(len(b))), ("Cache-Control", "max-age=86400")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)


def main(slow=4, shots=None, colors=True, size=(412, 915)):
    surco.LIB.update(version=surco.STATE["version"], json=json.dumps({"version": 1, "albums": muchos.albums(colors=colors)}, ensure_ascii=False).encode())
    surco.STATE["version"] = surco.LIB["version"] = 1
    surco.save_config({**surco.load_config(), "dirs": ["/inventada"]})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = Browser(*size, touch=True, scale=2.625, init=FPS)
    snap = (lambda n: b.shot(os.path.join(shots, n + ".png"))) if shots else (lambda n: None)

    def busy(name, fn):
        """Cuánto trabaja el hilo principal (ms) mientras corre fn."""
        m0 = {m["name"]: m["value"] for m in b.cmd("Performance.getMetrics")["metrics"]}
        r = fn()
        m1 = {m["name"]: m["value"] for m in b.cmd("Performance.getMetrics")["metrics"]}
        d = {es: round((m1[k] - m0[k]) * 1000) for es, k in (("total", "TaskDuration"), ("script", "ScriptDuration"), ("estilo", "RecalcStyleDuration"), ("acomodo", "LayoutDuration"))}
        print(f"{name:<34}{json.dumps(d)}  {json.dumps(r) if r else ''}")

    def scroll(sel, dx=0, dy=0, times=3):
        r = b.js(f"(()=>{{const r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return[r.x+r.width/2,Math.min(innerHeight-120,r.y+r.height/2)]}})()")
        b.js("window.m=medir(2600);0")
        for _ in range(times):
            b.cmd("Input.synthesizeScrollGesture", x=r[0], y=r[1], xDistance=dx, yDistance=dy, speed=2800, gestureSourceType="touch", preventFling=False)
        return b.js("window.m")

    try:
        b.cmd("Performance.enable")
        b.cmd("Emulation.setCPUThrottlingRate", rate=slow)
        print(f"freno {slow}×, {size[0]}×{size[1]}")
        t = time.time()
        busy("abrir (biblioteca y estante)", lambda: b.open(f"http://127.0.0.1:{srv.server_address[1]}/", "document.querySelectorAll('.spine[data-id]').length>1000"))
        print(f"  estante visible a los {time.time() - t:.1f} s; {b.js('document.querySelectorAll(String.fromCharCode(42)).length')} elementos")
        time.sleep(1.5); snap("1-estante")
        busy("deslizar el estante", lambda: scroll("#shelf", dx=-900)); snap("2-estante-deslizado")
        busy("ordenar por artista", lambda: b.js("medir(900,()=>document.querySelector('#sort [data-s=artist]').click())"))
        busy("cambiar a la pila", lambda: b.js("medir(900,()=>document.querySelector('#view [data-v=pile]').click())")); snap("3-pila")
        busy("deslizar la pila", lambda: scroll("#pile", dy=-900))
        b.js("document.querySelector('#view [data-v=shelf]').click()")
        busy("abrir un disco", lambda: b.js("medir(1500,()=>document.querySelectorAll('.spine[data-id]')[40].click())")); snap("4-disco")
        # lo que se mueve solo se mide sin contar cuadros: pedir cuadros obliga a redibujar y el gasto sería del medidor
        b.js("document.querySelector('#deck').classList.add('on')"); time.sleep(1.5)
        busy("disco girando, 3 s", lambda: time.sleep(3))
        b.js("{const r=document.querySelector('#rTracks');r.classList.remove('paused');const l=r.querySelector('li button');l.classList.add('now');l.lastChild.outerHTML='<span class=eq><i></i><i></i><i></i></span>'}"); time.sleep(.5)
        busy("y con la pista marcada, 3 s", lambda: time.sleep(3))
        busy("buscar", lambda: b.js("medir(900,()=>{document.querySelector('#rClose').click();const q=document.querySelector('#q');q.value='norte';q.dispatchEvent(new Event('input'))})"))
        print("memoria JS:", round(b.js("performance.memory.usedJSHeapSize") / 1e6), "MB;  errores:", b.errors)
    finally:
        b.close(); srv.shutdown()


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 4, sys.argv[2] if len(sys.argv) > 2 else None)
