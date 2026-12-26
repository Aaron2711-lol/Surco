"""Una biblioteca inventada y grande, para medir la página sin usar la música de nadie. Siempre sale igual."""
import colorsys, json, random, struct, sys, zlib

A = "Norte Lluvia Faro Vidrio Marea Polvo Ceniza Jardín Eco Invierno Neón Raíz Cobre Tregua Niebla Puerto Delta Sal Órbita Papel".split()
B = "Lento Azul Perdido Eléctrico Mudo Lejano Roto Dorado Interior Salvaje Mínimo Ausente Doble Oculto Blando Nocturno".split()
C = "de Medianoche|en Llamas|sin Nombre|del Sur|a Dos Voces|para Nadie|bajo Cero|en Reversa|(Edición de Aniversario)|vol. 2".split("|")
GENRES = ["Rock"] * 9 + ["Electrónica"] * 6 + ["Pop"] * 6 + ["Hip-Hop"] * 4 + ["Jazz"] * 3 + ["Clásica", "Folk", "Metal", "Ambient", "Bolero", "Sin clasificar"]
FMT = [("FLAC", 44100, 16, 0)] * 6 + [("FLAC", 96000, 24, 0)] * 3 + [("MP3", 44100, 0, 320), ("AAC", 44100, 0, 256)]


def albums(n=1100, seed=7, colors=True):
    r = random.Random(seed)
    artists = [f"{r.choice(['Los ', 'La ', '', '', ''])}{r.choice(A)} {r.choice(B)}" for _ in range(max(1, n // 4))]
    out = []
    for i in range(n):
        artist, title = r.choice(artists), f"{r.choice(A)} {r.choice(B)}" + (f" {r.choice(C)}" if r.random() < .45 else "")
        codec, sr, bits, kbps = r.choice(FMT)
        tr = []
        for k in range(r.choice([1, 4, 8, 9, 10, 10, 11, 12, 12, 13, 14, 16, 22])):
            t = f"{r.choice(A)} {r.choice(B)}"
            tr.append({"id": f"{i:08x}{k:08x}", "title": t, "artist": artist, "track": k + 1, "disc": 0,
                       "duration": round(r.uniform(95, 420), 2), "codec": codec, "sr": sr, "bits": bits, "kbps": kbps,
                       "pk": f"{artist}|{title}|{t}".lower(), "plays": int(r.paretovariate(1.2)) - 1 if r.random() < .3 else 0})
        rgb = colorsys.hls_to_rgb(r.random(), r.uniform(.2, .65), r.uniform(.1, .7))
        out.append({"id": f"{i:012x}", "title": title, "artist": artist, "genre": r.choice(GENRES), "year": str(r.randint(1965, 2026)),
                    "cover": r.random() < .96, "color": "#%02x%02x%02x" % tuple(int(v * 255) for v in rgb) if colors else None, "tracks": tr})
    return out


def cover(aid, size=500):
    """Un PNG de franjas de color, distinto para cada disco."""
    r = random.Random(aid)
    bands = [bytes(r.randrange(256) for _ in range(3)) * size for _ in range(10)]
    raw = b"".join(b"\0" + bands[y * 10 // size] for y in range(size))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


if __name__ == "__main__":  # python -m tests.muchos > biblioteca.json
    json.dump({"version": 1, "albums": albums()}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
