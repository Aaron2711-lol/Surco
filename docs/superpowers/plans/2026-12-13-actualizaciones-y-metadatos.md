# Actualizaciones y Revisar metadatos — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dos complementos nuevos en Surco: actualización en un clic desde la app, y revisión/corrección de metadatos con escritura segura de etiquetas en FLAC, MP3, M4A, Ogg y WAV.

**Architecture:** Todo sigue en `surco.py` (un solo archivo es como se distribuye: `install.sh`, PyInstaller y la actualización del código copian `surco.py` + `web/`). Secciones nuevas: «escritura de etiquetas», «complemento: revisar metadatos», «complemento: actualizaciones». La UI en `web/index.html`, con el mismo estilo de los complementos existentes. Pruebas con `unittest` en `tests/`, archivos de muestra hechos con ffmpeg.

**Tech Stack:** Python 3.9+ solo biblioteca estándar; HTML/CSS/JS sin dependencias; ffmpeg/ffprobe solo en las pruebas.

**Spec:** `docs/superpowers/specs/2026-12-13-actualizaciones-y-metadatos-design.md`

## Global Constraints

- Python 3.9+, solo biblioteca estándar. Nada de `mutagen` ni paquetes externos. Licencia MIT.
- Ninguna conexión a internet con el complemento correspondiente apagado: toda petición pasa por `fetch_json`/`fetch_bytes`, que lo comprueban.
- La ventana no sale a internet (CSP `connect-src 'self'` no cambia).
- Ningún archivo de audio se reemplaza sin: copia → audio idéntico (SHA-256) → relectura con los valores nuevos → `os.replace`.
- Nada se escribe sin aprobación explícita del usuario (casillas).
- Textos de la interfaz en español, con el tono del README.
- Repositorio de actualizaciones: `Aaron2711-lol/Surco`; revisión cada 12 h (`UPD_EVERY = 12 * 3600`), primera 60 s después de abrir.
- Instalación automática solo con nada sonando por ≥ 60 s.
- Deshacer: 30 días.
- Versión nueva: `VERSION = "1.1.0"`.
- Commits con `-c user.email=310354526+Aaron2711-lol@users.noreply.github.com` y las líneas Co-Authored-By/Claude-Session.

## Review Focus

1. **Archivo en una nube montada (rclone) que tarda o falla al escribir a medias** → el original queda intacto y la copia `.surco-tmp` se borra. Test: `test_safe_rewrite_failure_keeps_original` (Task 2).
2. **Etiqueta con campos que Surco no conoce (ReplayGain, MusicBrainz IDs, portadas, letras)** → se conservan tal cual tras escribir. Tests `test_*_keeps_unknown` en Tasks 2–6.
3. **Pista que el usuario cambió con otro programa entre «aplicar» y «deshacer»** → deshacer la salta y lo dice. Test: `test_undo_skips_changed` (Task 7).
4. **Sin conexión / GitHub caído / descarga cortada a la mitad** → mensaje claro, nada reemplazado, el archivo temporal se borra. Test: `test_download_truncated` (Task 10).
5. **Texto con acentos, ñ, emoji y nombres CJK** en todos los formatos → se lee igual que se escribió, y ffprobe lo lee igual. Cubierto por el valor `UNI = "Canción ñandú 🎵 東京"` en el test de ida y vuelta de cada formato.

---

## File Structure

- `surco.py` — modificar: `VERSION`, escritores, revisión, MB, actualizaciones, rutas API, `--after-update`.
- `web/index.html` — modificar: tarjetas de complementos, vista Metadatos, franja de actualización.
- `tests/__init__.py` — vacío.
- `tests/base.py` — importa `surco` con datos en un directorio temporal; genera muestras con ffmpeg.
- `tests/test_tags.py` — escritores y escritura segura.
- `tests/test_meta.py` — revisión local, MB (respuestas falsas), aplicar/deshacer.
- `tests/test_update.py` — actualización con un servidor falso de la API.
- `.github/workflows/build.yml` — pruebas, `Surco-codigo.zip`, chequeo de versión, notas.
- `README.md` — documentar ambos complementos.

---

### Task 1: Base de pruebas y VERSION

**Files:**
- Create: `tests/__init__.py`, `tests/base.py`, `tests/test_tags.py`
- Modify: `surco.py`

**Interfaces:**
- Produces: `surco.VERSION: str`; `tests.base.surco` (módulo importado con `XDG_DATA_HOME`/`APPDATA` en un temporal); `tests.base.sample(kind: str, dirpath: str, **tags) -> str` que crea con ffmpeg 1 s de tono y devuelve la ruta. `kind` ∈ `flac, flac_nopad, mp3, mp3_v23, mp3_notag, aac_m4a, alac_m4a, m4a_moov_end, ogg, opus, wav, wav_info`. `tests.base.ffprobe_tags(path) -> dict` (claves en minúsculas, de `format.tags` y `streams[0].tags`). `tests.base.audio_md5(path) -> str` (`ffmpeg -i path -map 0:a -f md5 -`).

- [ ] **Step 1:** Test `test_version_format`: `re.fullmatch(r"\d+\.\d+\.\d+", surco.VERSION)`, y `test_samples_exist`: cada `kind` produce un archivo que `surco.read_tags` lee con `duration > 0.5`.
- [ ] **Step 2:** `python -m unittest tests.test_tags -v` → falla (`VERSION` no existe).
- [ ] **Step 3:** Agregar `VERSION = "1.1.0"` tras los imports; escribir `tests/base.py`. `mp3_v23` usa `-id3v2_version 3`; `flac_nopad` se genera como `flac` y luego una función de prueba `strip_flac_padding(path)` en `tests/base.py` quita los bloques tipo 1 (PADDING) reescribiendo las cabeceras de bloque (bandera «último» en el bloque que quede al final). `m4a_moov_end` sin `-movflags +faststart`; `aac_m4a` y `alac_m4a` con `+faststart`. `wav_info` con `-metadata title=...` (ffmpeg escribe LIST/INFO).
- [ ] **Step 4:** Correr → PASS.
- [ ] **Step 5:** Commit «Pruebas: base con muestras de audio; VERSION 1.1.0».

### Task 2: Escritura segura y FLAC

**Files:** Modify `surco.py`; Test `tests/test_tags.py`

**Interfaces:**
- Produces:
  - `TAG_FIELDS = ("title","artist","album","albumartist","track","disc","year","genre")`
  - `audio_digest(path: str) -> str` — SHA-256 del audio según formato (FLAC: bytes tras los metadatos; MP3/.aac: tras ID3v2 y sin ID3v1 final de 128 bytes `TAG`; M4A: contenido de `mdat`; WAV: contenido de `data`; Ogg: paquetes de audio + granule positions). Lanza `Bad` si no reconoce el formato.
  - `write_tags(path: str, changes: dict) -> None` — despacha por extensión; `changes` con claves de `TAG_FIELDS`; `""`/`None`/`0` borra el campo. Valida y luego verifica (ver abajo). Lanza `Bad` con mensaje en español si rechaza.
  - `safe_rewrite(path: str, build: Callable[[str], None]) -> None` — `build(tmp)` escribe la copia completa en `tmp = path + ".surco-tmp"`; luego compara `audio_digest`, `shutil.copymode`, `os.replace`; en cualquier excepción borra `tmp` y relanza.
  - `flac_set_comments(path: str, changes: dict) -> None` (reemplaza a `flac_set_lyrics`; la letra pasa a ser `changes={"_lyrics": text}`).
- Mapeo Vorbis (compartido con Ogg): `VWRITE = {"title":"TITLE","artist":"ARTIST","album":"ALBUM","albumartist":"ALBUMARTIST","track":"TRACKNUMBER","disc":"DISCNUMBER","year":"DATE","genre":"GENRE"}`; al escribir un campo se borran también sus alias de `VKEYS` (p. ej. `ALBUM ARTIST`, `YEAR`).
- Verificación final en `write_tags`: tras escribir, `read_tags(path)` debe dar para cada campo cambiado el valor nuevo normalizado con `set_tag` (o ausencia si se borró); si no, `Bad("La etiqueta no quedó como esperaba; restauré el archivo.")` y se restaura desde una copia previa (`.surco-orig`, creada solo para la ruta en el lugar).

- [ ] **Step 1: Tests**
  - `test_flac_roundtrip`: escribir `{"title": UNI, "albumartist": "Fred again..", "track": 7, "year": "2021"}` → `read_tags` da esos valores; `ffprobe_tags` da `title == UNI`; `audio_md5` igual antes/después.
  - `test_flac_keeps_unknown`: muestra con `REPLAYGAIN_TRACK_GAIN=-6.1 dB` y `LYRICS=hola` → tras escribir `title`, ffprobe aún los trae.
  - `test_flac_nopad_grows`: `flac_nopad` + título de 5000 caracteres → funciona vía copia, audio idéntico.
  - `test_flac_delete_field`: `{"genre": ""}` → `read_tags` sin `genre`.
  - `test_lyrics_still_work`: `lyr_save` sobre FLAC sigue incrustando la letra (regresión).
  - `test_safe_rewrite_failure_keeps_original`: `safe_rewrite(p, build)` con un `build` que escribe la mitad y lanza `OSError` → original con el mismo SHA-256 de archivo completo y sin `.surco-tmp`.
  - `test_digest_mismatch_aborts`: `safe_rewrite` con un `build` que altera un byte del audio → `Bad`, original intacto.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar. La ruta en el lugar (relleno alcanza) de FLAC se conserva de `flac_set_lyrics`, con `audio_digest` antes/después; ruta por copia vía `safe_rewrite`. `lyr_save` llama a `flac_set_comments(path, {"_lyrics": text})`.
- [ ] **Step 4:** Correr → PASS.
- [ ] **Step 5:** Commit «Etiquetas: escritura segura y FLAC con todos los campos».

### Task 3: ID3v2 (MP3 y .aac)

**Files:** Modify `surco.py`; Test `tests/test_tags.py`

**Interfaces:**
- Produces: `id3_build(old_tag: bytes|None, version: int, changes: dict) -> bytes` (marcos sin cabecera ni relleno); `mp3_set_tags(path, changes)`.
- Marcos: `title TIT2, artist TPE1, album TALB, albumartist TPE2, track TRCK, disc TPOS, genre TCON`; año: `TDRC` en v2.4, `TYER` en v2.3 (al escribir año se quitan ambos y `TDAT`). Codificación: 3 (UTF-8) en v2.4, 1 (UTF-16 con BOM) en v2.3. `TRCK`/`TPOS` conservan el total: `"3/12"` + track 7 → `"7/12"`.
- Sin ID3v2: se crea v2.4. v2.2, bandera de desincronización global (0x80) o marcos con compresión/cifrado en v2.3/v2.4: `Bad("Esta etiqueta ID3 es de un tipo que Surco no sabe escribir.")`. Bandera de cabecera extendida: se descarta la cabecera extendida al reescribir.
- Si `10 + len(frames) <= 10 + tamaño_viejo`: reescritura en el lugar con relleno de ceros hasta el tamaño viejo. Si no: `safe_rewrite` con 2048 bytes de relleno. El pie (flag 0x10) se quita al reescribir.

- [ ] **Step 1: Tests** `test_mp3_roundtrip` (v2.4, con `UNI`, ffprobe coincide, audio_md5 igual), `test_mp3_v23_roundtrip` (sigue siendo v2.3: `open(p,'rb').read(4)[3] == 3`), `test_mp3_notag_creates`, `test_mp3_keeps_unknown` (APIC y `TXXX:REPLAYGAIN_TRACK_GAIN` siguen en ffprobe/`read_tags(...)["pic"]`), `test_mp3_track_total_kept` (`"3/12"` → `"7/12"`, leído crudo del marco), `test_mp3_inplace_when_fits` (tamaño de archivo igual tras cambiar un título corto), `test_v22_rejected` (cabecera fabricada `ID3\x02\x00...` → `Bad`).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Etiquetas: escritor ID3v2 para MP3».

### Task 4: WAV (INFO + id3)

**Files:** Modify `surco.py`; Test `tests/test_tags.py`

**Interfaces:**
- Produces: `wav_set_tags(path, changes)`. `p_wav` aprende el bloque `id3 ` (también `ID3 `): lo lee con la lógica de `id3()` sobre esos bytes, y sus valores tienen prioridad sobre INFO (leer `id3 ` primero, ya que `set_tag` no pisa valores).
- INFO: `INAM title, IART artist, IPRD album, ICRD year, IGNR genre, ITRK track`. Se reconstruye el `LIST/INFO` conservando subbloques desconocidos (p. ej. `ISFT`, `ICMT`). El `id3 ` se construye con `id3_build(old, 4, changes)`.
- Orden: se conservan todos los demás bloques en su lugar; `LIST/INFO` y `id3 ` nuevos van al final (después de `data`) si no existían; si existían, en su posición. Tamaños impares con byte de relleno; tamaño RIFF actualizado. `RF64` → `Bad`. Siempre vía `safe_rewrite`.

- [ ] **Step 1: Tests** `test_wav_roundtrip` (todos los campos, incluidos `albumartist` y `disc`, vuelven en `read_tags`; ffprobe ve `title`; audio_md5 igual), `test_wav_info_keeps_unknown` (`wav_info` con `ICMT` conservado), `test_wav_reads_id3_chunk` (prioridad id3 sobre INFO con títulos distintos).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Etiquetas: WAV con INFO e id3».

### Task 5: M4A (AAC y ALAC)

**Files:** Modify `surco.py`; Test `tests/test_tags.py`

**Interfaces:**
- Produces: `mp4_set_tags(path, changes)`.
- Átomos: `title ©nam, artist ©ART, album ©alb, albumartist aART, year ©day, genre ©gen` (texto, `data` tipo 1); `track trkn`, `disc disk` (`data` tipo 0, 8 bytes `00 00 NN NN TT TT 00 00`, conservando el total `TT` si existía); al escribir `genre` se quita `gnre`.
- Algoritmo: leer átomos de nivel superior; exigir uno `moov` y ningún `moof` (si no, `Bad("Este M4A está fragmentado; Surco no lo edita.")`). Reconstruir `moov` recursivamente sobre la ruta `moov/udta/meta/ilst` (crear `udta`, `meta` con `hdlr` `mdir`, e `ilst` si faltan), conservando todo lo demás byte por byte. `delta = len(moov_nuevo) - len(moov_viejo)`. Si `moov` está antes del `mdat`, sumar `delta` a cada entrada de todo `stco` (32 bits) y `co64` (64 bits) en `moov/trak/mdia/minf/stbl`; si una entrada de `stco` desborda 32 bits → `Bad`. Si hay un átomo `free` inmediatamente después de `moov` y `delta > 0` y `free` tiene ≥ `delta + 8`, se achica `free` y no hay que tocar offsets (y `delta < 0` agranda `free`). Siempre `safe_rewrite`.

- [ ] **Step 1: Tests** `test_m4a_aac_roundtrip`, `test_m4a_alac_roundtrip` (ambos con `UNI`; `audio_md5` igual — prueba directa de que los offsets quedaron bien), `test_m4a_moov_end_roundtrip`, `test_m4a_keeps_unknown` (portada `covr` sigue: `read_tags(p)["pic"]["len"] > 0`), `test_m4a_track_total_kept`, `test_m4a_creates_ilst` (muestra generada con `-map_metadata -1` sin `ilst`).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Etiquetas: escritor M4A».

### Task 6: Ogg Vorbis y Opus

**Files:** Modify `surco.py`; Test `tests/test_tags.py`

**Interfaces:**
- Produces: `ogg_set_tags(path, changes)`; `ogg_crc(data: bytes) -> int` (CRC-32 polinomio 0x04C11DB7, sin reflejar, valor inicial 0, tabla precalculada).
- Algoritmo: leer páginas (`OggS`); exigir un solo número de serie (si no, `Bad("Este Ogg tiene varios flujos; Surco no lo edita.")`). Reensamblar paquetes de cabecera: Vorbis 3 (`\x01vorbis`, `\x03vorbis`, `\x05vorbis`), Opus 2 (`OpusHead`, `OpusTags`). Reescribir el paquete de comentarios con `VWRITE` (Vorbis termina con el bit de framing `\x01`; Opus no; Opus conserva los bytes después de la lista de comentarios si los hay). Repaginar: página 0 = primer paquete solo (granule 0, bandera BOS); los demás paquetes de cabecera en páginas nuevas con granule 0 (máx. 255 segmentos por página, segmentos de 255 bytes, último < 255; si un paquete termina justo en múltiplo de 255 se agrega segmento 0). Las páginas de audio se copian con su número de secuencia renumerado y CRC recalculado. Siempre `safe_rewrite`.
- `audio_digest` para Ogg: SHA-256 de los paquetes de audio concatenados con sus granule positions (no de los bytes de página).

- [ ] **Step 1: Tests** `test_ogg_roundtrip`, `test_opus_roundtrip` (con `UNI`; ffprobe coincide; `audio_md5` igual), `test_ogg_crc_valid` (cada página del resultado tiene CRC correcto según `ogg_crc`), `test_ogg_keeps_unknown` (`METADATA_BLOCK_PICTURE` y `R128_TRACK_GAIN` conservados), `test_ogg_big_comment` (comentario de 200 KB → paquete de varias páginas; se lee bien), `test_ogg_chained_rejected` (dos muestras concatenadas con números de serie distintos → `Bad`).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Etiquetas: escritor Ogg Vorbis y Opus».

### Task 7: Aplicar lotes y deshacer

**Files:** Modify `surco.py`; Test `tests/test_meta.py`

**Interfaces:**
- Consumes: `write_tags`, `read_tags`, `reindex`.
- Produces:
  - Tabla `meta_undo(batch TEXT, path TEXT, before TEXT, after TEXT, time REAL)` en `SCHEMA`; tabla `meta_ignore(album_key TEXT PRIMARY KEY)`.
  - `current_fields(path: str) -> dict` — `read_tags` filtrado a `TAG_FIELDS`.
  - `META = {"job": False, "done": 0, "total": 0, "error": "", "last_batch": "", "results": {}, "version": -1}` y `META_LOCK`.
  - `meta_apply(items: list[dict]) -> str` — cada item `{"path": str, "changes": dict}`; corre sincrónico (el hilo lo lanza la ruta API); guarda `before` (solo campos tocados) y `after`, escribe, `reindex`; devuelve el id de lote (`time.strftime("%Y%m%d-%H%M%S")` + 4 hex). Los errores por archivo se acumulan en `META["error"]` como «N archivos no se pudieron cambiar: <primer mensaje>» y no detienen el lote.
  - `meta_undo(batch: str) -> dict` — `{"restored": n, "skipped": m}`; salta si `current_fields(path)` no coincide con `after` en los campos tocados.
  - `meta_history() -> list[dict]` — lotes de los últimos 30 días: `{"batch", "time", "files", "summary"}`; al abrir Surco se borran los mayores a 30 días.
- Paths: solo se aceptan rutas que estén en `build_library()["tracks"]` (no rutas arbitrarias del cliente).

- [ ] **Step 1: Tests** `test_apply_and_undo` (dos archivos de formatos distintos, aplicar, deshacer, valores originales), `test_undo_skips_changed` (cambiar el título con `write_tags` entre apply y undo → `skipped == 1`), `test_apply_rejects_unknown_path` (ruta fuera de la biblioteca → no escribe, error), `test_history_prunes_old`.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Metadatos: aplicar en lotes y deshacer».

### Task 8: Revisión local

**Files:** Modify `surco.py`; Test `tests/test_meta.py`

**Interfaces:**
- Produces: `meta_review() -> dict` — recorre `build_library()`; usa las filas crudas de `tracks` (antes de las deducciones de `build_library`) para saber qué falta de verdad. Devuelve `{"albums": [{"id", "artist", "title", "cover", "issues": [{"code","text","n"}], "fixes": int}], "ok": int, "version": STATE["version"]}` y guarda el detalle por disco en `META["results"][album_id] = [{"track_id","path","title","proposals":[{"field","now","new","why","source":"local"}],"warnings":[str]}]`. Los discos en `meta_ignore` se omiten.
- Para lo deducido, `build_library` necesita exponer por pista: `t["derived"] = {"title": bool, "album": str|None, "track": int|None}`; agregarlo ahí sin cambiar la salida JSON.
- Reglas y textos (código → texto del chip):
  - `notitle` «sin título» → propone el título deducido.
  - `prefix` «número en el título»: `^\s*\d{1,3}\s*[-.–_)]\s*` en el título y el número coincide con la pista o con el nombre del archivo → quitarlo.
  - `junk` «título con [Explicit]»: regex de `arreglar_tags.py` `\s*(\[explicit\]|\(explicit\)|\*\*bonus track\*\*)\s*` + `\s{2,}` → `" "` + `strip()`.
  - `notrack` «sin número de pista» → número del nombre del archivo.
  - `duptrack` «números de pista repetidos» → aviso (misma `disc` y `track` en 2+ pistas).
  - `noalbum` «sin nombre de disco» → el deducido de la carpeta.
  - `aa` «artista del álbum distinto» → el valor más común (`most`), si al menos la mitad de las pistas lo tienen; si no, aviso.
  - `year` «año distinto» → el más común con la misma regla.
  - `noartist` «sin artista» → artista del álbum.
  - `nocover` «sin portada» → aviso.
- `meta_review` se recalcula cuando cambia `STATE["version"]` (comparar con `META["version"]`).

- [ ] **Step 1: Tests** con una biblioteca temporal de muestras (configurar `dirs`, `scan()`): `test_review_clean_album_has_no_issues`, `test_review_explicit_and_prefix` (`"01 - Hola [Explicit]"` → propone `"Hola"`), `test_review_missing_track_from_filename` (`"05 Algo.flac"` sin TRACKNUMBER → 5), `test_review_albumartist_majority` (3 de 4 con `X`, uno con `Y` → propone `X` en la cuarta), `test_review_duplicate_track_is_warning`, `test_review_ignored_album_skipped`.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Metadatos: revisión local».

### Task 9: Comparar con MusicBrainz

**Files:** Modify `surco.py`; Test `tests/test_meta.py`

**Interfaces:**
- Consumes: `fetch_json(url, mb=True, need="meta")` — extender `fetch_json` para `need == "meta"` → exige `meta_cfg()["enabled"] and meta_cfg()["mb"]`.
- Produces: `meta_cfg() -> {"enabled": bool, "mb": bool}` / `meta_set(**kw)` (config `"meta"`); `MB_BASE = os.environ.get("SURCO_MB_BASE", "https://musicbrainz.org")`; `meta_mb(album_id: str, skip: int = 0) -> dict` → `{"match": {"title","artist","date","url","score":"alta|media|baja"}, "proposals_added": n}` y agrega propuestas con `"source": "mb"` al detalle del disco (reemplazando las mb anteriores).
- Búsqueda: `/ws/2/release/?query=artist:"A" AND release:"B"&fmt=json&limit=5`; puntaje = `40·(mismas pistas) − 2·(segundos de diferencia total, tope 30) + 30·(fracción de títulos que empatan por nkey)`; ordenar; `skip` elige el siguiente. Detalle: `/ws/2/release/<id>?inc=recordings+artist-credits&fmt=json`. Alta ≥ 60, media ≥ 35, si no baja.
- Emparejamiento: por posición si el total coincide; si no, por `nkey(título)` y duración ±3 s. Campos: `title`, `artist` (artist-credit unido con `joinphrase`), `album`, `albumartist`, `track`, `disc` (posición del medio), `year` (4 primeros dígitos de `date`). Solo propone si difiere de lo actual normalizado.

- [ ] **Step 1: Tests** con un `http.server` local que sirve JSON fijo y `SURCO_MB_BASE` apuntando a él: `test_mb_off_no_network` (con `mb=False` → `Bad` y el servidor falso no recibió peticiones), `test_mb_proposes_differences` (título distinto en la pista 2 → una propuesta `source="mb"`), `test_mb_skip_next_candidate`, `test_mb_track_count_mismatch_matches_by_title`.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar (el `_mb_last` de 2.5 s se reutiliza; en pruebas, `surco._mb_last[0] = 0` y parchear `time.sleep`).
- [ ] **Step 4:** PASS. **Step 5:** Commit «Metadatos: comparar con MusicBrainz».

### Task 10: Actualizaciones (servidor)

**Files:** Modify `surco.py`; Test `tests/test_update.py`

**Interfaces:**
- Produces:
  - `GH_API = os.environ.get("SURCO_GH_API", "https://api.github.com/repos/Aaron2711-lol/Surco")`.
  - `upd_cfg() -> {"enabled": bool, "auto": bool, "last": float}` / `upd_set(**kw)` (config `"updates"`); `fetch_json(..., need="updates")` y nueva `fetch_bytes(url, dest: str, need: str, on_progress: Callable[[int,int],None]) -> str` (devuelve el sha256 hex; respeta el complemento encendido; `User-Agent` `Surco/<VERSION>`).
  - `UPD = {"checking": False, "latest": None, "notes": "", "asset": None, "state": "idle|downloading|ready|installing|error", "progress": 0, "error": "", "staged": "", "wake": threading.Event()}`.
  - `vtuple(s: str) -> tuple[int,...]` (quita `v` inicial; no numérico → `(0,)`).
  - `install_kind() -> "exe"|"source"|"git"|"readonly"` — `exe` si `FROZEN`; `git` si `(APP_DIR/".git").exists()`; `readonly` si `not os.access(APP_DIR, os.W_OK)` o (exe y no se puede escribir la carpeta de `sys.executable`); si no `source`.
  - `asset_name() -> str` — según el spec (Windows/Linux/macOS arm64 vs intel; código → `Surco-codigo.zip`).
  - `upd_check() -> None` — llena `latest`, `notes` (cuerpo recortado a 4000), `asset` (`{"url","digest","size"}`) si `vtuple(tag) > vtuple(VERSION)`; si `auto` lanza `upd_download()`.
  - `upd_download() -> None` — baja a `<destino>.surco-nuevo` (exe: junto a `sys.executable`; código: `APP_DIR/.surco-nuevo.zip`); compara con `digest` (`sha256:` obligatorio); estado `ready` y `staged = ruta`; en error borra y `state="error"`.
  - `upd_install() -> None` — exe: Windows renombrar a `.old` + mover nuevo (revertir si falla); POSIX `chmod 0o755` + `os.replace`. Código: validar ZIP (contiene `surco.py` y `web/index.html`, ninguna ruta absoluta ni con `..`; el ZIP puede tener una carpeta raíz única que se quita), extraer a `APP_DIR/.surco-nuevo/`, reemplazar `surco.py` y `web/` (`web`→`web.old`→borrar), copiar `Surco.bat`, `README.md`, `LICENSE`, `install.sh` solo si ya existían. `git`/`readonly` → `Bad`.
  - `upd_worker()` — hilo: espera 60 s, luego revisa si `enabled` y pasaron `UPD_EVERY` desde `last`; despierta con `UPD["wake"]`.
  - Al arrancar `main()`: borrar `<exe>.old`, `APP_DIR/web.old`, `.surco-nuevo*` sobrantes.
- `upd_state() -> dict` para la API: `{**upd_cfg(), "version": VERSION, "kind": install_kind(), "latest", "notes", "state", "progress", "error", "checking"}`.

- [ ] **Step 1: Tests** con un servidor HTTP local falso (`SURCO_GH_API`) que sirve `releases/latest` y los assets, `APP_DIR` apuntando a una carpeta temporal copiada del repo (parchear `surco.APP_DIR`): `test_off_no_network`, `test_newer_version_detected`, `test_same_version_nothing`, `test_bad_digest_rejected` (estado `error`, sin archivo temporal), `test_missing_digest_rejected`, `test_download_truncated` (el servidor corta a la mitad → `error`, temporal borrado), `test_install_source_replaces_files` (ZIP con `Surco/surco.py` que tiene `VERSION = "9.9.9"` → `APP_DIR/surco.py` nuevo, `web/` nuevo, `web.old` no existe), `test_zip_with_dotdot_rejected`, `test_git_checkout_not_installed`, `test_vtuple_order` (`"1.10.0" > "1.9.9"`).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS.
- [ ] **Step 5:** Commit «Actualizaciones: revisar, bajar, verificar e instalar».

### Task 11: Reinicio y rutas API

**Files:** Modify `surco.py`; Test `tests/test_update.py`, `tests/test_meta.py`

**Interfaces:**
- Produces rutas (POST exigen `X-Surco: 1` como las demás; errores `Bad` → 400 `{"error"}`):
  - `GET /api/ping` → `{"app": "surco", "version": VERSION}`.
  - `GET /api/update` → `upd_state()`; `POST /api/update/config {enabled?, auto?}`, `/check`, `/download`, `/apply` (instala y reinicia; responde `{"ok": true}` antes de reiniciar).
  - `GET /api/meta` → `meta_review()` + `{**meta_cfg(), "job","done","total","error","history": meta_history()}`; `GET /api/meta/album/<id>` → detalle; `POST /api/meta/config {enabled?, mb?}`, `/mb {id, skip}`, `/apply {items}` (lanza hilo; 409 si hay uno corriendo), `/ignore {id, on}`, `/undo {batch}`.
- `restart_after_update(srv)`: `srv.shutdown(); srv.server_close()`; `cmd = [sys.executable] + sys.argv[1:]` si `FROZEN`, si no `[sys.executable, str(APP_DIR / "surco.py")] + sys.argv[1:]`; quitar `--after-update` repetido y agregarlo una vez; `subprocess.Popen(cmd, creationflags=DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP en Windows, start_new_session=True en POSIX, stdin/stdout/stderr=DEVNULL)`; `os._exit(0)`.
- `main()`: argumento oculto `--after-update` (`argparse.SUPPRESS`): reintenta abrir el puerto 30 veces cada 0.5 s; no abre ventana de entrada; espera hasta 15 s a `ALIVE["seen"]` y si no llega llama a `open_window(url)`.

- [ ] **Step 1: Tests** `test_ping_has_version` (servidor en un hilo, `urlopen`), `test_meta_routes_reject_without_header` (POST sin `X-Surco` → 403), `test_after_update_retries_port` (ocupar el puerto, liberar a los 2 s; `main(["--after-update","--no-window", ...])` termina de arrancar — correr `main` en un hilo y comprobar `/api/ping`).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar (`main` recibe `argv=None` opcional para poder probarse). **Step 4:** PASS.
- [ ] **Step 5:** Commit «Rutas de los complementos y reinicio tras actualizar».

### Task 12: Interfaz

**Files:** Modify `web/index.html`

**Interfaces:**
- Consumes: rutas de Task 11.
- Copy fijo (del spec):
  - Tarjeta 1: título «Actualizaciones», etiqueta «Recomendado», texto «Revisa en GitHub si hay una versión nueva de Surco y la instala desde aquí. Solo consulta la lista de versiones; no envía nada tuyo.»; casilla «Instalar sin preguntar» con «Se instala sola cuando no esté sonando nada.»
  - Franja: «Surco {v} está disponible · Ver novedades · Actualizar»; estados «Descargando… {p} %», «Verificando…», «Reiniciando…». En `git`: «Hay una versión nueva ({v}). Esta copia es un repositorio git: actualízala con `git pull`.» En `readonly`: mismo aviso con enlace a la página de descarga (`https://github.com/Aaron2711-lol/Surco/releases/latest`, abierto con `target=_blank`; es navegación, no `connect-src`).
  - Tarjeta de metadatos: «Revisar metadatos» / «Busca etiquetas incompletas o inconsistentes en tus discos y te propone cómo corregirlas. No cambia nada sin que lo apruebes. La revisión no usa internet.»; casilla «Comparar con MusicBrainz (usa internet). Solo envía el artista y el nombre del disco que compares.»
  - Vista «Metadatos»: resumen «{n} discos con algo que revisar · {m} bien»; filtros «Todos / Con correcciones / Solo avisos»; tabla «Campo · Ahora · Propuesto»; botones «Aplicar seleccionados», «Comparar con MusicBrainz», «Otro resultado», «Ignorar este disco»; progreso «Guardando {i} de {n}…»; fin «Listo: {n} pistas corregidas» + «Deshacer»; sección «Cambios recientes».
  - Chip en el disco abierto: «Revisar metadatos».
- Comportamiento:
  - Punto en el botón Complementos hasta abrir el panel una vez (`localStorage["surco.addonsSeen"]`).
  - Tarjeta Actualizaciones primera en el panel.
  - Al reconectar `/api/alive` (después de un error del `EventSource`), pedir `/api/ping`; si `version` cambió → `location.reload()`.
  - Auto-instalación: si `update.auto && update.state === "ready"` y el audio está pausado o sin fuente desde hace ≥ 60 s → `POST /api/update/apply`.
  - Aviso del sistema (`Notification`, como `notifyNew`) una vez por versión (`localStorage["surco.updNotified"]`).
  - Propuestas `source:"local"` marcadas, `source:"mb"` desmarcadas; las del mismo campo y pista: si hay mb y local, la mb reemplaza visualmente a la local pero desmarcada.
  - Accesible: casillas con `<label>`, la tabla con `<th scope>`, progreso en `role="status"`, foco al abrir/cerrar como en las vistas existentes.

- [ ] **Step 1:** Implementar la tarjeta y franja de actualizaciones; probar a mano con `SURCO_GH_API` apuntando a un servidor falso con versión 9.9.9 (instalación `source` en una copia temporal): ver la franja, Ver novedades, Actualizar → la ventana se recarga y `/api/ping` da `9.9.9`.
- [ ] **Step 2:** Implementar tarjeta y vista Metadatos; probar a mano sobre una carpeta temporal con muestras con defectos (de `tests/base.py`): aplicar, ver «Listo», deshacer, ignorar.
- [ ] **Step 3:** Comprobar la consola del navegador sin errores y Esc/Tab en los diálogos nuevos.
- [ ] **Step 4:** Commit «Interfaz de actualizaciones y metadatos».

### Task 13: CI, README y versión

**Files:** Modify `.github/workflows/build.yml`, `README.md`

- [ ] **Step 1:** Workflow: job `tests` (ubuntu-22.04, `apt-get install -y ffmpeg`, `python -m unittest discover -s tests -v`) del que depende `build`; en `build`, antes de armar, si `github.ref` es etiqueta: `python -c "import re,sys;v=re.search(r'^VERSION = \"(.+?)\"',open('surco.py').read(),re.M).group(1);sys.exit(0 if 'v'+v=='${{ github.ref_name }}' else 1)"`. Job `source-zip` (ubuntu) que arma `Surco-codigo.zip` con `git archive --format=zip --prefix=Surco/ HEAD surco.py web Surco.bat README.md LICENSE install.sh` y lo sube como artefacto; `release` lo incluye y usa `generate_release_notes: true`.
- [ ] **Step 2:** README: secciones «Complemento: actualizaciones» y «Complemento: revisar metadatos» (qué hace, qué envía a internet, formatos, deshacer, limitación de WAV en programas que solo leen INFO); en «Cómo funciona» cambiar «Solo lee» para mencionar el complemento de metadatos; docstring de `surco.py` menciona los complementos que usan internet.
- [ ] **Step 3:** `python -m unittest discover -s tests -v` → todo PASS; `./install.sh` y abrir Surco en la biblioteca real **sin aplicar cambios**: la vista Metadatos carga y la revisión termina.
- [ ] **Step 4:** Commit «CI con pruebas y zip del código; README de los complementos nuevos».
- [ ] **Step 5:** (Con el visto bueno del usuario) `git push`, `git tag v1.1.0 && git push origin v1.1.0`, vigilar el flujo, comprobar que el release tiene 5 archivos con `digest`.
