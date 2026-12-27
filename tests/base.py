"""Base de las pruebas: importa surco con sus datos en un temporal y genera audio de muestra con ffmpeg."""
import hashlib, json, os, struct, subprocess, sys, tempfile

TMP = tempfile.mkdtemp(prefix="surco-test-")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = TMP
if sys.platform == "darwin":
    os.environ["HOME"] = TMP  # ahí los datos siempre van en la carpeta personal
os.environ["LC_ALL"] = "es_MX.UTF-8"  # los textos que comprueban las pruebas están en español; el inglés, en test_english.py
os.environ.pop("LANGUAGE", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import surco  # noqa: E402

if not str(surco.DATA).startswith(TMP):  # alguien lo cargó antes: las pruebas borrarían las listas y los conteos de quien las corre
    raise RuntimeError(f"Las pruebas usarían la biblioteca de verdad ({surco.DATA}). Hay que cargarlo con «from tests.base import surco».")

UNI = "Canción ñandú 🎵 東京"
KINDS = ("flac", "flac_nopad", "mp3", "mp3_v23", "mp3_notag", "aac_m4a", "alac_m4a", "m4a_moov_end",
         "ogg", "opus", "wav", "wav_info")
_ARGS = {
    "flac": (".flac", ["-c:a", "flac"]),
    "flac_nopad": (".flac", ["-c:a", "flac"]),
    "mp3": (".mp3", ["-c:a", "libmp3lame", "-id3v2_version", "4"]),
    "mp3_v23": (".mp3", ["-c:a", "libmp3lame", "-id3v2_version", "3"]),
    "mp3_notag": (".mp3", ["-c:a", "libmp3lame", "-id3v2_version", "0", "-write_xing", "1"]),
    "aac_m4a": (".m4a", ["-c:a", "aac", "-movflags", "+faststart"]),
    "alac_m4a": (".m4a", ["-c:a", "alac", "-movflags", "+faststart"]),
    "m4a_moov_end": (".m4a", ["-c:a", "aac"]),
    "ogg": (".ogg", ["-c:a", "libvorbis"]),
    "opus": (".opus", ["-c:a", "libopus"]),
    "wav": (".wav", ["-c:a", "pcm_s16le"]),
    "wav_info": (".wav", ["-c:a", "pcm_s16le"]),
}


def sample(kind, dirpath, name=None, cover=False, seconds=1, **tags):
    """Crea un tono (de 1 s, si no se pide otra cosa) con las etiquetas dadas; devuelve la ruta. cover=True incrusta una portada."""
    ext, args = _ARGS[kind]
    path = os.path.join(dirpath, (name or kind) + ext)
    if kind == "wav_info" and not tags:
        tags = {"title": "Info", "comment": "conservar"}
    meta = []
    if kind in ("wav", "mp3_notag") or not tags:
        meta += ["-map_metadata", "-1"]
    for k, v in tags.items():
        meta += ["-metadata", f"{k}={v}"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}:sample_rate=44100",
           "-ac", "2", *args, *meta, "-fflags", "+bitexact", path]
    if cover:
        img = os.path.join(dirpath, "_cover.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=16x16", "-frames:v", "1", img], check=True)
        i = cmd.index("-ac")
        cmd[i:i] = ["-i", img, "-map", "0:a", "-map", "1:v", "-c:v", "png" if kind.startswith("flac") else "mjpeg",
                    "-disposition:v", "attached_pic"]
    if kind == "wav":
        cmd[-1:-1] = ["-write_bext", "0"]
    subprocess.run(cmd, check=True)
    if kind == "flac_nopad":
        strip_flac_padding(path)
    return path


def strip_flac_padding(path):
    """Quita los bloques PADDING de un FLAC (para probar el camino que reescribe el archivo)."""
    with open(path, "rb") as f:
        data = f.read()
    assert data[:4] == b"fLaC"
    p, blocks, last = 4, [], False
    while not last:
        h = data[p:p + 4]
        last, typ, ln = bool(h[0] & 0x80), h[0] & 0x7F, int.from_bytes(h[1:4], "big")
        blocks.append((typ, data[p + 4:p + 4 + ln]))
        p += 4 + ln
    blocks = [b for b in blocks if b[0] != 1]
    out = [b"fLaC"]
    for i, (typ, d) in enumerate(blocks):
        out.append(bytes([typ | (0x80 if i == len(blocks) - 1 else 0)]) + len(d).to_bytes(3, "big") + d)
    with open(path, "wb") as f:
        f.write(b"".join(out) + data[p:])


def ffprobe_tags(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    out = {}
    for s in d.get("streams", []):
        out.update({k.lower(): v for k, v in (s.get("tags") or {}).items()})
    out.update({k.lower(): v for k, v in (d.get("format", {}).get("tags") or {}).items()})
    return out


def audio_md5(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a", "-f", "md5", "-"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()
