#!/usr/bin/env python3
"""Surco: reproductor local con forma de caja de discos. Funciona sin internet.

Indexa tu biblioteca una sola vez (caché SQLite, escaneos posteriores solo
revisan cambios), sirve la interfaz en http://127.0.0.1:8642 y la abre en una
ventana propia. Solo usa la biblioteca estándar de Python 3.9+.
Solo se conecta a internet si activas un complemento: «Actualizaciones»
(GitHub), «Lanzamientos nuevos» (MusicBrainz y Deezer), «Letras de internet»
(LRCLIB) o la comparación con MusicBrainz de «Revisar metadatos».
ffmpeg es opcional: si está instalado, los discos ALAC se convierten a FLAC
(sin pérdida) para que suenen en Chromium.
"""
import argparse, base64, calendar, csv, functools, hashlib, hmac, io, ipaddress, json, mimetypes, os, platform, random, re, secrets, select, shutil, signal, socket, socketserver, sqlite3, ssl
import math, struct, subprocess, sys, threading, time, unicodedata, uuid, webbrowser, zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlparse
from xml.etree import ElementTree
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

VERSION = "1.8.0"
FROZEN = getattr(sys, "frozen", False)  # ejecutable de un solo archivo (PyInstaller)
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) if FROZEN else Path(__file__).resolve().parent
WEB = APP_DIR / "web"


# ---------------------------------------------------------------- idioma
# El código y la página están en español. Si el sistema está en otro idioma, todo sale en inglés: web/en.json trae cada texto, con
# el español como clave y {0}, {1}… donde va un dato. La app de Android usa el mismo archivo.
def in_spanish():
    lang = next(filter(None, map(os.environ.get, ("LANGUAGE", "LC_ALL", "LC_MESSAGES"))), "")
    if not lang:
        lang = os.environ.get("LANG", "")
        if platform.system() == "Windows":
            import ctypes
            lang = "es" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x0A else ""  # los 10 bits bajos: el idioma sin el país
        elif platform.system() == "Darwin":  # abierta desde Finder, una app no recibe LANG
            said = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True).stdout
            lang = (re.findall(r"[A-Za-z][\w-]*", said) or [lang])[0]
    return bool(re.match(r"es(?![a-z])", lang, re.I))


EN = {} if in_spanish() else json.loads((WEB / "en.json").read_text(encoding="utf-8"))


def tr(es, *data):
    s = EN.get(es, es)
    return s.format(*data) if data else s


# Los nombres que Surco inventa cuando faltan etiquetas. Son parte de los identificadores, así que se traducen solo al mostrarlos.
UNNAMED = ("Sin título", "Varios artistas", "Artista desconocido", "Sin clasificar")


def shown(name):
    return tr(name) if name in UNNAMED else name


def in_lang(html):
    return html.replace('<html lang="es">', '<html lang="en">', 1) if EN else html


AUDIO_EXT = {".flac", ".mp3", ".m4a", ".mp4", ".aac", ".wav", ".wave", ".ogg", ".oga", ".opus"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
LOSSLESS = {"FLAC", "ALAC", "WAV"}
CTYPE = {".flac": "audio/flac", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac",
         ".wav": "audio/wav", ".wave": "audio/wav", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg"}
GENRES = ("Blues,Classic Rock,Country,Dance,Disco,Funk,Grunge,Hip-Hop,Jazz,Metal,New Age,Oldies,Other,Pop,R&B,Rap,Reggae,"
          "Rock,Techno,Industrial,Alternative,Ska,Death Metal,Pranks,Soundtrack,Euro-Techno,Ambient,Trip-Hop,Vocal,Jazz+Funk,"
          "Fusion,Trance,Classical,Instrumental,Acid,House,Game,Sound Clip,Gospel,Noise,Alternative Rock,Bass,Soul,Punk,Space,"
          "Meditative,Instrumental Pop,Instrumental Rock,Ethnic,Gothic,Darkwave,Techno-Industrial,Electronic,Pop-Folk,Eurodance,"
          "Dream,Southern Rock,Comedy,Cult,Gangsta,Top 40,Christian Rap,Pop/Funk,Jungle,Native American,Cabaret,New Wave,"
          "Psychedelic,Rave,Showtunes,Trailer,Lo-Fi,Tribal,Acid Punk,Acid Jazz,Polka,Retro,Musical,Rock & Roll,Hard Rock").split(",")


def data_dir():
    s = platform.system()
    if s == "Windows":
        d = Path(os.environ.get("APPDATA") or Path.home()) / "Surco"
    elif s == "Darwin":
        d = Path.home() / "Library" / "Application Support" / "Surco"
    else:
        d = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "surco"
    d.mkdir(parents=True, exist_ok=True)
    return d


DATA = data_dir()
CONFIG = DATA / "config.json"
CACHE = DATA / "cache"
LISTS_DIR = DATA / "listas"


# ---------------------------------------------------------------- etiquetas
def clean(v):
    return str(v or "").split("\0")[0].strip()


def norm_genre(g):
    m = re.match(r"^\((\d+)\)(.*)$", g)
    if m:
        return m.group(2).strip() or (GENRES[int(m.group(1))] if int(m.group(1)) < len(GENRES) else "")
    if g.isdigit():
        return GENRES[int(g)] if int(g) < len(GENRES) else ""
    return re.split(r"\s*[;,]\s*|\s/\s", g)[0].strip()


def set_tag(o, k, v):
    if len([x for x in str(v or "").split("\0") if x.strip()]) > 1:
        o.setdefault("_multi", set()).add(k)  # varios valores en un solo campo (ID3 v2.4)
    v = clean(v)
    if not v:
        return
    if o.get(k):
        if k in ("title", "artist", "album", "albumartist", "genre") and o[k] != (norm_genre(v) if k == "genre" else v):
            o.setdefault("_multi", set()).add(k)  # el mismo campo repetido con otro valor (Vorbis)
        return
    if k == "year":
        m = re.search(r"\d{4}", v)
        v = m.group(0) if m else ""
    elif k in ("track", "disc"):
        m = re.match(r"\d+", v)
        v = int(m.group(0)) if m else 0
    elif k == "genre":
        v = norm_genre(v)
    if v:
        o[k] = v


def set_pic(o, p):
    if p and p.get("len", 1) > 0 and (not o.get("pic") or (p.get("type") == 3 and o["pic"].get("type") != 3)):
        o["pic"] = p


VKEYS = {"TITLE": "title", "ARTIST": "artist", "ALBUM": "album", "ALBUMARTIST": "albumartist", "ALBUM ARTIST": "albumartist",
         "GENRE": "genre", "TRACKNUMBER": "track", "DISCNUMBER": "disc", "DATE": "year", "YEAR": "year"}


def flac_pic(b, base):
    p = 0
    typ = struct.unpack_from(">I", b, p)[0]; p += 4
    ml = struct.unpack_from(">I", b, p)[0]; p += 4
    mime = b[p:p + ml].decode("latin1"); p += ml
    dl = struct.unpack_from(">I", b, p)[0]; p += 4 + dl + 16
    ln = struct.unpack_from(">I", b, p)[0]; p += 4
    return {"type": typ, "mime": mime if "/" in mime else "image/jpeg", "off": base + p, "len": ln, "hdr": p}


def vorbis(b, o, p=0, want_pic=False):
    vl = struct.unpack_from("<I", b, p)[0]; p += 4 + vl
    n = struct.unpack_from("<I", b, p)[0]; p += 4
    for _ in range(n):
        if p + 4 > len(b):
            break
        ln = struct.unpack_from("<I", b, p)[0]; p += 4
        s = b[p:p + ln].decode("utf-8", "replace"); p += ln
        k, _, v = s.partition("=")
        k = k.upper()
        if k in VKEYS:
            set_tag(o, VKEYS[k], v)
        elif k in ("LYRICS", "UNSYNCEDLYRICS", "UNSYNCED LYRICS"):
            set_lyrics(o, v, "vorbis")
        elif k == "METADATA_BLOCK_PICTURE":
            try:
                raw = base64.b64decode(v)
                pi = flac_pic(raw, 0)
                set_pic(o, {"type": pi["type"], "mime": pi["mime"], "off": -1, "len": pi["len"]})
                if want_pic:
                    o["_picbytes"] = raw[pi["off"]:pi["off"] + pi["len"]]
            except Exception:
                pass


def syncsafe(b):
    return (b[0] & 127) << 21 | (b[1] & 127) << 14 | (b[2] & 127) << 7 | (b[3] & 127)


def dec_enc(e, b):
    if e == 0:
        return b.decode("latin1")
    if e == 3:
        return b.decode("utf-8", "replace")
    if e == 2:
        return b.decode("utf-16-be", "replace")
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    return b.decode("utf-16-le", "replace")


def set_lyrics(o, text, src):
    text = (text or "").replace("\0", "").strip()
    if text:  # se guardan todas: un archivo puede traer LYRICS sincronizada y UNSYNCEDLYRICS simple
        o.setdefault("_lyrics", []).append((text, src))


def id3_str(d, i, e):
    """Lee una cadena terminada en nulo desde d[i]; devuelve (texto, posición siguiente)."""
    if e in (0, 3):
        j = d.find(b"\0", i)
        j = len(d) if j < 0 else j
        return dec_enc(e, d[i:j]), j + 1
    j = i
    while j + 1 < len(d) and not (d[j] == 0 and d[j + 1] == 0):
        j += 2
    return dec_enc(e, d[i:j]), j + 2


def id3_sylt(d):
    """SYLT: texto sincronizado. Solo entiende marcas en milisegundos (formato 2)."""
    e, fmt = d[0], d[4]
    if fmt != 2:
        return []
    _, i = id3_str(d, 6, e)
    out = []
    while i < len(d):
        txt, i = id3_str(d, i, e)
        if i + 4 > len(d):
            break
        ms = struct.unpack_from(">I", d, i)[0]; i += 4
        out.append((ms / 1000, txt))
    if any(x.startswith(("\n", "\r")) for _, x in out):  # sílabas: une hasta el siguiente salto
        lines = []
        for ts, x in out:
            if x.startswith(("\n", "\r")) or not lines:
                lines.append([ts, x.lstrip("\r\n")])
            else:
                lines[-1][1] += x
        out = [tuple(l) for l in lines]
    return [{"t": round(ts, 3), "line": x.strip()} for ts, x in out]


ID3K = {"TIT2": "title", "TT2": "title", "TPE1": "artist", "TP1": "artist", "TPE2": "albumartist", "TP2": "albumartist",
        "TALB": "album", "TAL": "album", "TCON": "genre", "TCO": "genre", "TRCK": "track", "TRK": "track", "TPOS": "disc",
        "TPA": "disc", "TYER": "year", "TYE": "year", "TDRC": "year"}


def id3(f, o, base=0):
    """Lee la etiqueta ID3v2 del principio de f. base: dónde empieza f dentro del archivo, para ubicar la portada."""
    f.seek(0)
    h = f.read(10)
    if len(h) < 10 or h[:3] != b"ID3":
        return 0
    v, fl, size = h[3], h[5], syncsafe(h[6:10])
    t = f.read(size)
    p = 0
    if fl & 0x40:
        p = syncsafe(t[0:4]) if v == 4 else struct.unpack_from(">I", t, 0)[0] + 4
    il, hl = (3, 6) if v == 2 else (4, 10)
    while p + hl <= len(t):
        fid = t[p:p + il].decode("latin1")
        if not re.fullmatch(r"[A-Z0-9]+", fid):
            break
        if v == 2:
            sz = int.from_bytes(t[p + 3:p + 6], "big")
        elif v == 4:
            sz = syncsafe(t[p + 4:p + 8])
        else:
            sz = struct.unpack_from(">I", t, p + 4)[0]
        st = p + hl
        p = st + sz
        if sz <= 0 or p > len(t):
            break
        d = t[st:p]
        if fid in ID3K:
            set_tag(o, ID3K[fid], dec_enc(d[0], d[1:]))
        elif fid in ("USLT", "ULT") and len(d) > 4:
            try:
                _, i = id3_str(d, 4, d[0])
                set_lyrics(o, dec_enc(d[0], d[i:]), "uslt")
            except Exception:
                pass
        elif fid in ("SYLT", "SLT") and len(d) > 6 and not o.get("_sylt"):
            try:
                o["_sylt"] = [x for x in id3_sylt(d) if x["line"] or x["t"]]
            except Exception:
                pass
        elif fid in ("APIC", "PIC"):
            e, i = d[0], 1
            if fid == "APIC":
                j = d.find(b"\0", 1)
                if j < 0 or j + 1 >= len(d):
                    continue  # portada dañada: lo demás sí se lee
                mime = d[1:j].decode("latin1").lower(); i = j + 1
            else:
                mime = d[1:4].decode("latin1").lower(); i = 4
            if "/" not in mime:
                mime = "image/png" if "png" in mime else "image/jpeg"
            if mime == "image/jpg":
                mime = "image/jpeg"
            typ = d[i]; i += 1
            if e in (0, 3):
                while i < len(d) and d[i] != 0:
                    i += 1
                i += 1
            else:
                while i + 1 < len(d) and not (d[i] == 0 and d[i + 1] == 0):
                    i += 2
                i += 2
            if i < len(d):
                set_pic(o, {"type": typ, "mime": mime, "off": base + 10 + st + i, "len": len(d) - i})
    return 10 + size + (10 if fl & 0x10 else 0)


def p_flac(f, o):
    start = id3(f, {})
    f.seek(start)
    if f.read(4) != b"fLaC":
        return
    last = False
    while not last:
        h = f.read(4)
        if len(h) < 4:
            break
        last = bool(h[0] & 0x80)
        t, ln, pos = h[0] & 0x7F, int.from_bytes(h[1:4], "big"), f.tell()
        if t == 0:
            s = f.read(18)
            sr = (s[10] << 12) | (s[11] << 4) | (s[12] >> 4)
            o["ch"] = ((s[12] >> 1) & 7) + 1
            o["bits"] = (((s[12] & 1) << 4) | (s[13] >> 4)) + 1
            o["sr"] = sr
            tot = ((s[13] & 15) << 32) | struct.unpack_from(">I", s, 14)[0]
            if sr and tot:
                o["duration"] = tot / sr
        elif t == 4:
            vorbis(f.read(ln), o)
        elif t == 6:
            b = f.read(min(ln, 8192))
            try:
                pi = flac_pic(b, pos)
                if pi["hdr"] > len(b):
                    raise ValueError
            except Exception:
                f.seek(pos); pi = flac_pic(f.read(ln), pos)
            set_pic(o, {"type": pi["type"], "mime": pi["mime"], "off": pi["off"], "len": pi["len"]})
        f.seek(pos + ln)


MP3_BR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
          2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}


def p_mp3(f, o, size):
    start = id3(f, o)
    f.seek(start)
    b = f.read(131072)
    for i in range(len(b) - 4):
        if b[i] != 0xFF or (b[i + 1] & 0xE0) != 0xE0:
            continue
        ver, layer = (b[i + 1] >> 3) & 3, (b[i + 1] >> 1) & 3
        bri, sri = b[i + 2] >> 4, (b[i + 2] >> 2) & 3
        if ver == 1 or layer != 1 or bri in (0, 15) or sri == 3:
            continue
        mpeg1 = ver == 3
        br = MP3_BR[1 if mpeg1 else 2][bri]
        sr = [44100, 48000, 32000][sri] // (1 if mpeg1 else (2 if ver == 2 else 4))
        spf = 1152 if mpeg1 else 576
        mono = (b[i + 3] >> 6) == 3
        xo = i + (21 if mono else 36) if mpeg1 else i + (13 if mono else 21)
        o["sr"] = sr
        if b[xo:xo + 4] in (b"Xing", b"Info"):
            flags = struct.unpack_from(">I", b, xo + 4)[0]
            if flags & 1:
                o["duration"] = struct.unpack_from(">I", b, xo + 8)[0] * spf / sr
        elif b[i + 36:i + 40] == b"VBRI":
            o["duration"] = struct.unpack_from(">I", b, i + 50)[0] * spf / sr
        if not o.get("duration") and br:
            o["duration"] = (size - start - i) * 8 / (br * 1000)
        return


def boxes(b, s, e):
    while s + 8 <= e:
        sz = struct.unpack_from(">I", b, s)[0]
        t = b[s + 4:s + 8].decode("latin1")
        h = 8
        if sz == 1:
            sz = struct.unpack_from(">Q", b, s + 8)[0]; h = 16
        elif sz == 0:
            sz = e - s
        if sz < 8 or s + sz > e:
            return
        yield t, s + h, s + sz
        s += sz


def kid(b, s, e, name):
    for t, p, q in boxes(b, s, e):
        if t == name:
            return p, q
    return None


def p_mp4(f, o, size):
    pos, moov, mp = 0, None, 0
    while pos + 8 <= size:
        f.seek(pos)
        h = f.read(16)
        if len(h) < 8:
            return
        sz = struct.unpack_from(">I", h, 0)[0]
        t = h[4:8]
        if sz == 1:
            sz = struct.unpack_from(">Q", h, 8)[0]
        elif sz == 0:
            sz = size - pos
        if sz < 8:
            return
        if t == b"moov":
            f.seek(pos); moov = f.read(sz); mp = pos
            break
        pos += sz
    if not moov:
        return
    b = moov
    root = (8, len(b))
    mv = kid(b, *root, "mvhd")
    if mv:
        p = mv[0]
        if b[p]:
            ts, du = struct.unpack_from(">I", b, p + 20)[0], struct.unpack_from(">Q", b, p + 24)[0]
        else:
            ts, du = struct.unpack_from(">I", b, p + 12)[0], struct.unpack_from(">I", b, p + 16)[0]
        if ts:
            o["duration"] = du / ts
    for t, p, q in boxes(b, *root):
        if t != "trak":
            continue
        n = (p, q)
        for name in ("mdia", "minf", "stbl", "stsd"):
            n = n and kid(b, *n, name)
        if not n:
            continue
        e = n[0] + 8
        fmt = b[e + 4:e + 8].decode("latin1")
        a = e + 8
        codec = {"alac": "ALAC", "mp4a": "AAC", "fLaC": "FLAC", "Opus": "Opus"}.get(fmt)
        if not codec:
            continue
        o["codec"] = codec
        o["ch"] = struct.unpack_from(">H", b, a + 16)[0]
        o["bits"] = struct.unpack_from(">H", b, a + 18)[0] if codec != "AAC" else 0
        o["sr"] = struct.unpack_from(">I", b, a + 24)[0] >> 16
        if fmt == "alac" and b[a + 32:a + 36] == b"alac":
            r = a + 36
            o["bits"], o["ch"], o["sr"] = b[r + 9], b[r + 13], struct.unpack_from(">I", b, r + 24)[0]
        break
    ud = kid(b, *root, "udta")
    me = ud and kid(b, *ud, "meta")
    il = me and kid(b, me[0] + 4, me[1], "ilst")
    if not il:
        return
    m = {"\xa9nam": "title", "\xa9ART": "artist", "aART": "albumartist", "\xa9alb": "album", "\xa9gen": "genre", "\xa9day": "year"}
    for t, p, q in boxes(b, *il):
        d = kid(b, p, q, "data")
        if not d:
            continue
        ty = struct.unpack_from(">I", b, d[0])[0] & 0xFFFFFF
        s = d[0] + 8
        if t in m:
            set_tag(o, m[t], b[s:d[1]].decode("utf-8", "replace"))
        elif t in ("trkn", "disk"):
            set_tag(o, "track" if t == "trkn" else "disc", str(struct.unpack_from(">H", b, s + 2)[0]))
        elif t == "\xa9lyr":
            set_lyrics(o, b[s:d[1]].decode("utf-8", "replace"), "mp4")
        elif t == "gnre":
            g = struct.unpack_from(">H", b, s)[0]
            set_tag(o, "genre", GENRES[g - 1] if 0 < g <= len(GENRES) else "")
        elif t == "covr":
            set_pic(o, {"type": 3, "mime": "image/png" if ty == 14 else "image/jpeg", "off": mp + s, "len": d[1] - s})


def p_wav(f, o, size):
    f.seek(0)
    h = f.read(12)
    if h[:4] != b"RIFF" or h[8:12] != b"WAVE":
        return
    o["codec"] = "WAV"
    p, br, info = 12, 0, []
    while p + 8 <= size:
        f.seek(p)
        c = f.read(8)
        if len(c) < 8:
            break
        cid, sz = c[:4], struct.unpack_from("<I", c, 4)[0]
        if cid == b"fmt ":
            b = f.read(16)
            o["ch"], o["sr"], br, o["bits"] = struct.unpack_from("<H", b, 2)[0], struct.unpack_from("<I", b, 4)[0], \
                struct.unpack_from("<I", b, 8)[0], struct.unpack_from("<H", b, 14)[0]
        elif cid == b"data" and br:
            o["duration"] = sz / br
        elif cid == b"LIST":
            b = f.read(min(sz, 65536))
            if b[:4] == b"INFO":
                for k, v in riff_sub(b[4:]):
                    if k in WINFO:
                        info.append((WINFO[k], v.decode("utf-8", "replace")))
        elif cid in (b"id3 ", b"ID3 ") and sz < 16 << 20:
            try:
                id3(io.BytesIO(f.read(sz)), o, p + 8)  # tiene prioridad sobre INFO, que no tiene todos los campos
            except Exception:
                pass
        p += 8 + sz + (sz & 1)
    for k, v in info:
        set_tag(o, k, v)


WINFO = {b"INAM": "title", b"IART": "artist", b"IPRD": "album", b"IGNR": "genre", b"ICRD": "year", b"ITRK": "track",
         b"IPRT": "track"}


def riff_sub(b):
    """Subbloques (id, valor sin nulos finales) de un LIST/INFO."""
    i, out = 0, []
    while i + 8 <= len(b):
        k, ln = b[i:i + 4], struct.unpack_from("<I", b, i + 4)[0]
        out.append((k, b[i + 8:i + 8 + ln].rstrip(b"\0")))
        i += 8 + ln + (ln & 1)
    return out


def p_ogg(f, o, size, want_pic=False):
    f.seek(0)
    b = f.read(min(size, 1 << 20))
    rate, pre = 0, 0
    i = b.find(b"\x01vorbis")
    if i >= 0:
        o["codec"], o["ch"] = "Vorbis", b[i + 11]
        rate = o["sr"] = struct.unpack_from("<I", b, i + 12)[0]
    else:
        i = b.find(b"OpusHead")
        if i >= 0:
            o["codec"], o["ch"], o["sr"], rate = "Opus", b[i + 9], 48000, 48000
            pre = struct.unpack_from("<H", b, i + 10)[0]
    try:  # el paquete de comentarios puede ocupar varias páginas: se reensambla
        kind, pkts, _, _ = ogg_headers(f)
        vorbis(pkts[1], o, 7 if kind == "vorbis" else 8, want_pic)
    except Exception:
        c = b.find(b"\x03vorbis")
        c = c + 7 if c >= 0 else (b.find(b"OpusTags") + 8 if b.find(b"OpusTags") >= 0 else -1)
        if c >= 0:
            try:
                vorbis(b, o, c, want_pic)
            except Exception:
                pass
    if rate:
        f.seek(max(0, size - 65536))
        tail = f.read()
        j = tail.rfind(b"OggS")
        if j >= 0 and j + 14 <= len(tail):
            gp = struct.unpack_from("<q", tail, j + 6)[0]
            if gp > 0:
                o["duration"] = (gp - pre) / rate


def read_tags(path, size, want_pic=False, ext=None):
    o = {}
    ext = ext or os.path.splitext(path)[1].lower()
    try:
        with open(path, "rb") as f:
            if ext == ".flac":
                o["codec"] = "FLAC"; p_flac(f, o)
            elif ext == ".mp3":
                o["codec"] = "MP3"; p_mp3(f, o, size)
            elif ext in (".m4a", ".mp4"):
                o["codec"] = "AAC"; p_mp4(f, o, size)
            elif ext == ".aac":
                o["codec"] = "AAC"; id3(f, o)
            elif ext in (".wav", ".wave"):
                p_wav(f, o, size)
            else:
                p_ogg(f, o, size, want_pic)
    except Exception:
        pass
    return o


# ---------------------------------------------------------------- base de datos
SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER, title TEXT, artist TEXT,
 albumartist TEXT, album TEXT, genre TEXT, year TEXT, track INTEGER, disc INTEGER, duration REAL, codec TEXT, sr INTEGER,
 bits INTEGER, ch INTEGER, pic_off INTEGER, pic_len INTEGER, pic_mime TEXT);
CREATE TABLE IF NOT EXISTS plays(key TEXT PRIMARY KEY, n INTEGER, last REAL);
CREATE TABLE IF NOT EXISTS colors(album TEXT PRIMARY KEY, color TEXT);
CREATE TABLE IF NOT EXISTS images(dir TEXT PRIMARY KEY, path TEXT);
CREATE TABLE IF NOT EXISTS playlists(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL);
CREATE TABLE IF NOT EXISTS playlist_items(playlist_id INTEGER NOT NULL, pos INTEGER NOT NULL, track_key TEXT NOT NULL,
 PRIMARY KEY(playlist_id, pos));
CREATE TABLE IF NOT EXISTS rel_artists(name TEXT PRIMARY KEY, mb_id TEXT, mb_name TEXT, dz_id TEXT, dz_name TEXT,
 checked REAL, baseline INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta_undo(batch TEXT, path TEXT, before TEXT, after TEXT, time REAL);
CREATE TABLE IF NOT EXISTS meta_ignore(album_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS stars(kind TEXT, key TEXT, time REAL, PRIMARY KEY(kind, key));
CREATE TABLE IF NOT EXISTS remote(id TEXT PRIMARY KEY, body TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sug_no(key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sug_artist(artist TEXT PRIMARY KEY, playlist_id INTEGER);
CREATE TABLE IF NOT EXISTS playqueue(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT);
CREATE TABLE IF NOT EXISTS listens(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scrobbles(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history(at INTEGER, by TEXT, song TEXT, PRIMARY KEY(at, by, song)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS releases(key TEXT PRIMARY KEY, artist TEXT, title TEXT, kind TEXT, date TEXT, source TEXT,
 url TEXT, found REAL, recent INTEGER, seen INTEGER DEFAULT 0, notified INTEGER DEFAULT 0);
"""
DBLOCK = threading.Lock()


def db():
    c = sqlite3.connect(DATA / "library.db", check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


CON = db()
# La versión del esquema vive en «PRAGMA user_version». 0 = antes de los identificadores estables (Surco 1.1.1 y
# anteriores); 1 = identificadores estables. La migración corre al importar este módulo, más abajo (migrate()).
DB_VERSION = 1


def load_config():
    try:
        return json.loads(CONFIG.read_text("utf-8"))
    except Exception:
        return {"dirs": []}


def save_config(cfg):
    CONFIG.touch(mode=0o600)
    try:
        os.chmod(CONFIG, 0o600)  # puede guardar la contraseña del complemento de servidor
    except OSError:
        pass
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), "utf-8")


STATE = {"scanning": False, "phase": "", "done": 0, "total": 0, "found": 0, "version": 0, "error": ""}
SCAN_LOCK = threading.Lock()
IMG_RANK = [r"^cover", r"^folder", r"^front", r"^album"]


def tid(path):
    return hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def scan():
    """Pide a cada fuente que actualice su catálogo. Solo un escaneo a la vez."""
    if not SCAN_LOCK.acquire(blocking=False):
        return
    try:
        STATE.update(scanning=True, phase=tr("Buscando archivos"), done=0, total=0, found=0, error="")
        changed = False
        for src in sources():
            changed = src.scan() or changed
        if changed or STATE["version"] == 0:
            STATE["version"] += 1
    except Exception as e:
        STATE["error"] = str(e)
    finally:
        STATE.update(scanning=False, phase="")
        SCAN_LOCK.release()


def track_row(p, mt, sz):
    o = read_tags(p, sz)
    pic = o.get("pic") or {}
    return (tid(p), p, mt, sz, o.get("title"), o.get("artist"), o.get("albumartist"), o.get("album"), o.get("genre"),
            o.get("year"), o.get("track"), o.get("disc"), o.get("duration"), o.get("codec"), o.get("sr"), o.get("bits"),
            o.get("ch"), pic.get("off"), pic.get("len"), pic.get("mime"))


def reindex(p):
    """Vuelve a leer una pista que Surco acaba de modificar (la portada incrustada cambia de posición)."""
    st = os.stat(p)
    flush([track_row(p, st.st_mtime, st.st_size)])
    STATE["version"] += 1


def path_keys(con=None):
    """La clave de cada archivo: {ruta: «artista|disco|título»}."""
    return {t["path"]: t["pk"] for t in assemble(con, [LocalSource([], con)])[2].values()}


def follow_keys(was, con=None):
    """A una canción que ya se conocía le cambiaron las etiquetas, y con ellas su clave: sus listas y sus reproducciones se van con ella.
    was: las claves de antes. Si otra canción se sigue llamando así, lo que había es de esa."""
    con, now = con or CON, path_keys(con)
    still = set(now.values())
    moved = {}
    for p in sorted(was):
        if p in now and was[p] not in still:
            moved.setdefault(was[p], now[p])
    if not moved:
        return
    with DBLOCK:
        for old, new in moved.items():
            con.execute("INSERT INTO plays SELECT ?,n,last FROM plays WHERE key=? ON CONFLICT(key) DO UPDATE SET n=n+excluded.n,last=MAX(last,excluded.last)", (new, old))
            con.execute("DELETE FROM plays WHERE key=?", (old,))
            con.execute("UPDATE OR REPLACE sug_no SET key=? WHERE key=?", (new, old))
        for (pid,) in con.execute("SELECT DISTINCT playlist_id FROM playlist_items").fetchall():
            items = [r[0] for r in con.execute("SELECT track_key FROM playlist_items WHERE playlist_id=? ORDER BY pos", (pid,))]
            new = list(dict.fromkeys(moved.get(k, k) for k in items))
            if new != items:
                con.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
                con.executemany("INSERT INTO playlist_items VALUES(?,?,?)", [(pid, i, k) for i, k in enumerate(new)])
        con.commit()


def flush(batch, con=None):
    if not batch:
        return
    con = con or CON
    with DBLOCK:
        con.executemany("INSERT OR REPLACE INTO tracks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
        con.commit()


# ---------------------------------------------------------------- biblioteca
LIB = {"version": -1, "json": b"", "covers": {}, "tracks": {}, "bypk": {}, "sources": {}, "heard": {}}
LIBLOCK = threading.Lock()


def most(vals):
    c = {}
    for v in vals:
        if v:
            c[v] = c.get(v, 0) + 1
    return max(c, key=c.get) if c else ""


def hid(text, n):
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:n]


def unique_ids(entries, n):
    """entries: [(clave, (desempate, …))] → identificadores en el mismo orden, sin repetirse.

    El identificador sale de la clave. Si varias entradas tienen la misma clave, la primera (por sus desempates)
    se queda con el limpio y las demás agregan sus desempates, uno a uno, hasta no chocar."""
    by = {}
    for i, (key, _) in enumerate(entries):
        by.setdefault(key, []).append(i)
    out, used, rest = [None] * len(entries), set(), []
    for key in sorted(by):
        idx = sorted(by[key], key=lambda i: entries[i][1])
        cand = hid(key, n)
        if cand in used:  # dos claves distintas con el mismo hash: casi imposible, pero no debe romper nada
            rest.append(idx[0])
        else:
            out[idx[0]] = cand
            used.add(cand)
        rest += idx[1:]
    for i in rest:
        key, tbs = entries[i]
        cand, k = None, key
        for tb in tbs:
            k += "|" + tb
            cand = hid(k, n)
            if cand not in used:
                break
        c = 2
        while cand is None or cand in used:
            cand = hid(f"{k}|{c}", n); c += 1
        out[i] = cand
        used.add(cand)
    return out


def id_key(*parts):
    """Clave para un identificador estable: sin mayúsculas, espacios dobles ni «[Explicit]»."""
    return "|".join(nkey(p) for p in parts)


def rel_path(path, roots):
    """Ruta dentro de la carpeta de la biblioteca que la contiene (con «/»): no cambia al mudar la carpeta entera."""
    for r in sorted(roots, key=len, reverse=True):
        r = r.rstrip("/\\")
        if path.startswith(r + os.sep) or (os.altsep and path.startswith(r + os.altsep)):
            return unicodedata.normalize("NFC", path[len(r) + 1:].replace("\\", "/"))
    return unicodedata.normalize("NFC", path.replace("\\", "/"))


# ---------------------------------------------------------------- fuentes de biblioteca
# Plan servidor-y-clientes, §4.2 (fases C0 y C1). La biblioteca sale de una o más «fuentes»: las carpetas
# de la computadora (LocalSource) y, si se conecta uno, un servidor Subsonic (RemoteSource, más abajo), con su propio
# catálogo en SQLite; el armado de discos e identificadores (assemble) y la página no necesitan saber de dónde vino
# cada pista.
class Source:
    sid = "?"  # nombre corto y estable de la fuente; va en el campo «src» de cada pista

    def scan(self):
        """Pone al día el catálogo de la fuente. Devuelve True si cambió algo."""
        raise NotImplementedError

    def tracks(self):
        """Pistas del catálogo, como dicts con los campos de la tabla «tracks» (las etiquetas) y además:
          · album (ya deducido si faltaba la etiqueta), group (pistas con el mismo group forman un disco),
          · raw: las etiquetas tal como vienen, antes de deducir nada (si falta, se copian de los campos);
          · rel y where: desempates estables para los identificadores (§3.3), del más al menos estable;
          · group_rel y group_where: lo mismo para el disco.
        Pueden traer más campos propios de la fuente."""
        raise NotImplementedError

    def cover(self, T):
        """Portada del disco con las pistas T: una tupla que entiende H.cover, o None."""
        return None

    def audio(self, t):
        """(ruta, tipo MIME) del audio a reproducir, o None si ya no está disponible."""
        return None


class LocalSource(Source):
    """Carpetas de la computadora (o montadas en ella). Catálogo: las tablas «tracks» e «images»."""
    sid = "local"

    def __init__(self, dirs, con=None):
        self.dirs = list(dirs)
        self.con = con or CON
        self.imgs = {}

    def scan(self):
        con = self.con
        # Carpetas que no se pudieron leer (un disco o un montaje de red desconectado). Lo que ya se conocía de ellas
        # se conserva: que no respondan no quiere decir que la música se haya borrado.
        files, images, off, lost = [], {}, [], []
        for root in self.dirs:
            try:
                if not os.path.isdir(root) or not any(os.scandir(root)):  # sin montar, el punto de montaje queda vacío
                    off.append(root); lost.append(root)
                    continue
            except OSError:
                off.append(root); lost.append(root)
                continue
            stack = [root]
            while stack:
                d = stack.pop()
                try:
                    it = list(os.scandir(d))
                except FileNotFoundError:
                    if not os.path.isdir(root):  # se desconectó a media lectura
                        off.append(root); lost.append(root)
                        break
                    continue
                except OSError:
                    off.append(d)
                    continue
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not e.name.startswith("."):
                                stack.append(e.path)
                            continue
                        ext = os.path.splitext(e.name)[1].lower()
                        if ext == ".surco-tmp":  # copia de una escritura que no terminó: el original quedó intacto
                            try:
                                os.remove(e.path)
                            except OSError:
                                pass
                            continue
                        if ext in AUDIO_EXT:
                            st = e.stat()
                            files.append((e.path, st.st_mtime, st.st_size))
                            if len(files) % 500 == 0:
                                STATE["found"] = len(files)
                        elif ext in IMG_EXT:
                            images.setdefault(d, []).append(e.name)
                    except OSError:
                        pass
        STATE["found"] = len(files)
        with DBLOCK:
            known = {r["path"]: (r["mtime"], r["size"]) for r in con.execute("SELECT path,mtime,size FROM tracks")}
        present = {p for p, _, _ in files}
        todo = [x for x in files if known.get(x[0]) != (x[1], x[2])]
        keep = tuple(d.rstrip("/\\") + os.sep for d in off)
        gone = [p for p in known if p not in present and not p.startswith(keep)]
        STATE.update(phase=tr("Leyendo etiquetas"), total=len(todo), done=0)

        def work(x):
            return track_row(*x)

        was = path_keys(con) if any(x[0] in known for x in todo) else None
        batch = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            for row in ex.map(work, todo, chunksize=16):
                batch.append(row)
                STATE["done"] += 1
                if len(batch) >= 300:
                    flush(batch, con); batch = []
        flush(batch, con)
        with DBLOCK:
            if gone:
                con.executemany("DELETE FROM tracks WHERE path=?", [(p,) for p in gone])
            old = con.execute("SELECT dir FROM images").fetchall()
            con.executemany("DELETE FROM images WHERE dir=?", [(r[0],) for r in old if not (r[0] + os.sep).startswith(keep)])
            rows = []
            for d, names in images.items():
                names.sort(key=lambda n: next((i for i, r in enumerate(IMG_RANK) if re.match(r, n, re.I)), 9))
                rows.append((d, os.path.join(d, names[0])))
            con.executemany("INSERT OR REPLACE INTO images VALUES(?,?)", rows)
            con.commit()
        if was:
            follow_keys(was, con)
        lost = [d for d in lost if any(p.startswith(d.rstrip("/\\") + os.sep) for p in known)]
        if lost:
            STATE["error"] = tr("no pude leer {0}. Conservé sus discos; revisa que esté conectada.", ", ".join(lost))
        return bool(todo or gone)

    def tracks(self):
        with DBLOCK:
            rows = [dict(r) for r in self.con.execute("SELECT * FROM tracks")]
            self.imgs = {r["dir"]: r["path"] for r in self.con.execute("SELECT * FROM images")}
        for t in rows:
            t["raw"] = {k: t[k] for k in TAG_FIELDS}  # lo que dicen las etiquetas, antes de deducir nada
            parent = os.path.dirname(t["path"])
            t["realdir"] = parent
            ad, up = os.path.basename(parent), os.path.basename(os.path.dirname(parent))
            m = re.match(r"^(?:cd|disc|disk|disco)\s*0*(\d+)$", ad, re.I)
            if m:
                t["disc"] = t["disc"] or int(m.group(1))
                parent = os.path.dirname(parent)
                ad, up = os.path.basename(parent), os.path.basename(os.path.dirname(parent))
            base = os.path.splitext(os.path.basename(t["path"]))[0]
            num = re.match(r"^(\d{1,3})[\s.\-_]+", base)
            if not t["track"] and num:
                t["track"] = int(num.group(1))
            if not t["title"]:
                ti = base[num.end():] if num else base
                if " - " in ti and not t["artist"]:
                    ti = ti.split(" - ")[-1]
                t["title"] = ti.strip() or base
            album = t["album"]
            if not album:
                mm = re.match(r"^(.+?)\s+-\s+(.+?)(?:\s*[\(\[](\d{4})[\)\]])?$", ad)
                if mm:
                    album, t["artistguess"] = mm.group(2), mm.group(1)
                    t["year"] = t["year"] or mm.group(3)
                else:
                    album = re.sub(r"\s*[\(\[]\d{4}[\)\]]$", "", ad) or "Sin título"
            if not t["artist"] and not t.get("artistguess"):
                t["artistguess"] = up
            t["album"] = album
            t["albumdir"] = parent
            t["group"] = (parent + "|" + album).lower()  # así agrupaba Surco 1.1.1; de aquí sale el aid de antes
            t["rel"], t["where"] = rel_path(t["path"], self.dirs), t["path"]
            t["group_rel"], t["group_where"] = rel_path(parent, self.dirs), parent
        return rows

    def cover(self, T):
        pic = next((t for t in T if t["pic_len"] and t["pic_off"] is not None), None)
        if pic:
            return ("embedded", pic["path"], pic["pic_off"], pic["pic_len"], pic["pic_mime"])
        for d in list(dict.fromkeys(t["realdir"] for t in T)) + [T[0]["albumdir"], os.path.dirname(T[0]["albumdir"])]:
            if d in self.imgs:
                return ("file", self.imgs[d])
        return None

    def audio(self, t):
        if not os.path.isfile(t["path"]):
            return None
        path, ctype = t["path"], CTYPE.get(os.path.splitext(t["path"])[1].lower(), "application/octet-stream")
        if t["codec"] == "ALAC" and has_ffmpeg():
            conv = alac_to_flac(t)
            if conv:
                path, ctype = str(conv), "audio/flac"
        return path, ctype


def sources(con=None, dirs=None):
    """Las fuentes de la biblioteca según la configuración: las carpetas y, si hay uno conectado, el servidor."""
    return [LocalSource(load_config().get("dirs", []) if dirs is None else dirs, con)] + ([RemoteSource(con)] if rem_cfg() else [])


def assemble(con=None, srcs=None):
    """Arma los discos con las pistas de todas las fuentes.
    Devuelve (discos, portadas, pistas, {aid de antes: aid nuevo}, {sid: fuente}).

    Identificadores estables (plan servidor-y-clientes, §3.3): no dependen de la ruta del archivo, así que mover o
    renombrar archivos y carpetas no los cambia.
      · pista = hash de «artista del disco|disco|número de disco|número|título»;
      · disco = hash de «artista del disco|disco».
    Si dos chocan, desempata la ruta dentro de la carpeta de la biblioteca y, si aún chocan, la ruta completa."""
    con = con or CON
    srcs = sources(con) if srcs is None else srcs
    with DBLOCK:
        plays = {r["key"]: r["n"] for r in con.execute("SELECT key,n FROM plays")}
        colors = {r["album"]: r["color"] for r in con.execute("SELECT * FROM colors")}
    groups = {}
    for src in srcs:
        for t in src.tracks():
            t["src"] = src.sid
            t.setdefault("raw", {k: t.get(k) for k in TAG_FIELDS})
            groups.setdefault((src.sid, t["group"]), (src, t["album"], []))[2].append(t)
    discs = []
    for (sid, key), (src, title, T) in groups.items():
        T.sort(key=lambda t: (t["disc"] or 1, t["track"] or 999, t["path"]))
        aa = most(t["albumartist"] for t in T)
        arts = {t["artist"] for t in T if t["artist"]}
        artist = aa or ("Varios artistas" if len(arts) > 2 and len(T) > 3 else
                        most(t["artist"] for t in T) or most(t.get("artistguess") for t in T) or "Artista desconocido")
        discs.append((src, key, title, artist, T))
    here = Counter()  # un disco que está en las carpetas y también en el servidor sale una vez: el de las carpetas, si no le faltan canciones
    for src, _, title, artist, T in discs:
        if src.sid == "local":
            here[id_key(artist, title)] = max(here[id_key(artist, title)], len(T))
    discs = [d for d in discs if d[0].sid == "local" or here[id_key(d[3], d[2])] < len(d[4])]
    aids = unique_ids([(id_key(artist, title), (T[0]["group_rel"], T[0]["group_where"]))
                       for _, _, title, artist, T in discs], 12)
    every = [(t, artist, title) for _, _, title, artist, T in discs for t in T]
    tids = unique_ids([(id_key(artist, title, t["disc"] or 1, t["track"] or 0, t["title"]), (t["rel"], t["where"]))
                       for t, artist, title in every], 16)
    for (t, _, _), i in zip(every, tids):
        t["id"] = i
    albums, covers, tracks, legacy = [], {}, {}, {}
    for (src, key, title, artist, T), aid in zip(discs, aids):
        if src.sid == "local":
            legacy[hid(key, 12)] = aid  # el identificador de Surco 1.1.1 y anteriores, para migrar colores y omisiones
        c = src.cover(T)
        if c:
            covers[aid] = c
        out = []
        for t in T:
            pk = (artist + "|" + title + "|" + t["title"]).lower()
            t.update(pk=pk, altitle=shown(title), alartist=shown(artist), aid=aid)
            tracks[t["id"]] = t
            kbps = 0
            if t["duration"] and t["codec"] not in LOSSLESS:
                kbps = round((t["size"] - (t["pic_len"] or 0)) * 8 / t["duration"] / 1000)
            o = {"id": t["id"], "title": t["title"], "artist": t["artist"] or "", "track": t["track"] or 0,
                 "disc": t["disc"] or 0, "duration": round(t["duration"] or 0, 2), "codec": t["codec"] or "",
                 "sr": t["sr"] or 0, "bits": t["bits"] or 0, "kbps": kbps, "pk": pk, "plays": plays.get(pk, 0)}
            if t["src"] != "local":  # las pistas locales no lo llevan: así el JSON de siempre no cambia
                o["src"] = t["src"]
            out.append(o)
        albums.append({"id": aid, "title": shown(title), "artist": shown(artist), "genre": most(t["genre"] for t in T) or tr("Sin clasificar"),
                       "year": most(t["year"] for t in T), "cover": aid in covers, "color": colors.get(aid), "tracks": out})
    return albums, covers, tracks, legacy, {src.sid: src for src in srcs}


def build_library():
    with LIBLOCK:
        if LIB["version"] == STATE["version"] and LIB["json"]:
            return LIB
        albums, covers, tracks, _, srcs = assemble()
        payload = {"version": STATE["version"], "albums": albums}
        bypk = {}
        for t in tracks.values():
            bypk.setdefault(t["pk"], t["id"])
        heard = lb_match(tracks)
        for t in (t for a in albums for t in a["tracks"]) if heard else ():
            t["plays"] = max(t["plays"], heard.get(t["pk"], (0, 0))[0])
        LIB.update(version=STATE["version"], covers=covers, tracks=tracks, bypk=bypk, sources=srcs, heard=heard,
                   json=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        return LIB


def here_only(lib=None):
    """Las canciones que son archivos de esta computadora: las únicas que se corrigen, se comparan o se reparten a otras apps."""
    return [t for t in (lib or build_library())["tracks"].values() if t["src"] == "local"]


def count_play(pk, at=None):
    """at: cuándo sonó, si no fue ahora: el reloj cuenta después lo que tocó lejos de casa."""
    with DBLOCK:
        CON.execute("INSERT INTO plays VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET n=n+1,last=max(last,excluded.last)",
                    (pk, at or time.time()))
        CON.commit()
    lib_stale()


def lib_stale():
    with LIBLOCK:
        LIB["json"] = b""  # se vuelve a generar con los conteos nuevos


def plays_all():
    """Las reproducciones de cada canción: {clave: (cuántas, cuándo fue la última)}. Lo que contó Surco o lo que dice ListenBrainz, lo que sea más.
    No se suman: lo que suena aquí también llega allá."""
    heard = build_library()["heard"]
    with DBLOCK:
        out = {r["key"]: (r["n"], r["last"]) for r in CON.execute("SELECT key,n,last FROM plays")}
    for k, (n, last) in heard.items():
        mine = out.get(k, (0, 0))
        out[k] = (max(n, mine[0]), max(last, mine[1] or 0))
    return out


def backup_db(con, dest):
    """Copia completa y coherente de la base (aunque esté en modo WAL), sin pisar un respaldo anterior."""
    if dest.exists():
        return
    tmp = dest.with_name(dest.name + ".tmp")
    out = sqlite3.connect(tmp)
    try:
        con.backup(out)
    finally:
        out.close()
    os.replace(tmp, dest)


def migrate(con=None, path=None, dirs=None):
    """Lleva la base a DB_VERSION. Es segura e idempotente:
      · si ya está al día, no hace nada;
      · antes de cambiar una base con datos, guarda una copia junto a ella (library-respaldo-v<N>.db);
      · todo el cambio va en una sola transacción: si algo falla, la base queda como estaba y se reintenta al
        volver a abrir Surco.
    Las listas y los conteos no se tocan: ya se guardan por «artista|disco|título», no por identificador."""
    con = con or CON
    path = Path(path or DATA / "library.db")
    v = con.execute("PRAGMA user_version").fetchone()[0]
    if v >= DB_VERSION:
        con.executescript(SCHEMA)  # tablas nuevas de versiones futuras que aún no tengan migración propia
        return v
    fresh = not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
    if not fresh:
        backup_db(con, path.with_name(f"library-respaldo-v{v}.db"))
    con.executescript(SCHEMA)
    try:
        con.execute("BEGIN IMMEDIATE")
        if v < 1 and not fresh:
            # v0 → v1: los colores de las portadas y los discos omitidos en «Revisar metadatos» se guardaban con el
            # identificador de disco de antes (salía de la carpeta). Se pasan al identificador estable.
            rf, con.row_factory = con.row_factory, sqlite3.Row
            try:
                legacy = assemble(con, sources(con, dirs))[3]
            finally:
                con.row_factory = rf
            for table, col in (("colors", "album"), ("meta_ignore", "album_key")):
                rows = con.execute(f"SELECT * FROM {table}").fetchall()
                moved = [(legacy[r[0]],) + tuple(r)[1:] for r in rows if r[0] in legacy]
                con.executemany(f"DELETE FROM {table} WHERE {col}=?", [(r[0],) for r in rows if r[0] in legacy])
                if moved:
                    con.executemany(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?' * len(moved[0]))})", moved)
        con.execute(f"PRAGMA user_version={DB_VERSION}")
        con.commit()
    except Exception as e:
        con.rollback()
        print(tr("Surco: no pude actualizar la base de datos (se reintentará): {0}", e), file=sys.stderr)
        return v
    if not fresh and v < 1:  # conversiones de ALAC guardadas con el identificador de antes: ya no se usarán
        for f in CACHE.glob("*.flac"):
            if re.fullmatch(r"[0-9a-f]{16}(\.tmp)?\.flac", f.name):
                try:
                    f.unlink()
                except OSError:
                    pass
    return DB_VERSION


# ---------------------------------------------------------------- letras
LRC_TS = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
LRC_WORD = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")
LRC_META = re.compile(r"\[(?:ar|al|ti|au|lr|by|re|ve|tool|length|offset|la|id|encoding|#):[^\]]*\]", re.I)  # no son letra


def parse_lrc(text):
    """Devuelve (sincronizada, simple). Entiende varias marcas por línea, [offset:] y marcas por palabra."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\ufeff")
    off = 0.0
    m = re.search(r"^\s*\[offset:\s*([+-]?\d+)\s*\]", text, re.I | re.M)
    if m:
        off = int(m.group(1)) / 1000
    synced, plain = [], []
    for raw in text.split("\n"):
        line, ts = raw.strip(), []
        while True:
            m = LRC_TS.match(line)
            if not m:
                break
            ts.append(int(m.group(1)) * 60 + float(m.group(2).replace(":", ".")))
            line = line[m.end():].lstrip()
        if ts:
            line = LRC_WORD.sub("", line).strip()
            synced += [{"t": round(max(0.0, x - off), 3), "line": line} for x in ts]
        if ts or not LRC_META.fullmatch(line):
            plain.append(line if ts else raw)
    if len(synced) < 2:
        return [], "\n".join(plain).strip()
    synced.sort(key=lambda x: x["t"])
    while synced and not synced[-1]["line"]:
        synced.pop()
    return synced, "\n".join(x["line"] for x in synced)


def lyrics_pack(text, src):
    synced, plain = parse_lrc(text)
    return {"synced": synced, "plain": plain, "source": src} if plain else None


def read_text(p, limit=1 << 20):
    with open(p, "rb") as f:
        b = f.read(limit)
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", "replace")


def sidecar(path):
    """Busca Pista.lrc / Pista.txt junto a la pista (sin importar mayúsculas en la extensión)."""
    folder, base = os.path.split(path)
    stem = os.path.splitext(base)[0]
    try:
        names = {n.lower(): n for n in os.listdir(folder)}
    except OSError:
        return None
    for ext in ("lrc", "txt"):
        n = names.get((stem + "." + ext).lower())
        if n:
            try:
                r = lyrics_pack(read_text(os.path.join(folder, n)), ext)
            except OSError:
                r = None
            if r:
                return r
    return None


def find_lyrics(t):
    empty = {"synced": [], "plain": "", "source": None}
    if t["src"] == RemoteSource.sid:
        return rem_lyrics(t) or empty
    if not os.path.isfile(t["path"]):
        return empty
    r = sidecar(t["path"])
    if r:
        return r
    o = read_tags(t["path"], os.path.getsize(t["path"]))
    if o.get("_sylt") and len(o["_sylt"]) > 1:
        return {"synced": o["_sylt"], "plain": "\n".join(x["line"] for x in o["_sylt"]), "source": "sylt"}
    found = [r for r in (lyrics_pack(x, src) for x, src in o.get("_lyrics", [])) if r]
    if found:
        return next((r for r in found if r["synced"]), found[0])
    return empty


# ---------------------------------------------------------------- listas de reproducción
# Las pistas se guardan por su clave estable (artista|álbum|título, la misma de las reproducciones),
# así que una lista sobrevive a un reescaneo o a mover los archivos.
class Bad(Exception):
    pass


def pl_name(v):
    v = re.sub(r"\s+", " ", str(v or "")).strip()[:120]
    return v or tr("Lista sin nombre")


def pl_keys(v):
    if not isinstance(v, list):
        raise Bad(tr("Faltan las pistas."))
    return [str(k)[:600] for k in v[:5000] if isinstance(k, str) and k.strip()]


def pl_get(pid):
    r = CON.execute("SELECT id,name,created FROM playlists WHERE id=?", (pid,)).fetchone()
    if not r:
        raise Bad(tr("Esa lista ya no existe."))
    items = [x[0] for x in CON.execute("SELECT track_key FROM playlist_items WHERE playlist_id=? ORDER BY pos", (pid,))]
    return {"id": r["id"], "name": r["name"], "created": r["created"], "items": items}


def pl_save(pid, keys):
    CON.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
    CON.executemany("INSERT INTO playlist_items VALUES(?,?,?)", [(pid, i, k) for i, k in enumerate(keys)])


def pl_all():
    with DBLOCK:
        fav = fav_id()
        out = [pl_get(r[0]) for r in CON.execute("SELECT id FROM playlists ORDER BY created, id").fetchall()]
    for p in out:
        if p["id"] == fav:
            p["fav"] = True
    return out


PL_TOP = 30


def pl_top():
    """«Más escuchadas»: se arma sola con lo que está en la biblioteca y no se guarda. None si todavía no se ha oído nada."""
    here, plays = build_library()["bypk"], plays_all()
    keys = sorted((k for k in plays if k in here), key=lambda k: (-plays[k][0], -(plays[k][1] or 0)))[:PL_TOP]
    return {"id": 0, "name": tr("Más escuchadas"), "created": max(plays[k][1] or 0 for k in keys), "items": keys, "auto": True} if keys else None


def pl_shown():
    """Las que se ven: primero la que se arma sola y luego las que hizo el usuario."""
    top = pl_top()
    return ([top] if top else []) + pl_all()


def fav_id():
    """La lista de favoritos: una lista normal, marcada en «stars». None si aún no existe (o la borraron)."""
    r = CON.execute("SELECT p.id FROM stars s JOIN playlists p ON p.id=CAST(s.key AS INTEGER) WHERE s.kind='list'").fetchone()
    return r[0] if r else None


def fav_set(keys, on):
    """Agrega o quita canciones de favoritos (por su clave). La lista se crea con la primera."""
    with DBLOCK:
        pid = fav_id()
        if pid is None:
            if not on:
                return None
            pid = CON.execute("INSERT INTO playlists(name,created) VALUES(?,?)", (tr("Favoritos"), time.time())).lastrowid
            CON.execute("DELETE FROM stars WHERE kind='list'")
            CON.execute("INSERT INTO stars VALUES('list',?,?)", (str(pid), time.time()))
        have = pl_get(pid)["items"]
        pl_save(pid, list(dict.fromkeys(have + keys)) if on else [k for k in have if k not in set(keys)])
        CON.commit()
        pl = {**pl_get(pid), "fav": True}
    m3u_bg(pid)
    return pl


def pl_do(pid, act, data):
    """pl_action y, si toca, poner al día la copia .m3u8."""
    old = None
    if act in ("rename", "delete"):
        with DBLOCK:
            old = pl_get(pid)["name"]
    r = pl_action(pid, act, data)
    if act != "export":
        m3u_bg(None if act == "delete" else pid, drop=old if old and (act == "delete" or
               safe_name(old) != safe_name(r["playlist"]["name"])) else None)
    if "playlist" in r:
        with DBLOCK:
            if fav_id() == pid:
                r["playlist"]["fav"] = True
    return r


def pl_create(name, keys):
    with DBLOCK:
        pid = CON.execute("INSERT INTO playlists(name,created) VALUES(?,?)", (pl_name(name), time.time())).lastrowid
        pl_save(pid, list(dict.fromkeys(keys)))
        CON.commit()
        return pl_get(pid)


def pl_action(pid, act, data):
    if act == "export":  # fuera de DBLOCK: build_library() también lo toma
        with DBLOCK:
            pl = pl_get(pid)
        return {"path": export_m3u(pl)}
    with DBLOCK:
        pl = pl_get(pid)
        items = pl["items"]
        if act == "delete":
            CON.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
            CON.execute("DELETE FROM playlists WHERE id=?", (pid,))
            CON.commit()
            return {"ok": True}
        if act == "rename":
            CON.execute("UPDATE playlists SET name=? WHERE id=?", (pl_name(data.get("name")), pid))
        elif act == "add":
            have = set(items)
            new = [k for k in dict.fromkeys(pl_keys(data.get("keys"))) if k not in have]
            pl_save(pid, items + new)
            CON.commit()
            return {"playlist": pl_get(pid), "added": len(new)}
        elif act == "remove":
            pos = data.get("positions")
            if not isinstance(pos, list) or not all(isinstance(i, int) and 0 <= i < len(items) for i in pos):
                raise Bad(tr("Posiciones no válidas."))
            drop = set(pos)
            pl_save(pid, [k for i, k in enumerate(items) if i not in drop])
        elif act == "move":
            a, b = data.get("from"), data.get("to")
            if not all(isinstance(x, int) and 0 <= x < len(items) for x in (a, b)):
                raise Bad(tr("Posiciones no válidas."))
            items.insert(b, items.pop(a))
            pl_save(pid, items)
        else:
            raise Bad(tr("Acción desconocida."))
        CON.commit()
        return {"playlist": pl_get(pid)}


def safe_name(n):
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", n).strip(" ._")
    return n[:80] or "lista"


M3U_MARK = "# Lista sincronizada por Surco"


def export_m3u(pl, dest_dir=None, relative=False):
    lib = build_library()
    dest_dir = Path(dest_dir or LISTS_DIR)
    out = ["#EXTM3U", "#PLAYLIST:" + pl["name"]] + ([M3U_MARK] if relative else [])
    # relativas solo si la carpeta de listas vive dentro de la biblioteca (p. ej. Música/Listas, como en un DAP)
    roots = [os.path.abspath(d) for d in load_config().get("dirs", [])]
    rel_ok = relative and any(os.path.commonpath([r, os.path.abspath(dest_dir)]) == r for r in roots
                              if os.path.splitdrive(r)[0] == os.path.splitdrive(os.path.abspath(dest_dir))[0])
    for k in pl["items"]:
        t = lib["tracks"].get(lib["bypk"].get(k))
        if not t or t["src"] != "local":  # lo del servidor no tiene un archivo que otro reproductor pueda abrir
            out.append("# No está en la biblioteca: " + k)
            continue
        path = t["path"]
        if rel_ok:  # rutas relativas: la lista sigue sirviendo si copias la biblioteca a un DAP o a otra computadora
            path = os.path.relpath(path, dest_dir).replace(os.sep, "/")
        out += ["#EXTINF:%d,%s - %s" % (round(t["duration"] or 0) or -1, t["artist"] or t["alartist"], t["title"]), path]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (safe_name(pl["name"]) + ".m3u8")
    if relative and dest.exists() and M3U_MARK not in read_text(dest, 1 << 16):
        # una lista que no hizo Surco (por ejemplo, la original del DAP): se respalda una vez, nunca se pierde
        bak = dest.with_name(dest.name + ".antes-de-surco")
        if not bak.exists():
            dest.replace(bak)
    with open(dest, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return str(dest)


def m3u_dir():
    d = load_config().get("m3u_dir") or ""
    return d if d and os.path.isdir(d) else ""


M3U_LOCK = threading.Lock()


def m3u_drop(name):
    """Borra la copia .m3u8 de una lista, solo si la escribió Surco."""
    d = m3u_dir()
    f = Path(d) / (safe_name(name) + ".m3u8") if d else None
    try:
        if f and f.exists() and M3U_MARK in read_text(f, 1 << 16):
            f.unlink()
    except OSError:
        pass


def m3u_sync(pid=None):
    """Mantiene al día la copia .m3u8 de las listas (de una o de todas) en la carpeta elegida."""
    d = m3u_dir()
    if not d:
        return
    with M3U_LOCK:
        with DBLOCK:
            try:
                pls = [pl_get(pid)] if pid is not None else [pl_get(r[0]) for r in CON.execute("SELECT id FROM playlists").fetchall()]
            except Bad:
                return
        for pl in pls:
            try:
                export_m3u(pl, d, relative=True)
            except OSError:
                pass


def m3u_bg(pid=None, drop=None):
    def run():
        if drop:
            m3u_drop(drop)
        m3u_sync(pid)
    threading.Thread(target=run, daemon=True).start()


def nkey(s):
    s = unicodedata.normalize("NFKC", str(s or "")).casefold()
    s = re.sub(r"\s*[\(\[](explicit|clean|explícita)[\)\]]\s*$", "", s)  # «Canción [Explicit]» = «Canción»
    return re.sub(r"\s+", " ", s).strip()


def tail_key(path):
    """Artista/Disco/archivo sin extensión: empata listas hechas para otra copia de la misma biblioteca."""
    parts = re.split(r"[\\/]+", os.path.splitext(path)[0])[-3:]
    return "/".join(nkey(x) for x in parts) if len(parts) == 3 else None


def import_m3u(path, name=None):
    p = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not os.path.isfile(p):
        raise Bad(tr("No existe el archivo: {0}", p))
    if os.path.splitext(p)[1].lower() not in (".m3u", ".m3u8"):
        raise Bad(tr("Solo puedo importar archivos .m3u o .m3u8."))
    if os.path.getsize(p) > 8 << 20:
        raise Bad(tr("El archivo es demasiado grande para ser una lista."))
    text, base, lib = read_text(p, 8 << 20), os.path.dirname(p), build_library()
    bypath, byat, bytail = {}, {}, {}
    for t in lib["tracks"].values():
        bypath[os.path.normcase(os.path.normpath(t["path"]))] = t
        bytail.setdefault(tail_key(t["path"]), t)
        for a in (t["artist"], t["alartist"]):
            if a:
                byat.setdefault((nkey(a), nkey(t["title"])), t)
    keys, missing, info, title = [], [], None, None
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.startswith("#"):
            if line[:8].upper() == "#EXTINF:":
                info = line.split(",", 1)[1].strip() if "," in line else None
            elif line[:10].upper() == "#PLAYLIST:":
                title = line[10:].strip()
            continue
        entry = line
        if entry.lower().startswith("file://"):
            entry = unquote(urlparse(entry).path)
            if re.match(r"^/[A-Za-z]:/", entry):  # file:///C:/...
                entry = entry[1:]
        elif re.match(r"^[a-z][a-z0-9+.-]*://", entry, re.I):  # transmisiones por red: no se pueden empatar
            missing.append(info or line); info = None
            continue
        if os.sep == "/":
            entry = entry.replace("\\", "/")
        fp = entry if os.path.isabs(entry) else os.path.join(base, entry)
        t = bypath.get(os.path.normcase(os.path.normpath(fp))) or bytail.get(tail_key(fp))
        if not t:
            cands = []
            if os.path.isfile(fp):
                o = read_tags(fp, os.path.getsize(fp))
                cands.append((o.get("artist") or o.get("albumartist"), o.get("title")))
            if info and " - " in info:
                cands.append(tuple(info.split(" - ", 1)))
            stem = re.sub(r"^\d{1,3}[\s.\-_]+", "", os.path.splitext(os.path.basename(fp))[0])
            if " - " in stem:
                cands.append(tuple(stem.split(" - ", 1)))
            for a, ti in cands:
                t = a and ti and byat.get((nkey(a), nkey(ti)))
                if t:
                    break
        if t:
            keys.append(t["pk"])
        else:
            missing.append(info or os.path.basename(entry))
        info = None
    pl = pl_create(name or title or os.path.splitext(os.path.basename(p))[0], keys)
    return {"playlist": pl, "matched": len(keys), "total": len(keys) + len(missing), "missing": missing[:100]}


# ---------------------------------------------------------------- sugerencias para las listas
# Cada lista de género («mix») aprende de lo que ya tiene (artistas, géneros y décadas) y propone canciones de la biblioteca que
# no están en ninguna lista. Solo propone de artistas que ya están en ella; por los nuevos se pregunta una vez y se recuerda.
SUG_MIN, SUG_SURE, SUG_PAGE, SUG_ASK = 10, .85, 15, 4
SUG_W = {"a": 3.0, "g": 1.0, "d": .35, "gd": .6}  # cuánto pesan artista, género, década y género en esa década
SUG_VARIOUS = {"", "various", "various artists", "unknown artist", *(x.casefold() for x in UNNAMED)}
SUG_SPLIT = re.compile(r"\s*[,;/&]\s*|\s+(?:x|feat\.?|ft\.?|with)\s+", re.I)
SUG_PART = re.compile(r"[(\[]([^)\]]*)[)\]]| [-–] (.*)")
SUG_OTHER = re.compile(r"\b(live|en\s+vivo|en\s+directo|unplugged|acoustic|acústic[oa]|demo|remix|karaoke|instrumental|commentary|reprise|a\s?cappella|"
                       r"rehearsal|outtake|alternate|take|intro|outro|interlud[ei]o?|skit|prelud[ei]o?)\b", re.I)
SUG_BIT = re.compile(r"(intro|outro|interlud[ei]o?|skit|prelud[ei]o?)(?!\w)[\W\d]*", re.I)
SUG_LIVE = re.compile(r"\b(unplugged|en\s+vivo|en\s+directo|live\s+(at|in|from|on))\b|[(\[]live\b", re.I)


def sug_fold(s):
    return nkey(str(s or "").translate({0x2010: "-", 0x2011: "-", 0x2019: "'"}))


def sug_song(t):
    """Lo que se compara de una canción: artistas (los nombres enteros y cada invitado), género, década y si es otra versión."""
    whole = [x for x in (t["albumartist"], t["artist"]) if sug_fold(x) not in SUG_VARIOUS]
    names = {}
    for x in whole + [p for x in whole for p in SUG_SPLIT.split(x)]:
        if sug_fold(x) not in SUG_VARIOUS:
            names.setdefault(sug_fold(x), x.strip())
    G = {sug_fold(g) for g in re.split(r"[;/]", str(t["genre"] or "")) if g.strip()}
    y = re.search(r"\d{4}", str(t["year"] or ""))
    d = int(y[0]) // 10 if y else None
    title, album = str(t["title"] or ""), str(t["album"] or "")
    F = [("a", a) for a in names] + [("g", g) for g in G] + ([("d", d)] + [("gd", g, d) for g in G] if d else [])
    first = next(iter(names), "")
    plain = re.sub(r"[^\w]+", " ", sug_fold(SUG_PART.sub(" ", title))).strip() or sug_fold(title)
    other = (any(SUG_OTHER.search(a or b) for a, b in SUG_PART.findall(title)) or SUG_BIT.fullmatch(title.strip()) or re.search(r"\bremix\s*$", title, re.I) or SUG_LIVE.search(album)
             or not 100 <= (t["duration"] or 0) <= 600)
    return {"pk": t["pk"], "names": names, "first": first, "F": F, "same": (first, plain), "other": bool(other), "title": title, "genre": t["genre"]}


def sug_mixes(lists, songs, told):
    """Las listas que reciben sugerencias. No cuentan las cortas, las de casi puro un artista ni las que repiten lo de otras (unos éxitos)."""
    sets = {}
    for pid, items in lists.items():
        S = [songs[k] for k in items if k in songs]
        most_of = max(Counter(a for s in S for a in s["names"]).values(), default=0)
        if pid in told or len(S) >= SUG_MIN and most_of <= len(S) * .7:
            sets[pid] = {s["pk"] for s in S}
    while True:
        shared = {p: len([k for k in S if any(k in o for q, o in sets.items() if q != p)]) / len(S) for p, S in sets.items() if S and p not in told}
        worst = max(shared, key=lambda p: (shared[p], p), default=None)
        if worst is None or shared[worst] <= .5:
            return sets
        del sets[worst]


def sug_state():
    """Todo de una vez: {lista: sugerencias en orden} y los artistas por los que hay que preguntar."""
    lib, plays = build_library(), plays_all()
    songs = {}
    for t in lib["tracks"].values():
        if t["pk"] not in songs:
            songs[t["pk"]] = sug_song(t)
    with DBLOCK:
        fav = fav_id()
        lists = {r[0]: [] for r in CON.execute("SELECT id FROM playlists ORDER BY id")}
        for r in CON.execute("SELECT playlist_id,track_key FROM playlist_items ORDER BY playlist_id,pos"):
            if r[0] in lists:
                lists[r[0]].append(r[1])
        no = {r[0] for r in CON.execute("SELECT key FROM sug_no")}
        told = {r[0]: r[1] for r in CON.execute("SELECT artist,playlist_id FROM sug_artist") if not r[1] or r[1] in lists}
    lists.pop(fav, None)
    mixes = sug_mixes(lists, songs, set(told.values()))
    seen, size, total = {}, {}, 0
    for pid, S in mixes.items():
        size[pid] = len(S) + 1
        total += len(S) + 1
        for k in S:
            for f in songs[k]["F"]:
                seen.setdefault(f, Counter())[pid] += 1
    taken = {songs[k]["same"] for items in lists.values() for k in items if k in songs}
    out, new = {p: [] for p in mixes}, {}
    if mixes:
        for s in sorted(songs.values(), key=lambda s: (-plays.get(s["pk"], (0,))[0], hid(s["pk"], 8))):
            if s["other"] or s["same"] in taken or s["pk"] in no or not s["first"]:
                continue
            taken.add(s["same"])  # la misma canción en dos discos se propone una vez
            if s["first"] in told:
                if told[s["first"]] in out:
                    out[told[s["first"]]].append((s, seen.get(("a", s["first"]), {}).get(told[s["first"]], 0), s["first"], True))
                continue
            if not any(("a", a) in seen for a in s["names"]):
                new.setdefault(s["first"], []).append(s)
                continue
            points = {}
            for p in mixes:
                share = size[p] / total
                points[p] = .3 * math.log(share)
                for f in s["F"]:
                    c = seen.get(f)
                    if c:
                        points[p] += SUG_W[f[0]] * math.log((c[p] + .5 * share) / (sum(c.values()) + .5) / share)
            best = max(points, key=points.get)
            n, _, a = max((seen.get(("a", a), {}).get(best, 0), len(a), a) for a in s["names"])
            if n > 1 and 1 / sum(math.exp(v - points[best]) for v in points.values()) >= SUG_SURE:
                out[best].append((s, n, a, False))
    for p, L in out.items():  # variado: un artista no sale seguido, y van antes los que tienen menos canciones en la lista
        turn, order = Counter(), {}
        for s, n, a, _ in L:
            order[s["pk"]] = 3 * turn[a] + n + 6 * int(hid(s["pk"], 4), 16) / 65536 - 2 * min(plays.get(s["pk"], (0,))[0], 5)
            turn[a] += 1
        L.sort(key=lambda x: order[x[0]["pk"]])
    asks = [{"key": a, "name": S[0]["names"][a], "n": len(S), "songs": [s["title"] for s in S[:3]],
             "genre": most(s["genre"] for s in S) or ""} for a, S in sorted(new.items(), key=lambda x: (-len(x[1]), x[0])) if len(S) >= SUG_ASK]
    return {"songs": songs, "lists": lists, "mixes": out, "asks": asks}


def sug_place(items, s, songs, fresh=()):
    """Dónde entra: lo más lejos posible de otra del mismo artista y de lo recién agregado, sin tocar la primera ni la última."""
    if len(items) < 2:
        return len(items)
    same = [i for i, k in enumerate(items) if k in songs and songs[k]["names"].keys() & s["names"].keys()]
    new = [i for i, k in enumerate(items) if k in fresh]
    gap = lambda A, p: min((p - i if i < p else i - p + 1 for i in A), default=99)
    turn = int(hid(s["pk"], 6), 16)  # si varios lugares valen igual, no siempre el primero
    spots = [1 + (i + turn) % (len(items) - 1) for i in range(len(items) - 1)]
    return max(spots, key=lambda p: 3 * min(gap(same, p), 30) + min(gap(new, p), 12))


def sug_page(st, pid, skip=0):
    L, items, out = st["mixes"][pid], st["lists"][pid], []
    for s, n, a, told in L[skip:skip + SUG_PAGE]:
        at = sug_place(items, s, st["songs"])
        out.append({"pk": s["pk"], "n": n, "artist": s["names"][a], "told": told, "after": items[at - 1] if at else None})
    return {"total": len(L), "items": out, "asks": st["asks"], "mixes": list(st["mixes"])}


def sug_get(pid, skip=0):
    """Una tanda de sugerencias de una lista; None si es de las que no reciben."""
    st = sug_state()
    if pid in st["mixes"]:
        return sug_page(st, pid, skip)
    with DBLOCK:
        pl_get(pid)
    return None


def sug_all():
    """La primera tanda de cada lista, en una sola petición: así el panel abre aunque las portadas tengan ocupada la conexión."""
    st = sug_state()
    return {str(p): sug_page(st, p) for p in st["mixes"]}


def sug_post(path, data):
    if path == "artist":
        who, pid = sug_fold(data.get("artist")), data.get("list")
        if not who or not (pid is None or type(pid) is int):
            raise Bad(tr("Acción desconocida."))
        with DBLOCK:
            if pid:
                pl_get(pid)
            CON.execute("DELETE FROM sug_artist WHERE artist=?", (who,))
            if pid is not None:  # 0 es «a ninguno»; sin lista, se olvida la respuesta
                CON.execute("INSERT INTO sug_artist VALUES(?,?)", (who, pid))
            CON.commit()
        return {"ok": True}
    m = re.fullmatch(r"(\d{1,18})/(add|no)", path)
    if not m:
        raise Bad(tr("Acción desconocida."))
    pid, keys = int(m[1]), list(dict.fromkeys(pl_keys(data.get("keys"))))
    if m[2] == "no":
        with DBLOCK:
            pl_get(pid)
            CON.executemany("INSERT OR IGNORE INTO sug_no VALUES(?)" if data.get("on", True) else "DELETE FROM sug_no WHERE key=?", [(k,) for k in keys])
            CON.commit()
        return {"ok": True}
    lib = build_library()
    with DBLOCK:
        items = pl_get(pid)["items"]
        songs = {k: sug_song(lib["tracks"][lib["bypk"][k]]) for k in items + keys if k in lib["bypk"]}
        added = [k for k in keys if k in songs and k not in items]
        for i, k in enumerate(added):
            items.insert(sug_place(items, songs[k], songs, added[:i]), k)
        pl_save(pid, items)
        CON.commit()
        pl = pl_get(pid)
    m3u_bg(pid)
    return {"playlist": pl, "added": added}


# ---------------------------------------------------------------- escritura de etiquetas
# Surco solo escribe etiquetas cuando el usuario lo aprueba (letras, revisión de metadatos). Toda escritura
# comprueba que el audio queda idéntico y que las etiquetas se leen como se pidió ANTES de reemplazar el
# archivo; si algo falla, el original no se toca.
TAG_FIELDS = ("title", "artist", "album", "albumartist", "track", "disc", "year", "genre")
VWRITE = {"title": "TITLE", "artist": "ARTIST", "album": "ALBUM", "albumartist": "ALBUMARTIST", "track": "TRACKNUMBER",
          "disc": "DISCNUMBER", "year": "DATE", "genre": "GENRE"}
VALIAS = {f: tuple(k for k, v in VKEYS.items() if v == f) for f in TAG_FIELDS}
LYR_KEYS = (b"LYRICS", b"UNSYNCEDLYRICS", b"UNSYNCED LYRICS")


def norm_changes(changes):
    """{campo: valor} con solo campos conocidos; "" quiere decir borrar."""
    out = {}
    for k, v in (changes or {}).items():
        if k == "_lyrics":
            out[k] = v
        elif k in TAG_FIELDS:
            v = "" if v is None or v == 0 and k in ("track", "disc") else str(v).strip()
            if k in ("track", "disc") and v and not re.fullmatch(r"\d{1,4}", v):
                raise Bad(tr("«{0}» no es un número de pista.", v) if k == "track" else tr("«{0}» no es un número de disco.", v))
            out[k] = v
    return out


def with_total(old, new):
    """Conserva el total de «3/12» al cambiar el número: with_total("3/12", "7") == "7/12"."""
    m = re.match(r"^\s*\d*\s*/\s*(\d+)", old or "")
    return f"{new}/{m.group(1)}" if new and m else new


def tags_ok(o, changes):
    """¿Las etiquetas leídas (o) tienen los valores pedidos?"""
    for k, v in changes.items():
        if k == "_lyrics":
            continue
        want = {}
        set_tag(want, k, v)
        if o.get(k) != want.get(k):
            return False
    return True


def check_bytes(parse, data, changes):
    o = {}
    parse(io.BytesIO(data), o)
    if not tags_ok(o, changes):
        raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))


def flac_meta_end(f):
    """Posición donde terminan los metadatos de un FLAC (ahí empieza el audio)."""
    start = id3(f, {})
    f.seek(start)
    if f.read(4) != b"fLaC":
        raise Bad(tr("No es un FLAC válido."))
    last = False
    while not last:
        h = f.read(4)
        if len(h) < 4:
            raise Bad(tr("Metadatos de FLAC incompletos."))
        last = bool(h[0] & 0x80)
        f.seek(int.from_bytes(h[1:4], "big"), 1)
    return f.tell()


def id3_end(f):
    f.seek(0)
    h = f.read(10)
    if len(h) == 10 and h[:3] == b"ID3":
        return 10 + syncsafe(h[6:10]) + (10 if h[5] & 0x10 else 0)
    return 0


def _sha_range(f, start, end, h):
    f.seek(start)
    left = end - start
    while left > 0:
        b = f.read(min(1 << 20, left))
        if not b:
            break
        h.update(b)
        left -= len(b)


def audio_digest(path, ext=None):
    """SHA-256 solo del audio (sin etiquetas), para comprobar que escribir etiquetas no lo cambió."""
    ext = ext or os.path.splitext(path)[1].lower()
    h = hashlib.sha256()
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if ext == ".flac":
            _sha_range(f, flac_meta_end(f), size, h)
        elif ext in (".mp3", ".aac"):
            end = size
            if size >= 128:
                f.seek(size - 128)
                if f.read(3) == b"TAG":
                    end = size - 128
            _sha_range(f, id3_end(f), end, h)
        elif ext in (".m4a", ".mp4"):
            for t, a, e in mp4_top(path):
                if t == b"mdat":
                    _sha_range(f, a, e, h)  # incluye la cabecera de mdat: su tamaño tampoco debe cambiar
        elif ext in (".ogg", ".oga", ".opus"):
            _, _, at, serial = ogg_headers(f)
            f.seek(at)
            while True:  # el contenido de cada página de audio, sin número de página ni CRC
                pg = ogg_page(f)
                if pg is None:
                    break
                hd, lace, data = pg
                if hd[14:18] != serial:
                    raise Bad(tr("Este Ogg tiene varios flujos; Surco no lo edita."))
                h.update(hd[5:14] + lace + data)
        elif ext in (".wav", ".wave"):
            for cid, off, sz in riff_chunks(f, size):
                if cid == b"data":
                    _sha_range(f, off, off + sz, h)
        else:
            raise Bad(tr("Surco no sabe escribir etiquetas en este formato."))
    return h.hexdigest()


def safe_rewrite(path, build, check=None):
    """build(tmp) escribe la versión nueva completa en una copia; se reemplaza el original solo si el audio
    quedó idéntico y check(tmp) no se queja. Si algo falla, se borra la copia y el original queda igual."""
    ext = os.path.splitext(path)[1].lower()
    tmp = path + ".surco-tmp"
    try:
        before = audio_digest(path)
        build(tmp)
        if audio_digest(tmp, ext) != before:
            raise Bad(tr("El audio habría cambiado; no toqué el archivo."))
        if check:
            check(tmp)
        try:
            shutil.copymode(path, tmp)
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _copy_after(path, tmp, head, start):
    """Escribe head y después los bytes de path desde start (el audio), y fuerza a disco."""
    with open(path, "rb") as src, open(tmp, "wb") as dst:
        dst.write(head)
        src.seek(start)
        shutil.copyfileobj(src, dst, 1 << 20)
        dst.flush()
        os.fsync(dst.fileno())


def vorbis_edit(comments, changes):
    """Aplica changes a una lista de comentarios Vorbis (bytes «CLAVE=valor»), conservando el resto."""
    keys = {}
    for k, v in changes.items():
        if k == "_lyrics":
            keys.update({x: None for x in LYR_KEYS})
        else:
            keys.update({a.encode(): None for a in VALIAS[k]})
    old = {}
    for c in comments:
        k, _, v = c.partition(b"=")
        old.setdefault(k.upper(), v.decode("utf-8", "replace"))
    out = [c for c in comments if c.partition(b"=")[0].upper() not in keys]
    for k, v in changes.items():
        if k == "_lyrics":
            if v is not None:
                out.append(b"LYRICS=" + v.encode("utf-8"))
        elif v:
            if k in ("track", "disc"):
                v = with_total(old.get(VWRITE[k].encode()), v)
            out.append(VWRITE[k].encode() + b"=" + v.encode("utf-8"))
    return out


def flac_set_comments(path, changes):
    """Cambia los comentarios Vorbis de un FLAC. Si el relleno alcanza, solo reescribe los metadatos (el audio
    no se toca); si no, rehace el archivo en una copia y la cambia al final."""
    with open(path, "rb") as f:
        if id3_end(f):
            raise Bad(tr("Este FLAC trae una etiqueta ID3 al inicio; Surco no lo edita."))
        f.seek(0)
        if f.read(4) != b"fLaC":
            raise Bad(tr("No es un FLAC válido."))
        blocks, last = [], False
        while not last:
            h = f.read(4)
            if len(h) < 4:
                raise Bad(tr("Metadatos de FLAC incompletos."))
            last, typ, ln = bool(h[0] & 0x80), h[0] & 0x7F, int.from_bytes(h[1:4], "big")
            blocks.append([typ, f.read(ln)])
        meta_end = f.tell()
    vendor, comments = b"Surco", []
    for b in blocks:
        if b[0] == 4:
            d = b[1]
            vl = struct.unpack_from("<I", d, 0)[0]; vendor = d[4:4 + vl]; p = 4 + vl
            n = struct.unpack_from("<I", d, p)[0]; p += 4
            for _ in range(n):
                ln = struct.unpack_from("<I", d, p)[0]; p += 4
                comments.append(d[p:p + ln]); p += ln
    comments = vorbis_edit(comments, changes)
    vc = struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments)) + b"".join(
        struct.pack("<I", len(c)) + c for c in comments)
    if len(vc) >= 1 << 24:
        raise Bad(tr("Las etiquetas son demasiado largas."))
    keep = [b for b in blocks if b[0] not in (1, 4)]  # sin relleno ni comentarios viejos
    keep.insert(1 if keep and keep[0][0] == 0 else 0, [4, vc])
    used = 4 + sum(4 + len(b[1]) for b in keep)
    room = meta_end - used  # espacio que quedaría para relleno si reescribimos en su lugar

    def header(bs, pad):
        out = [b"fLaC"]
        allb = bs + ([[1, b"\0" * pad]] if pad is not None else [])
        for i, (typ, d) in enumerate(allb):
            out.append(bytes([typ | (0x80 if i == len(allb) - 1 else 0)]) + len(d).to_bytes(3, "big") + d)
        return b"".join(out)

    def check(tmp):
        with open(tmp, "rb") as f:
            o = {}
            p_flac(f, o)
        if not tags_ok(o, changes):
            raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))

    if room == 0 or room >= 4:  # cabe: solo se reescriben los metadatos, el audio no se toca
        hdr = header(keep, room - 4 if room >= 4 else None)
        assert len(hdr) == meta_end
        check_bytes(p_flac, hdr, changes)
        with open(path, "r+b") as f:
            f.write(hdr)
            f.flush()
            os.fsync(f.fileno())
        return
    hdr = header(keep, 8192)
    safe_rewrite(path, lambda tmp: _copy_after(path, tmp, hdr, meta_end), check)


ID3W = {"title": ("TIT2",), "artist": ("TPE1",), "album": ("TALB",), "albumartist": ("TPE2",), "track": ("TRCK",),
        "disc": ("TPOS",), "genre": ("TCON",), "year": ("TDRC", "TYER", "TDAT")}
ID3_BAD = tr("Esta etiqueta ID3 es de un tipo que Surco no sabe escribir.")


def ss_bytes(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def id3_frames(tag, ver):
    """Marcos crudos [(id, banderas, datos)] del cuerpo de una etiqueta ID3v2.3/2.4 (sin cabecera)."""
    out, p = [], 0
    while p + 10 <= len(tag):
        fid = tag[p:p + 4]
        if not re.fullmatch(rb"[A-Z0-9]{4}", fid):
            if tag[p:].strip(b"\0"):  # no es relleno: perderíamos marcos al reescribir
                raise Bad(ID3_BAD)
            break  # relleno
        sz = syncsafe(tag[p + 4:p + 8]) if ver == 4 else struct.unpack_from(">I", tag, p + 4)[0]
        fl = tag[p + 8:p + 10]
        if p + 10 + sz > len(tag):
            raise Bad(ID3_BAD)
        nxt = tag[p + 10 + sz:p + 14 + sz]
        if nxt and nxt != b"\0\0\0\0"[:len(nxt)] and not re.fullmatch(rb"[A-Z0-9]{4}", nxt) and p + 14 + sz <= len(tag):
            raise Bad(ID3_BAD)  # tamaños mal escritos (p. ej. enteros simples en v2.4): no se arriesga
        if (ver == 4 and fl[1] & 0x0E) or (ver == 3 and fl[1] & 0xC0):  # comprimido, cifrado o desincronizado
            raise Bad(ID3_BAD)
        out.append((fid.decode("latin1"), fl, tag[p + 10:p + 10 + sz]))
        p += 10 + sz
    return out


def id3_text(fid, ver, text):
    d = (b"\x03" + text.encode("utf-8")) if ver == 4 else (b"\x01" + text.encode("utf-16"))
    return (fid, b"\0\0", d)


def id3_build(old_tag, ver, changes):
    """Cuerpo nuevo de la etiqueta (marcos, sin cabecera ni relleno) con changes aplicados."""
    frames = id3_frames(old_tag, ver) if old_tag else []
    drop = {f for k in changes for f in ID3W[k]}
    old = {fid: dec_enc(d[0], d[1:]) for fid, _, d in frames if fid in ("TRCK", "TPOS") and d}
    frames = [x for x in frames if x[0] not in drop]
    for k, v in changes.items():
        if not v:
            continue
        if k in ("track", "disc"):
            v = with_total(clean(old.get(ID3W[k][0])), v)
        fid = ("TDRC" if ver == 4 else "TYER") if k == "year" else ID3W[k][0]
        frames.append(id3_text(fid, ver, v))
    return b"".join(fid.encode("latin1") + (ss_bytes(len(d)) if ver == 4 else struct.pack(">I", len(d))) + fl + d
                    for fid, fl, d in frames)


def mp3_set_tags(path, changes):
    """ID3v2 en MP3 y .aac: conserva los marcos que no se tocan; usa el relleno si cabe."""
    with open(path, "rb") as f:
        h = f.read(10)
        has = len(h) == 10 and h[:3] == b"ID3"
        ver, fl, size = (h[3], h[5], syncsafe(h[6:10])) if has else (4, 0, 0)
        if has and (ver not in (3, 4) or fl & 0x80):
            raise Bad(ID3_BAD)
        body = f.read(size) if has else b""
        end = 10 + size + (10 if fl & 0x10 else 0) if has else 0
    if fl & 0x40:  # cabecera extendida: se descarta al reescribir
        body = body[syncsafe(body[0:4]):] if ver == 4 else body[struct.unpack_from(">I", body, 0)[0] + 4:]
    frames = id3_build(body, ver, changes)

    def tag(pad):
        return b"ID3" + bytes([ver, 0, 0]) + ss_bytes(len(frames) + pad) + frames + b"\0" * pad

    def check(p):
        with open(p, "rb") as f:
            o = {}
            id3(f, o)
        if not tags_ok(o, changes):
            raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))

    if has and not fl & 0x10 and len(frames) <= size:
        new = tag(size - len(frames))
        check_bytes(id3, new, changes)
        with open(path, "r+b") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        return
    new = tag(2048)
    safe_rewrite(path, lambda tmp: _copy_after(path, tmp, new, end), check)


def riff_chunks(f, size):
    """Bloques de un WAV: [id, desplazamiento de los datos, tamaño]."""
    f.seek(0)
    h = f.read(12)
    if h[:4] == b"RF64":
        raise Bad(tr("Este WAV es RF64 (más de 4 GB); Surco no lo edita."))
    if h[:4] != b"RIFF" or h[8:12] != b"WAVE":
        raise Bad(tr("No es un WAV válido."))
    out, p = [], 12
    while p + 8 <= size:
        f.seek(p)
        c = f.read(8)
        cid, sz = c[:4], struct.unpack_from("<I", c, 4)[0]
        if p + 8 + sz > size:
            if cid != b"data":
                raise Bad(tr("El WAV está incompleto."))
            sz = size - p - 8
        out.append([cid, p + 8, sz])
        p += 8 + sz + (sz & 1)
    return out


def riff_chunk(cid, data):
    return cid + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b"")


WINFO_W = {"title": b"INAM", "artist": b"IART", "album": b"IPRD", "genre": b"IGNR", "year": b"ICRD", "track": b"ITRK"}


def wav_set_tags(path, changes):
    """WAV: escribe LIST/INFO (lo que admite) y un bloque «id3 » con todos los campos."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        chunks = riff_chunks(f, size)
        small = {i: (f.seek(off), f.read(sz))[1] for i, (cid, off, sz) in enumerate(chunks)
                 if cid in (b"LIST", b"id3 ", b"ID3 ")}
    cur = read_tags(path, size)
    info_i = next((i for i, d in small.items() if chunks[i][0] == b"LIST" and d[:4] == b"INFO"), None)
    id3_i = next((i for i in small if chunks[i][0] in (b"id3 ", b"ID3 ")), None)
    seed = {k: (str(cur[k]) if k in cur else "") for k in TAG_FIELDS}
    # INFO: solo sus campos; si no existía, se siembra con lo que ya se ve
    sub = riff_sub(small[info_i][4:]) if info_i is not None else []
    want = {**({k: v for k, v in seed.items() if k in WINFO_W} if info_i is None else {}),
            **{k: v for k, v in changes.items() if k in WINFO_W}}
    drop = {WINFO_W[k] for k in want} | ({b"IPRT"} if "track" in want else set())
    sub = [(k, v) for k, v in sub if k not in drop] + [(WINFO_W[k], v.encode("utf-8")) for k, v in want.items() if v]
    info = b"INFO" + b"".join(riff_chunk(k, v + b"\0") for k, v in sub)
    # id3: todos los campos
    if id3_i is not None:
        d = small[id3_i]
        if d[:3] != b"ID3" or d[3] not in (3, 4) or d[5] & 0xC0:
            raise Bad(ID3_BAD)
        ver, body = d[3], d[10:10 + syncsafe(d[6:10])]
        frames = id3_build(body, ver, changes)
    else:
        ver = 4
        frames = id3_build(b"", 4, {**{k: v for k, v in seed.items() if v}, **changes})
    tag = b"ID3" + bytes([ver, 0, 0]) + ss_bytes(len(frames)) + frames
    if info_i is None:
        chunks.append([b"LIST", None, 0]); info_i = len(chunks) - 1
    if id3_i is None:
        chunks.append([b"id3 ", None, 0]); id3_i = len(chunks) - 1
    new = {info_i: info, id3_i: tag}

    def build(tmp):
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            dst.write(b"RIFF\0\0\0\0WAVE")
            for i, (cid, off, sz) in enumerate(chunks):
                if i in new:
                    dst.write(riff_chunk(cid, new[i]))
                    continue
                dst.write(cid + struct.pack("<I", sz))
                src.seek(off)
                left = sz
                while left > 0:
                    b = src.read(min(1 << 20, left))
                    if not b:
                        raise Bad(tr("No pude leer el WAV completo."))
                    dst.write(b)
                    left -= len(b)
                if sz & 1:
                    dst.write(b"\0")
            total = dst.tell()
            if total - 8 >= 1 << 32:
                raise Bad(tr("El WAV quedaría de más de 4 GB."))
            dst.seek(4)
            dst.write(struct.pack("<I", total - 8))
            dst.flush()
            os.fsync(dst.fileno())

    def check(tmp):
        if not tags_ok(read_tags(tmp, os.path.getsize(tmp), ext=".wav"), changes):
            raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))

    safe_rewrite(path, build, check)


MP4W = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART", "year": "\xa9day",
        "genre": "\xa9gen", "track": "trkn", "disc": "disk"}
MP4_CONT = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts", b"udta", b"dinf"}


def atoms(b, s, e):
    """Átomos entre s y e: [(tipo, inicio, inicio de datos, fin)]."""
    out = []
    while s + 8 <= e:
        sz, t, h = struct.unpack_from(">I", b, s)[0], bytes(b[s + 4:s + 8]), 8
        if sz == 1:
            sz, h = struct.unpack_from(">Q", b, s + 8)[0], 16
        elif sz == 0:
            sz = e - s
        if sz < h or s + sz > e:
            raise Bad(tr("El M4A tiene una estructura que Surco no entiende."))
        out.append((t, s, s + h, s + sz))
        s += sz
    return out


def atom(t, payload):
    if len(payload) + 8 >= 1 << 32:
        raise Bad(tr("Átomo demasiado grande."))
    return struct.pack(">I", len(payload) + 8) + t + payload


def mp4_top(path):
    """Átomos de nivel superior leyendo solo las cabeceras: [(tipo, inicio, fin)]."""
    size, out, pos = os.path.getsize(path), [], 0
    with open(path, "rb") as f:
        while pos + 8 <= size:
            f.seek(pos)
            h = f.read(16)
            sz, t = struct.unpack_from(">I", h, 0)[0], h[4:8]
            if sz == 1:
                sz = struct.unpack_from(">Q", h, 8)[0]
            elif sz == 0:
                sz = size - pos
            if sz < 8 or pos + sz > size:
                raise Bad(tr("El M4A está incompleto."))
            out.append((t, pos, pos + sz))
            pos += sz
    return out


def mp4_item(name, value, old=None):
    if name in ("trkn", "disk"):
        total = 0
        # átomo + data (8 + 8) + tipo y locale (8) + 00 00 NN NN TT TT: conserva el total (pista 3 de 12)
        if old is not None and len(old) >= 30:
            total = struct.unpack_from(">H", old, 28)[0]
        payload = struct.pack(">HHH", 0, int(value), total) + (b"\0\0" if name == "trkn" else b"")
        return atom(name.encode("latin1"), atom(b"data", struct.pack(">II", 0, 0) + payload))
    return atom(name.encode("latin1"), atom(b"data", struct.pack(">II", 1, 0) + value.encode("utf-8")))


def mp4_ilst(payload, changes):
    kids = atoms(payload, 0, len(payload))
    names = {MP4W[k].encode("latin1") for k in changes} | ({b"gnre"} if "genre" in changes else set())
    old = {t: payload[s:e] for t, s, _, e in kids}
    out = b"".join(payload[s:e] for t, s, _, e in kids if t not in names)
    for k, v in changes.items():
        if v:
            n = MP4W[k]
            out += mp4_item(n, v, old.get(n.encode("latin1")))
    return out


HDLR_MDIR = atom(b"hdlr", b"\0" * 8 + b"mdirappl" + b"\0" * 9)


def mp4_set_child(payload, path, leaf):
    """Reemplaza (o crea) el hijo path[0] dentro de payload y sigue bajando; leaf(payload) -> payload nuevo."""
    name = path[0]
    kids = atoms(payload, 0, len(payload))
    hit = next((k for k in kids if k[0] == name), None)
    if hit:
        inner = payload[hit[2]:hit[3]]
    else:
        inner = b"\0\0\0\0" + HDLR_MDIR if name == b"meta" else b""
    pre, body = (inner[:4], inner[4:]) if name == b"meta" else (b"", inner)
    body = mp4_set_child(body, path[1:], leaf) if len(path) > 1 else leaf(body)
    new = atom(name, pre + body)
    if hit:
        return payload[:hit[1]] + new + payload[hit[3]:]
    return payload + new


def mp4_offsets(b, s, e, fn):
    """Llama fn(pos, ancho) por cada entrada de stco (4 bytes) y co64 (8 bytes) dentro de moov."""
    for t, a, p, q in atoms(b, s, e):
        if t in MP4_CONT:
            mp4_offsets(b, p, q, fn)
        elif t in (b"stco", b"co64"):
            n, w = struct.unpack_from(">I", b, p + 4)[0], 4 if t == b"stco" else 8
            for i in range(n):
                fn(p + 8 + i * w, w)


def mp4_chunk_sig(path):
    """Huella de los primeros bytes de cada fragmento de audio al que apuntan stco/co64: si los
    desplazamientos quedaran mal, cambia."""
    top = mp4_top(path)
    mv = next(x for x in top if x[0] == b"moov")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(mv[1])
        b = f.read(mv[2] - mv[1])
        offs = []
        mp4_offsets(b, 8, len(b), lambda p, w: offs.append(int.from_bytes(b[p:p + w], "big")))
        for o in offs:
            f.seek(o)
            h.update(f.read(16))
    return h.hexdigest()


def mp4_set_tags(path, changes):
    """M4A (AAC, ALAC): reconstruye moov/udta/meta/ilst. Si moov va antes del audio y cambia de tamaño,
    usa un átomo free vecino para compensar o corrige los desplazamientos de stco/co64."""
    top = mp4_top(path)
    if any(t == b"moof" for t, _, _ in top):
        raise Bad(tr("Este M4A está fragmentado; Surco no lo edita."))
    mi = [i for i, x in enumerate(top) if x[0] == b"moov"]
    if len(mi) != 1:
        raise Bad(tr("El M4A no tiene un moov válido."))
    mi = mi[0]
    _, ms, me = top[mi]
    with open(path, "rb") as f:
        f.seek(ms)
        moov = f.read(me - ms)
    hl = 16 if struct.unpack_from(">I", moov, 0)[0] == 1 else 8
    body = mp4_set_child(moov[hl:], [b"udta", b"meta", b"ilst"], lambda p: mp4_ilst(p, changes))
    new = bytearray(atom(b"moov", body))
    delta = len(new) - (me - ms)
    before_audio = any(t == b"mdat" and a > ms for t, a, _ in top)
    pieces = [(t, a, e) for t, a, e in top]  # se copian tal cual salvo moov (y un free vecino)
    repl = {mi: bytes(new)}
    if delta and before_audio:
        nx = mi + 1 if mi + 1 < len(top) and top[mi + 1][0] in (b"free", b"skip") else None
        fsz = top[nx][2] - top[nx][1] if nx is not None else 0
        if nx is not None and fsz - delta >= 8:
            repl[nx] = atom(b"free", b"\0" * (fsz - delta - 8))
        elif nx is None and delta <= -8:
            repl[mi] = bytes(new) + atom(b"free", b"\0" * (-delta - 8))
        else:
            if nx is not None:
                repl[nx] = b""  # el free se va y los desplazamientos se corrigen
                delta -= fsz

            def fix(p, w):
                v = int.from_bytes(new[p:p + w], "big") + delta
                if v < 0 or v >= 1 << (8 * w):
                    raise Bad(tr("No pude ajustar los desplazamientos del M4A."))
                new[p:p + w] = v.to_bytes(w, "big")
            mp4_offsets(new, 8, len(new), fix)
            repl[mi] = bytes(new)
    sig = mp4_chunk_sig(path)

    def build(tmp):
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            for i, (t, a, e) in enumerate(pieces):
                if i in repl:
                    dst.write(repl[i])
                    continue
                src.seek(a)
                left = e - a
                while left > 0:
                    b = src.read(min(1 << 20, left))
                    if not b:
                        raise Bad(tr("No pude leer el M4A completo."))
                    dst.write(b)
                    left -= len(b)
            dst.flush()
            os.fsync(dst.fileno())

    def check(tmp):
        if mp4_chunk_sig(tmp) != sig:
            raise Bad(tr("El audio quedaría desalineado; no toqué el archivo."))
        if not tags_ok(read_tags(tmp, os.path.getsize(tmp), ext=".m4a"), changes):
            raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))

    safe_rewrite(path, build, check)


def _ogg_table():
    t = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else r << 1
        t.append(r & 0xFFFFFFFF)
    return t


OGG_T = _ogg_table()


def ogg_crc_slow(data):
    """CRC-32 de Ogg (polinomio 0x04C11DB7, sin reflejar, inicio 0), con el campo CRC en ceros."""
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFFFFFF) ^ OGG_T[(c >> 24) ^ b]
    return c


BITREV = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def ogg_crc(data):
    """Lo mismo que ogg_crc_slow, ~50 veces más rápido: es el CRC-32 reflejado de zlib sobre los bytes con
    los bits invertidos (con inicio 0 y sin la inversión final), y el resultado también invertido."""
    r = ~zlib.crc32(bytes(data).translate(BITREV), 0xFFFFFFFF) & 0xFFFFFFFF
    return int(f"{r:032b}"[::-1], 2)


def ogg_page(f):
    """Lee la página siguiente: (cabecera de 27 bytes, tabla de segmentos, datos) o None al final."""
    h = f.read(27)
    if not h:
        return None
    if len(h) < 27 or h[:4] != b"OggS":
        raise Bad(tr("El Ogg está dañado o incompleto."))
    lace = f.read(h[26])
    data = f.read(sum(lace))
    if len(lace) < h[26] or len(data) < sum(lace):
        raise Bad(tr("El Ogg está incompleto."))
    return h, lace, data


def ogg_headers(f):
    """Paquetes de cabecera de un Ogg Vorbis u Opus: (tipo, paquetes, posición del primer audio, serie)."""
    f.seek(0)
    pkts, cur, need, kind, serial = [], b"", None, None, None
    while True:
        pg = ogg_page(f)
        if pg is None:
            raise Bad(tr("El Ogg no tiene cabeceras completas."))
        h, lace, data = pg
        sr = h[14:18]
        if serial is None:
            serial = sr
        elif sr != serial:
            raise Bad(tr("Este Ogg tiene varios flujos; Surco no lo edita."))
        p = 0
        for n in lace:
            cur += data[p:p + n]; p += n
            if n < 255:
                pkts.append(cur); cur = b""
                if need is None:
                    if pkts[0][:7] == b"\x01vorbis":
                        kind, need = "vorbis", 3
                    elif pkts[0][:8] == b"OpusHead":
                        kind, need = "opus", 2
                    else:
                        raise Bad(tr("Surco solo edita Ogg con Vorbis u Opus."))
        if need and len(pkts) >= need:
            if len(pkts) > need or cur:
                raise Bad(tr("Las cabeceras de este Ogg no terminan su página; Surco no lo edita."))
            return kind, pkts, f.tell(), serial


def ogg_comment_split(kind, pkt):
    """(lista de comentarios, vendor, lo que sigue a la lista) del paquete de comentarios."""
    p = 7 if kind == "vorbis" else 8
    vl = struct.unpack_from("<I", pkt, p)[0]; vendor = pkt[p + 4:p + 4 + vl]; p += 4 + vl
    n = struct.unpack_from("<I", pkt, p)[0]; p += 4
    out = []
    for _ in range(n):
        ln = struct.unpack_from("<I", pkt, p)[0]; p += 4
        out.append(pkt[p:p + ln]); p += ln
    return out, vendor, pkt[p:]


def ogg_pages_for(packets, serial, seq0, bos):
    """Empaqueta paquetes de cabecera en páginas nuevas (granule 0 donde termina un paquete, -1 si no)."""
    segs = []
    for pk in packets:
        segs.append([pk[i:i + 255] for i in range(0, len(pk) - len(pk) % 255, 255)] + [pk[len(pk) - len(pk) % 255:]])
    pages, seq, cont = [], seq0, False
    flat = [(seg, i == len(ss) - 1) for ss in segs for i, seg in enumerate(ss)]
    while flat:
        chunk, flat = flat[:255], flat[255:]
        ends = any(last for _, last in chunk)
        h = bytearray(b"OggS\0" + bytes([(1 if cont else 0) | (2 if bos and seq == seq0 else 0)]))
        h += struct.pack("<q", 0 if ends else -1) + serial + struct.pack("<I", seq) + b"\0\0\0\0" + bytes([len(chunk)])
        h += bytes(len(seg) for seg, _ in chunk)
        pg = bytes(h) + b"".join(seg for seg, _ in chunk)
        pg = pg[:22] + struct.pack("<I", ogg_crc(pg)) + pg[26:]
        pages.append(pg)
        cont = not chunk[-1][1]
        seq += 1
    return pages


def ogg_set_tags(path, changes):
    """Ogg Vorbis/Opus: reemplaza el paquete de comentarios, repagina las cabeceras y renumera las páginas
    de audio (con su CRC). El contenido de las páginas de audio no cambia."""
    with open(path, "rb") as f:
        kind, pkts, audio_at, serial = ogg_headers(f)
    comments, vendor, rest = ogg_comment_split(kind, pkts[1])
    comments = vorbis_edit(comments, changes)
    head = b"\x03vorbis" if kind == "vorbis" else b"OpusTags"
    body = struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments)) + b"".join(
        struct.pack("<I", len(c)) + c for c in comments)
    pkts = [pkts[0], head + body + (rest if kind == "opus" else b"\x01")] + pkts[2:]
    new_head = ogg_pages_for(pkts[:1], serial, 0, True) + ogg_pages_for(pkts[1:], serial, 1, False)

    def build(tmp):
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            for pg in new_head:
                dst.write(pg)
            seq = len(new_head)
            src.seek(audio_at)
            while True:
                pg = ogg_page(src)
                if pg is None:
                    break
                h, lace, data = pg
                if h[14:18] != serial:
                    raise Bad(tr("Este Ogg tiene varios flujos; Surco no lo edita."))
                out = bytearray(h + lace + data)
                out[18:22] = struct.pack("<I", seq)
                out[22:26] = b"\0\0\0\0"
                out[22:26] = struct.pack("<I", ogg_crc(out))
                dst.write(out)
                seq += 1
            dst.flush()
            os.fsync(dst.fileno())

    ext = os.path.splitext(path)[1].lower()

    def check(tmp):
        if not tags_ok(read_tags(tmp, os.path.getsize(tmp), ext=ext), changes):
            raise Bad(tr("La etiqueta no quedó como esperaba; no toqué el archivo."))

    safe_rewrite(path, build, check)


WRITERS = {".flac": flac_set_comments, ".mp3": mp3_set_tags, ".aac": mp3_set_tags, ".wav": wav_set_tags,
           ".wave": wav_set_tags, ".m4a": mp4_set_tags, ".mp4": mp4_set_tags, ".ogg": ogg_set_tags,
           ".oga": ogg_set_tags, ".opus": ogg_set_tags}


def write_tags(path, changes):
    """Escribe los campos pedidos (TAG_FIELDS; "" borra) en el archivo, de forma segura."""
    changes = norm_changes(changes)
    if not changes:
        return
    ext = os.path.splitext(path)[1].lower()
    w = WRITERS.get(ext)
    if not w:
        raise Bad(tr("Surco no sabe escribir etiquetas en este formato."))
    w(path, changes)


# ---------------------------------------------------------------- complemento: revisar metadatos
# La revisión local no usa internet; comparar con MusicBrainz es aparte y a pedido. Nada se escribe sin que
# el usuario marque el cambio, y cada lote se puede deshacer durante UNDO_DAYS días.
META = {"job": False, "done": 0, "total": 0, "error": "", "last_batch": "", "results": {}, "albums": [], "ok": 0,
        "version": -1, "dups": None}
META_LOCK = threading.Lock()
UNDO_DAYS = 30


def current_fields(path):
    o = read_tags(path, os.path.getsize(path))
    return {k: str(o[k]) for k in TAG_FIELDS if o.get(k)}


JUNK = re.compile(r"\s*(\[explicit\]|\(explicit\)|\*\*bonus track\*\*)\s*", re.I)
PREFIX = re.compile(r"^\s*(\d{1,3})\s*[-.–_)]\s*")
ISSUE_TEXT = {"notitle": tr("sin título"), "prefix": tr("número en el título"), "junk": tr("título con [Explicit]"),
              "notrack": tr("sin número de pista"), "duptrack": tr("números de pista repetidos"), "noalbum": tr("sin nombre de disco"),
              "aa": tr("artista del álbum distinto"), "year": tr("año distinto"), "noartist": tr("sin artista"), "nocover": tr("sin portada"),
              "mb": tr("diferencias con MusicBrainz")}
WARN_TEXT = {"duptrack": tr("Hay números de pista repetidos en este disco."), "nocover": tr("El disco no tiene portada."),
             "aa": tr("Las pistas tienen artistas del álbum muy distintos; no hay uno que predomine."),
             "year": tr("Las pistas tienen años muy distintos; no hay uno que predomine.")}


def meta_ignored():
    with DBLOCK:
        return {r[0] for r in CON.execute("SELECT album_key FROM meta_ignore")}


def meta_ignore(aid, on):
    with DBLOCK:
        if on:
            CON.execute("INSERT OR IGNORE INTO meta_ignore VALUES(?)", (aid,))
        else:
            CON.execute("DELETE FROM meta_ignore WHERE album_key=?", (aid,))
        CON.commit()
    META["version"] = -1  # que la próxima revisión lo tome en cuenta


def review_album(T, has_cover):
    """Propuestas y avisos de un disco: [{track_id, path, title, proposals, warnings}], códigos de problema."""
    rows = [{"track_id": t["id"], "path": t["path"], "title": t["title"], "proposals": [], "warnings": []} for t in T]
    codes = []

    def prop(i, field, new, code):
        now = T[i]["raw"][field]
        rows[i]["proposals"].append({"field": field, "now": "" if now is None else str(now), "new": str(new),
                                     "why": ISSUE_TEXT[code], "source": "local"})
        codes.append(code)

    def majority(field, code):
        vals = [str(t["raw"][field] or "") for t in T]
        if len(set(vals)) <= 1:
            return
        best = most(v for v in vals if v)
        if vals.count(best) * 2 >= len(vals):
            for i, v in enumerate(vals):
                if v != best:
                    prop(i, field, best, code)
        else:
            codes.append(code)
            rows[0]["warnings"].append(WARN_TEXT[code])

    for i, t in enumerate(T):
        raw = t["raw"]
        if not raw["title"]:
            if t["title"]:
                prop(i, "title", t["title"], "notitle")
        else:
            new, code = raw["title"], None
            m = PREFIX.match(new)
            num = raw["track"] or t["track"]
            if m and num and int(m.group(1)) == num and PREFIX.sub("", new).strip():
                new, code = PREFIX.sub("", new), "prefix"
            cleaned = re.sub(r"\s{2,}", " ", JUNK.sub(" ", new)).strip()
            if cleaned != new:
                new, code = cleaned, code or "junk"
            if new != raw["title"] and new:
                prop(i, "title", new, code)
        if not raw["track"] and t["track"]:
            prop(i, "track", t["track"], "notrack")
        if not raw["album"] and t["altitle"] != tr("Sin título"):
            prop(i, "album", t["altitle"], "noalbum")
        if not raw["artist"]:
            who = most(x["raw"]["albumartist"] for x in T) or t["alartist"]
            if who not in (tr("Artista desconocido"), tr("Varios artistas")):
                prop(i, "artist", who, "noartist")
    majority("albumartist", "aa")
    majority("year", "year")
    seen = {}
    for t in T:
        if t["track"]:
            seen.setdefault((t["disc"] or 1, t["track"]), []).append(t)
    if any(len(v) > 1 for v in seen.values()):
        codes.append("duptrack")
        rows[0]["warnings"].append(WARN_TEXT["duptrack"])
    if not has_cover:
        codes.append("nocover")
        rows[0]["warnings"].append(WARN_TEXT["nocover"])
    return rows, codes


def meta_review():
    """Revisa toda la biblioteca sin internet. Guarda el detalle por disco en META["results"]."""
    lib = build_library()
    with META_LOCK:
        if META["version"] == lib["version"]:
            return {"albums": META["albums"], "ok": META["ok"], "version": META["version"]}
        groups = {}
        for t in here_only(lib):
            groups.setdefault(t["aid"], []).append(t)
        ignored = meta_ignored()
        albums, results, ok = [], {}, 0
        for aid, T in groups.items():
            if aid in ignored:
                continue
            T.sort(key=lambda t: (t["disc"] or 1, t["track"] or 999, t["path"]))
            rows, codes = review_album(T, aid in lib["covers"])
            old = META["results"].get(aid) or []
            mb = {(r["track_id"], p["field"]): p for r in old for p in r["proposals"] if p["source"] == "mb"}
            raws = {t["id"]: t["raw"] for t in T}
            for r in rows:  # lo que ya se trajo de MusicBrainz sigue ahí tras un escaneo, salvo lo ya aplicado
                cur = raws.get(r["track_id"]) or {}
                left = [p for (tid_, f), p in mb.items() if tid_ == r["track_id"] and str(cur.get(f) or "") != p["new"]]
                r["proposals"] += left
                codes += ["mb"] * len(left)
            if not codes:
                ok += 1
                continue
            results[aid] = rows
            counts = {}
            for c in codes:
                counts[c] = counts.get(c, 0) + 1
            albums.append({"id": aid, "artist": T[0]["alartist"], "title": T[0]["altitle"], "cover": aid in lib["covers"],
                           "issues": [{"code": c, "text": ISSUE_TEXT[c], "n": n} for c, n in counts.items()],
                           "fixes": sum(len(r["proposals"]) for r in rows)})
        albums.sort(key=lambda a: (a["artist"].lower(), a["title"].lower()))
        META.update(albums=albums, results=results, ok=ok, version=lib["version"])
        return {"albums": albums, "ok": ok, "version": lib["version"]}


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def meta_dups():
    """Busca archivos idénticos (byte por byte). Solo lee los que comparten tamaño con otro; nunca borra nada."""
    sizes = {}
    for t in here_only():
        sizes.setdefault(t["size"], []).append(t)
    cand = [t for g in sizes.values() if len(g) > 1 for t in g]
    META.update(done=0, total=len(cand), error="", dups=None)
    groups, bad = {}, 0
    for t in cand:
        try:
            groups.setdefault(file_sha(t["path"]), []).append(t)
        except OSError:
            bad += 1
        META["done"] += 1
    if bad:
        META["error"] = tr("No pude leer 1 archivo.") if bad == 1 else tr("No pude leer {0} archivos.", bad)
    dups = [{"size": g[0]["size"], "files": [{"title": t["title"], "artist": t["alartist"], "path": t["path"]}
                                             for t in sorted(g, key=lambda t: t["path"])]}
            for g in groups.values() if len(g) > 1]
    dups.sort(key=lambda d: d["files"][0]["path"].lower())
    META["dups"] = dups


def meta_csv():
    """La revisión como CSV: una fila por propuesta o aviso. Con BOM, para que Excel respete los acentos."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([tr("Artista"), tr("Disco"), tr("Pista"), tr("Campo"), tr("Ahora"), tr("Propuesto"), tr("Motivo"), tr("Archivo")])
    for a in meta_review()["albums"]:
        for t in META["results"].get(a["id"], []):
            base = [a["artist"], a["title"], t["title"]]
            rows = [base + [p["field"], p["now"], p["new"], p["why"], t["path"]] for p in t["proposals"]]
            rows += [base[:2] + ["", "", "", "", x, os.path.dirname(t["path"])] for x in t["warnings"]]
            for row in rows:  # una etiqueta que empieza con «=» no debe correr como fórmula en la hoja de cálculo
                w.writerow(["'" + v if v[:1] in ("=", "+", "-", "@") else v for v in map(str, row)])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def meta_cfg():
    c = load_config().get("meta") or {}
    return {"enabled": bool(c.get("enabled")), "mb": bool(c.get("mb"))}


def meta_set(**kw):
    cfg = load_config()
    cfg["meta"] = {**meta_cfg(), **kw}
    save_config(cfg)


def album_tracks(aid):
    T = sorted((t for t in here_only() if t["aid"] == aid),
               key=lambda t: (t["disc"] or 1, t["track"] or 999, t["path"]))
    if not T:
        raise Bad(tr("No encontré ese disco."))
    return T


def meta_detail(aid):
    """Detalle de un disco (aunque no tenga problemas, para poder compararlo con MusicBrainz)."""
    meta_review()
    if aid not in META["results"]:
        T = album_tracks(aid)
        META["results"][aid] = review_album(T, aid in build_library()["covers"])[0]
    T = {t["id"]: t for t in album_tracks(aid)}
    rows = [{**r, "track": T[r["track_id"]]["track"], "disc": T[r["track_id"]]["disc"]} for r in META["results"][aid]
            if r["track_id"] in T]
    return {"id": aid, "tracks": rows, "mb": META.setdefault("mb", {}).get(aid)}


def mb_credit(ac):
    return "".join(a.get("name", "") + a.get("joinphrase", "") for a in ac or []).strip()


def meta_mb(aid, skip=0):
    """Busca el disco en MusicBrainz y agrega propuestas (desmarcadas en la interfaz) donde difiere."""
    if not (meta_cfg()["enabled"] and meta_cfg()["mb"]):
        raise Bad(tr("Activa «Comparar con MusicBrainz» en Configuración primero."))
    T = album_tracks(aid)
    artist, album = T[0]["alartist"], T[0]["altitle"]
    q = f'artist:"{artist.replace(chr(34), "")}" AND release:"{album.replace(chr(34), "")}"'
    found = fetch_json(f"{MB_BASE}/ws/2/release/?query={quote(q)}&fmt=json&limit=5", mb=True, need="meta").get("releases") or []
    if not found:
        raise Bad(tr("MusicBrainz no tiene un disco con ese artista y nombre."))
    found.sort(key=lambda r: (r.get("track-count") == len(T), r.get("score", 0)), reverse=True)
    if skip >= len(found):
        raise Bad(tr("No hay más resultados en MusicBrainz."))
    rel = fetch_json(f"{MB_BASE}/ws/2/release/{quote(found[skip]['id'])}?inc=recordings+artist-credits&fmt=json",
                     mb=True, need="meta")
    media = rel.get("media") or []
    mbt = [{"title": tr.get("title") or "", "artist": mb_credit(tr.get("artist-credit")), "track": tr.get("position") or 0,
            "disc": m.get("position") or 1, "len": (tr.get("length") or 0) / 1000}
           for m in media for tr in m.get("tracks") or []]
    pairs = []
    if len(mbt) == len(T):
        pairs = list(zip(T, mbt))
    else:
        free = list(mbt)
        for t in T:
            hit = next((m for m in free if nkey(m["title"]) == nkey(t["title"])
                        and (not m["len"] or not t["duration"] or abs(m["len"] - t["duration"]) <= 3)), None)
            if hit:
                free.remove(hit)
                pairs.append((t, hit))
    diff = sum(abs(m["len"] - (t["duration"] or 0)) for t, m in pairs if m["len"])

    def alike(a, b):  # «Dos» y «Dos (Remix)» cuentan como el mismo título
        a, b = nkey(a), nkey(b)
        return bool(a and b) and (a in b or b in a)
    same_titles = sum(alike(m["title"], t["title"]) for t, m in pairs) / max(1, len(T))
    score = 40 * (len(mbt) == len(T)) - 2 * min(diff, 30) + 30 * same_titles
    year = (rel.get("date") or "")[:4]
    aa = mb_credit(rel.get("artist-credit"))
    meta_detail(aid)  # asegura que el disco tenga su detalle aunque no tenga problemas locales
    rows = {r["track_id"]: r for r in META["results"][aid]}
    for r in rows.values():
        r["proposals"] = [p for p in r["proposals"] if p["source"] != "mb"]
    added = 0
    for t, m in pairs:
        want = {"title": m["title"], "artist": m["artist"], "album": rel.get("title") or "", "albumartist": aa,
                "track": m["track"], "year": year}
        if len(media) > 1:
            want["disc"] = m["disc"]
        r = rows[t["id"]]
        for f, v in want.items():
            now = t["raw"][f]
            if v in ("", 0) or str(now or "") == str(v):
                continue
            r["proposals"].append({"field": f, "now": "" if now is None else str(now), "new": str(v),
                                   "why": tr("según MusicBrainz"), "source": "mb"})
            added += 1
    match = {"title": rel.get("title") or "", "artist": aa, "date": rel.get("date") or "",
             "url": f"https://musicbrainz.org/release/{rel.get('id', '')}", "skip": skip,
             "score": "alta" if score >= 60 else "media" if score >= 35 else "baja"}
    META.setdefault("mb", {})[aid] = match
    return {"match": match, "proposals_added": added}


def meta_apply(items):
    """Escribe cada {"path", "changes"} (solo pistas de la biblioteca) y guarda lo anterior para deshacer.
    Devuelve el id del lote."""
    known = {t["path"] for t in here_only()}
    batch = time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex()
    fails, first, was = 0, "", path_keys()
    META.update(done=0, total=len(items), error="")
    try:
        for it in items:
            path, changes, row = it.get("path"), it.get("changes") or {}, None
            try:
                if path not in known:
                    raise Bad(tr("Esa pista no está en tu biblioteca."))
                changes = norm_changes(changes)
                if changes:
                    o = read_tags(path, os.path.getsize(path))
                    multi = [k for k in changes if k in o.get("_multi", ())]
                    if multi:
                        raise Bad(tr("tiene varios valores en un campo; Surco no lo cambia para no perder ninguno."))
                    before = {k: str(o[k]) if o.get(k) else "" for k in changes}
                    with DBLOCK:  # lo de antes queda guardado ANTES de escribir, por si Surco se cierra a la mitad
                        row = CON.execute("INSERT INTO meta_undo VALUES(?,?,?,?,?)",
                                          (batch, path, json.dumps(before, ensure_ascii=False),
                                           json.dumps(changes, ensure_ascii=False), time.time())).lastrowid
                        CON.commit()
                    write_tags(path, changes)
                    reindex(path)
            except Exception as e:
                if row is not None:
                    with DBLOCK:
                        CON.execute("DELETE FROM meta_undo WHERE rowid=?", (row,))
                        CON.commit()
                fails += 1
                msg = str(e) if isinstance(e, Bad) else getattr(e, "strerror", None) or tr("error inesperado al escribir")
                first = first or f"{os.path.basename(str(path))}: {msg}"
            META["done"] += 1
    finally:
        follow_keys(was)
        if fails:
            META["error"] = (tr("1 archivo no se pudo cambiar.") if fails == 1 else tr("{0} archivos no se pudieron cambiar.", fails)) + " " + first
        META["last_batch"] = batch
    return batch


def meta_undo(batch):
    """Vuelve a poner los valores de antes en cada archivo del lote que siga como Surco lo dejó."""
    with DBLOCK:
        rows = [dict(r) for r in CON.execute("SELECT * FROM meta_undo WHERE batch=?", (batch,))]
    restored, skipped, was = 0, 0, path_keys()
    for r in rows:
        try:
            after = json.loads(r["after"])
            if not os.path.exists(r["path"]) or not tags_ok(read_tags(r["path"], os.path.getsize(r["path"])), after):
                skipped += 1  # alguien lo cambió después: no se pisa
                continue
            write_tags(r["path"], json.loads(r["before"]))
            reindex(r["path"])
            restored += 1
        except Exception:
            skipped += 1
    follow_keys(was)
    with DBLOCK:
        CON.execute("DELETE FROM meta_undo WHERE batch=?", (batch,))
        CON.commit()
    return {"restored": restored, "skipped": skipped}


def meta_history():
    with DBLOCK:
        CON.execute("DELETE FROM meta_undo WHERE time<?", (time.time() - UNDO_DAYS * 86400,))
        CON.commit()
        rows = CON.execute("SELECT batch, MIN(time) t, COUNT(*) n, GROUP_CONCAT(after, '\n') a FROM meta_undo "
                           "GROUP BY batch ORDER BY t DESC LIMIT 50").fetchall()
    out = []
    for r in rows:
        fields = set()
        for line in (r["a"] or "").split("\n"):
            try:
                fields |= set(json.loads(line))
            except ValueError:
                pass
        names = {"title": tr("título"), "artist": tr("artista"), "album": tr("disco"), "albumartist": tr("artista del álbum"),
                 "track": tr("número"), "disc": tr("disco n.º"), "year": tr("año"), "genre": tr("género")}
        out.append({"batch": r["batch"], "time": r["t"], "files": r["n"],
                    "summary": ", ".join(names.get(f, f) for f in TAG_FIELDS if f in fields)})
    return out


# ---------------------------------------------------------------- complemento: actualizaciones
# Apagado por defecto. Encendido, pregunta a GitHub por la última versión publicada (no envía nada del
# usuario), y si el usuario lo pide la baja, verifica su huella SHA-256 contra la que publica GitHub y se
# reemplaza. Una carpeta con git (la del desarrollador) solo recibe el aviso.
GH_API = os.environ.get("SURCO_GH_API", "https://api.github.com/repos/Aaron2711-lol/Surco")
GH_PAGE = "https://github.com/Aaron2711-lol/Surco/releases/latest"
UPD_EVERY = 12 * 3600
UPD = {"checking": False, "latest": None, "notes": "", "asset": None, "state": "idle", "progress": 0, "error": "",
       "staged": "", "wake": threading.Event()}
UPD_LOCK = threading.Lock()
SOURCE_EXTRA = ("Surco.bat", "README.md", "LICENSE", "install.sh")


def upd_cfg():
    c = load_config().get("updates") or {}
    return {"enabled": bool(c.get("enabled")), "auto": bool(c.get("auto")), "last": float(c.get("last") or 0)}


def upd_set(**kw):
    cfg = load_config()
    cfg["updates"] = {**upd_cfg(), **kw}
    save_config(cfg)


def vtuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("vV").split("."))
    except ValueError:
        return (0,)


def install_kind():
    if FROZEN:
        return "exe" if os.access(Path(sys.executable).parent, os.W_OK) else "readonly"
    if (APP_DIR / ".git").exists():
        return "git"
    return "source" if os.access(APP_DIR, os.W_OK) else "readonly"


def asset_name():
    if not FROZEN:
        return "Surco-codigo.zip"
    s = platform.system()
    if s == "Windows":
        return "Surco-windows-x64.exe"
    if s == "Darwin":
        return "Surco-macos-arm64" if platform.machine() == "arm64" else "Surco-macos-intel"
    return "Surco-linux-x86_64"


def staged_path():
    return str(Path(sys.executable).with_name(Path(sys.executable).name + ".surco-nuevo")) if FROZEN \
        else str(APP_DIR / ".surco-nuevo.zip")


def fetch_bytes(url, dest, need, on_progress=None):
    """Baja url a dest (solo con el complemento encendido) y devuelve su SHA-256. Si se corta, borra dest."""
    if not {"updates": upd_cfg}[need]()["enabled"]:
        raise Bad(tr("El complemento está apagado."))
    h = hashlib.sha256()
    try:
        with urlopen(Request(url, headers={"User-Agent": f"Surco/{VERSION}"}), timeout=30) as r, open(dest, "wb") as f:
            total, got = int(r.headers.get("Content-Length") or 0), 0
            while True:
                b = r.read(1 << 16)
                if not b:
                    break
                f.write(b); h.update(b); got += len(b)
                if on_progress:
                    on_progress(got, total)
            if total and got != total:
                raise Bad(tr("La descarga se cortó. Inténtalo de nuevo."))
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        if os.path.exists(dest):
            os.remove(dest)
        raise
    return h.hexdigest()


def upd_check():
    """Pregunta a GitHub por la última versión. Lanza Bad si el complemento está apagado."""
    with UPD_LOCK:
        if UPD["checking"]:
            return
        UPD["checking"] = True
    try:
        d = fetch_json(GH_API + "/releases/latest", need="updates")
        tag = str(d.get("tag_name") or "")
        if vtuple(tag) > vtuple(VERSION):
            a = next((x for x in d.get("assets") or [] if x.get("name") == asset_name()), None)
            UPD.update(latest=tag.lstrip("vV"), notes=str(d.get("body") or "")[:4000],
                       asset={"url": a["browser_download_url"], "digest": a.get("digest") or "", "size": a.get("size") or 0}
                       if a else None, error="")
        else:
            UPD.update(latest=None, notes="", asset=None)
        upd_set(last=time.time())
    except Bad:
        raise
    except Exception:
        UPD["error"] = tr("No pude consultar GitHub (¿sin conexión?). Lo intento más tarde.")
    finally:
        UPD["checking"] = False
    if UPD["latest"] and upd_cfg()["auto"] and install_kind() in ("exe", "source") and UPD["state"] in ("idle", "error"):
        upd_download()


def upd_download():
    """Baja la versión nueva junto a la app y verifica su huella. Deja state="ready" o "error"."""
    kind = install_kind()
    if kind not in ("exe", "source"):
        raise Bad(tr("Esta copia de Surco no se puede actualizar desde aquí."))
    a = UPD["asset"]
    if not UPD["latest"] or not a:
        raise Bad(tr("No hay una versión nueva para descargar."))
    dest = staged_path()
    UPD.update(state="downloading", progress=0, error="")
    try:
        want = a["digest"]
        if not want.startswith("sha256:"):
            raise Bad(tr("La versión nueva no trae huella para verificarla; no la instalo."))
        got = fetch_bytes(a["url"], dest, "updates", lambda g, t: UPD.update(progress=int(g * 100 / t) if t else 0))
        if got != want[7:].lower():
            os.remove(dest)
            raise Bad(tr("La descarga no coincide con la versión publicada; no la instalo."))
        UPD.update(state="ready", staged=dest, progress=100)
    except Bad as e:
        UPD.update(state="error", error=str(e))
    except Exception:
        UPD.update(state="error", error=tr("La descarga falló (¿sin conexión?). Inténtalo de nuevo."))


def zip_plan(z):
    """Nombres del ZIP sin la carpeta raíz única; rechaza rutas que salgan de la carpeta."""
    names = [n for n in z.namelist() if not n.endswith("/")]
    roots = {n.split("/", 1)[0] for n in names}
    strip = len(roots) == 1 and all("/" in n for n in names)
    out = {}
    for n in names:
        rel = n.split("/", 1)[1] if strip else n
        parts = rel.replace("\\", "/").split("/")
        if rel.startswith("/") or ".." in parts or ":" in parts[0]:
            raise Bad(tr("La descarga trae rutas peligrosas; no la instalo."))
        out[rel] = n
    if "surco.py" not in out or "web/index.html" not in out:
        raise Bad(tr("La descarga no parece una versión de Surco; no la instalo."))
    return out


def upd_install():
    """Reemplaza el ejecutable o el código por lo descargado (ya verificado). No reinicia."""
    kind = install_kind()
    if kind not in ("exe", "source") or UPD["state"] != "ready" or not os.path.exists(UPD["staged"]):
        raise Bad(tr("No hay una actualización lista para instalar."))
    UPD["state"] = "installing"
    staged = UPD["staged"]
    try:
        if kind == "exe":
            exe = sys.executable
            if platform.system() == "Windows":
                old = exe + ".old"
                if os.path.exists(old):
                    os.remove(old)
                os.replace(exe, old)  # Windows deja renombrar un .exe en uso, no sobrescribirlo
                try:
                    os.replace(staged, exe)
                except OSError:
                    os.replace(old, exe)
                    raise
            else:
                os.chmod(staged, 0o755)
                os.replace(staged, exe)
        else:
            import zipfile
            tmp = APP_DIR / ".surco-nuevo"
            shutil.rmtree(tmp, ignore_errors=True)
            with zipfile.ZipFile(staged) as z:
                plan = zip_plan(z)
                for rel, n in plan.items():
                    dst = tmp / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as src, open(dst, "wb") as out:
                        shutil.copyfileobj(src, out)
            web, old = APP_DIR / "web", APP_DIR / "web.old"
            shutil.rmtree(old, ignore_errors=True)
            if web.exists():
                os.replace(web, old)
            try:
                os.replace(tmp / "web", web)
                os.replace(tmp / "surco.py", APP_DIR / "surco.py")
            except OSError:
                if old.exists():
                    shutil.rmtree(web, ignore_errors=True)
                    os.replace(old, web)
                raise
            for name in SOURCE_EXTRA:
                if (APP_DIR / name).exists() and (tmp / name).exists():
                    os.replace(tmp / name, APP_DIR / name)
            shutil.rmtree(old, ignore_errors=True)
            shutil.rmtree(tmp, ignore_errors=True)
            os.remove(staged)
        UPD.update(state="installed", staged="")
    except Bad as e:
        UPD.update(state="error", error=str(e))
        raise
    except OSError as e:
        UPD.update(state="error", error=tr("No pude reemplazar los archivos: {0}", e.strerror or str(e)))
        raise Bad(UPD["error"])
    finally:
        shutil.rmtree(APP_DIR / ".surco-nuevo", ignore_errors=True)


def upd_cleanup():
    """Al arrancar: borra lo que haya quedado de una actualización anterior."""
    for p in ([sys.executable + ".old", staged_path()] if FROZEN else [str(APP_DIR / ".surco-nuevo.zip")]):
        try:
            os.remove(p)
        except OSError:
            pass
    if not FROZEN:
        shutil.rmtree(APP_DIR / "web.old", ignore_errors=True)
        shutil.rmtree(APP_DIR / ".surco-nuevo", ignore_errors=True)


def upd_worker():
    UPD["wake"].wait(60)
    while True:
        UPD["wake"].clear()
        cfg = upd_cfg()
        if cfg["enabled"] and time.time() - cfg["last"] >= UPD_EVERY:
            try:
                upd_check()
            except Bad:
                pass
        UPD["wake"].wait(600)


def upd_state():
    return {**upd_cfg(), "version": VERSION, "kind": install_kind(), "page": GH_PAGE,
            **{k: UPD[k] for k in ("checking", "latest", "notes", "state", "progress", "error")}}


def bg(fn, *a):
    def run():
        try:
            fn(*a)
        except Bad:
            pass
    threading.Thread(target=run, daemon=True).start()


def upd_post(act, data):
    if act == "config":
        kw = {k: bool(data[k]) for k in ("enabled", "auto") if k in data}
        if kw.get("enabled"):
            kw["last"] = 0  # revisar pronto al encenderlo
        upd_set(**kw)
        if not upd_cfg()["enabled"]:
            UPD.update(latest=None, notes="", asset=None, error="")
        UPD["wake"].set()
        return upd_state()
    if not upd_cfg()["enabled"]:
        raise Bad(tr("Activa el complemento de actualizaciones primero."))
    if act == "check":
        bg(upd_check)
        return {**upd_state(), "checking": True}
    if act == "download":
        if UPD["state"] == "downloading":
            return {**upd_state(), "busy": True}
        if install_kind() not in ("exe", "source"):
            raise Bad(tr("Esta copia de Surco no se puede actualizar desde aquí."))
        UPD["state"] = "downloading"
        bg(upd_download)
        return upd_state()
    if act == "apply":
        if UPD["state"] != "ready":
            raise Bad(tr("La actualización todavía no está lista."))
        if META["job"]:
            raise Bad(tr("Espera a que Surco termine de guardar los metadatos."))

        def go():
            time.sleep(0.4)  # que la respuesta alcance a salir
            try:
                upd_install()
            except Bad:
                return
            restart_after_update()
        threading.Thread(target=go, daemon=True).start()
        return {"ok": True}
    raise Bad(tr("Acción desconocida."))


def meta_state():
    st = {**meta_cfg(), **{k: META[k] for k in ("job", "done", "total", "error", "last_batch")},
          "undo": META.get("undo"), "dups": META["dups"], "history": meta_history(), "mb_on": meta_cfg()["mb"]}
    if st["enabled"]:
        st.update(meta_review())
    return st


def meta_job(fn, *a):
    def run():
        try:
            fn(*a)
        finally:
            META["job"] = False
    with META_LOCK:
        if META["job"]:
            return False
        META["job"] = True
    threading.Thread(target=run, daemon=True).start()
    return True


def meta_post(act, data):
    if act == "config":
        kw = {k: bool(data[k]) for k in ("enabled", "mb") if k in data}
        meta_set(**kw)
        return meta_state()
    if not meta_cfg()["enabled"]:
        raise Bad(tr("Activa «Revisar metadatos» en Configuración primero."))
    if act == "mb":
        try:
            return meta_mb(str(data.get("id", "")), max(0, int(data.get("skip") or 0)))
        except Bad:
            raise
        except Exception:
            raise Bad(tr("No pude consultar MusicBrainz (¿sin conexión?)."))
    if act == "ignore":
        meta_ignore(str(data.get("id", "")), bool(data.get("on", True)))
        return {"ok": True}
    if act == "apply":
        tracks = build_library()["tracks"]
        items = []
        for it in (data.get("items") or [])[:5000]:
            t = tracks.get(str(it.get("id", "")))
            ch = it.get("changes")
            if t and isinstance(ch, dict):
                items.append({"path": t["path"], "changes": {k: v for k, v in ch.items() if k in TAG_FIELDS}})
        if not items:
            raise Bad(tr("No hay cambios seleccionados."))
        META.update(done=0, total=len(items), error="", undo=None)
        return {"ok": True} if meta_job(meta_apply, items) else {"busy": True}
    if act == "dups":
        return {"ok": True} if meta_job(meta_dups) else {"busy": True}
    if act == "undo":
        def undo(b):
            META.update(done=0, total=0, error="")
            META["undo"] = meta_undo(b)
        return {"ok": True} if meta_job(undo, str(data.get("batch", ""))) else {"busy": True}
    raise Bad(tr("Acción desconocida."))


# ---------------------------------------------------------------- complemento: lanzamientos nuevos
# Lo ÚNICO de Surco que usa internet, y solo si el usuario lo activa. La ventana sigue sin poder salir
# (CSP connect-src 'self'): quien consulta MusicBrainz y Deezer es este servidor, y solo con los
# nombres de los artistas que el usuario eligió. No descarga música: solo avisa.
REL = {"checking": False, "error": "", "progress": "", "wake": threading.Event()}
REL_EVERY = 6 * 3600          # revisa cada 6 horas mientras Surco está abierto
REL_RECENT = 45               # días: lo publicado en este lapso (o anunciado a futuro) cuenta como nuevo
UA = "Surco/1.0 (reproductor local; complemento de lanzamientos)"
_mb_last = [0.0]
MB_GAP = 2.5                  # MusicBrainz da 503 si se le consulta más seguido
MB_BASE = os.environ.get("SURCO_MB_BASE", "https://musicbrainz.org")


def rel_cfg():
    c = load_config().get("releases") or {}
    return {"enabled": bool(c.get("enabled")), "artists": [str(a) for a in c.get("artists", [])][:500],
            "last": float(c.get("last") or 0)}


def rel_set(**kw):
    cfg = load_config()
    cfg["releases"] = {**rel_cfg(), **kw}
    save_config(cfg)


def fetch_json(url, mb=False, need="releases"):
    on = {"lyrics": lambda: lyr_cfg()["enabled"], "meta": lambda: meta_cfg()["enabled"] and meta_cfg()["mb"],
          "releases": lambda: rel_cfg()["enabled"], "updates": lambda: upd_cfg()["enabled"]}[need]()
    if not on:  # nunca salir a internet con el complemento apagado
        raise Bad(tr("El complemento está apagado."))
    for intento in range(6):
        if mb:  # MusicBrainz pide como máximo una consulta por segundo
            wait = _mb_last[0] + MB_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _mb_last[0] = time.time()
        try:
            with urlopen(Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=20) as r:
                return json.loads(r.read(4 << 20).decode("utf-8"))
        except HTTPError as e:
            if e.code not in (429, 502, 503) or intento == 5:  # 503/429: el servicio pide bajar el ritmo
                raise
            time.sleep(3 + intento * 3)


def rnorm(s):
    s = nkey(s)
    s = re.sub(r"\s*[\(\[][^\)\]]*(deluxe|edition|edición|remaster|version|versión|expanded|anniversary)[^\)\]]*[\)\]]", "", s)
    return re.sub(r"[^\w]+", "", s)


def same_artist(a, b):
    return rnorm(a) == rnorm(b)


def mb_releases(name, row, since):
    mbid = row["mb_id"]
    if not mbid:
        r = fetch_json("https://musicbrainz.org/ws/2/artist?fmt=json&limit=5&query=" + quote(f'artist:"{name}"'), mb=True)
        best = next((a for a in r.get("artists", []) if int(a.get("score", 0)) >= 90 and same_artist(a.get("name"), name)), None)
        if not best:
            return None, None, []
        mbid, row["mb_name"] = best["id"], best["name"]
    q = f"arid:{mbid} AND firstreleasedate:[{since} TO 2999-12-31]"
    r = fetch_json("https://musicbrainz.org/ws/2/release-group?fmt=json&limit=100&query=" + quote(q), mb=True)
    out = []
    for g in r.get("release-groups", []):
        kind = (g.get("primary-type") or "").lower()
        if kind not in ("album", "ep", "single"):
            continue
        sec = [x.lower() for x in g.get("secondary-types", [])]
        if any(x in sec for x in ("compilation", "live", "remix", "demo", "dj-mix", "mixtape/street")):
            kind = kind + " · " + sec[0]
        out.append({"title": g.get("title"), "kind": kind, "date": g.get("first-release-date") or "",
                    "url": "https://musicbrainz.org/release-group/" + g["id"], "source": "MusicBrainz"})
    return mbid, row.get("mb_name"), out


def dz_releases(name, row, since):
    dzid = row["dz_id"]
    if not dzid:
        r = fetch_json("https://api.deezer.com/search/artist?limit=5&q=" + quote(name))
        best = next((a for a in r.get("data", []) if same_artist(a.get("name"), name)), None)
        if not best:
            return None, None, []
        dzid, row["dz_name"] = str(best["id"]), best["name"]
    r = fetch_json(f"https://api.deezer.com/artist/{dzid}/albums?limit=100")
    out = []
    for a in r.get("data", []):
        d = a.get("release_date") or ""
        if d and d < since:
            continue
        kind = {"album": "album", "ep": "ep", "single": "single", "compile": "album · compilation"}.get(a.get("record_type"), "album")
        out.append({"title": a.get("title"), "kind": kind, "date": d, "url": a.get("link") or "", "source": "Deezer"})
    return dzid, row.get("dz_name"), out


def rel_check():
    cfg = rel_cfg()
    if not cfg["enabled"] or REL["checking"]:
        return
    REL.update(checking=True, error="", progress="")
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 400 * 86400))
    recent = time.strftime("%Y-%m-%d", time.localtime(time.time() - REL_RECENT * 86400))
    errors = 0
    try:
        for i, name in enumerate(cfg["artists"]):
            if not rel_cfg()["enabled"]:
                break
            REL["progress"] = tr("{0} de {1}: {2}", i + 1, len(cfg["artists"]), name)
            with DBLOCK:
                r = CON.execute("SELECT * FROM rel_artists WHERE name=?", (name,)).fetchone()
            row = dict(r) if r else {"name": name, "mb_id": None, "mb_name": None, "dz_id": None, "dz_name": None, "baseline": 0}
            found = []
            for src in (mb_releases, dz_releases):
                try:
                    rid, rname, items = src(name, row, since)
                    row["mb_id" if src is mb_releases else "dz_id"] = rid
                    found += items
                except Bad:
                    raise
                except Exception:
                    errors += 1
            now = time.time()
            with DBLOCK:
                for it in found:
                    if not it.get("title"):
                        continue
                    key = rnorm(name) + "|" + rnorm(it["title"])
                    is_recent = 1 if it["date"] and it["date"] >= recent else 0  # incluye lo anunciado a futuro
                    # la primera vez solo cuenta lo reciente; el catálogo viejo entra ya «visto»
                    seen = 0 if is_recent else 1
                    CON.execute("INSERT OR IGNORE INTO releases(key,artist,title,kind,date,source,url,found,recent,seen,notified)"
                                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                (key, name, it["title"], it["kind"], it["date"], it["source"], it["url"], now, is_recent, seen, seen))
                CON.execute("INSERT OR REPLACE INTO rel_artists(name,mb_id,mb_name,dz_id,dz_name,checked,baseline) VALUES(?,?,?,?,?,?,1)",
                            (name, row.get("mb_id"), row.get("mb_name"), row.get("dz_id"), row.get("dz_name"), now))
                CON.commit()
        rel_set(last=time.time())
        if errors:
            REL["error"] = tr("{0} consultas fallaron (¿sin conexión?). Se reintentará en la próxima revisión.", errors)
    except Bad:
        pass
    finally:
        REL.update(checking=False, progress="")


def rel_worker():
    while True:
        cfg = rel_cfg()
        if cfg["enabled"] and cfg["artists"] and time.time() - cfg["last"] >= REL_EVERY:
            rel_check()
        REL["wake"].wait(600)
        REL["wake"].clear()


def rel_state():
    cfg = rel_cfg()
    with DBLOCK:
        rows = [dict(r) for r in CON.execute("SELECT key,artist,title,kind,date,source,url,found,recent,seen,notified FROM releases "
                                             "WHERE recent=1 ORDER BY date DESC, found DESC LIMIT 300")]
        matched = {r["name"]: {"mb": r["mb_name"], "dz": r["dz_name"]} for r in CON.execute("SELECT name,mb_name,dz_name FROM rel_artists")}
    # MusicBrainz y Deezer pueden traer el mismo disco: se juntan en una sola tarjeta
    merged = {}
    for r in rows:
        k = r["key"]
        if k in merged:
            continue
        merged[k] = r
    return {**cfg, "checking": REL["checking"], "progress": REL["progress"], "error": REL["error"],
            "matched": matched, "items": list(merged.values())}


def rel_post(act, data):
    if act == "config":
        kw = {}
        if "enabled" in data:
            kw["enabled"] = bool(data["enabled"])
        if "artists" in data:
            arts = data["artists"]
            if not isinstance(arts, list):
                raise Bad(tr("Lista de artistas no válida."))
            kw["artists"] = list(dict.fromkeys(str(a).strip()[:200] for a in arts if str(a).strip()))[:500]
            kw["last"] = 0  # que la próxima revisión incluya a los nuevos
        rel_set(**kw)
        REL["wake"].set()
        return rel_state()
    if act == "check":
        if not rel_cfg()["enabled"]:
            raise Bad(tr("Activa el complemento primero."))
        rel_set(last=0)
        REL["wake"].set()
        return {"ok": True}
    if act in ("seen", "notified"):
        keys = [str(k)[:600] for k in data.get("keys", []) if isinstance(k, str)][:1000]
        with DBLOCK:
            CON.executemany(f"UPDATE releases SET {act}=1 WHERE key=?", [(k,) for k in keys])
            if act == "seen":
                CON.executemany("UPDATE releases SET notified=1 WHERE key=?", [(k,) for k in keys])
            CON.commit()
        return {"ok": True}
    if act == "forget":  # borrar todo lo que guardó el complemento
        with DBLOCK:
            CON.execute("DELETE FROM releases")
            CON.execute("DELETE FROM rel_artists")
            CON.commit()
        rel_set(enabled=False, artists=[], last=0)
        return rel_state()
    raise Bad(tr("Acción desconocida."))


# ---------------------------------------------------------------- complemento: letras de internet
# Apagado por defecto. Encendido, busca en LRCLIB (lrclib.net, letras libres y sincronizadas) la letra que
# a una pista le falta, y si se lo pides la incrusta: en FLAC dentro de la etiqueta LYRICS; en otros
# formatos como un archivo .lrc o .txt junto a la pista (Surco ya lee ambos).
LYR = {"job": False, "done": 0, "total": 0, "found": 0, "saved": 0, "error": "", "cache": {}}
LYR_LOCK = threading.Lock()


def lyr_cfg():
    c = load_config().get("lyrics_net") or {}
    return {"enabled": bool(c.get("enabled")), "embed": bool(c.get("embed", True))}


def lyr_set(**kw):
    cfg = load_config()
    cfg["lyrics_net"] = {**lyr_cfg(), **kw}
    save_config(cfg)


def lrclib_find(t):
    """Devuelve el texto LRC (o simple) de LRCLIB para la pista, o None si no hay."""
    artist = t.get("artist") or t.get("albumartist") or ""
    title = t.get("title") or ""
    if not artist or not title:
        return None
    dur = float(t.get("duration") or 0)
    q = {"artist_name": artist, "track_name": title, "album_name": t.get("album") or ""}
    if dur:
        q["duration"] = str(round(dur))
    base = "https://lrclib.net/api/"
    enc = lambda d: "&".join(f"{k}={quote(v)}" for k, v in d.items())
    hit = None
    try:
        hit = fetch_json(base + "get?" + enc(q), need="lyrics")
    except HTTPError as e:
        if e.code != 404:
            raise
    if not hit or not (hit.get("syncedLyrics") or hit.get("plainLyrics")):
        res = fetch_json(base + "search?" + enc({"track_name": title, "artist_name": artist}), need="lyrics") or []
        res = [r for r in res if (r.get("syncedLyrics") or r.get("plainLyrics"))
               and (not dur or not r.get("duration") or abs(float(r["duration"]) - dur) <= 4)]
        res.sort(key=lambda r: (not r.get("syncedLyrics"), abs(float(r.get("duration") or dur) - dur)))
        hit = res[0] if res else None
    if not hit:
        return None
    if hit.get("instrumental") and not (hit.get("syncedLyrics") or hit.get("plainLyrics")):
        return None
    return (hit.get("syncedLyrics") or hit.get("plainLyrics") or "").strip() or None


def lyr_save(t, text):
    """Guarda la letra: incrustada en FLAC, o como .lrc/.txt al lado en los demás formatos."""
    path = t["path"]
    synced = bool(re.search(r"^\[\d+:\d", text, re.M))
    if path.lower().endswith(".flac"):
        flac_set_comments(path, {"_lyrics": text})
        reindex(path)
        return "flac"
    side = os.path.splitext(path)[0] + (".lrc" if synced else ".txt")
    if os.path.exists(side):
        raise Bad(tr("Ya hay un archivo de letra junto a la pista."))
    with open(side, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return "lrc" if synced else "txt"


def lyr_one(t, save):
    cur = find_lyrics(t)
    if cur.get("plain"):
        return {**cur, "had": True}
    text = LYR["cache"].get(t["id"]) or lrclib_find(t)
    if not text:
        return {"synced": [], "plain": "", "source": None, "note": tr("Tampoco la encontré en LRCLIB.")}
    LYR["cache"][t["id"]] = text
    r = lyrics_pack(text, "lrclib") or {"synced": [], "plain": "", "source": None}
    if save and t["src"] == "local":
        r["saved"] = lyr_save(t, text)
    return r


def lyr_batch(ids):
    tracks = build_library()["tracks"]
    LYR.update(job=True, done=0, total=len(ids), found=0, saved=0, error="")
    fails = 0
    try:
        for i in ids:
            if not lyr_cfg()["enabled"]:
                break
            t = tracks.get(i)
            if t:
                try:
                    r = lyr_one(t, save=True)
                    if r.get("saved"):
                        LYR["found"] += 1; LYR["saved"] += 1
                except Bad as e:
                    LYR["error"] = str(e)
                except Exception:
                    fails += 1
            LYR["done"] += 1
        if fails:
            LYR["error"] = tr("{0} búsquedas fallaron (¿sin conexión?).", fails)
    finally:
        LYR["job"] = False


def lyr_post(act, data):
    if act == "config":
        kw = {k: bool(data[k]) for k in ("enabled", "embed") if k in data}
        lyr_set(**kw)
        if not lyr_cfg()["enabled"]:
            LYR["cache"].clear()
        return lyr_state()
    if not lyr_cfg()["enabled"]:
        raise Bad(tr("Activa el complemento de letras primero."))
    tracks = build_library()["tracks"]
    if act in ("find", "save"):
        t = tracks.get(str(data.get("id", "")))
        if not t:
            raise Bad(tr("No encontré esa pista."))
        try:
            r = lyr_one(t, save=act == "save" or lyr_cfg()["embed"])
        except Bad:
            raise
        except Exception:
            raise Bad(tr("No pude consultar LRCLIB (¿sin conexión?)."))
        return r
    if act == "batch":
        with LYR_LOCK:
            if LYR["job"]:
                raise Bad(tr("Ya estoy buscando letras."))
            ids = [str(i) for i in data.get("ids", []) if str(i) in tracks][:2000]
            LYR["job"] = True
        threading.Thread(target=lyr_batch, args=(ids,), daemon=True).start()
        return lyr_state()
    raise Bad(tr("Acción desconocida."))


def lyr_state():
    return {**lyr_cfg(), **{k: LYR[k] for k in ("job", "done", "total", "found", "saved", "error")}}


# ---------------------------------------------------------------- utilidades del sistema
def has_ffmpeg():
    return shutil.which("ffmpeg") is not None


def pick_folder(title=tr("Elige tu carpeta de música")):
    cmds = []
    s = platform.system()
    if s == "Windows":
        ps = ("Add-Type -AssemblyName System.Windows.Forms;$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
              f"$d.Description='{title}';if($d.ShowDialog() -eq 'OK'){{$d.SelectedPath}}")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True,
                               timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return r.stdout.strip()
        except Exception:
            return None
    if s == "Darwin":
        try:
            r = subprocess.run(["osascript", "-e", f'POSIX path of (choose folder with prompt "{title}")'],
                               capture_output=True, text=True, timeout=600)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return None
    if shutil.which("zenity"):
        cmds.append(["zenity", "--file-selection", "--directory", "--title=" + title])
    if shutil.which("kdialog"):
        cmds.append(["kdialog", "--getexistingdirectory", str(Path.home())])
    if not FROZEN:  # dentro del ejecutable, sys.executable es Surco mismo
        cmds.append([sys.executable, "-c", "import tkinter as t,tkinter.filedialog as f,sys;r=t.Tk();r.withdraw();"
                     "r.attributes('-topmost',1);print(f.askdirectory(title=sys.argv[1]) or '')", title])
    for c in cmds:
        try:
            r = subprocess.run(c, capture_output=True, text=True, timeout=600)
            if r.returncode == 0:
                return r.stdout.strip()
            if r.returncode == 1 and c[0] in ("zenity", "kdialog"):
                return ""  # el usuario canceló
        except Exception:
            continue
    return None


# ---------------------------------------------------------------- por dónde sale el sonido
# Para «Recorrido del sonido»: a qué aparato manda el sistema la música y en qué la convierte. Solo se pregunta; no se cambia nada.
# Cada función devuelve name, kind (bt, usb, cable, bocina, hdmi, red o ""), hz, bits y codec. Lo que el sistema no dice va en None.
OUT = {"at": 0.0, "is": None}
OUT_LOCK = threading.Lock()
BT_CODECS = {"sbc": "SBC", "sbc_xq": "SBC XQ", "aac": "AAC", "aac_eld": "AAC-ELD", "ldac": "LDAC", "aptx": "aptX", "aptx_hd": "aptX HD",
             "aptx_ll": "aptX LL", "aptx_ll_duplex": "aptX LL", "faststream": "FastStream", "faststream_duplex": "FastStream", "lc3": "LC3",
             "lc3plus_hr": "LC3plus HR", "lc3plus_h3": "LC3plus", "cvsd": "CVSD", "msbc": "mSBC", "lc3_swb": "LC3-SWB"}


def out_ask(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8, env={**own_env(), "LC_ALL": "C"})
    if r.returncode:
        raise OSError(cmd[0])
    return r.stdout


def pactl_blocks(text):
    """Lo que dice «pactl list»: por cada cosa, su número, sus renglones y sus propiedades."""
    for part in re.split(r"(?m)^(?=[A-Z][\w -]* #\d+$)", text):
        m = re.match(r"[A-Z][\w -]* #(\d+)\n", part)
        if m:
            yield {"n": m[1], "says": dict(re.findall(r"(?m)^\t([A-Z][\w ]*): (.*)$", part)), "has": dict(re.findall(r'(?m)^\t\t([\w.-]+) = "(.*)"$', part)),
                   "port": dict((a, b) for a, b in re.findall(r"(?m)^\t\t(\S+): .*\(type: ([^,)]+)", part))}


def out_window(pid):
    """¿Ese proceso es la ventana de Surco? El usuario pudo mandarla a otra salida que la de todos."""
    try:
        with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
            return os.fsencode(str(DATA / "window")) in f.read()
    except (OSError, TypeError, ValueError):
        return False


def out_linux():
    sinks = list(pactl_blocks(out_ask("pactl", "list", "sinks")))
    mine = [x["says"].get("Sink") for x in pactl_blocks(out_ask("pactl", "list", "sink-inputs")) if out_window(x["has"].get("application.process.id"))]
    main = re.search(r"(?m)^Default Sink: (.*)$", out_ask("pactl", "info"))
    s = next((x for x in sinks if x["n"] in mine), None) or next((x for x in sinks if main and x["says"].get("Name") == main[1]), None)
    if not s:
        return None
    has, port = s["has"], s["port"].get(s["says"].get("Active Port", ""), "").lower()
    spec = re.search(r"(\d+)?(?:le|be|ne)?(?:-32)? \d+ch (\d+)Hz", s["says"].get("Sample Specification", ""))
    codec = (has.get("api.bluez5.codec") or has.get("bluetooth.codec") or "").lower()
    bus, form = has.get("device.bus", ""), has.get("device.form_factor", "")
    kind = ("bt" if codec or bus == "bluetooth" or has.get("device.api", "").startswith("bluez") else "hdmi" if port == "hdmi" or ".hdmi" in s["says"].get("Name", "")
            else "usb" if bus == "usb" else "cable" if port in ("headphones", "headset") or form in ("headphone", "headset")
            else "bocina" if port == "speaker" or form in ("speaker", "internal") else "")
    bits = int(spec[1]) if spec and spec[1] else None
    return {"name": has.get("device.description") or s["says"].get("Description"), "kind": kind, "hz": int(spec[2]) if spec else None,
            "bits": 24 if bits == 32 and "float" in s["says"]["Sample Specification"] else bits,
            "codec": BT_CODECS.get(codec) or ("Opus" if codec.startswith("opus") else codec.upper()) or None}


def out_mac_read(data):
    for part in data.get("SPAudioDataType") or []:
        for d in part.get("_items") or []:
            if d.get("coreaudio_default_audio_output_device") == "spaudio_yes":
                by = str(d.get("coreaudio_device_transport") or "").replace("coreaudio_device_type_", "")
                name, hz = d.get("_name"), str(d.get("coreaudio_device_srate") or "")
                kind = ("bt" if by.startswith("bluetooth") else "usb" if by == "usb" else "hdmi" if by in ("hdmi", "displayport") else "red" if by == "airplay"
                        else "" if by != "builtin" else "cable" if re.search("headphone|auricular|audífono", f"{name} {d.get('coreaudio_output_source')}", re.I) else "bocina")
                return {"name": name, "kind": kind, "hz": int(float(hz)) if re.fullmatch(r"\d+(\.\d+)?", hz) else None, "bits": None, "codec": None}
    return None


def out_mac():
    return out_mac_read(json.loads(out_ask("system_profiler", "SPAudioDataType", "-json")))


def out_wave(b):
    """La forma del audio en un WAVEFORMATEX de Windows: frecuencia y bits que de verdad se usan."""
    if len(b) < 16:
        return None, None
    tag, _, hz, _, _, bits = struct.unpack_from("<HHIIHH", b)
    if tag == 0xFFFE and len(b) >= 20:  # WAVEFORMATEXTENSIBLE: 24 bits pueden viajar en cajas de 32
        bits = struct.unpack_from("<H", b, 18)[0] or bits
    return hz or None, bits or None


def out_windows_kind(bus, form):
    """bus: por dónde está conectado. form: EndpointFormFactor."""
    bus = (bus or "").upper()
    return "bt" if bus.startswith("BTH") else "hdmi" if form == 9 else "usb" if bus.startswith("USB") else "cable" if form in (3, 5) else "bocina" if form == 1 else "red" if form == 0 else ""


def out_windows():
    """Le pregunta a la API de audio de Windows (MMDevice), que es COM: cada método se llama por su lugar en la tabla."""
    import ctypes
    from ctypes import POINTER, byref, c_long, c_ulong, c_ushort, c_void_p, c_wchar_p
    ole = ctypes.OleDLL("ole32")
    ole.CoTaskMemFree.restype = None
    ole.CoTaskMemFree.argtypes = [c_void_p]

    class Key(ctypes.Structure):
        _fields_ = [("id", ctypes.c_ubyte * 16), ("n", c_ulong)]

    class Blob(ctypes.Structure):
        _fields_ = [("size", c_ulong), ("data", c_void_p)]

    class Any(ctypes.Union):
        _fields_ = [("text", c_wchar_p), ("number", c_ulong), ("blob", Blob)]

    class Value(ctypes.Structure):  # PROPVARIANT
        _fields_ = [("type", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("is_", Any)]

    def guid(text):
        return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def call(it, i, *args):
        """El método i de un objeto COM. args: pares (tipo, valor)."""
        table = ctypes.cast(it, POINTER(POINTER(c_void_p)))[0]
        r = ctypes.WINFUNCTYPE(c_long, c_void_p, *[t for t, _ in args])(table[i])(it, *[v for _, v in args])
        if r < 0:
            raise OSError(f"0x{r & 0xFFFFFFFF:08X}")

    mine, held = False, []
    try:
        ole.CoInitializeEx(None, 0)
        mine = True
    except OSError:  # este hilo ya usa COM de otra forma: así también sirve
        pass
    try:
        def new():
            held.append(c_void_p())
            return held[-1]
        every, dev, props = new(), None, None
        ole.CoCreateInstance(byref(guid("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23, byref(guid("A95664D2-9614-4F35-A746-DE8DB63617E6")), byref(every))
        dev = new()
        call(every, 4, (c_long, 0), (c_long, 1), (c_void_p, ctypes.addressof(dev)))  # GetDefaultAudioEndpoint(eRender, eMultimedia)
        props = new()
        call(dev, 4, (c_ulong, 0), (c_void_p, ctypes.addressof(props)))  # OpenPropertyStore(STGM_READ)

        def get(key, n):
            k, v = Key(guid(key), n), Value()
            call(props, 5, (c_void_p, ctypes.addressof(k)), (c_void_p, ctypes.addressof(v)))  # GetValue
            try:
                return (v.is_.text if v.type == 31 else v.is_.number if v.type == 19 else
                        ctypes.string_at(v.is_.blob.data, v.is_.blob.size) if v.type == 65 and v.is_.blob.data else None)
            finally:
                ole.PropVariantClear(byref(v))
        hz, bits = out_wave(get("f19f064d-082c-4e27-bc73-6882a1bb8e4c", 0) or b"")
        return {"name": get("a45c254e-df1c-4efd-8020-67d146a850e0", 14), "hz": hz, "bits": bits, "codec": None,
                "kind": out_windows_kind(get("a45c254e-df1c-4efd-8020-67d146a850e0", 24), get("1da5d803-d492-4edd-8c23-e0c0ffee7f0e", 0))}
    finally:
        for it in reversed(held):
            if it:
                call(it, 2)  # Release
        if mine:
            ole.CoUninitialize()


def out_state():
    s = platform.system()
    with OUT_LOCK:  # la página pregunta seguido, y en una Mac contestar toma alrededor de un segundo
        if time.time() - OUT["at"] > 2:
            try:
                OUT["is"] = {"Linux": out_linux, "Windows": out_windows, "Darwin": out_mac}[s]()
            except (OSError, KeyError, ValueError, AttributeError, subprocess.SubprocessError):
                OUT["is"] = None  # sin pactl, sin tarjeta de sonido o en un sistema que no conocemos
            OUT["at"] = time.time()
        return {"sys": {"Darwin": "macOS"}.get(s, s), **(OUT["is"] or {})}


def cover_bytes(c):
    """(imagen, tipo MIME) de una entrada de LIB["covers"]."""
    if c[0] == "remote":
        return rem_cover(c[1])
    if c[0] == "file":
        return Path(c[1]).read_bytes(), mimetypes.guess_type(c[1])[0] or "image/jpeg"
    _, path, off, ln, mime = c
    if off == -1:  # portada en base64 dentro de Ogg/Opus
        return read_tags(path, os.path.getsize(path), want_pic=True).get("_picbytes", b""), mime or "image/jpeg"
    with open(path, "rb") as f:
        f.seek(off)
        return f.read(ln), mime or "image/jpeg"


def alac_to_flac(t):
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / (t["id"] + ".flac")
    if out.exists() and out.stat().st_mtime >= t["mtime"]:
        return out
    tmp = CACHE / (t["id"] + ".tmp.flac")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", t["path"], "-map", "0:a:0", "-c:a", "flac",
                        "-compression_level", "1", str(tmp)], capture_output=True)
    if r.returncode != 0:
        return None
    tmp.replace(out)
    return out


# La forma de una canción: lo fuerte que está cada lado, 50 veces por segundo (izquierdo, derecho, izquierdo…; un byte cada uno). La calcula la página
# la primera vez que suena y aquí se guarda, porque leer la canción completa otra vez cuesta si la música está en la red.
SHAPE_BYTES = 2 * 50 * 3600


def shape_file(t):
    return CACHE / f"forma-{t['id']}.bin"


def shape_load(t):
    try:
        f = shape_file(t)
        return f.read_bytes() if f.stat().st_mtime >= t["mtime"] else None
    except OSError:
        return None


def shape_save(t, data):
    if not data or len(data) % 2 or len(data) > SHAPE_BYTES:
        return False
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / f"forma-{t['id']}.{threading.get_ident()}.tmp"
    tmp.write_bytes(data)
    tmp.replace(shape_file(t))
    return True


# ---------------------------------------------------------------- complemento: ListenBrainz
# Apunta lo que se escucha en la cuenta del usuario y lee de ahí lo que oyó en otras apps, para saber cuáles son sus más escuchadas. Lo que falta
# mandar está en «listens»; lo leído, en «history». El teléfono manda lo suyo por su cuenta (Listens.kt).
LB = {"busy": False, "reading": False, "error": "", "wake": threading.Event(), "free": 0, "read": 0, "songs": None}
LB_LOCK = threading.Lock()  # una vuelta a la vez
LB_HOME = "https://api.listenbrainz.org"
LB_PAGE = "https://listenbrainz.org/settings/"  # ahí está su token
LB_EVERY = 3600             # cada cuánto lee lo nuevo
LB_AGAIN = 3 * 86400        # lo de estos días se vuelve a leer: hay apps que mandan lo suyo tarde, y allá se puede borrar
LB_SINCE = 1033430400       # lo más viejo que aceptan (octubre de 2002)
LB_MANY = 100               # cuántas escuchas van en una petición
LB_GAP = 1                  # segundos entre una petición y otra
LB_AND = re.compile(r"\s*[,;/&+]\s*|\s+(?:feat|ft|featuring|x|y|and|con|with|vs)\b\.?\s*")
LB_ASIDE = re.compile(r"\s*[(\[][^)\]]*[)\]]|\s+-\s+(?:(?!\s-\s).)*$")
LB_SAME = re.compile(r"\b(?:feat|ft|featuring|with|con|remaster\w*|version|edit|mono|stereo|deluxe|explicit|clean|bonus\s+track|from)\b")
LB_OTHER = re.compile(r"\b(?:live|vivo|acoustic\w*|acustic\w*|demo|rehearsal|remix|instrumental|karaoke|sessions?|sesion\w*)\b")


@functools.lru_cache(maxsize=None)
def lb_song(artist, title):
    """El nombre de una canción, igual para todas las apps: «Uno (feat. Ana)», «Uno - 2011 Remaster» y «Uno» son la misma. En vivo, demo o remezcla, no."""
    bare = lambda s: re.sub(r"[\W_]+", "", s)
    a, t = sub_fold(artist), sub_fold(title)
    short = LB_ASIDE.sub(lambda m: "" if LB_SAME.search(m[0]) and not LB_OTHER.search(m[0]) else m[0], t)
    short = re.sub(r"\s+(?:feat|ft|featuring)\b.*$", "", short)
    return f"{bare(LB_AND.split(a)[0]) or bare(a) or a}|{bare(short) or bare(t) or t}"


def lb_songs():
    """Lo escuchado, según ListenBrainz: {canción: (veces, cuándo fue la última)}. Si dos apps apuntan lo mismo cada una lo dice a su hora: de cada
    canción cuenta, por día, la que más dijo."""
    if not lb_cfg()["enabled"]:
        return {}
    if LB["songs"] is None:
        with DBLOCK:
            LB["songs"] = {r["song"]: (r["n"], r["last"]) for r in CON.execute(
                "SELECT song,SUM(n) n,MAX(last) last FROM (SELECT song,MAX(n) n,MAX(last) last FROM "
                "(SELECT song,at/86400 day,by,COUNT(*) n,MAX(at) last FROM history GROUP BY song,day,by) GROUP BY song,day) GROUP BY song")}
    return LB["songs"]


def lb_match(tracks):
    """Lo mismo, de las que están en la biblioteca: {clave: (veces, cuándo)}. Si una está en varios discos cuenta la que se llama exactamente así."""
    songs, best, out = lb_songs(), {}, {}
    for t in tracks.values() if songs else ():
        for who in {t["artist"], t["albumartist"], t["alartist"]} - {None, ""}:
            s = lb_song(who, t["title"])
            if s in songs:
                rank = (re.sub(r"[\W_]+", "", sub_fold(t["title"])) != s.split("|", 1)[1], t["pk"])
                best[s] = min(best.get(s, rank), rank)
    for s, (_, pk) in best.items():
        out[pk] = max(out.get(pk, (0, 0)), songs[s])
    return out


def lb_cfg():
    c = load_config().get("listenbrainz") or {}
    return {"enabled": bool(c.get("enabled")), **{k: str(c.get(k) or "") for k in ("token", "user")}, "url": str(c.get("url") or LB_HOME)}


def lb_set(**kw):
    cfg = load_config()
    cfg["listenbrainz"] = {**lb_cfg(), **kw}
    save_config(cfg)


def lb_state():
    c = lb_cfg()
    with DBLOCK:
        waiting = CON.execute("SELECT COUNT(*) FROM listens").fetchone()[0]
    return {"enabled": c["enabled"], "user": c["user"], "waiting": waiting, "busy": LB["busy"], "error": LB["error"], **({"reading": True} if LB["reading"] else {})}


def lb_post(act, data):
    """Lo que se cambió en la página: enabled, o el token de la cuenta. url: otro servidor que hable igual; la página no lo pregunta."""
    if act == "page":  # en su navegador de siempre, donde ya entró a su cuenta: la ventana de Surco es otro
        return {"ok": webbrowser.open(LB_PAGE)}
    if act != "config":
        raise Bad(tr("Acción desconocida."))
    if "enabled" in data:
        lb_set(enabled=bool(data["enabled"]))
        lib_stale()
    LB["error"] = ""
    if "token" in data:
        token = str(data["token"] or "").strip()
        if not token:
            raise Bad(tr("Falta el token."))
        if not re.fullmatch(r"[!-~]{1,200}", token):
            raise Bad(tr("Ese token no está bien copiado."))
        LB["busy"] = True
        threading.Thread(target=lb_connect, args=(token, str(data.get("url") or LB_HOME).rstrip("/")), daemon=True).start()
    else:
        LB["wake"].set()
    return lb_state()


def lb_stale():
    return tr("ListenBrainz no reconoce tu token. Cópialo otra vez.")


def lb_try(*steps):
    """Lo que salió mal, o nada."""
    try:
        for step in steps:
            step()
        return ""
    except Bad as e:
        return str(e)


def lb_connect(token, url):
    def check():
        who = lb_ask({"token": token, "url": url}, "validate-token")[1]
        if not who.get("valid"):
            raise Bad(lb_stale())
        with DBLOCK:  # quizá es otra cuenta
            CON.execute("DELETE FROM history")
            CON.commit()
        LB.update(reading=True, busy=False, read=0, songs=None)
        lb_set(enabled=True, token=token, url=url, user=str(who.get("user_name") or ""))
    with LB_LOCK:
        LB["error"] = lb_try(check, lb_flush, lb_read)
        LB.update(busy=False, reading=False)


def lb_heard(pk, at):
    """Una canción que ya cuenta como escuchada. at: cuándo empezó."""
    c, lib = lb_cfg(), build_library()
    t = lib["tracks"].get(lib["bypk"].get(pk)) if c["enabled"] and c["user"] else None
    about = t and lb_about(t)
    if about:
        with DBLOCK:
            CON.execute("INSERT INTO listens(body) VALUES(?)", (json.dumps({"listened_at": int(at), "track_metadata": about}),))
            CON.commit()
        LB["wake"].set()


def lb_about(t):
    """Lo que dicen sus etiquetas. Sin artista no la aceptan, y uno sacado del nombre de una carpeta podría ser «Music»."""
    artist = t["raw"]["artist"] or t["raw"]["albumartist"]
    if not artist:
        return None
    info = {"media_player": "Surco", "media_player_version": VERSION, "submission_client": "Surco", "submission_client_version": VERSION}
    if t["duration"]:
        info["duration_ms"] = round(t["duration"] * 1000)
    if t["track"]:
        info["tracknumber"] = str(t["track"])
    return {"artist_name": artist[:500], "track_name": t["title"][:500], "additional_info": info, **({"release_name": t["altitle"][:500]} if t["raw"]["album"] else {})}


def lb_past(x):
    """La hora que dice alguien que sonó, en segundos. Si no tiene sentido, ahora."""
    now = time.time()
    return x if isinstance(x, (int, float)) and LB_SINCE <= x <= now else now


def lb_ask(c, path, body=None):
    """Una petición: (código, respuesta). Piden no hacerles más de una por segundo, y dicen en la respuesta cuándo hay que esperar más."""
    head = {"Authorization": "Token " + c["token"], "Content-Type": "application/json", "User-Agent": f"Surco/{VERSION} ( {GH_PAGE.split('/releases')[0]} )"}
    for _ in range(3):
        wait = LB["free"] - time.time()
        if wait > 0:
            time.sleep(min(wait, 30))
        try:
            try:
                r = urlopen(Request(f"{c['url']}/1/{path}", None if body is None else json.dumps(body).encode("utf-8"), head), timeout=30)
            except HTTPError as e:
                r = e
            with r:
                code, said = r.status, r.read(64 << 20)
        except (OSError, HTTPException):
            raise Bad(tr("No pude conectarme a ListenBrainz."))
        reset = r.headers.get("X-RateLimit-Reset-In", "")
        slow = reset.isdecimal() and (code == 429 or r.headers.get("X-RateLimit-Remaining") == "0")
        LB["free"] = time.time() + (int(reset) + .1 if slow else LB_GAP)
        if code != 429:
            break
    if code == 401:
        lb_set(user="")
        raise Bad(lb_stale())
    try:
        said = json.loads(said)
    except ValueError:
        said = None
    if code not in (200, 400) or not isinstance(said, dict):
        raise Bad(tr("ListenBrainz contestó con un error ({0}).", code))
    return code, said


def lb_flush():
    """Manda lo que espera, lo más viejo primero. Si no aceptan un grupo se parte a la mitad, hasta dar con la que está mal."""
    c, many = lb_cfg(), LB_MANY
    while True:
        with DBLOCK:
            some = CON.execute("SELECT id,body FROM listens ORDER BY id LIMIT ?", (many,)).fetchall()
        if not some:
            return
        code, _ = lb_ask(c, "submit-listens", {"listen_type": "single" if len(some) == 1 else "import", "payload": [json.loads(r["body"]) for r in some]})
        if code == 400 and len(some) > 1:
            many = len(some) // 2
            continue
        with DBLOCK:
            CON.executemany("DELETE FROM listens WHERE id=?", [(r["id"],) for r in some])
            CON.commit()
        if code == 400:
            many = LB_MANY


def lb_read():
    """Lee lo que se escuchó desde la última vez, en cualquier app."""
    c, first = lb_cfg(), True
    with DBLOCK:
        since = max(0, (CON.execute("SELECT MAX(at) FROM history").fetchone()[0] or 0) - LB_AGAIN)
    while True:
        said = lb_ask(c, f"user/{quote(c['user'], safe='')}/listens?count=1000&min_ts={since}")[1]
        try:
            got = [(int(x["listened_at"]), str((x["track_metadata"].get("additional_info") or {}).get("submission_client") or ""),
                    lb_song(x["track_metadata"]["artist_name"], x["track_metadata"]["track_name"])) for x in said["payload"]["listens"]]
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Bad(tr("ListenBrainz contestó algo que no entiendo."))
        with DBLOCK:
            if first:
                CON.execute("DELETE FROM history WHERE at>?", (since,))
            CON.executemany("INSERT OR IGNORE INTO history VALUES(?,?,?)", got)
            CON.commit()
        last = max((at for at, _, _ in got), default=0) - 1  # otra vez ese segundo: ahí pudo haber más de las que cupieron
        if last <= since:
            break
        first, since = False, last
    LB.update(read=time.time(), songs=None)
    lib_stale()


def lb_round():
    """Manda lo que falte y, si ya toca, lee lo nuevo. No hace nada mientras el complemento esté apagado."""
    with LB_LOCK:
        c = lb_cfg()
        if c["enabled"] and c["user"]:
            LB["error"] = lb_try(lb_flush, *([lb_read] if time.time() - LB["read"] >= LB_EVERY else []))


def lb_worker():
    while True:
        lb_round()
        LB["wake"].wait(LB_EVERY)
        LB["wake"].clear()


# ---------------------------------------------------------------- complemento: Last.fm
# Apunta lo que se escucha en la cuenta del usuario. Solo manda: leer el historial de ahí pide una cuenta de pago. Cada quien pone su clave, porque
# Surco es público y no puede llevar una dentro. Lo que falta mandar está en «scrobbles».
LF = {"busy": False, "error": "", "token": "", "wake": threading.Event()}
LF_LOCK = threading.Lock()  # una vuelta a la vez
LF_HOME = "https://ws.audioscrobbler.com/2.0/"
LF_PAGE = "https://www.last.fm/api/account/create"  # ahí se crea la clave
LF_ALLOW = "https://www.last.fm/api/auth/?"         # ahí el usuario le da permiso
LF_EVERY = 3600             # cada cuánto reintenta lo que no se pudo mandar
LF_MANY = 50                # cuántas van en una petición
LF_SHORT = 30               # segundos: las más cortas no cuentan


class LfNo(Bad):
    """Last.fm contestó que no. code: su número de error."""
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def lf_cfg():
    c = load_config().get("lastfm") or {}
    return {"enabled": bool(c.get("enabled")), **{k: str(c.get(k) or "") for k in ("key", "secret", "session", "user")}, "url": str(c.get("url") or LF_HOME)}


def lf_set(**kw):
    cfg = load_config()
    cfg["lastfm"] = {**lf_cfg(), **kw}
    save_config(cfg)


def lf_state():
    c = lf_cfg()
    with DBLOCK:
        waiting = CON.execute("SELECT COUNT(*) FROM scrobbles").fetchone()[0]
    return {"enabled": c["enabled"], "user": c["user"], "waiting": waiting, "busy": LF["busy"], "error": LF["error"], "allow": bool(LF["token"])}


def lf_allow():
    """La página donde el usuario dice que sí, en su navegador de siempre."""
    return webbrowser.open(LF_ALLOW + urlencode({"api_key": lf_cfg()["key"], "token": LF["token"]}))


def lf_post(act, data):
    """Lo que se cambió en la página: enabled, o la clave y el secreto. allowed: ya dio permiso. url: solo para las pruebas."""
    if act == "page":
        return {"ok": webbrowser.open(LF_PAGE)}
    if act == "allow":
        return {"ok": bool(LF["token"]) and lf_allow()}
    if act not in ("config", "allowed"):
        raise Bad(tr("Acción desconocida."))
    LF["error"] = ""
    if act == "allowed":
        if LF["token"] and not LF["busy"]:
            LF["busy"] = True
            threading.Thread(target=lf_session, daemon=True).start()
        return lf_state()
    if "enabled" in data:
        lf_set(enabled=bool(data["enabled"]))
        LF["token"] = ""
    if "key" in data:
        key, secret = (str(data.get(k) or "").strip().lower() for k in ("key", "secret"))
        if not all(re.fullmatch(r"[0-9a-f]{32}", x) for x in (key, secret)):
            raise Bad(tr("La clave y el secreto tienen 32 letras y números cada uno. Cópialos completos."))
        LF.update(busy=True, token="")
        threading.Thread(target=lf_connect, args=(key, secret, str(data.get("url") or LF_HOME)), daemon=True).start()
    else:
        LF["wake"].set()
    return lf_state()


def lf_try(*steps):
    """Lo que salió mal, o nada."""
    try:
        for step in steps:
            step()
        return ""
    except Bad as e:
        return str(e)


def lf_connect(key, secret, url):
    """Primer paso: pide un permiso y abre la página donde se acepta. Hasta aquí sigue sirviendo la cuenta de antes."""
    def ask():
        token = str(lf_ask({"key": key, "secret": secret, "url": url}, "auth.getToken").get("token") or "")
        if not token:
            raise Bad(tr("Last.fm contestó algo que no entiendo."))
        lf_set(enabled=True, key=key, secret=secret, url=url, session="", user="")
        LF["token"] = token
        lf_allow()
    with LF_LOCK:
        LF["error"] = lf_try(ask)
        LF["busy"] = False


def lf_session():
    """Segundo paso: ya aceptó. Lo que esperaba se manda de una vez."""
    def ask():
        try:
            who = lf_ask(lf_cfg(), "auth.getSession", token=LF["token"]).get("session")
        except LfNo as e:
            if e.code in (4, 15):  # el permiso caducó: hay que empezar otra vez
                LF["token"] = ""
            raise
        if not isinstance(who, dict) or not who.get("key"):
            raise Bad(tr("Last.fm contestó algo que no entiendo."))
        lf_set(session=str(who["key"]), user=str(who.get("name") or "Last.fm"))
        LF["token"] = ""
    with LF_LOCK:
        LF["error"] = lf_try(ask, lf_flush)
        LF["busy"] = False


def lf_heard(pk, at):
    """Una canción que ya cuenta como escuchada. at: cuándo empezó."""
    c, lib = lf_cfg(), build_library()
    t = lib["tracks"].get(lib["bypk"].get(pk)) if c["enabled"] and c["user"] else None
    artist = t and (t["raw"]["artist"] or t["raw"]["albumartist"])  # nunca uno sacado del nombre de una carpeta
    if not artist or t["duration"] and t["duration"] <= LF_SHORT:
        return
    about = {"artist": artist, "track": t["title"], "timestamp": int(at), "album": t["raw"]["album"] and t["altitle"], "albumArtist": t["raw"]["albumartist"],
             "trackNumber": t["track"], "duration": t["duration"] and round(t["duration"])}
    with DBLOCK:
        CON.execute("INSERT INTO scrobbles(body) VALUES(?)", (json.dumps({k: str(v)[:500] for k, v in about.items() if v}),))
        CON.commit()
    LF["wake"].set()


def lf_sign(secret, q):
    """La firma que piden: todo en orden alfabético y pegado, el secreto al final, en MD5."""
    return hashlib.md5(("".join(k + q[k] for k in sorted(q)) + secret).encode("utf-8")).hexdigest()


def lf_ask(c, method, **q):
    q = {"method": method, "api_key": c["key"], **q}
    q.update(api_sig=lf_sign(c["secret"], q), format="json")  # format no se firma
    head = {"User-Agent": f"Surco/{VERSION} ( {GH_PAGE.split('/releases')[0]} )"}
    try:
        try:
            r = urlopen(Request(c["url"], urlencode(q).encode("ascii"), head), timeout=30)
        except HTTPError as e:
            r = e
        with r:
            code, said = r.status, r.read(4 << 20)
    except (OSError, HTTPException):
        raise Bad(tr("No pude conectarme a Last.fm."))
    try:
        said = json.loads(said)
    except ValueError:
        said = None
    if not isinstance(said, dict) or code != 200 and "error" not in said:
        raise Bad(tr("Last.fm contestó con un error ({0}).", code))
    if "error" in said:
        no = said["error"]
        raise LfNo(no, {4: tr("Ese permiso ya caducó. Haz clic en Conectar otra vez."), 15: tr("Ese permiso ya caducó. Haz clic en Conectar otra vez."),
                        9: tr("Last.fm ya no le da permiso a Surco. Conéctalo otra vez."), 10: tr("Last.fm no reconoce esa clave. Cópiala otra vez."),
                        13: tr("Ese secreto no es el de esa clave. Cópialo otra vez."), 14: tr("Todavía no le das permiso en la página de Last.fm."),
                        26: tr("Last.fm suspendió esa clave."), 33: tr("Last.fm pide una cuenta Pro para usar esa clave.")}.get(no)
                   or tr("Last.fm contestó con un error ({0}).", no))
    return said


def lf_flush():
    """Manda lo que espera, lo más viejo primero. Si no aceptan un grupo por cómo viene se parte a la mitad, hasta dar con la que está mal."""
    many = LF_MANY
    while (c := lf_cfg())["user"]:
        with DBLOCK:
            some = CON.execute("SELECT id,body FROM scrobbles ORDER BY id LIMIT ?", (many,)).fetchall()
        if not some:
            return
        try:
            lf_ask(c, "track.scrobble", sk=c["session"], **{f"{k}[{i}]": v for i, r in enumerate(some) for k, v in json.loads(r["body"]).items()})
        except LfNo as e:
            if e.code == 9:
                lf_set(session="", user="")
            if e.code != 6:  # 6: algo de lo que se mandó está mal. Lo demás se arregla solo o lo arregla el usuario: mientras, esperan
                raise
            if len(some) > 1:
                many = len(some) // 2
                continue
            many = LF_MANY
        with DBLOCK:
            CON.executemany("DELETE FROM scrobbles WHERE id=?", [(r["id"],) for r in some])
            CON.commit()


def lf_round():
    """Manda lo que falte. No hace nada mientras el complemento esté apagado."""
    with LF_LOCK:
        c = lf_cfg()
        if c["enabled"] and c["user"]:
            LF["error"] = lf_try(lf_flush)


def lf_worker():
    while True:
        lf_round()
        LF["wake"].wait(LF_EVERY)
        LF["wake"].clear()


# ---------------------------------------------------------------- complemento: música de otro servidor (cliente de Subsonic)
# Plan servidor-y-clientes, §4 (fase C1). Navidrome, Gonic, Airsonic u otro Surco: sus discos salen en el mismo estante. Aquí solo se guarda el
# catálogo (tabla «remote») y las portadas; el audio pasa por Surco cada vez que suena. La ventana nunca recibe la contraseña.
REM = {"error": "", "busy": False}
REM_LOCK = threading.Lock()
REM_FAILS = (OSError, HTTPException, ValueError)  # URLError, HTTPError y los tiempos agotados son OSError
REM_CODEC = {"flac": "FLAC", "mp3": "MP3", "ogg": "Vorbis", "oga": "Vorbis", "opus": "Opus", "wav": "WAV", "aac": "AAC", "m4a": "AAC", "mp4": "AAC"}
REM_PAGE, REM_TOP = 500, 1000  # canciones por petición, y cuántas páginas como mucho


class RemStay(HTTPRedirectHandler):
    """Sigue una redirección solo dentro del mismo servidor: las peticiones llevan la clave."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        a, b = urlparse(req.full_url), urlparse(newurl)
        if a.hostname != b.hostname or (a.scheme, b.scheme) == ("https", "http"):
            raise HTTPError(newurl, 502, "redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


REM_WEB = build_opener(RemStay)


def rem_cfg():
    """El servidor conectado: {url, user, password, plain}, o None."""
    c = load_config().get("remote")
    return c if isinstance(c, dict) and c.get("url") and c.get("user") else None


def rem_url(v):
    """La dirección como la escriba la persona, con o sin http:// y aunque copie la de la página de Navidrome."""
    v = str(v or "").strip()
    if v and "://" not in v:
        v = "http://" + v
    try:
        u = urlparse(v)
        u.port
    except ValueError:
        u = None
    if not u or u.scheme not in ("http", "https") or not u.hostname or u.username or re.search(r"\s", v) or len(v) > 300:
        raise Bad(tr("Esa dirección no es válida. Ejemplo: http://192.168.1.20:4533"))
    return f"{u.scheme}://{u.netloc}" + re.sub(r"/+(?:rest|app)?/*$", "", u.path)


def rem_open(method, headers=None, cfg=None, **q):
    c = cfg or rem_cfg()
    if not c:
        raise OSError  # se desconectó mientras tanto
    if c.get("plain"):  # servidores que no aceptan el token (los que toman sus usuarios de otro lado)
        who = {"u": c["user"], "p": "enc:" + c["password"].encode("utf-8").hex()}
    else:
        salt = secrets.token_hex(8)
        who = {"u": c["user"], "s": salt, "t": hashlib.md5((c["password"] + salt).encode("utf-8")).hexdigest()}
    query = urlencode({**who, "v": "1.16.1", "c": "Surco", "f": "json", **q})
    return REM_WEB.open(Request(f"{c['url']}/rest/{method}?{query}", headers={"User-Agent": "Surco/" + VERSION, **(headers or {})}), timeout=20)


class RemError(ValueError):
    """El servidor contestó que no. code: el de Subsonic."""
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def rem_ask(method, cfg=None, **q):
    with rem_open(method, cfg=cfg, **q) as r:
        d = json.loads(r.read(64 << 20).decode("utf-8", "replace"))
    d = d.get("subsonic-response") if isinstance(d, dict) else None
    if not isinstance(d, dict):
        raise RemError(0, tr("Lo que contesta en esa dirección no es un servidor Subsonic."))
    if d.get("status") != "ok":
        e = d.get("error") if isinstance(d.get("error"), dict) else {}
        raise RemError(e.get("code"), str(e.get("message") or "")[:200])
    return d


def rem_why(e):
    """Un error de red, dicho para una persona."""
    if isinstance(e, RemError):
        return tr("Usuario o contraseña incorrectos.") if e.code in (40, 41, 44) else str(e) or tr("El servidor contestó con un error.")
    if isinstance(e, HTTPError):
        return tr("El servidor contestó con el error {0}.", e.code)
    if isinstance(e, ValueError):
        return tr("Lo que contesta en esa dirección no es un servidor Subsonic.")
    if isinstance(getattr(e, "reason", e), ssl.SSLError):
        return tr("El certificado de ese servidor no es válido.")
    return tr("No pude conectar con el servidor. Revisa la dirección y que esté encendido.")


def rem_list(d, *keys):
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return [x for x in d if isinstance(x, dict) and x.get("id")] if isinstance(d, list) else []


def rem_pages(method, keys, count, offset, **q):
    """Todas las páginas de una lista. Termina también si el servidor no hace caso del desplazamiento y repite la primera."""
    seen = {}
    for _ in range(REM_TOP):
        page = rem_list(rem_ask(method, **{**q, count: REM_PAGE, offset: len(seen)}), *keys)
        new = {str(x["id"]): x for x in page if str(x["id"]) not in seen}
        seen.update(new)
        STATE["found"] = len(seen)
        if not new:  # algunos mandan páginas más chicas de lo que se pide: se sigue hasta que no haya nada nuevo
            break
    return seen


def rem_num(v, kind=int):
    try:
        v = kind(v)
        return v if 0 <= v < 1e12 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def rem_row(s, al):
    """Una canción del servidor con los campos de la tabla «tracks». al: su disco."""
    text = lambda *v: next((clean(x)[:500] for x in v if isinstance(x, str) and clean(x)), None)
    ext = re.sub(r"[^a-z0-9]", "", str(s.get("suffix") or "").lower())[:8]
    bits, kbps = rem_num(s.get("bitDepth")), rem_num(s.get("bitRate"))
    codec = "ALAC" if ext in ("m4a", "mp4") and (bits >= 16 or kbps > 500) else REM_CODEC.get(ext, ext.upper())
    size, dur = rem_num(s.get("size")), rem_num(s.get("duration"), float)
    created = re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", str(s.get("created") or ""))
    try:
        at = calendar.timegm(time.strptime(created[0], "%Y-%m-%dT%H:%M:%S")) if created else 0
    except (ValueError, OverflowError):
        at = 0
    genre = text(s.get("genre"), al.get("genre"))
    return {"rid": str(s["id"])[:200], "alid": str(s.get("albumId") or s.get("parent") or "")[:200], "mtime": at, "size": size or round(kbps * 125 * dur),
            "title": text(s.get("title")) or "?", "artist": text(s.get("displayArtist"), s.get("artist")),
            "albumartist": text(s.get("displayAlbumArtist"), al.get("displayArtist"), al.get("artist")),
            "album": text(s.get("album"), al.get("name"), al.get("title")) or "Sin título", "genre": norm_genre(genre) if genre else None,
            "year": str(rem_num(s.get("year")) or rem_num(al.get("year")) or "") or None, "track": rem_num(s.get("track")), "disc": rem_num(s.get("discNumber")),
            "duration": dur, "codec": codec, "sr": rem_num(s.get("samplingRate")), "bits": bits if codec in LOSSLESS else 0, "ch": rem_num(s.get("channelCount")),
            "art": str(al.get("coverArt") or s.get("coverArt") or "")[:300]}


def rem_catalog():
    """{id: canción} con todo lo que tiene el servidor."""
    albums = rem_pages("getAlbumList2", ("albumList2", "album"), "size", "offset", type="alphabeticalByName")
    try:  # sin palabras, los servidores de hoy dan todas las canciones de corrido
        songs = rem_pages("search3", ("searchResult3", "song"), "songCount", "songOffset", query='""', artistCount=0, albumCount=0)
    except RemError:
        songs = {}
    got = Counter(str(s.get("albumId")) for s in songs.values())
    # y a los que no, se les pregunta disco por disco
    short = [i for i, al in albums.items() if got[i] < max(1, rem_num(al.get("songCount")))]
    STATE.update(phase=tr("Leyendo el servidor"), total=len(short), done=0)

    def one(i):
        try:
            return rem_list(rem_ask("getAlbum", id=i), "album", "song")
        except RemError as e:
            if e.code == 70:  # lo quitaron mientras tanto
                return []
            raise
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, page in zip(short, ex.map(one, short)):
            songs.update({str(s["id"]): {**s, "albumId": i} for s in page})
            STATE["done"] += 1
    return {i: rem_row(s, albums.get(str(s.get("albumId")), {})) for i, s in songs.items() if not s.get("isDir") and not s.get("isVideo")}


class RemoteSource(Source):
    """Un servidor Subsonic. Si no contesta, se conserva el catálogo de la última vez."""
    sid = "remoto"

    def __init__(self, con=None):
        self.con = con or CON

    def scan(self):
        c = rem_cfg()
        REM.update(busy=True, error="")
        try:
            new = {i: json.dumps(t, ensure_ascii=False, sort_keys=True) for i, t in rem_catalog().items()}
        except REM_FAILS as e:
            REM["error"] = rem_why(e)
            return False
        finally:
            REM["busy"] = False
        with DBLOCK:
            if rem_cfg() != c:  # lo desconectaron o lo cambiaron mientras se leía
                return False
            old = {r["id"]: r["body"] for r in self.con.execute("SELECT id,body FROM remote")}
            if old == new:
                return False
            self.con.execute("DELETE FROM remote")
            self.con.executemany("INSERT INTO remote VALUES(?,?)", new.items())
            self.con.commit()
        return True

    def tracks(self):
        with DBLOCK:
            rows = [json.loads(r["body"]) for r in self.con.execute("SELECT body FROM remote")]
        for t in rows:
            # path no es un archivo: solo ordena y distingue. Nada de lo que abre archivos toca las canciones de otra fuente
            t.update(path="remoto:" + t["rid"], pic_len=0, pic_off=None, group=t["alid"] or (t["albumartist"] or "") + "|" + t["album"],
                     rel=t["rid"], where=t["rid"], group_rel=t["alid"], group_where=t["alid"])
        return rows

    def cover(self, T):
        art = next((t["art"] for t in T if t["art"]), None)
        return ("remote", art) if art else None

    def audio(self, t):
        """Solo para ALAC, que ningún navegador abre: se baja y se convierte, igual que los de la computadora."""
        out = CACHE / (t["id"] + ".flac")
        if not out.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = CACHE / f"{t['id']}.{threading.get_ident()}.tmp.m4a"
            try:
                with rem_open("stream", id=t["rid"], format="raw") as r, open(tmp, "wb") as f:
                    shutil.copyfileobj(r, f, 1 << 18)
                if not alac_to_flac({**t, "path": str(tmp)}):
                    return None
            except REM_FAILS:
                return None
            finally:
                tmp.unlink(missing_ok=True)
        return str(out), "audio/flac"


def rem_cover(art):
    c = rem_cfg() or {}
    f = CACHE / f"portada-{hid(str(c.get('url')) + '|' + art, 24)}.img"
    try:
        data = f.read_bytes()
    except OSError:
        with rem_open("getCoverArt", id=art, size=1000) as r:
            data = r.read(20 << 20)
        if not pic_kind(data):
            raise ValueError
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{threading.get_ident()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(f)
    return data, pic_kind(data)


def pic_kind(b):
    """El tipo se decide por lo que trae, no por lo que diga el servidor."""
    return ("image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/png" if b[:8] == b"\x89PNG\r\n\x1a\n" else
            "image/webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else "image/gif" if b[:4] == b"GIF8" else None)


def rem_lyrics(t):
    try:
        found = rem_ask("getLyricsBySongId", id=t["rid"]).get("lyricsList") or {}
        best = None
        for x in found.get("structuredLyrics") or []:
            lines = [l for l in x.get("line") or [] if isinstance(l.get("value"), str)]
            plain = "\n".join(l["value"] for l in lines).strip()
            if not plain:
                continue
            synced = [{"t": max(0, (l["start"] - (x.get("offset") or 0)) / 1000), "line": l["value"]} for l in lines] if x.get("synced") else []
            if synced or not best:
                best = {"synced": synced, "plain": plain, "source": "servidor"}
            if synced:
                break
        return best
    except (*REM_FAILS, AttributeError, KeyError, TypeError):  # sin conexión, no tiene letras o las manda de otra forma
        return None


def rem_state():
    c = rem_cfg()
    with DBLOCK:
        n = CON.execute("SELECT COUNT(*) FROM remote").fetchone()[0]
    return {"on": bool(c), "url": c["url"] if c else "", "user": c["user"] if c else "", "n": n, "busy": REM["busy"], "error": REM["error"]}


def rem_forget():
    with DBLOCK:
        CON.execute("DELETE FROM remote")
        CON.commit()
    for f in CACHE.glob("portada-*.img"):
        f.unlink(missing_ok=True)
    REM["error"] = ""
    STATE["version"] += 1


def rem_scan():
    """Espera a que termine el escaneo que esté en marcha: ese empezó con el servidor de antes."""
    for _ in range(600):
        if not STATE["scanning"]:
            break
        time.sleep(0.5)
    scan()


def rem_post(act, data):
    with REM_LOCK:
        if act == "connect":
            c = {"url": rem_url(data.get("url")), "user": str(data.get("user") or "").strip()[:200], "password": str(data.get("password") or "")[:500], "plain": False}
            if not c["user"] or not c["password"]:
                raise Bad(tr("Escribe el usuario y la contraseña."))
            try:
                try:
                    rem_ask("ping", c)
                except RemError as e:
                    if e.code != 41:
                        raise
                    c["plain"] = True
                    rem_ask("ping", c)
            except REM_FAILS as e:
                raise Bad(rem_why(e))
            old = rem_cfg()
            save_config({**load_config(), "remote": c})
            if old and (old["url"], old["user"]) != (c["url"], c["user"]):
                rem_forget()
            REM["busy"] = True
            threading.Thread(target=rem_scan, daemon=True).start()
        elif act == "forget":
            save_config({k: v for k, v in load_config().items() if k != "remote"})
            rem_forget()
        else:
            raise Bad(tr("Acción desconocida."))
    return rem_state()


# ---------------------------------------------------------------- complemento: servidor para otras apps (Subsonic)
# Plan servidor-y-clientes, §3 (fase S1). Apagado por defecto. Al encenderlo, Surco escucha en la red de casa en un
# puerto APARTE que solo responde /rest/: la página y /api/ siguen únicamente en 127.0.0.1. Todo pide contraseña, la
# música es de solo lectura y los archivos se buscan por identificador, nunca por una ruta que mande el cliente.
SUB = {"srv": None, "hello": None, "error": "", "clients": {}, "fails": {}}
SUB_LOCK = threading.Lock()
SUB_USER = "surco"
SUB_PORT = 4533
SUB_HELLO = 4533  # UDP. Este no se cambia: es donde un reloj pregunta quién tiene Surco
SUB_FAILS, SUB_WINDOW = 20, 300  # intentos fallidos por aparato, y segundos en que se cuentan
SUB_THUMBS = threading.Semaphore(2)
SUB_COVER_SIZES = (128, 256, 512, 1024)


def sub_cfg():
    c = load_config().get("subsonic") or {}
    port = c.get("port")
    return {"enabled": bool(c.get("enabled")), "key": str(c.get("key") or ""),
            "port": port if isinstance(port, int) and 1024 <= port <= 65535 else SUB_PORT}


def sub_set(**kw):
    cfg = load_config()
    cfg["subsonic"] = {**sub_cfg(), **kw}
    save_config(cfg)


def lan_ip():
    """La dirección de esta computadora en la red de casa. No envía nada: solo pregunta qué interfaz se usaría."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def at_home(ip):
    return not ipaddress.ip_address(ip).is_global


# Conectar un reloj sin escribir la contraseña. Los dos acuerdan una clave (Diffie-Hellman, grupo 14 del RFC 3526) y enseñan el mismo número,
# que compara su dueño: con alguien en medio saldrían distintos. El reloj manda antes la huella de su parte; si no, el de en medio podría probar
# partes hasta dar con una del mismo número.
MEET_P = int("ffffffffffffffffc90fdaa22168c234c4c6628b80dc1cd129024e088a67cc74020bbea63b139b22514a08798e3404ddef9519b3cd3a431b302b0a6df25f1437"
             "4fe1356d6d51c245e485b576625e7ec6f44c42e9a637ed6b0bff5cb6f406b7edee386bfb5a899fa5ae9f24117c4b1fe649286651ece45b3dc2007cb8a163bf05"
             "98da48361c55d39a69163fa8fd24cf5f83655d23dca3ad961c62f356208552bb9ed529077096966d670c354e4abc9804f1746c08ca18217c32905e462e36ce3b"
             "e39e772c180e86039b2783a2ec07a28fb5c55df06f4c52c9de2bcbf6955817183995497cea956ae515d2261898fa051015728e5a8aacaa68ffffffffffffffff", 16)
MEET_OPEN, MEET_QUIET, MEET_MANY = 300, 20, 5  # segundos que se aceptan relojes, segundos sin saber de uno para olvidarlo, y cuántos a la vez
MEET_TRIES = 10  # cuántas veces se puede empezar: el de en medio también podría dejarlo a la mitad y repetir hasta que le toque el mismo número
MEET = {"until": 0, "asks": {}, "done": "", "tries": 0}


def meet_asks():
    """Los relojes que siguen ahí. Con SUB_LOCK."""
    now = time.time()
    MEET["asks"] = {i: a for i, a in MEET["asks"].items() if now - a["seen"] < MEET_QUIET and (now < MEET["until"] or a["ok"] is not None)}
    return MEET["asks"]


def meet_state():
    with SUB_LOCK:
        asks = [{"id": i, "name": a["name"], "code": a["code"]} for i, a in meet_asks().items() if a["code"] and a["ok"] is None]
        return {"open": time.time() < MEET["until"], "asks": asks, "done": MEET["done"]}


def meet_post(act, data):
    """Lo que decide su dueño: aceptar relojes o ya no, y si ese es el suyo."""
    with SUB_LOCK:
        if act == "meet":
            MEET.update(until=time.time() + MEET_OPEN if data.get("open") else 0, done="", tries=0, asks={i: a for i, a in meet_asks().items() if a["ok"]})
            return
        a = meet_asks().get(str(data.get("id")))
        if a and a["code"]:
            a["ok"] = bool(data.get("ok"))
            if a["ok"]:
                MEET.update(until=0, done=a["name"])


def meet_hear(d):
    """Lo que manda un reloj: primero su nombre y la huella de su parte; después su parte, una y otra vez hasta que le contesten."""
    first = re.fullmatch(r"[0-9a-f]{64}", str(d.get("hash")))
    if not first and not (isinstance(d.get("id"), str) and re.fullmatch(r"[0-9a-f]{512}", str(d.get("key")))):
        raise ValueError
    now, key = time.time(), sub_cfg()["key"]
    with SUB_LOCK:
        asks = meet_asks()
        if first and now < MEET["until"]:
            MEET["tries"] += 1
            if MEET["tries"] > MEET_TRIES:
                MEET.update(until=0, asks={i: a for i, a in asks.items() if a["ok"]})
                return {"closed": True}
            for i in list(asks)[:max(0, len(asks) - MEET_MANY + 1)]:  # el que más lleva deja su lugar
                del asks[i]
            i, secret = secrets.token_hex(8), secrets.randbits(256)
            asks[i] = {"name": " ".join(str(d.get("name") or "").split())[:40] or tr("Reloj"), "hash": first[0], "secret": secret,
                       "mine": pow(2, secret, MEET_P), "code": "", "ok": None, "seen": now}
            return {"id": i, "key": f"{asks[i]['mine']:0512x}"}
        a = None if first else asks.get(d["id"])
        if not a:
            return {"gone": True} if now < MEET["until"] else {"closed": True}
        theirs = int(d["key"], 16)
        raw = theirs.to_bytes(256, "big")
        if hashlib.sha256(raw).hexdigest() != a["hash"] or not 1 < theirs < MEET_P - 1:
            del asks[d["id"]]
            return {"gone": True}
        a["seen"] = now
        a["code"] = f"{int.from_bytes(hashlib.sha256(raw + a['mine'].to_bytes(256, 'big')).digest()[:4], 'big') % 10000:04}"
        if a["ok"] is None:
            return {"wait": True}
        if not a["ok"]:
            return {"no": True}
        pad = hashlib.sha256(b"surco" + pow(theirs, a["secret"], MEET_P).to_bytes(256, "big")).digest()
        return {"password": bytes(x ^ y for x, y in zip(key.encode(), pad)).hex()}


# Código QR (ISO 18004): solo bytes, corrección M y versiones 1 a 6; sobra para una dirección con su contraseña.
QR_M = {1: (1, 16, 10), 2: (1, 28, 16), 3: (1, 44, 26), 4: (2, 32, 18), 5: (2, 43, 24), 6: (4, 27, 16)}  # bloques, datos, corrección
QR_MASK = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
           lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
           lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)


def qr_ecc(data, n):
    """Los n bytes de corrección Reed-Solomon de un bloque."""
    def mul(a, b):
        r = 0
        while b:
            r ^= a if b & 1 else 0
            a, b = (a << 1) ^ (0x11D if a & 0x80 else 0), b >> 1
        return r
    gen, x = [1], 1
    for _ in range(n):
        gen = [a ^ mul(b, x) for a, b in zip(gen + [0], [0] + gen)]
        x = mul(x, 2)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        k = rem[i]
        for j, g in enumerate(gen):
            rem[i + j] ^= mul(g, k)
    return rem[-n:]


@functools.lru_cache(maxsize=4)
def qr_matrix(text):
    """El código como filas de 0 y 1 (1 = oscuro), sin el margen."""
    raw = text.encode()
    v = next((v for v, (b, d, _) in QR_M.items() if len(raw) + 2 <= b * d), None)
    if v is None:
        raise ValueError(tr("Texto demasiado largo para el código QR."))
    blocks, size, ecc = QR_M[v]
    bits = f"0100{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(blocks * size - len(data))]
    parts = [data[i * size:(i + 1) * size] for i in range(blocks)]
    words = [b for col in zip(*parts) for b in col] + [b for col in zip(*(qr_ecc(p, ecc) for p in parts)) for b in col]
    stream = "".join(f"{b:08b}" for b in words)
    n = 17 + 4 * v
    fixed = {}
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # esquinas, con su borde blanco
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    fixed[r0 + r, c0 + c] = int(max(abs(r - 3), abs(c - 3)) not in (2, 4))
    for i in range(8, n - 8):
        fixed[6, i] = fixed[i, 6] = 1 - i % 2
    if v > 1:
        for r in range(-2, 3):
            for c in range(-2, 3):
                fixed[n - 7 + r, n - 7 + c] = int(max(abs(r), abs(c)) != 1)
    spots = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]
    twins = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for p in spots + twins:
        fixed[p] = 0
    fixed[n - 8, 8] = 1
    order = [(r, c - k) for i, c in enumerate([*range(n - 1, 6, -2), 5, 3, 1])
             for r in (range(n) if i % 2 else range(n - 1, -1, -1)) for k in (0, 1) if (r, c - k) not in fixed]

    def build(m):
        g = dict(fixed)
        for i, (r, c) in enumerate(order):
            g[r, c] = int(i < len(stream) and stream[i] == "1") ^ (not QR_MASK[m](r, c))
        rem = m << 10  # nivel M = 00
        for i in range(4, -1, -1):
            rem ^= (0x537 << i) if rem >> (i + 10) & 1 else 0
        fmt = f"{(m << 10 | rem) ^ 0x5412:015b}"
        for b, p, q in zip(fmt, spots, twins):
            g[p] = g[q] = int(b)
        return tuple(tuple(g[r, c] for c in range(n)) for r in range(n))

    def ugly(g):
        """Los castigos de la norma: rachas, cuadros de 2×2, falsas esquinas y desequilibrio."""
        s = 0
        for line in (*g, *zip(*g)):
            t = "".join(map(str, line))
            s += sum(len(x) - 2 for x in re.findall(r"0{5,}|1{5,}", t))
            s += 40 * (t.count("10111010000") + t.count("00001011101"))
        s += 3 * sum(g[r][c] == g[r][c + 1] == g[r + 1][c] == g[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
        return s + 10 * int(abs(sum(map(sum, g)) * 100 / n / n - 50) / 5)
    return min(map(build, range(8)), key=ugly)


def qr_path(text):
    """(lado, trazo SVG) del código, con el margen blanco de 4 módulos que pide la norma."""
    g = qr_matrix(text)
    return len(g) + 8, "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(g) for c, x in enumerate(row) if x)


# La página que abre el QR. No lleva ningún dato: la contraseña viaja después del «#», que el navegador nunca envía. {{…}}: se traduce.
SUB_PAGE = """<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{{Conectar con Surco}}</title><style>
:root{color-scheme:light dark;--bg:#f2efe8;--ink:#171612;--mute:#5f5b52;--card:#fbfaf6;--line:#d6d0c3}
@media(prefers-color-scheme:dark){:root{--bg:#171612;--ink:#f2efe8;--mute:#a8a398;--card:#22201b;--line:#3b382f}}
*{box-sizing:border-box}body{margin:0 auto;max-width:480px;padding:28px 20px;background:var(--bg);color:var(--ink);font:17px/1.5 system-ui,sans-serif}
h1{font-size:26px;margin:0 0 6px}p{color:var(--mute);margin:0 0 20px}div{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:0 0 12px}
label{display:block;color:var(--mute);font-size:14px}input{width:100%;border:0;background:none;color:inherit;font:600 17px ui-monospace,monospace;padding:4px 0 10px;outline-offset:4px}
button,a{width:100%;min-height:48px;border:0;border-radius:24px;background:var(--ink);color:var(--bg);font:600 16px system-ui,sans-serif}
a{display:grid;place-items:center;text-decoration:none;margin:14px 0 24px}[hidden]{display:none}</style>
<h1>{{Conectar con Surco}}</h1><a id="o" hidden>{{Abrir en la app de Surco}}</a><p id="t">{{En tu app, agrega un servidor <b>Subsonic</b> o <b>Navidrome</b> y pega estos tres datos.}}</p>
<main id="m" hidden><div><label for="a">{{Dirección}}</label><input id="a" readonly><button data-c="a">{{Copiar dirección}}</button></div>
<div><label for="u">{{Usuario}}</label><input id="u" readonly value="surco"><button data-c="u">{{Copiar usuario}}</button></div>
<div><label for="k">{{Contraseña}}</label><input id="k" readonly><button data-c="k">{{Copiar contraseña}}</button></div></main>
<p role="status" id="s"></p><script>
const $=i=>document.getElementById(i);let k=decodeURIComponent(location.hash.slice(1));
try{if(k)sessionStorage.k=k;else k=sessionStorage.k||''}catch(e){}
history.replaceState(null,'',location.pathname);
if(k){$('a').value=location.origin;$('k').value=k;$('m').hidden=false;
if(/Android/.test(navigator.userAgent)){$('o').href='surco://'+location.host+'/#'+encodeURIComponent(k);$('o').hidden=false}}else $('t').textContent='{{Escanea otra vez el código QR de Surco: está en Configuración, en «Servidor para otras apps».}}';
document.addEventListener('click',e=>{const b=e.target.closest('[data-c]');if(!b)return;const i=$(b.dataset.c);i.focus();i.setSelectionRange(0,i.value.length);
let ok=false;try{ok=document.execCommand('copy')}catch(e){}
const t=b.textContent;b.textContent=ok?'{{Copiado}}':'{{Mantén presionado el texto para copiarlo}}';$('s').textContent=b.textContent;setTimeout(()=>{b.textContent=t},1800)});
</script></html>"""


def sub_state():
    c = sub_cfg()
    st = {"enabled": c["enabled"], "running": SUB["srv"] is not None, "error": SUB["error"], "port": c["port"]}
    if c["enabled"]:
        with SUB_LOCK:
            seen = sorted(SUB["clients"].items(), key=lambda x: -x[1])[:8]
        st.update(url=f"http://{lan_ip()}:{c['port']}", user=SUB_USER, password=c["key"],
                  qr=qr_path(f"http://{lan_ip()}:{c['port']}/#{quote(c['key'], safe='')}"),
                  clients=[{"app": a, "ip": ip, "last": t} for (a, ip), t in seen], meet=meet_state())
    return st


def sub_stop():
    with SUB_LOCK:
        MEET.update(until=0, asks={}, done="")
    for k in ("srv", "hello"):
        srv, SUB[k] = SUB[k], None
        if srv:
            srv.shutdown()
            srv.server_close()


def sub_apply():
    """Enciende o apaga el servidor según la configuración."""
    sub_stop()
    SUB["error"] = ""
    c = sub_cfg()
    if not c["enabled"]:
        return
    if not c["key"]:
        sub_set(key=secrets.token_urlsafe(12))
    try:
        srv = SubServer(("0.0.0.0", c["port"]), Rest)
    except OSError:
        SUB["error"] = tr("El puerto {0} está ocupado por otro programa (¿Navidrome?).", c["port"])
        return
    SUB["srv"] = srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        SUB["hello"] = srv = socketserver.UDPServer(("0.0.0.0", SUB_HELLO), SubHello)
    except OSError:
        return  # el servidor funciona igual; en el reloj habrá que escribir la dirección
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def sub_post(act, data):
    if act == "config":
        kw = {}
        if "enabled" in data:
            kw["enabled"] = bool(data["enabled"])
        if "port" in data:
            if not isinstance(data["port"], int) or not 1024 <= data["port"] <= 65535:
                raise Bad(tr("El puerto debe ser un número entre 1024 y 65535."))
            kw["port"] = data["port"]
        sub_set(**kw)
    elif act == "newkey":
        sub_set(key=secrets.token_urlsafe(12))
        with SUB_LOCK:
            SUB["clients"].clear()
    elif act in ("meet", "answer"):
        meet_post(act, data)
        return sub_state()
    else:
        raise Bad(tr("Acción desconocida."))
    sub_apply()
    return sub_state()


class SubError(Exception):
    def __init__(self, code, msg, http=200):
        super().__init__(msg)
        self.code, self.http = code, http


def sub_auth(q, ip):
    """Comprueba quién llama. Acepta clave de API (OpenSubsonic), token con sal o contraseña."""
    now, key = time.time(), sub_cfg()["key"]
    with SUB_LOCK:
        fails = [t for t in SUB["fails"].get(ip, []) if now - t < SUB_WINDOW]
        if len(fails) >= SUB_FAILS:
            raise SubError(40, tr("Demasiados intentos fallidos. Espera unos minutos."), 429)
    same = lambda a, b: hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))
    code = 40
    if "apiKey" in q:
        if "u" in q:
            raise SubError(43, tr("Manda la clave de API o el usuario, no los dos."))
        ok, code = same(q["apiKey"], key), 44
    elif "u" in q and "t" in q and "s" in q:
        ok = same(q["t"].lower(), hashlib.md5((key + q["s"]).encode("utf-8", "replace")).hexdigest())
    elif "u" in q and "p" in q:
        p = q["p"]
        if p.startswith("enc:"):
            try:
                p = bytes.fromhex(p[4:]).decode("utf-8", "replace")
            except ValueError:
                p = ""
        ok = same(p, key)
    else:
        raise SubError(10, tr("Faltan el usuario o la contraseña."))
    if "apiKey" not in q:
        ok = same(q["u"].lower(), SUB_USER) and ok
    if not (ok and key):
        with SUB_LOCK:
            if len(SUB["fails"]) > 1000:
                SUB["fails"].clear()
            SUB["fails"][ip] = fails + [now]
        raise SubError(code, tr("Usuario o contraseña incorrectos."))
    with SUB_LOCK:
        SUB["fails"].pop(ip, None)
        if len(SUB["clients"]) < 200:
            SUB["clients"][(q.get("c", "")[:40] or "App", ip)] = now


def sub_iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t or 0))


def sub_fold(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


SUB_IX = {"tracks": None}


def sub_index():
    """La biblioteca ordenada como la pide Subsonic: artistas, discos y canciones."""
    lib = build_library()
    if SUB_IX["tracks"] is lib["tracks"]:
        return SUB_IX["ix"]
    groups = {}
    for t in here_only(lib):  # lo de otro servidor no se vuelve a repartir desde aquí
        groups.setdefault(t["aid"], []).append(t)
    albums, artists = {}, {}
    for aid, T in groups.items():
        T.sort(key=lambda t: (t["disc"] or 1, t["track"] or 999, t["path"]))
        name = T[0]["alartist"]
        arid = "ar-" + hid(id_key(name), 12)
        y = re.search(r"\d{4}", str(most(t["year"] for t in T) or ""))
        a = {"id": aid, "name": T[0]["altitle"], "artist": name, "artistId": arid, "tracks": T,
             "year": int(y[0]) if y else 0, "genre": most(t["genre"] for t in T), "cover": aid in lib["covers"],
             "created": max(t["mtime"] or 0 for t in T), "duration": round(sum(t["duration"] or 0 for t in T))}
        a["find"] = sub_fold(a["name"] + " " + name)
        albums[aid] = a
        artists.setdefault(arid, {"id": arid, "name": name, "find": sub_fold(name), "albums": []})["albums"].append(a)
    for ar in artists.values():
        ar["albums"].sort(key=lambda a: (a["year"], a["name"].lower()))
    mine = {t["id"]: t for a in albums.values() for t in a["tracks"]}
    ix = {"lib": {**lib, "tracks": mine}, "albums": albums, "artists": artists, "covers": lib["covers"],
          "bypk": {k: i for k, i in lib["bypk"].items() if i in mine},
          "songs": [(sub_fold(f"{t['title']} {t['artist'] or ''} {t['altitle']}"), t)
                    for a in sorted(albums.values(), key=lambda a: a["find"]) for t in a["tracks"]]}
    SUB_IX.update(tracks=lib["tracks"], ix=ix)
    return ix


class SubPlays(dict):
    """Reproducciones por clave de canción, más los favoritos. own: solo las que contó Surco, que son las que se sincronizan con el teléfono."""
    songs, songs_at, stars, own = frozenset(), 0, {}, {}


def sub_plays():
    p = SubPlays(plays_all())
    with DBLOCK:
        p.own = {r["key"]: r["n"] for r in CON.execute("SELECT key,n FROM plays")}
        p.stars = {(r["kind"], r["key"]): r["time"] for r in CON.execute("SELECT * FROM stars")}
        pid = fav_id()
        if pid is not None:
            fav = pl_get(pid)
            p.songs, p.songs_at = set(fav["items"]), fav["created"]
    return p


class SubQuery(dict):
    """Los parámetros de una petición. Como dict da el último valor; all() los da todos."""
    def __init__(self, pairs=()):
        super().__init__(pairs)
        self.pairs = list(pairs)

    def all(self, k):
        return [v for n, v in self.pairs if n == k]


def sub_song(ix, t, plays):
    a = ix["albums"][t["aid"]]
    ext = os.path.splitext(t["path"])[1].lower()
    o = {"id": t["id"], "parent": t["aid"], "isDir": False, "title": t["title"], "album": a["name"],
         "artist": t["artist"] or a["artist"], "albumId": t["aid"], "artistId": a["artistId"], "type": "music",
         "mediaType": "song", "isVideo": False, "size": t["size"] or 0, "suffix": ext[1:],
         "contentType": CTYPE.get(ext, "application/octet-stream"), "duration": round(t["duration"] or 0),
         "discNumber": t["disc"] or 1, "created": sub_iso(t["mtime"]), "playCount": plays.get(t["pk"], (0,))[0],
         # una ruta inventada con los datos de la canción: la verdadera no sale de la computadora
         "path": "/".join(safe_name(x) for x in (a["artist"], a["name"], t["title"])) + ext}
    if t["duration"]:
        o["bitRate"] = round(((t["size"] or 0) - (t["pic_len"] or 0)) * 8 / t["duration"] / 1000)
    if o["playCount"] != plays.own.get(t["pk"], 0):
        o["ownCount"] = plays.own.get(t["pk"], 0)
    last = plays.get(t["pk"], (0, 0))[1]
    if last:
        o["played"] = sub_iso(last)
    if t["pk"] in plays.songs:
        o["starred"] = sub_iso(plays.songs_at)
    if t["codec"] == "ALAC" and has_ffmpeg():  # se entrega convertido a FLAC (sin pérdida), igual que en la ventana
        o.update(transcodedSuffix="flac", transcodedContentType="audio/flac")
    y = re.search(r"\d{4}", str(t["year"] or ""))
    for k, v in (("track", t["track"]), ("year", int(y[0]) if y else 0), ("genre", t["genre"]), ("samplingRate", t["sr"]),
                 ("bitDepth", t["bits"]), ("channelCount", t["ch"]), ("coverArt", t["aid"] if a["cover"] else None)):
        if v:
            o[k] = v
    return o


def sub_album(a, plays, legacy=False):
    o = {"id": a["id"], "name": a["name"], "artist": a["artist"], "artistId": a["artistId"], "songCount": len(a["tracks"]),
         "duration": a["duration"], "created": sub_iso(a["created"]),
         "playCount": sum(plays.get(t["pk"], (0,))[0] for t in a["tracks"])}
    for k, v in (("year", a["year"]), ("genre", a["genre"]), ("coverArt", a["id"] if a["cover"] else None)):
        if v:
            o[k] = v
    if ("album", a["id"]) in plays.stars:
        o["starred"] = sub_iso(plays.stars["album", a["id"]])
    if legacy:  # apps viejas, que navegan por «carpetas»
        o.update(parent=a["artistId"], isDir=True, title=a["name"], album=a["name"])
    return o


def sub_artist(ar, plays=None):
    o = {"id": ar["id"], "name": ar["name"], "albumCount": len(ar["albums"])}
    cov = next((a["id"] for a in ar["albums"] if a["cover"]), None)
    if cov:
        o["coverArt"] = cov
    if plays and ("artist", ar["id"]) in plays.stars:
        o["starred"] = sub_iso(plays.stars["artist", ar["id"]])
    return o


def sub_artists(ix):
    by = {}
    for ar in sorted(ix["artists"].values(), key=lambda x: x["find"]):
        c = ar["find"][:1].upper()
        by.setdefault(c if c.isalpha() else "#", []).append(sub_artist(ar))
    return [{"name": k, "artist": v} for k, v in sorted(by.items())]


def sub_int(q, k, default, top=None):
    try:
        v = max(0, int(q.get(k, default)))
    except ValueError:
        raise SubError(0, tr("«{0}» debe ser un número.", k))
    return min(v, top) if top else v


def sub_need(q, k):
    if not q.get(k):
        raise SubError(10, tr("Falta «{0}».", k))
    return q[k]


def sub_get(table, i, what):
    v = table.get(i)
    if v is None:
        raise SubError(70, tr("No encontré {0}.", what))
    return v


def sub_album_list(ix, q, plays):
    A, kind = list(ix["albums"].values()), sub_need(q, "type")
    A.sort(key=lambda a: (sub_fold(a["name"]), a["id"]))
    last = lambda a: max(plays.get(t["pk"], (0, 0))[1] or 0 for t in a["tracks"])
    total = lambda a: sum(plays.get(t["pk"], (0,))[0] for t in a["tracks"])
    if kind == "random":
        random.shuffle(A)
    elif kind == "newest":
        A.sort(key=lambda a: -a["created"])
    elif kind in ("frequent", "highest"):
        A = sorted((a for a in A if total(a)), key=lambda a: -total(a))
    elif kind == "recent":
        A = sorted((a for a in A if last(a)), key=lambda a: -last(a))
    elif kind == "alphabeticalByArtist":
        A.sort(key=lambda a: (sub_fold(a["artist"]), a["year"], sub_fold(a["name"])))
    elif kind == "byYear":
        lo, hi = sub_int(q, "fromYear", 0), sub_int(q, "toYear", 9999)
        A = sorted((a for a in A if min(lo, hi) <= a["year"] <= max(lo, hi) and a["year"]), key=lambda a: a["year"], reverse=lo > hi)
    elif kind == "byGenre":
        g = sub_fold(sub_need(q, "genre"))
        A = [a for a in A if sub_fold(a["genre"]) == g]
    elif kind == "starred":
        A = sorted((a for a in A if ("album", a["id"]) in plays.stars), key=lambda a: -plays.stars["album", a["id"]])
    elif kind != "alphabeticalByName":
        raise SubError(0, tr("Tipo de lista desconocido."))
    off = sub_int(q, "offset", 0)
    return A[off:off + sub_int(q, "size", 10, 500)]


def sub_search(ix, q, plays, legacy=False):
    words = sub_fold(q.get("query", "").replace('"', " ").replace("*", " ")).split()
    hit = lambda text: all(w in text for w in words)  # sin palabras devuelve todo: así sincronizan varias apps

    def cut(items, k):
        off = sub_int(q, k + "Offset", 0)
        return items[off:off + sub_int(q, k + "Count", 20, 1000)]
    artists = sorted((a for a in ix["artists"].values() if hit(a["find"])), key=lambda a: a["find"])
    albums = sorted((a for a in ix["albums"].values() if hit(a["find"])), key=lambda a: (a["find"], a["id"]))
    return {"artist": [sub_artist(a) for a in cut(artists, "artist")],
            "album": [sub_album(a, plays, legacy) for a in cut(albums, "album")],
            "song": [sub_song(ix, t, plays) for t in cut([t for f, t in ix["songs"] if hit(f)], "song")]}


def sub_playlist(ix, p, plays, full=False):
    T = [ix["lib"]["tracks"][ix["bypk"][k]] for k in p["items"] if k in ix["bypk"]]
    o = {"id": str(p["id"]), "name": p["name"], "owner": SUB_USER, "public": False, "songCount": len(T),
         "duration": round(sum(t["duration"] or 0 for t in T)), "created": sub_iso(p["created"]), "changed": sub_iso(p["created"]),
         "readonly": bool(p.get("auto"))}
    if full:
        o["entry"] = [sub_song(ix, t, plays) for t in T]
    return o


def sub_edit_playlist(ix, m, q):
    """Crear, cambiar y borrar listas. Las canciones de una lista que hoy no están en la biblioteca no se pierden."""
    keys = lambda ids: [sub_get(ix["lib"]["tracks"], i, tr("esa canción"))["pk"] for i in ids[:5000]]
    raw = q.get("playlistId") if m == "createPlaylist" else q.get("id") if m == "deletePlaylist" else sub_need(q, "playlistId")
    try:
        if m == "createPlaylist" and not raw:
            pid = pl_create(sub_need(q, "name"), keys(q.all("songId")))["id"]
            m3u_bg(pid)
        else:
            pid = int(raw) if (raw or "").isdecimal() else -1
            with DBLOCK:
                items = pl_get(pid)["items"]
            if m == "deletePlaylist":
                pl_do(pid, "delete", {})
                return {}
            shown = [k for k in items if k in ix["bypk"]]  # lo que ve la app: los índices se refieren a esto
            if m == "createPlaylist":  # con playlistId, reemplaza el contenido
                new = keys(q.all("songId")) + [k for k in items if k not in ix["bypk"]]
            else:
                out = {shown[int(i)] for i in q.all("songIndexToRemove") if i.isdecimal() and int(i) < len(shown)}
                new = [k for k in items if k not in out] + keys(q.all("songIdToAdd"))
            with DBLOCK:
                pl_save(pid, list(dict.fromkeys(new)))
                CON.commit()
            if q.get("name"):
                pl_do(pid, "rename", {"name": q["name"]})
            else:
                m3u_bg(pid)
            if m == "updatePlaylist":
                return {}
        with DBLOCK:
            p = pl_get(pid)
    except Bad as e:
        raise SubError(70, str(e))
    return {"playlist": sub_playlist(ix, p, sub_plays(), True)}


# Versiones ligeras (fase S3): solo si la app las pide, para no gastar datos móviles con FLAC. Se hacen completas en la
# caché y luego se envían: así se sabe el tamaño y se puede adelantar la canción.
SUB_LIGHT = {"mp3": ("mp3", "audio/mpeg", ["-c:a", "libmp3lame"], (64, 96, 128, 160, 192, 256, 320)),
             "opus": ("opus", "audio/ogg", ["-c:a", "libopus", "-f", "ogg"], (48, 64, 96, 128, 160, 192, 256))}
SUB_CACHE_MAX = 2 * 1024 ** 3
SUB_CONV = threading.Semaphore(2)
SUB_CONV_LOCKS = {}
SUB_CONV_MAX = 1800  # segundos: una canción pesada que está en la nube puede tardar muchos minutos en leerse


def sub_light_plan(t, q):
    """(formato, kbps) si hay que convertir la canción para esta petición; None si va el original."""
    fmt, top = q.get("format", "").lower(), sub_int(q, "maxBitRate", 0)
    if fmt == "raw" or not has_ffmpeg() or not t["duration"]:
        return None
    now = ((t["size"] or 0) - (t["pic_len"] or 0)) * 8 / t["duration"] / 1000
    ext = os.path.splitext(t["path"])[1].lower()[1:]
    fmt = {"ogg": "opus", "oga": "opus"}.get(fmt, fmt)
    other = fmt in SUB_LIGHT and fmt != {"ogg": "opus", "oga": "opus"}.get(ext, ext)
    if not other and not (top and now > top * 1.1):
        return None
    fmt = fmt if fmt in SUB_LIGHT else "mp3"  # lo que cualquier aparato entiende
    rates = SUB_LIGHT[fmt][3]
    return fmt, max((r for r in rates if r <= (top or 192)), default=rates[0])


def sub_prune():
    """Mantiene la caché de versiones ligeras y portadas por debajo del límite: borra lo que lleva más sin usarse."""
    files = []
    for f in [*CACHE.glob("ligera-*"), *CACHE.glob("portada-*")]:
        try:
            st = f.stat()
            files.append((st.st_mtime, st.st_size, f))
        except OSError:
            pass
    total = sum(x[1] for x in files)
    for _, size, f in sorted(files, key=lambda x: x[0]):
        if total <= SUB_CACHE_MAX:
            break
        try:
            f.unlink()
            total -= size
        except OSError:
            pass


def sub_light(t, fmt, kbps, gone=lambda: False):
    """(ruta, tipo MIME) de la versión ligera, o None si no se pudo convertir. gone: ¿ya colgó quien la pidió?"""
    ext, ctype, codec, _ = SUB_LIGHT[fmt]
    out = CACHE / f"ligera-{hid(t['path'] + '|' + str(t['mtime']), 20)}-{kbps}.{ext}"
    with SUB_LOCK:
        lock = SUB_CONV_LOCKS.setdefault(out.name, threading.Lock())
    with lock:  # dos peticiones de la misma canción no la convierten dos veces
        if out.exists():
            os.utime(out)
        else:
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp")
            with SUB_CONV:
                if gone():  # si no, cada intento de quien se cansa de esperar sería otra conversión
                    raise ConnectionResetError
                try:
                    ok = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", t["path"], "-map", "0:a:0", "-b:a", f"{kbps}k",
                                         *codec, *([] if fmt == "opus" else ["-f", "mp3"]), str(tmp)],
                                        capture_output=True, stdin=subprocess.DEVNULL, timeout=SUB_CONV_MAX).returncode == 0
                except (OSError, subprocess.SubprocessError):
                    ok = False
            if ok:
                tmp.replace(out)
                sub_prune()
            else:
                tmp.unlink(missing_ok=True)
    return (str(out), ctype) if out.exists() else None


def sub_call(m, q):
    """Un método de Subsonic que responde datos (no archivos)."""
    if m == "ping":
        return {}
    if m == "getLicense":
        return {"license": {"valid": True}}
    if m == "getMusicFolders":
        return {"musicFolders": {"musicFolder": [{"id": 1, "name": "Surco"}]}}
    if m == "getUser":
        no = {k + "Role": False for k in ("admin", "settings", "upload", "coverArt", "comment", "podcast",
                                         "share", "jukebox", "videoConversion")}
        return {"user": {"username": SUB_USER, "scrobblingEnabled": True, "streamRole": True, "downloadRole": True, "playlistRole": True,
                         **no, "folder": [1]}}
    ix, plays = sub_index(), sub_plays()
    if m == "getArtists":
        return {"artists": {"ignoredArticles": "", "index": sub_artists(ix)}}
    if m == "getIndexes":
        return {"indexes": {"ignoredArticles": "", "index": sub_artists(ix),
                            "lastModified": round(1000 * max((a["created"] for a in ix["albums"].values()), default=0))}}
    if m == "getArtist":
        ar = sub_get(ix["artists"], sub_need(q, "id"), tr("ese artista"))
        return {"artist": {**sub_artist(ar, plays), "album": [sub_album(a, plays) for a in ar["albums"]]}}
    if m == "getAlbum":
        a = sub_get(ix["albums"], sub_need(q, "id"), tr("ese disco"))
        return {"album": {**sub_album(a, plays), "song": [sub_song(ix, t, plays) for t in a["tracks"]]}}
    if m == "getMusicDirectory":
        i = sub_need(q, "id")
        if i in ix["artists"]:
            ar = ix["artists"][i]
            return {"directory": {"id": i, "name": ar["name"], "child": [sub_album(a, plays, True) for a in ar["albums"]]}}
        a = sub_get(ix["albums"], i, tr("esa carpeta"))
        return {"directory": {"id": i, "parent": a["artistId"], "name": a["name"],
                              "child": [sub_song(ix, t, plays) for t in a["tracks"]]}}
    if m == "getSong":
        return {"song": sub_song(ix, sub_get(ix["lib"]["tracks"], sub_need(q, "id"), tr("esa canción")), plays)}
    if m in ("getAlbumList", "getAlbumList2"):
        old = m == "getAlbumList"
        return {m[3].lower() + m[4:]: {"album": [sub_album(a, plays, old) for a in sub_album_list(ix, q, plays)]}}
    if m == "getGenres":
        g = {}
        for a in ix["albums"].values():
            if a["genre"]:
                x = g.setdefault(a["genre"], [0, 0])
                x[0] += len(a["tracks"]); x[1] += 1
        return {"genres": {"genre": [{"value": k, "songCount": n, "albumCount": d} for k, (n, d) in sorted(g.items())]}}
    if m in ("getRandomSongs", "getSongsByGenre"):
        T = [t for _, t in ix["songs"]]
        if q.get("genre") or m == "getSongsByGenre":
            g = sub_fold(sub_need(q, "genre"))
            T = [t for t in T if sub_fold(t["genre"]) == g or sub_fold(ix["albums"][t["aid"]]["genre"]) == g]
        if m == "getSongsByGenre":
            off = sub_int(q, "offset", 0)
            return {"songsByGenre": {"song": [sub_song(ix, t, plays) for t in T[off:off + sub_int(q, "count", 10, 500)]]}}
        lo, hi = sub_int(q, "fromYear", 0), sub_int(q, "toYear", 9999)
        if "fromYear" in q or "toYear" in q:
            T = [t for t in T if lo <= ix["albums"][t["aid"]]["year"] <= hi]
        T = random.sample(T, min(len(T), sub_int(q, "size", 10, 500)))
        return {"randomSongs": {"song": [sub_song(ix, t, plays) for t in T]}}
    if m in ("search2", "search3"):
        return {"searchResult" + m[-1]: sub_search(ix, q, plays, m == "search2")}
    if m == "getPlaylists":
        return {"playlists": {"playlist": [sub_playlist(ix, p, plays) for p in pl_shown()]}}
    if m == "getPlaylist":
        p = next((p for p in pl_shown() if str(p["id"]) == sub_need(q, "id")), None)
        if not p:
            raise SubError(70, tr("No encontré esa lista."))
        return {"playlist": sub_playlist(ix, p, plays, True)}
    if m in ("createPlaylist", "updatePlaylist", "deletePlaylist"):
        return sub_edit_playlist(ix, m, q)
    if m in ("getStarred", "getStarred2"):
        old, stars = m == "getStarred", plays.stars
        when = lambda kind, table: sorted((x for i, x in table.items() if (kind, i) in stars), key=lambda x: -stars[kind, x["id"]])
        return {m[3].lower() + m[4:]: {"artist": [sub_artist(x, plays) for x in when("artist", ix["artists"])],
                                       "album": [sub_album(x, plays, old) for x in when("album", ix["albums"])],
                                       "song": [sub_song(ix, t, plays) for _, t in ix["songs"] if t["pk"] in plays.songs]}}
    if m in ("star", "unstar"):
        songs, marks = [], []
        for i in q.all("id") + q.all("albumId") + q.all("artistId"):
            if i in ix["lib"]["tracks"]:
                songs.append(ix["lib"]["tracks"][i]["pk"])
            else:
                marks.append(("album" if i in ix["albums"] else "artist", i))
                if i not in ix["albums"]:
                    sub_get(ix["artists"], i, tr("eso que quieres marcar"))
        if not songs and not marks:
            raise SubError(10, tr("Falta «id»."))
        with DBLOCK:
            if m == "star":
                CON.executemany("INSERT OR IGNORE INTO stars VALUES(?,?,?)", [(k, i, time.time()) for k, i in marks])
            else:
                CON.executemany("DELETE FROM stars WHERE kind=? AND key=?", marks)
            CON.commit()
        if songs:
            fav_set(songs, m == "star")
        return {}
    if m == "getLyricsBySongId":
        t = sub_get(ix["lib"]["tracks"], sub_need(q, "id"), tr("esa canción"))
        ly = find_lyrics(t)
        lines = [{"start": round(x["t"] * 1000), "value": x["line"]} for x in ly["synced"]] or \
                [{"value": x} for x in ly["plain"].split("\n") if ly["plain"]]
        return {"lyricsList": {"structuredLyrics": [{"displayArtist": t["artist"] or t["alartist"], "displayTitle": t["title"],
                                                     "lang": "und", "synced": bool(ly["synced"]), "line": lines}] if lines else []}}
    if m == "getLyrics":  # la forma vieja: por artista y título
        ar, ti = sub_fold(q.get("artist")), sub_fold(q.get("title"))
        t = next((t for _, t in ix["songs"] if ti and sub_fold(t["title"]) == ti and
                  (not ar or ar in (sub_fold(t["artist"]), sub_fold(t["alartist"])))), None)
        text = find_lyrics(t)["plain"] if t else ""
        return {"lyrics": {"artist": t["artist"] or t["alartist"], "title": t["title"], "value": text} if text else {}}
    if m == "savePlayQueue":
        ids = [i for i in q.all("id") if i in ix["lib"]["tracks"]][:5000]
        data = {"ids": ids, "current": q.get("current", ""), "position": sub_int(q, "position", 0), "time": time.time(),
                "by": q.get("c", "")[:40]}
        with DBLOCK:
            CON.execute("INSERT OR REPLACE INTO playqueue VALUES(1,?)", (json.dumps(data),))
            CON.commit()
        return {}
    if m == "getPlayQueue":
        with DBLOCK:
            row = CON.execute("SELECT data FROM playqueue WHERE id=1").fetchone()
        d = json.loads(row[0]) if row else {"ids": []}
        T = [ix["lib"]["tracks"][i] for i in d["ids"] if i in ix["lib"]["tracks"]]
        if not T:
            return {}
        o = {"position": d["position"], "username": SUB_USER, "changed": sub_iso(d["time"]), "changedBy": d["by"],
             "entry": [sub_song(ix, t, plays) for t in T]}
        if d["current"] in d["ids"]:
            o["current"] = d["current"]
        return {"playQueue": o}
    if m == "scrobble":
        T = [sub_get(ix["lib"]["tracks"], i, tr("esa canción")) for i in q.all("id") or [sub_need(q, "id")]]
        if q.get("submission", "true").lower() != "false":  # «false» solo avisa que empezó a sonar
            times = [int(x) / 1000 if x.isdecimal() else None for x in q.all("time")]
            for t, at in zip(T, times + [None] * len(T)):
                at = lb_past(at)
                count_play(t["pk"], at)
                lf_heard(t["pk"], at)  # también lo del teléfono: él no habla con Last.fm
                if q.get("c") != "Surco Android":  # solo pone al día la cuenta: a ListenBrainz manda lo suyo él mismo
                    lb_heard(t["pk"], at)
        return {}
    raise SubError(0, tr("Surco todavía no ofrece esa función."))


def sub_xml(name, v):
    """dict → XML de Subsonic: los valores simples son atributos; las listas y los dicts, elementos hijos."""
    el = ElementTree.Element(name)
    clean_ = lambda x: re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(x))
    if not isinstance(v, dict):
        el.text = clean_(v)
        return el
    for k, x in v.items():
        if isinstance(x, dict):
            el.append(sub_xml(k, x))
        elif isinstance(x, list):
            el.extend(sub_xml(k, i) for i in x)
        elif k == "value":
            el.text = clean_(x)
        else:
            el.set(k, str(x).lower() if isinstance(x, bool) else clean_(x))
    return el


def sub_thumb(data, size):
    """La portada reducida (JPEG), guardada en la caché. None si no hay ffmpeg o no se pudo."""
    size = next((s for s in SUB_COVER_SIZES if s >= size), None)
    if not size or not has_ffmpeg():
        return None
    out = CACHE / f"portada-{hashlib.sha1(data).hexdigest()[:20]}-{size}.jpg"
    if not out.exists():
        with SUB_THUMBS:
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-vf",
                                f"scale='min({size},iw)':-2", "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"],
                               input=data, capture_output=True, timeout=30)
        if r.returncode or not r.stdout:
            return None
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_bytes(r.stdout)
        tmp.replace(out)
    return out.read_bytes()


# ---------------------------------------------------------------- servidor HTTP
# Cada ventana de Surco mantiene abierta /api/alive. El servidor vive mientras haya al menos una:
# así no depende del proceso de Chromium, que en algunos escritorios se separa (otro scope de systemd,
# o una ventana que se entrega a una instancia ya abierta) y engañaba al cierre automático.
ALIVE = {"n": 0, "seen": False, "last": 0.0}
ALIVE_LOCK = threading.Lock()
# Surco funciona sin internet: la ventana solo puede hablar con este mismo servidor.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' blob: data:; media-src 'self'; font-src 'self'; connect-src 'self'; "
       "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'")
class H(BaseHTTPRequestHandler):
    server_version = "Surco"

    def log_message(self, *a):
        pass

    def ok_host(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        if not self.ok_host():
            return self.send_error(403)
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self.page()
            if re.fullmatch(r"/fonts/[a-z0-9-]+\.woff2", path) and (WEB / path[1:]).is_file():
                return self.send_file(WEB / path[1:], "font/woff2")
            if path == "/icon.svg":
                return self.send_file(WEB / "icon.svg", "image/svg+xml")
            if path == "/api/alive":
                return self.alive()
            if path == "/api/ping":
                return self.send_json({"app": "surco", "version": VERSION})
            if path == "/api/update":
                return self.send_json(upd_state())
            if path == "/api/subsonic":
                return self.send_json(sub_state())
            if path == "/api/meta":
                return self.send_json(meta_state())
            if path == "/api/meta/csv" and meta_cfg()["enabled"]:
                b = meta_csv()
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="surco-metadatos.csv"')
                self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(b)
            if path.startswith("/api/meta/album/"):
                try:
                    return self.send_json(meta_detail(path[16:]))
                except Bad as e:
                    return self.send_json({"error": str(e)}, 404)
            if path == "/api/status":
                cfg = load_config()
                return self.send_json({**STATE, "dirs": cfg.get("dirs", []), "ffmpeg": has_ffmpeg(), "m3u_dir": cfg.get("m3u_dir", "")})
            if path == "/api/output":
                return self.send_json(out_state())
            if path == "/api/releases":
                return self.send_json(rel_state())
            if path == "/api/library":
                lib = build_library()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(lib["json"])))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(lib["json"])
            if path == "/api/playlists":
                return self.send_json(pl_shown())
            if path == "/api/suggest":
                return self.send_json(sug_all())
            if path.startswith("/api/suggest/"):
                pid, skip = path[13:], (parse_qs(urlparse(self.path).query).get("skip") or ["0"])[0]
                try:
                    if not re.fullmatch(r"[0-9]{1,18}", pid) or not re.fullmatch(r"[0-9]{1,9}", skip):
                        raise Bad(tr("Esa lista ya no existe."))
                    return self.send_json(sug_get(int(pid), int(skip)))
                except Bad as e:
                    return self.send_json({"error": str(e)}, 400)
            if path == "/api/remote":
                return self.send_json(rem_state())
            if path == "/api/listenbrainz":
                return self.send_json(lb_state())
            if path == "/api/lastfm":
                return self.send_json(lf_state())
            if path == "/api/lyricsnet":
                return self.send_json(lyr_state())
            if path.startswith("/api/lyrics/"):
                t = build_library()["tracks"].get(path[12:])
                return self.send_json(find_lyrics(t)) if t else self.send_json({"error": tr("No encontré esa pista.")}, 404)
            if path.startswith("/api/shape/"):
                t = build_library()["tracks"].get(path[11:])
                b = shape_load(t) if t else None
                self.send_response(200 if b else 204)  # 204: todavía no se calcula
                self.send_header("Content-Type", "application/octet-stream")
                if b:
                    self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(b or b"")
            if path.startswith("/cover/"):
                return self.cover(path[7:])
            if path.startswith("/audio/"):
                return self.audio(path[7:])
        except (BrokenPipeError, ConnectionResetError):
            return
        self.send_error(404)

    def do_POST(self):
        if not self.ok_host() or self.headers.get("X-Surco") != "1":
            return self.send_error(403)
        path = urlparse(self.path).path
        if path.startswith("/api/shape/"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            t = build_library()["tracks"].get(path[11:])
            if not t or not 0 < n <= SHAPE_BYTES:
                self.close_connection = True  # lo que venga no se lee
                return self.send_error(400)
            try:
                return self.send_json({"ok": shape_save(t, self.rfile.read(n))})
            except OSError:  # disco lleno o caché de solo lectura: se vuelve a calcular la próxima vez
                return self.send_json({"ok": False})
        try:
            data = self.body()
        except Exception:
            return self.send_error(400)
        if path == "/api/pick":
            p = pick_folder(str(data.get("title") or tr("Elige tu carpeta de música"))[:80])
            return self.send_json({"path": p} if p is not None else {"error": tr("No hay un selector de carpetas disponible.")})
        if path == "/api/dirs":
            dirs = [os.path.abspath(os.path.expanduser(str(d))) for d in data.get("dirs", []) if str(d).strip()]
            bad = [d for d in dirs if not os.path.isdir(d)]
            if bad:
                return self.send_json({"error": tr("No existe la carpeta: {0}", bad[0])}, 400)
            save_config({**load_config(), "dirs": list(dict.fromkeys(dirs))})
            threading.Thread(target=scan, daemon=True).start()
            return self.send_json({"ok": True})
        if path == "/api/rescan":
            threading.Thread(target=lambda: (scan(), m3u_sync()), daemon=True).start()
            return self.send_json({"ok": True})
        if path.startswith("/api/listenbrainz/"):
            try:
                return self.send_json(lb_post(path[18:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/lastfm/"):
            try:
                return self.send_json(lf_post(path[12:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/remote/"):
            try:
                return self.send_json(rem_post(path[12:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/lyricsnet/"):
            try:
                return self.send_json(lyr_post(path[15:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/update/") or path.startswith("/api/meta/"):
            try:
                fn = upd_post if path.startswith("/api/update/") else meta_post
                r = fn(path.split("/")[3], data if isinstance(data, dict) else {})
                return self.send_json(r, 409 if r.get("busy") else 200)
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/subsonic/"):
            try:
                return self.send_json(sub_post(path[14:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/releases/"):
            try:
                return self.send_json(rel_post(path[14:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path == "/api/play":
            pk = str(data.get("pk", ""))[:600]
            if pk:
                at = lb_past(data.get("at"))
                count_play(pk, at)
                lb_heard(pk, at)
                lf_heard(pk, at)
            return self.send_json({"ok": True})
        if path.startswith("/api/suggest/"):
            try:
                return self.send_json(sug_post(path[13:], data if isinstance(data, dict) else {}))
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/playlists"):
            data = data if isinstance(data, dict) else {}
            try:
                if path == "/api/playlists":
                    r = {"playlist": pl_create(data.get("name"), pl_keys(data.get("keys", [])))}
                    m3u_bg(r["playlist"]["id"])
                    return self.send_json(r)
                if path == "/api/playlists/import":
                    r = import_m3u(data.get("path"), data.get("name"))
                    m3u_bg(r["playlist"]["id"])
                    return self.send_json(r)
                if path == "/api/playlists/m3udir":
                    d = str(data.get("dir") or "").strip()
                    d = os.path.abspath(os.path.expanduser(d)) if d else ""
                    if d and not os.path.isdir(d):
                        raise Bad(tr("No existe la carpeta: {0}", d))
                    save_config({**load_config(), "m3u_dir": d})
                    m3u_bg()
                    return self.send_json({"ok": True, "dir": d})
                m = re.fullmatch(r"/api/playlists/(\d+)/(rename|delete|add|remove|move|export)", path)
                if m:
                    return self.send_json(pl_do(int(m.group(1)), m.group(2), data))
                if path == "/api/playlists/star":
                    return self.send_json({"playlist": fav_set(pl_keys(data.get("keys")), bool(data.get("on", True)))})
            except Bad as e:
                return self.send_json({"error": str(e)}, 400)
            except OSError as e:
                return self.send_json({"error": tr("No pude leer o escribir el archivo: {0}", e.strerror or str(e))}, 400)
        if path == "/api/colors":
            rows = [(str(k)[:12], str(v)[:7]) for k, v in (data.get("colors") or {}).items()
                    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))]
            with DBLOCK:
                CON.executemany("INSERT OR REPLACE INTO colors VALUES(?,?)", rows)
                CON.commit()
            with LIBLOCK:
                LIB["json"] = b""
            return self.send_json({"ok": True})
        self.send_error(404)

    def alive(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with ALIVE_LOCK:
            ALIVE["n"] += 1
            ALIVE["seen"] = True
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            self.connection.settimeout(20)
            while True:
                try:
                    if not self.connection.recv(64):  # la ventana cerró la conexión
                        break
                except socket.timeout:
                    self.wfile.write(b": sigo aqui\n\n")
                    self.wfile.flush()
        except OSError:
            pass
        finally:
            with ALIVE_LOCK:
                ALIVE["n"] -= 1
                ALIVE["last"] = time.time()
            self.close_connection = True

    def page(self):
        """La página. En inglés lleva sus textos adentro: así no hay un parpadeo en español mientras los pide."""
        html, slot = in_lang((WEB / "index.html").read_text(encoding="utf-8")), '<script id="en" type="application/json">'
        self.send_bytes(html.replace(slot, slot + json.dumps(EN, ensure_ascii=False) if EN else slot, 1).encode("utf-8"), "text/html; charset=utf-8", cache=False)

    def send_file(self, p, ctype, cache=True):
        self.send_bytes(Path(p).read_bytes(), ctype, cache)

    def send_bytes(self, b, ctype, cache=True):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP.replace("img-src 'self'", f"img-src 'self' http://localhost:{self.server.server_address[1]}"))  # las portadas de las listas
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(b)

    def cover(self, aid):
        lib = build_library()
        c = lib["covers"].get(aid.split("?")[0])
        if not c:
            return self.send_error(404)
        if c[0] == "file":
            return self.send_file(c[1], mimetypes.guess_type(c[1])[0] or "image/jpeg")
        try:
            data, mime = cover_bytes(c)
        except REM_FAILS:
            return self.send_error(502)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def audio(self, track_id):
        lib = build_library()
        t = lib["tracks"].get(track_id)
        src = t and lib["sources"].get(t["src"])
        if isinstance(src, RemoteSource) and not (t["codec"] == "ALAC" and has_ffmpeg()):
            return self.relay(t)
        got = src.audio(t) if src else None
        if not got:
            return self.send_error(404)
        self.send_audio(*got)

    def relay(self, t):
        """Pasa a la ventana el audio que manda el servidor, sin guardarlo. La ventana nunca ve su dirección ni la contraseña."""
        rng = self.headers.get("Range")
        try:
            r = rem_open("stream", {"Range": rng} if rng else {}, id=t["rid"], format="raw")
        except HTTPError as e:
            return self.send_error(416 if e.code == 416 else 502)
        except REM_FAILS:
            return self.send_error(502)
        with r:
            ctype = r.headers.get_content_type()
            if r.status not in (200, 206) or not (ctype.startswith("audio/") or ctype in ("application/octet-stream", "application/ogg", "video/mp4")):
                return self.send_error(502)  # un error de Subsonic llega con estado 200, en JSON o XML
            self.send_response(r.status)
            self.send_header("Content-Type", ctype)
            for h in ("Content-Length", "Content-Range", "Accept-Ranges"):
                if r.headers.get(h):
                    self.send_header(h, re.sub(r"[^ -~]", "", r.headers[h]))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while True:
                try:
                    chunk = r.read1(262144)
                except REM_FAILS:  # se cortó a la mitad: se cierra, y la ventana sabe que falta
                    self.close_connection = True
                    return
                if not chunk:
                    return
                self.wfile.write(chunk)

    def send_audio(self, path, ctype):
        size = os.path.getsize(path)
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(262144, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


class SubServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """Como HTTPServer, pero sin buscar el nombre de la computadora por DNS: podía tardar varios segundos."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "surco", self.server_address[1]


class SubHello(socketserver.BaseRequestHandler):
    """A quien pregunta en la red de casa dónde está Surco. Así un reloj la encuentra, aunque le hayan cambiado la dirección."""

    def handle(self):
        said, sock = self.request
        if said == b"surco?" and at_home(self.client_address[0]):
            try:
                sock.sendto(json.dumps({"app": "surco", "name": socket.gethostname(), "port": sub_cfg()["port"]}).encode(), self.client_address)
            except OSError:
                pass


class Rest(H):
    """El puerto para otras apps. Solo /rest/, /enlace y la página del QR, que no lleva datos: nada de la app ni de /api/."""
    timeout = 300  # una conexión muda no se queda ocupando un hilo

    def do_GET(self):
        if self.path == "/":
            b = in_lang(re.sub(r"\{\{(.+?)\}\}", lambda m: tr(m[1]), SUB_PAGE)).encode()
            self.send_response(200)
            for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(b))), ("Cache-Control", "no-store"),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                         ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'")):
                self.send_header(k, v)
            self.end_headers()
            return self.wfile.write(b)
        self.rest(urlparse(self.path).query)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self.send_error(400)
        if not 0 <= n <= 1 << 20:
            return self.send_error(413)
        body = self.rfile.read(n).decode("utf-8", "replace")
        if self.path != "/enlace":
            return self.rest(urlparse(self.path).query + "&" + body)
        try:
            d = json.loads(body) if self.headers.get_content_type() == "application/json" else None
            self.send_json(meet_hear(d if isinstance(d, dict) else {}))
        except (ValueError, RecursionError):
            self.send_error(400)

    def reply(self, q, body, http=200):
        head = {"status": "failed" if "error" in body else "ok", "version": "1.16.1", "type": "surco",
                "serverVersion": VERSION, "openSubsonic": True}
        if q.get("f") in ("json", "jsonp"):  # jsonp se contesta como json: ninguna página ajena debe leer esto
            b, ctype = json.dumps({"subsonic-response": {**head, **body}}, ensure_ascii=False).encode("utf-8", "replace"), "application/json"
        else:
            el = sub_xml("subsonic-response", {**head, **body})
            el.set("xmlns", "http://subsonic.org/restapi")
            b, ctype = ElementTree.tostring(el, "utf-8", xml_declaration=True), "text/xml"
        self.send_response(http)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def rest(self, query):
        m = re.fullmatch(r"/rest/([A-Za-z0-9]+)(?:\.view)?", urlparse(self.path).path)
        if not m:
            return self.send_error(404)
        q, m = SubQuery(parse_qsl(query, keep_blank_values=True)), m[1]
        try:
            try:
                if m == "getOpenSubsonicExtensions":  # la especificación pide que sea pública
                    return self.reply(q, {"openSubsonicExtensions": [{"name": "apiKeyAuthentication", "versions": [1]},
                                                                     {"name": "formPost", "versions": [1]},
                                                                     {"name": "songLyrics", "versions": [1]}]})
                sub_auth(q, self.client_address[0])
                if m in ("stream", "download"):
                    return self.song(m, sub_need(q, "id"), q)
                if m == "getCoverArt":
                    return self.art(sub_need(q, "id"), sub_int(q, "size", 0))
                self.reply(q, sub_call(m, q))
            except SubError as e:
                self.reply(q, {"error": {"code": e.code, "message": str(e)}}, e.http)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def gone(self):
        """¿Ya colgó?"""
        try:
            return bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def song(self, m, i, q):
        t = sub_get(sub_index()["lib"]["tracks"], i, tr("esa canción"))
        if not os.path.isfile(t["path"]):
            raise SubError(70, tr("Ese archivo no está disponible."))
        if m == "download" and t["src"] == "local":  # el archivo tal cual, aunque sea ALAC
            return self.send_audio(t["path"], CTYPE.get(os.path.splitext(t["path"])[1].lower(), "application/octet-stream"))
        plan = sub_light_plan(t, q) if t["src"] == "local" else None
        light = sub_light(t, *plan, self.gone) if plan else None
        if light:
            return self.send_audio(*light)
        self.audio(i)

    def art(self, i, size):
        ix = sub_index()
        if i in ix["lib"]["tracks"]:
            i = ix["lib"]["tracks"][i]["aid"]
        elif i in ix["artists"]:
            i = sub_artist(ix["artists"][i]).get("coverArt")
        c = sub_get(ix["covers"], i, tr("esa portada"))
        try:
            data, mime = cover_bytes(c)
        except OSError:
            raise SubError(70, tr("Esa portada no está disponible."))
        small = sub_thumb(data, size) if size else None
        if small:
            data, mime = small, "image/jpeg"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        self.wfile.write(data)


# ---------------------------------------------------------------- ventana de la app
def find_browser():
    names = ["chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "brave-browser",
             "vivaldi-stable", "vivaldi", "microsoft-edge-stable", "microsoft-edge", "thorium-browser"]
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    if platform.system() == "Windows":
        for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
            for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                        r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe"):
                p = Path(base) / rel
                if base and p.exists():
                    return str(p)
    if platform.system() == "Darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
                  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi"):
            if os.path.exists(p):
                return p
    return None


def find_firefox():
    """Para quien no tiene ninguno de los anteriores: Firefox no abre ventanas de aplicación, pero con un perfil propio se le quitan las barras."""
    for n in ("firefox", "firefox-esr", "librewolf"):
        p = shutil.which(n)
        if p:
            return p
    p = "/Applications/Firefox.app/Contents/MacOS/firefox"
    return p if platform.system() == "Darwin" and os.path.exists(p) else None


FOX_CSS = "#navigator-toolbox{visibility:collapse!important}\n"
FOX_PREFS = {"toolkit.legacyUserProfileCustomizations.stylesheets": True, "media.autoplay.default": 0, "media.autoplay.blocking_policy": 0,
             "browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False, "browser.startup.page": 0, "browser.tabs.warnOnClose": False,
             "browser.startup.homepage_override.mstone": "ignore", "browser.sessionstore.resume_from_crash": False, "browser.tabs.inTitlebar": 0,
             "termsofuse.bypassNotification": True, "browser.translations.automaticallyPopup": False, "signon.rememberSignons": False,
             # que la ventana tampoco salga a internet por su cuenta
             "datareporting.policy.dataSubmissionEnabled": False, "datareporting.healthreport.uploadEnabled": False, "toolkit.telemetry.unified": False,
             "app.normandy.enabled": False, "app.update.auto": False, "browser.safebrowsing.malware.enabled": False, "browser.safebrowsing.phishing.enabled": False,
             "browser.newtabpage.enabled": False, "network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False,
             "extensions.update.enabled": False, "extensions.getAddons.cache.enabled": False, "services.settings.server": "data:,"}


def firefox_profile():
    prof = DATA / "window-firefox"
    if os.path.exists("/snap/bin/firefox") and not shutil.which("firefox-esr"):  # el de Ubuntu no puede leer carpetas ocultas
        prof = Path.home() / "snap/firefox/common/surco"
    (prof / "chrome").mkdir(parents=True, exist_ok=True)
    (prof / "chrome" / "userChrome.css").write_text(FOX_CSS, "utf-8")
    (prof / "user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in FOX_PREFS.items()), "utf-8")
    return prof


# Linux sin ninguno de los dos: el motor web del sistema (WebKitGTK), que suele venir con el escritorio. Corre en el Python del sistema, porque el
# ejecutable de Surco trae uno propio sin las piezas de GTK.
GTK_WINDOW = """
import sys, gi
gi.require_version("Gtk", "3.0")
try:
    gi.require_version("WebKit2", "4.1")
except ValueError:
    gi.require_version("WebKit2", "4.0")
from gi.repository import GLib, Gtk, WebKit2 as W
if len(sys.argv) < 3:
    sys.exit(0)
url, data = sys.argv[1:3]
GLib.set_prgname("Surco")
GLib.set_application_name("Surco")
ctx = W.WebContext.new_with_website_data_manager(W.WebsiteDataManager(base_data_directory=data, base_cache_directory=data + "/cache"))
view = W.WebView(web_context=ctx, website_policies=W.WebsitePolicies(autoplay=W.AutoplayPolicy.ALLOW))
win = Gtk.Window(title="Surco")
win.set_default_size(1440, 900)
win.add(view)
win.connect("destroy", Gtk.main_quit)


def out(uri):  # lo que no es Surco se abre en el navegador de siempre
    if uri.startswith(("http://", "https://")):
        Gtk.show_uri_on_window(win, uri, 0)


def decide(_, d, kind):
    if kind == W.PolicyDecisionType.RESPONSE:
        return False
    uri = d.get_navigation_action().get_request().get_uri()
    if kind == W.PolicyDecisionType.NAVIGATION_ACTION and (uri.startswith((url, "about:", "blob:")) or not d.get_navigation_action().is_user_gesture()):
        return False
    d.ignore()
    out(uri)
    return True


def allow(_, r):  # avisos de lanzamientos y de actualizaciones: la página ya preguntó
    r.allow() if isinstance(r, W.NotificationPermissionRequest) else r.deny()
    return True


view.connect("decide-policy", decide)
view.connect("permission-request", allow)
view.load_uri(url)
win.show_all()
Gtk.main()
"""


def own_env():
    """El entorno sin lo que le agrega el ejecutable de Surco: con sus bibliotecas, el Python del sistema no arranca."""
    e = dict(os.environ)
    if getattr(sys, "frozen", False):
        e.pop("LD_LIBRARY_PATH", None)
        if e.get("LD_LIBRARY_PATH_ORIG"):
            e["LD_LIBRARY_PATH"] = e["LD_LIBRARY_PATH_ORIG"]
    return e


def find_webkit():
    """El Python del sistema, si puede abrir una ventana con WebKitGTK."""
    if platform.system() != "Linux":
        return None
    for p in ("/usr/bin/python3", shutil.which("python3")):
        try:
            if p and os.path.exists(p) and not subprocess.run([p, "-c", GTK_WINDOW], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                             timeout=20, env=own_env()).returncode:
                return p
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def open_window(url):
    exe, quiet = find_browser(), {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not exe:
        exe = find_firefox()
        try:
            if exe:
                return subprocess.Popen([exe, "--profile", str(firefox_profile()), "--name", "Surco", "--class", "Surco", "--new-window", url], **quiet)
        except OSError:
            pass
        py = find_webkit()
        if py:
            return subprocess.Popen([py, "-c", GTK_WINDOW, url, str(DATA / "window-webkit")], env=own_env(), **quiet)
        webbrowser.open(url)
        return None
    prof = DATA / "window"
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--class=Surco", "--name=Surco",
                             "--no-first-run", "--no-default-browser-check", "--window-size=1440,900",
                             "--autoplay-policy=no-user-gesture-required", "--ozone-platform-hint=auto",
                             # que la ventana tampoco salga a internet por su cuenta
                             "--disable-background-networking", "--disable-component-update", "--disable-sync",
                             "--disable-domain-reliability", "--no-pings"], **quiet)


def main(argv=None):
    if sys.stdout is None or sys.stderr is None:  # pythonw y el ejecutable de Windows no tienen consola
        try:
            log = open(DATA / "surco.log", "w", encoding="utf-8", buffering=1)
        except OSError:
            log = open(os.devnull, "w")
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    ap = argparse.ArgumentParser(description=tr("Surco: reproductor local con forma de caja de discos."))
    ap.add_argument("--music", action="append", help=tr("Carpeta de música (se puede repetir). Se guarda para la próxima vez."))
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--no-window", action="store_true", help=tr("No abrir ventana; solo servir en el puerto."))
    ap.add_argument("--scan-only", action="store_true", help=tr("Escanear la biblioteca y salir."))
    ap.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    url = f"http://127.0.0.1:{a.port}/"
    if a.music:
        save_config({**load_config(), "dirs": [os.path.abspath(os.path.expanduser(d)) for d in a.music]})
    if a.scan_only:
        t0 = time.time(); scan()
        n = CON.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        print(tr("{0} pistas en la biblioteca ({1} leídas ahora) en {2} s", n, STATE["total"], f"{time.time() - t0:.1f}"))
        return
    upd_cleanup()
    srv = None
    for _ in range(30 if a.after_update else 1):  # tras actualizar, la versión anterior tarda un poco en soltar el puerto
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
            break
        except OSError:
            if a.after_update:
                time.sleep(0.5)
    if srv is None:
        print(tr("Surco ya está abierto en {0}", url))
        if not a.no_window:
            open_window(url)
        return
    srv.daemon_threads = True
    SERVER["srv"] = srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=scan, daemon=True).start()
    threading.Thread(target=rel_worker, daemon=True).start()  # no hace nada mientras el complemento esté apagado
    threading.Thread(target=upd_worker, daemon=True).start()  # tampoco
    threading.Thread(target=lb_worker, daemon=True).start()  # tampoco
    threading.Thread(target=lf_worker, daemon=True).start()  # ni esto
    sub_apply()  # el servidor para otras apps, solo si está encendido
    print(tr("Surco en {0}  (Ctrl+C para cerrar)", url), flush=True)
    try:
        if a.no_window:
            while True:
                time.sleep(3600)
        # Cerrar la terminal no debe dejar una ventana abierta sin servidor.
        if hasattr(signal, "SIGHUP"):
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
        if a.after_update:  # la ventana de antes se reconecta sola; si no aparece, se abre una
            t0 = time.time()
            while not ALIVE["seen"] and time.time() - t0 < 15:
                time.sleep(0.25)
            if not ALIVE["seen"]:
                open_window(url)
        else:
            open_window(url)
        while True:
            time.sleep(1)
            with ALIVE_LOCK:
                gone = ALIVE["seen"] and ALIVE["n"] == 0 and time.time() - ALIVE["last"] > 6
            if gone:  # se cerró la última ventana (una recarga vuelve a conectarse antes)
                return
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()


SERVER = {"srv": None}


def restart_after_update():
    """Suelta el puerto, lanza la versión nueva con --after-update y termina este proceso."""
    sub_stop()
    srv = SERVER["srv"]
    if srv:
        srv.shutdown()
        srv.server_close()
    args = [x for x in sys.argv[1:] if x != "--after-update"] + ["--after-update"]
    cmd = [sys.executable] + args if FROZEN else [sys.executable, str(APP_DIR / "surco.py")] + args
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform.system() == "Windows":
        kw["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    if FROZEN:  # sin esto el ejecutable nuevo usaría la carpeta temporal del viejo, que se borra al cerrar
        kw["env"] = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(cmd, **kw)
    os._exit(0)


migrate()  # al final del módulo: la migración usa funciones definidas más arriba

if __name__ == "__main__":
    main()
