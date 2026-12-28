"""El contrato con la app de Android: música inventada y lo que surco.py entiende de ella.

    python -m tests.contrato CARPETA

Deja en CARPETA los archivos de muestra y «esperado.json». Las pruebas de android/core leen los mismos archivos y deben
llegar a lo mismo, para que las listas y los conteos sirvan en los dos lados. Lo corre Gradle antes de las pruebas."""
import base64, json, os, random, shutil, struct, sys, unicodedata
from tests import alac
from tests.base import surco, sample, KINDS, UNI


# ---------------------------------------------------------------- piezas para armar etiquetas raras a mano
def frame(ver, fid, data):
    if ver == 2:
        return fid + len(data).to_bytes(3, "big") + data
    return fid + (surco.ss_bytes(len(data)) if ver == 4 else struct.pack(">I", len(data))) + b"\0\0" + data


def tag(ver, *frames, flags=0, ext=b"", tail=b""):
    body = ext + b"".join(frame(ver, *f) for f in frames) + b"\0" * 32
    return b"ID3" + bytes([ver, 0, flags]) + surco.ss_bytes(len(body)) + body + tail


def utf16(s, bom=b"\xff\xfe"):
    return bom + s.encode("utf-16-be" if bom == b"\xfe\xff" else "utf-16-le")


def apic(typ, data, enc=0, desc=b"", end=b"\0", mime=b"image/png"):
    return bytes([enc]) + mime + b"\0" + bytes([typ]) + desc + end + data


def sylt(*items, enc=3):
    return bytes([enc]) + b"spa\x02\x01desc\0" + b"".join(t.encode() + b"\0" + struct.pack(">I", ms) for ms, t in items)


def read(p):
    with open(p, "rb") as f:
        return f.read()


def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b)
    return p


PNG = b"\x89PNG\r\n\x1a\n" + b"portada" * 9


def tag_files(d):
    """Un archivo por cada caso que los lectores de etiquetas deben entender."""
    os.makedirs(d)
    for k in KINDS:
        sample(k, d, title=UNI, artist="Á. Prueba", album="Disco", album_artist="Varios", track="3/12", disc="2/2",
               date="2021-05-03", genre="Rock; Pop")
        sample(k, d, name="sin_" + k)
    for k in ("flac", "mp3", "aac_m4a"):
        sample(k, d, name="portada_" + k, cover=True, title="Con portada", LYRICS="[00:01.00]uno\n[00:02.00]dos")
    mp3 = read(os.path.join(d, "sin_mp3_notag.mp3"))
    mp3 = mp3[surco.id3_end(__import__("io").BytesIO(mp3)):]
    flac, wav = read(os.path.join(d, "flac.flac")), read(os.path.join(d, "sin_wav.wav"))

    def ff(name, *args):  # variantes que sample() no hace
        import subprocess
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", *args, "-fflags",
                        "+bitexact", os.path.join(d, name)], check=True)
    ff("mono22.mp3", "-ac", "1", "-ar", "22050", "-c:a", "libmp3lame")
    ff("mono44.mp3", "-ac", "1", "-ar", "44100", "-c:a", "libmp3lame", "-q:a", "6")
    ff("cbr_sin_xing.mp3", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k", "-write_xing", "0", "-id3v2_version", "0")
    ff("alta.flac", "-ac", "2", "-ar", "96000", "-sample_fmt", "s32", "-c:a", "flac", "-metadata", "title=Alta")
    ff("crudo.aac", "-ac", "2", "-c:a", "aac")
    pic = struct.pack(">II", 3, 9) + b"image/png" + struct.pack(">I", 5) + b"ta\xc3\xb1a" + b"\0" * 16 + struct.pack(">I", len(PNG)) + PNG
    ff("portada.ogg", "-c:a", "libvorbis", "-metadata:s:a:0", "METADATA_BLOCK_PICTURE=" + base64.b64encode(pic).decode(),
       "-metadata:s:a:0", "TITLE=Ogg con portada")
    ff("portada.opus", "-c:a", "libopus", "-metadata:s:a:0", "METADATA_BLOCK_PICTURE=" + base64.b64encode(pic * 1).decode(),
       "-metadata:s:a:0", "TITLE=" + "larguísimo " * 9000, "-metadata:s:a:0", "LYRICS=letra simple")

    w = lambda name, b: write(os.path.join(d, name), b)
    w("v22.mp3", tag(2, (b"TT2", b"\0Canci\xf3n"), (b"TP1", b"\1" + utf16("Ñandú")), (b"TAL", b"\0Disco"), (b"TP2", b"\0Banda"),
      (b"TCO", b"\0(17)"), (b"TRK", b"\0" + b"3/12"), (b"TPA", b"\0" + b"2/2"), (b"TYE", b"\0" + b"1999"),
      (b"ULT", b"\0spa\0hola\nadi\xf3s"), (b"PIC", b"\0PNG\3\0" + PNG)) + mp3)
    w("v23.mp3", tag(3, (b"TIT2", b"\1" + utf16("Título 🎵", b"\xfe\xff")), (b"TPE1", b"\1" + "sin marca".encode("utf-16-le")),
      (b"TCON", b"\0" + b"17"), (b"TYER", b"\0" + b"en 1987, creo"), (b"TRCK", b"\0A7"), (b"APIC", apic(0, b"\1\2\3")),
      (b"APIC", apic(3, PNG, 1, utf16("tapa"), b"\0\0", b"image/jpg")), (b"USLT", b"\1spa" + utf16("d") + b"\0\0" + utf16("línea\nlínea")),
      (b"SYLT", sylt((0, "uno"), (1500, "dos"), (3250, "tres"))), flags=0x40, ext=struct.pack(">I", 6) + b"\0" * 6) + mp3)
    w("v24.mp3", tag(4, (b"TIT2", b"\3Uno\0Dos"), (b"TPE1", b"\2" + "Grande".encode("utf-16-be")), (b"TPE2", b"\3  con espacios  "),
      (b"TCON", b"\3(4)Eurodisco"), (b"TDRC", b"\3" + b"2021-05-03"), (b"TIT2", b"\3Repetido"), (b"TPOS", b"\3" + b"0"),
      (b"SYLT", sylt((0, "\nCan"), (300, "ción"), (900, "\notra "), (1200, "línea"))), flags=0x50,
      ext=surco.ss_bytes(6) + b"\1\0", tail=b"3DI" + b"\0" * 7) + mp3)
    w("roto_marco.mp3", tag(3, (b"TIT2", b"\0Bien")).replace(b"\0\0\0\5\0\0\0Bien", b"\0\0\0\5\0\0\0Bien" + b"TPE1\x7f\xff\xff\xff\0\0\0mal") + mp3)
    w("roto_apic.mp3", tag(4, (b"TIT2", b"\3Antes"), (b"APIC", b"\0" + b"x" * 40), (b"TALB", "\3Después".encode())) + mp3)
    w("grande.mp3", tag(4, (b"TIT2", b"\3Grande"), (b"APIC", apic(3, b"\xff\xd8" + b"j" * 300000, mime=b"JPG"))) + mp3)
    w("con_id3.flac", tag(4, (b"TIT2", b"\3Ignorado")) + flac)
    w("con_id3.aac", tag(4, (b"TIT2", b"\3Crudo")) + read(os.path.join(d, "crudo.aac")))
    chunk = lambda cid, b: cid + struct.pack("<I", len(b)) + b + b"\0" * (len(b) & 1)
    w("id3.wav", wav + chunk(b"LIST", b"INFO" + chunk(b"INAM", b"De INFO\0") + chunk(b"IGNR", b"Jazz\0\0")) +
      chunk(b"id3 ", tag(3, (b"TIT2", b"\0De id3"), (b"APIC", apic(3, PNG)))))
    data = lambda typ, b: surco.atom(b"data", struct.pack(">II", typ, 0) + b)
    ilst = b"".join(surco.atom(t, data(*x)) for t, x in (
        (b"\xa9nam", (1, "Ítem".encode())), (b"gnre", (0, struct.pack(">H", 18))), (b"trkn", (0, struct.pack(">4H", 0, 5, 9, 0))),
        (b"disk", (0, struct.pack(">3H", 0, 1, 1))), (b"\xa9day", (1, b"2004-01-01T00:00:00Z")), (b"\xa9lyr", (1, b"letra mp4")), (b"covr", (14, PNG))))
    moov = surco.atom(b"mvhd", b"\1" + b"\0" * 19 + struct.pack(">IQ", 1000, 90500) + b"\0" * 80) + \
        surco.atom(b"udta", surco.atom(b"meta", b"\0" * 4 + surco.atom(b"ilst", ilst)))
    w("itunes.m4a", surco.atom(b"ftyp", b"M4A ") + struct.pack(">I4sQ", 1, b"free", 24) + b"\0" * 8 + surco.atom(b"moov", moov))
    for name in ("flac.flac", "mp3.mp3", "aac_m4a.m4a", "m4a_moov_end.m4a", "ogg.ogg", "opus.opus", "wav_info.wav"):
        b, (stem, ext) = read(os.path.join(d, name)), os.path.splitext(name)
        w("cortado_" + stem + ext, b[:len(b) // 2])
        w("minimo_" + stem + ext, b[:60])
    rnd = random.Random(7)
    for ext in ("flac", "mp3", "m4a", "ogg", "opus", "wav", "aac"):
        w("vacio." + ext, b"")
        w("ruido." + ext, rnd.randbytes(5000))


def loud_files(d):
    """Pistas con su volumen medido (ReplayGain), de cada forma en que se escribe. surco.py no lo usa: lo que dice cada una está en LoudnessTest.kt."""
    os.makedirs(d)
    tags = {f"REPLAYGAIN_{k}": v for k, v in (("TRACK_GAIN", "-9.40 dB"), ("TRACK_PEAK", "0.988553"), ("ALBUM_GAIN", "-8.12 dB"), ("ALBUM_PEAK", "1.050000"))}
    for k in ("flac", "ogg", "opus", "mp3", "mp3_v23"):
        sample(k, d, **tags)
    sample("flac", d, name="nada", title="Nada")
    sample("flac", d, name="raro", REPLAYGAIN_TRACK_GAIN="fuerte", REPLAYGAIN_ALBUM_GAIN="+3,5 dB", REPLAYGAIN_TRACK_PEAK="0.000000", REPLAYGAIN_ALBUM_PEAK="-1")
    sample("flac", d, name="imposible", REPLAYGAIN_TRACK_GAIN="-1200 dB")
    sample("opus", d, name="r128", R128_TRACK_GAIN="-2560", R128_ALBUM_GAIN="256")
    sample("opus", d, name="los_dos", R128_TRACK_GAIN="-2560", REPLAYGAIN_TRACK_GAIN="-1.5 dB")
    w = lambda name, b: write(os.path.join(d, name), b)
    w("minusculas.mp3", tag(3, (b"TXXX", b"\1" + utf16("replaygain_track_gain") + b"\0\0" + utf16("-3.25 dB")), (b"TXXX", b"\0Otra cosa\0-7 dB"),
                            (b"TXXX", b"\0replaygain_track_peak\0" + b"0.5"), (b"TXXX", b"\0sin final")))
    w("v22.mp3", tag(2, (b"TXX", b"\0REPLAYGAIN_ALBUM_GAIN\0-6 dB")))
    data, full = (lambda b: surco.atom(b"data", struct.pack(">II", 1, 0) + b)), (lambda t, b: surco.atom(t, b"\0" * 4 + b))
    free = lambda name, v: surco.atom(b"----", full(b"mean", b"com.apple.iTunes") + full(b"name", name) + data(v))
    ilst = surco.atom(b"\xa9nam", data(b"Con volumen")) + free(b"replaygain_track_gain", b"-9.40 dB") + free(b"replaygain_track_peak", b"0.988553") + \
        free(b"iTunNORM", b" 00000 dB") + free(b"REPLAYGAIN_ALBUM_GAIN", b"-8.12 dB") + free(b"replaygain_album_peak", b"1.05") + surco.atom(b"----", b"")
    w("itunes.m4a", surco.atom(b"ftyp", b"M4A ") + surco.atom(b"moov", surco.atom(b"udta", full(b"meta", surco.atom(b"ilst", ilst)))))


def tags_of(p):
    o = surco.read_tags(p, os.path.getsize(p))
    pic = o.get("pic")
    return {**{k: o.get(k) for k in surco.TAG_FIELDS + ("codec",)}, "duration": round(o.get("duration") or 0, 6),
            **{k: o.get(k) or 0 for k in ("sr", "bits", "ch")}, "pic": pic and [pic["type"], pic["mime"], pic["off"], pic["len"]],
            "lyrics": o.get("_lyrics", []), "sylt": [[x["t"], x["line"]] for x in o.get("_sylt") or []]}


def picture_of(p):
    """La huella de la portada que trae el archivo, o None."""
    pic = surco.read_tags(p, os.path.getsize(p)).get("pic")
    return pic and surco.hid(surco.cover_bytes(("embedded", p, pic["off"], pic["len"], pic["mime"]))[0].decode("latin-1"), 40)


# ---------------------------------------------------------------- una biblioteca completa
def music(root):
    """Carpetas con los casos que cambian cómo se arman los discos."""
    def song(where, name, kind="mp3", cover=False, **t):
        d = os.path.join(root, *where.split("/"))
        os.makedirs(d, exist_ok=True)
        return sample(kind, d, name=name, cover=cover, **t)
    for i, t in enumerate(("Uno", "Dos [Explicit]", "Tres"), 1):
        song("Los Faros/Marea alta", f"{i:02} {t}", "flac", cover=i == 2, title=t, artist="Los Faros", album="Marea alta",
             album_artist="Los Faros", track=str(i), date="2019", genre="Rock")
    for cd in (1, 2):
        for i in (1, 2):
            song(f"Los Faros/Doble (2003)/CD {cd}", f"{i} - Parte {cd}.{i}", title=f"Parte {cd}.{i}", artist="Los Faros", album="Doble")
    for i, a in enumerate(("Ana", "Beto", "Caro", "Dani", "Ana"), 1):
        song("Compilados/Verano", f"{i}", title=f"Tema {i}", artist=a, album="Verano", genre="Pop" if i > 2 else "Cumbia", track=str(i))
    song("Copia/Marea alta", "otra", "flac", title="Uno", artist="Los Faros", album="Marea alta", album_artist="Los Faros", track="1")
    song("Copia/Marea alta", "otra más", "flac", title="Uno", artist="Los Faros", album="Marea alta", album_artist="Los Faros", track="1")
    song("Alguien - Sin etiquetas [1999]", "03. Tercera", "wav")
    song("Alguien - Sin etiquetas [1999]", "Otro - Cuarta", "wav")
    song("Suelta (2010)", "12_Suelta", "mp3_notag")
    song("Straße/ΑΣ ΣΑΣ", "ı İ ß", "ogg", title="ı İ ß ΟΔΟΣ", artist="Straße", album="ΑΣ ΣΑΣ", track="0")
    song("Straße/ΑΣ ΣΑΣ", "largo", "opus", title="Ｆｕｌｌ  ｗｉｄｔｈ ﬁn", artist="Straße", album="ΑΣ ΣΑΣ", LYRICS="[ti:x]\n[00:03.5]b\n[00:01.25][00:09.00]a")
    song("", "En la raíz", "aac_m4a", title="En la raíz")
    faros = os.path.join(root, "Los Faros", "Marea alta")
    write(os.path.join(faros, "01 Uno.LRC"), "\ufeff[offset:500]\n[00:01.00]<00:01.00>una <00:02.00>línea\n[00:04:50]otra\n[00:08.00]\n".encode())
    write(os.path.join(faros, "03 Tres.txt"), "Canción sin tiempos\nni marcas".encode("cp1252"))
    write(os.path.join(root, "Compilados", "Verano", "1.lrc"), "[00:01.00]uno\n[00:02.00]dos".encode("utf-16"))
    write(os.path.join(root, "Compilados", "Verano", "2.lrc"), b"[00:01.00]una sola marca")
    write(os.path.join(root, "Compilados", "Verano", "4.lrc"), "[ar:Dani]\n[ti:Tema 4]\n[Length: 03:20]\n\n[Coro: Dani]\n  con sangría\n[al:Verano] pegada\nfin\n".encode())
    write(os.path.join(root, "Compilados", "Verano", "5.lrc"), b"[ar:Ana]\n[ti:Tema 5]\n")
    write(os.path.join(root, "Compilados", "Verano", "3.txt"), b"  \n ")


def library(root):
    surco.save_config({"dirs": [root]})
    surco.scan()
    for t in list(surco.build_library()["tracks"].values()):
        for _ in range(len(t["title"]) % 4):
            surco.count_play(t["pk"])
    lib = json.loads(surco.build_library()["json"])
    aid = next(a["id"] for a in lib["albums"] if a["title"] == "Verano")
    with surco.DBLOCK:
        surco.CON.execute("INSERT INTO colors VALUES(?,?)", (aid, "#a1b2c3"))
        surco.CON.commit()
    with surco.LIBLOCK:
        surco.LIB["json"] = b""
    lib = surco.build_library()
    rel = lambda p: os.path.relpath(p, root).replace(os.sep, "/")
    return {"json": json.loads(lib["json"]), "files": {i: rel(t["path"]) for i, t in lib["tracks"].items()},
            "covers": {a: [rel(c[1]), c[2], c[3], c[4]] for a, c in lib["covers"].items()},
            "lyrics": {rel(t["path"]): surco.find_lyrics(t) for t in lib["tracks"].values()}}


def lists(root, out):
    """Listas .m3u8 hechas en otros lados, para importarlas."""
    faros = "Los Faros/Marea alta/01 Uno.flac"
    rows = {
        "del DAP.m3u8": ["#EXTM3U", "#PLAYLIST: De viaje ", "#EXTINF:10,Los Faros - Uno", "../musica/" + faros,
                         "D:\\Music\\Compilados\\Verano\\2.mp3", "/otra/copia/Los Faros/Doble (2003)/CD 1/2 - Parte 1.2.flac",
                         "#EXTINF:3,Radio", "http://radio.example/en-vivo", "#EXTINF:-1,Caro - Tema 3", "no/existe.mp3",
                         "carpeta/07 Dani - Tema 4.mp3", "#EXTINF:5,Nadie - Nada", "nada.mp3", "", "# un comentario", "sin rastro.flac"],
        "vacía.m3u": [], "sin título.m3u8": ["file://" + __import__("urllib.parse").parse.quote(os.path.join(root, faros))]}
    for name, r in rows.items():
        write(os.path.join(out, "listas", name), "\r\n".join(r).encode())
    return sorted(rows)


def api(root, out):
    """Órdenes a la API, una tras otra, y lo que contesta surco.py a cada una."""
    import threading, urllib.error, urllib.request
    srv = surco.ThreadingHTTPServer(("127.0.0.1", 0), surco.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def still(x):  # la fecha de creación cambia cada vez, menos la de la que se arma sola: es la última vez que se oyó algo de ella
        if isinstance(x, dict):
            return {k: 0 if k == "created" and not x.get("auto") else still(v) for k, v in x.items()}
        return [still(v) for v in x] if isinstance(x, list) else x

    def call(path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", None if body is None else json.dumps(body).encode(), {"X-Surco": "1"})
        try:
            with urllib.request.urlopen(req) as r:
                return still(json.load(r))
        except urllib.error.HTTPError as e:
            b = e.read()
            return json.loads(b) if b[:1] == b"{" else None
    with surco.DBLOCK:  # la biblioteca de arriba ya tenía reproducciones, y aquí se empieza de cero
        surco.CON.execute("DELETE FROM plays")
        surco.CON.commit()
    P, k = "/api/playlists", ["los faros|marea alta|uno", "x|y|z", "ana|verano|tema 1"]
    top, at = ["varios artistas|verano|tema 3", "los faros|doble|parte 1.1", "los faros|marea alta|tres"], 1_767_200_000
    steps = [(P, {"name": "  Para   la carretera\n", "keys": [k[0], k[0], "", "  ", 5, k[1]]}), (P, {"name": None}), (P, {"keys": "no"}), (P, {"name": "n" * 130}),
             (P + "/1/add", {"keys": [k[1], k[2], k[2]]}), (P + "/1/add", {}), (P + "/1/move", {"from": 0, "to": 2}), (P + "/1/move", {"from": 0, "to": 3}),
             (P + "/1/move", {"from": "0", "to": 1}), (P + "/1/remove", {"positions": [1]}), (P + "/1/remove", {"positions": [0, 9]}), (P + "/1/remove", {}),
             (P + "/1/rename", {"name": "Otra"}), (P + "/1/rename", {}), (P + "/77/rename", {"name": "x"}), (P + "/77/delete", {}), (P + "/2/delete", {}),
             (P + "/star", {"keys": [k[0]], "on": False}), (P + "/star", {"keys": [k[0], k[2]]}), (P + "/star", {"keys": [k[0]], "on": False}), (P, None),
             (P + "/4/add", {"keys": [k[1]]}), (P + "/4/delete", {}), (P, None), (P + "/star", {"keys": [k[1]]}), (P, None), (P + "/1/bailar", {}),
             ("/api/play", {"pk": k[2]}), ("/api/play", {}), (P, None),
             *(("/api/play", {"pk": x, "at": at + s}) for x, s in ((top[2], 30), (top[0], 10), (top[1], 20), (top[0], 5), (k[1], 50), (k[1], 60), (k[1], 70))), (P, None),
             *((f"{P}/0/{what}", b) for what, b in (("rename", {"name": "x"}), ("add", {"keys": [k[0]]}), ("remove", {"positions": [0]}), ("move", {"from": 0, "to": 1}), ("delete", {}))),
             (P, None), ("/api/colors", {"colors": {"aaaaaaaaaaaa": "#010203", "bbbbbbbbbbbb": "rojo"}}), ("/api/colors", {}),
             ("/api/ping", None), ("/api/nada", None), ("/api/nada", {}), ("/api/lyrics/0", None)]
    talk = [[p, b, call(p, b)] for p, b in steps]
    imported = {n: call(P + "/import", {"path": os.path.join(out, "listas", n)}) for n in lists(root, out)}
    for r in imported.values():
        del r["playlist"]["id"]
    pid = call(P, {"name": "Para exportar", "keys": ["los faros|marea alta|tres", "nadie|nada|nunca", k[2]]})["playlist"]["id"]
    call(P + "/star", {"keys": []})
    text = surco.read_text(call(f"{P}/{pid}/export", {})["path"])
    off = {p: call(p) for p in ("/api/update", "/api/releases", "/api/lyricsnet", "/api/meta", "/api/subsonic", "/api/status")}
    srv.shutdown()
    return {"talk": talk, "import": imported, "export": text.replace(root, "RAIZ"), "off": off}


def texts():
    """Claves y nombres: deben salir letra por letra iguales, porque de ellos salen los identificadores."""
    s = ["", " x ", "Canción  [Explicit]", "Song (Clean) ", "Obra (Explícita)", "Straße", "ΑΣ ΣΑΣ", "İstanbul ılık", "ﬁn Ⅳ ½ ２", "a\u00a0b\u3000c\u2003d",
         "a\tb\nc\x1fd\x85e", "ǅ ŉ ΐ ẞ Å K Ω", "ᏣᎳᎩ ꭰ", UNI, "e\u0301 = é", "[Explicit]", "x (explicit) y"]
    fold = {}
    for c in range(0x21, 0x20000):  # cada letra que cambia al comparar
        if not 0xD800 <= c < 0xE000 and unicodedata.category(chr(c)) != "Cn" and surco.nkey(chr(c)) != chr(c):
            fold[c] = surco.nkey(chr(c))
    genres = ["(17)", "17", "(17)Rock duro", "(999)", "999", "Rock;Pop", "Rock , Pop", "Rock / Pop", "R/B", "Drum & Bass", " ; x", "(x)", "()"]
    names = ["", "  ", "a/b:c*?", "...", "x" * 200, "«Mix» 2024", ". punto .", "a\x01b", "CON|x"]
    return {"nkey": [[x, surco.nkey(x)] for x in s], "fold": fold, "lower": [[x, x.lower()] for x in s],
            "genre": [[g, surco.norm_genre(g)] for g in genres], "safe": [[n, surco.safe_name(n)] for n in names]}


def main(out):
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    tag_files(os.path.join(out, "etiquetas"))
    loud_files(os.path.join(out, "volumen"))
    alac.make(os.path.join(out, "alac"))
    music(os.path.join(out, "musica"))
    files = {n: os.path.join(out, "etiquetas", n) for n in sorted(os.listdir(os.path.join(out, "etiquetas"))) if os.path.splitext(n)[1] in surco.AUDIO_EXT}
    want = {"tags": {n: tags_of(p) for n, p in files.items()}, "pictures": {n: picture_of(p) for n, p in files.items()},
            "library": library(os.path.join(out, "musica")), "api": api(os.path.join(out, "musica"), out), "text": texts()}
    with open(os.path.join(out, "esperado.json"), "w", encoding="utf-8") as f:
        json.dump(want, f, ensure_ascii=False, indent=1)
    print(f"{len(want['tags'])} archivos sueltos, {len(want['library']['files'])} pistas en {len(want['library']['json']['albums'])} discos")


if __name__ == "__main__":
    main(sys.argv[1])
