"""Música inventada para probar el decodificador ALAC de la app.

De cada muestra hay dos archivos: NOMBRE.pcm, lo que se tiene que oír, y NOMBRE.alac, los paquetes: la configuración (24 bytes) y, por cada
uno, 4 bytes con su tamaño y el paquete. ffmpeg hace casi todas al momento (ver make). Las de tests/alac/ las hizo una vez el codificador de
Apple (ALACEncoder), con paquetes de 256 cuadros, porque ffmpeg no escribe ni 20 ni 32 bits; la que dice «modo1», con su variable mode en 1."""
import json, os, random, shutil, subprocess, sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "alac")
PART = 256
LAYOUTS = {3: "3.0", 4: "4.0", 5: "5.0", 6: "5.1", 7: "6.1(back)", 8: "7.1(wide)"}
# ALAC guarda primero el canal del centro. En qué lugar va cada uno en el orden de siempre: izquierdo, derecho, centro, graves…
PLACES = {3: (2, 0, 1), 4: (2, 0, 1, 3), 5: (2, 0, 1, 3, 4), 6: (2, 0, 1, 4, 5, 3), 7: (2, 0, 1, 4, 5, 6, 3), 8: (2, 6, 7, 0, 1, 4, 5, 3)}


def read(p):
    with open(p, "rb") as f:
        return f.read()


def width(bits):
    return (bits + 7) // 8


def signal(bits, channels, frames, part):
    """De todo un poco, en pedazos de part cuadros: algo como música, silencio con un clic, ruido a todo volumen, los dos extremos, y algo que
    casi no cambia. Los de 20 bits van en 3 bytes, hacia arriba."""
    rnd, top, out = random.Random(bits * 10 + channels), 1 << bits - 1, bytearray()
    for i in range(frames):
        for c in range(channels):
            t = i * (c + 3) & 255
            v = ((min(t, 256 - t) - 64 << bits - 8) + rnd.getrandbits(max(4, bits - 13)), int(i % 200 == 7), rnd.getrandbits(bits) - top,
                 top - 1 if i // (9 + c) % 2 else -top, (i >> 5) - 300 + c)[i // part % 5]
            out += (v << 4 if bits == 20 else v).to_bytes(width(bits), "little", signed=True)
    return bytes(out)


def packets(path):
    """Los paquetes de un .m4a de ffmpeg."""
    b = read(path)
    at = b.index(b"alac", b.index(b"alac") + 4) + 8
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "packet=pos,size", "-of", "json", path], capture_output=True, check=True)
    found = [(int(p["pos"]), int(p["size"])) for p in json.loads(r.stdout)["packets"]]
    return b[at:at + 24] + b"".join(size.to_bytes(4, "big") + b[pos:pos + size] for pos, size in found)


def make(d):
    """Todas las muestras, en la carpeta d."""
    os.makedirs(d)

    def put(name, pcm, alac):
        for ext, b in ((".pcm", pcm), (".alac", alac)):
            with open(os.path.join(d, name + ext), "wb") as f:
                f.write(b)
    for bits, channels, order in [(16, 1, 6), (16, 2, 6), (16, 6, 6), (24, 1, 6), (24, 2, 6), (16, 2, 30), (24, 2, 30)] + [(24, c, 6) for c in LAYOUTS]:
        pcm = signal(bits, channels, 4096 * 5 + 1000, 4096)
        p = os.path.join(d, "x.m4a")
        layout = ["-ch_layout", LAYOUTS[channels]] if channels > 2 else ["-ac", str(channels)]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", f"s{bits}le", "-ar", "48000", *layout, "-i", "pipe:0", "-c:a", "alac", "-max_prediction_order", str(order),
                        "-movflags", "+faststart", "-fflags", "+bitexact", p], input=pcm, check=True)
        put(f"ffmpeg {bits} {channels} {order}", pcm, packets(p))
        os.remove(p)
    for name in sorted(os.listdir(HERE)):
        bits, channels = map(int, name.split(".")[0].split()[1:3])
        put(name[:-5], signal(bits, channels, PART * 5 + 50, PART), read(os.path.join(HERE, name)))


def by_apple(programs):
    """Rehace las de tests/alac/. programs: carpeta con «mio» y «mio1» (mode en 1), que reciben el PCM y escriben los paquetes con ALACEncoder."""
    shutil.rmtree(HERE, ignore_errors=True)
    os.makedirs(HERE)
    for bits, channels, mode in [(b, c, 0) for b in (16, 20, 24, 32) for c in (1, 2)] + [(20, 6, 0), (32, 6, 0), (16, 8, 0), (16, 2, 1), (24, 2, 1)]:
        pcm, w = signal(bits, channels, PART * 5 + 50, PART), width(bits)
        if channels > 2:
            pcm = b"".join(pcm[f + p * w:f + p * w + w] for f in range(0, len(pcm), w * channels) for p in PLACES[channels])
        r = subprocess.run([os.path.join(programs, "mio1" if mode else "mio"), str(bits), str(channels), "44100", str(PART)], input=pcm, capture_output=True, check=True)
        with open(os.path.join(HERE, f"apple {bits} {channels}{' modo1' if mode else ''}.alac"), "wb") as f:
            f.write(r.stdout)


if __name__ == "__main__":
    by_apple(sys.argv[1])
