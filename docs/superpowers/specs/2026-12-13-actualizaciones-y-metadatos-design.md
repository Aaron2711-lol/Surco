# Complementos: Actualizaciones y Revisar metadatos

Fecha: 2026-12-13 · Estado: aprobado

## Para qué

Surco ya lo usan amigos del autor (Windows 11, sin saber de GitHub ni de Python). Dos cosas les faltan:

1. **Recibir versiones nuevas sin ir a GitHub.** Hoy, para actualizar, hay que entender la página de Releases y bajar el archivo correcto a mano. Queremos que Surco se actualice desde la app.
2. **Arreglar los metadatos de su música.** Sus bibliotecas no pasan por el proceso del autor (`arreglar_tags.py`). Surco debe revisar las etiquetas, decir qué está mal y corregirlo con su aprobación.

## Metas, no-metas, anti-metas

**Metas**
- Actualización en un clic desde la app, para el ejecutable y para el código (ZIP o `install.sh`), verificada antes de reemplazar nada.
- Revisión de metadatos útil sin internet, y comparación opcional con MusicBrainz.
- Escritura de etiquetas en FLAC, MP3 (y .aac con ID3), M4A (AAC y ALAC), Ogg (Vorbis y Opus) y WAV, sin paquetes externos.

**No-metas**
- Cambiar portadas, letras o géneros desde MusicBrainz (MB no tiene géneros confiables).
- Renombrar o mover archivos.
- Huellas acústicas (AcoustID necesita `fpcalc` y una clave).
- Actualizar una carpeta con git (la del desarrollador): solo avisa.

**Anti-metas (si pasa esto, falló aunque "funcione")**
- Dañar un archivo de audio, aunque sea uno.
- Escribir algo que el usuario no aprobó.
- Conectarse a internet con el complemento apagado.
- Reiniciar Surco a media canción sin que el usuario lo pida.
- Instalar un archivo que no coincide con la huella publicada.

## Restricciones

- Python 3.9+, solo biblioteca estándar; licencia MIT (por eso no `mutagen`, que es GPL).
- La ventana no puede salir a internet (CSP `connect-src 'self'`): todas las consultas las hace el servidor.
- Todo complemento viene apagado y respeta `fetch_json`: sin complemento encendido no hay red.
- El ejecutable es PyInstaller `--onefile`; en Windows no se puede sobrescribir un `.exe` en uso, pero sí renombrarlo.
- La biblioteca puede estar en una nube montada (rclone): escribir es lento y re-sube el archivo.

## Enfoques considerados (escritura de etiquetas)

1. **Escritores propios, sin dependencias** — elegido. Más trabajo, Surco sigue sin dependencias y MIT.
2. **`mutagen`** — rápido y probado, pero GPL contaminaría los ejecutables y obligaría a instalarlo al correr desde el código. Descartado por el usuario.

Para la actualización del código se consideró bajar el `zipball` automático de GitHub; se descartó porque no trae huella. En su lugar, cada versión publica `Surco-codigo.zip` como asset, y GitHub le calcula el `digest`.

---

## Complemento 1: Actualizaciones

### Lo que ve el usuario

- En **Complementos**, primera tarjeta: «Actualizaciones» con la etiqueta **Recomendado**. Apagada. El botón Complementos lleva un punto hasta que el usuario abre el panel una vez.
- Texto: «Revisa en GitHub si hay una versión nueva de Surco y la instala desde aquí. Solo consulta la lista de versiones; no envía nada tuyo.»
- Encendida: muestra la versión actual, «Revisar ahora», la última revisión, y una casilla **Instalar sin preguntar** (apagada).
- Cuando hay versión nueva: aviso del sistema + franja en la parte superior: «Surco 1.0.4 está disponible · Ver novedades · Actualizar». «Ver novedades» despliega las notas de la versión (texto plano). «Actualizar» → «Descargando… 45 %» → «Verificando…» → «Reiniciando…»; la ventana se recarga sola con la versión nueva.
- En una carpeta con git: «Hay una versión nueva (1.0.4). Esta copia es un repositorio git: actualízala con `git pull`.» Sin botón Actualizar.
- Si la carpeta de la app no se puede escribir: el mismo aviso con enlace a la página de descarga.

### Reglas

- `VERSION = "1.0.4"` en `surco.py`. El flujo de GitHub falla si la etiqueta `vX.Y.Z` no coincide con `VERSION`.
- Revisa `https://api.github.com/repos/Aaron2711-lol/Surco/releases/latest` un minuto después de abrir y luego cada 12 h, solo con el complemento encendido (pasa por `fetch_json`, que ya bloquea la red con el complemento apagado; se agrega `need="updates"`).
- Compara versiones como tuplas de enteros; ignora borradores y prereleases (el endpoint `latest` ya los excluye).
- Qué archivo baja:
  - Ejecutable (`FROZEN`): Windows → `Surco-windows-x64.exe`; Linux → `Surco-linux-x86_64`; macOS → `Surco-macos-arm64` si `platform.machine()` es `arm64`, si no `Surco-macos-intel`.
  - Código: `Surco-codigo.zip`.
  - Sin `digest` `sha256:` en el asset → no instala («La versión no trae huella; no la instalo»).
- Descarga a un archivo temporal junto al destino (misma unidad), calcula SHA-256 mientras baja, compara con el digest. Si no coincide, borra y avisa.
- Instalar, ejecutable:
  - Windows: renombra el `.exe` en uso a `<nombre>.old`, mueve el nuevo a su lugar. Si algo falla, deshace el renombrado. Al arrancar, Surco borra un `.old` que haya quedado.
  - Linux/macOS: `chmod 755` al nuevo y `os.replace` sobre el actual.
- Instalar, código: abre el ZIP, exige que traiga `surco.py` y `web/index.html` y ninguna ruta que salga de la carpeta (`..` o absoluta). Extrae a `APP_DIR/.surco-nuevo/`, luego reemplaza `surco.py` y la carpeta `web/` (renombra `web` → `web.old`, mueve la nueva, borra la vieja); los demás archivos del ZIP (`Surco.bat`, `README.md`, `LICENSE`, `install.sh`) se copian si ya existían en la carpeta. Detecta git si existe `APP_DIR/.git`.
- Reiniciar: el servidor responde, deja de escuchar, lanza el nuevo proceso (`[exe] + args` o `[sys.executable, surco.py] + args`) con el argumento interno `--after-update`, y termina. El nuevo proceso reintenta abrir el puerto hasta 15 s; con `--after-update` no abre ventana: espera hasta 15 s a que la ventana existente se reconecte (`/api/alive`) y, si no, abre una.
- La página: al reconectarse, si `/api/ping` devuelve otra versión, `location.reload()`.
- **Instalar sin preguntar:** la descarga y verificación ocurren en segundo plano apenas se detecta; la página aplica la actualización cuando no está sonando nada (pausado o sin reproducir) desde hace al menos 1 minuto, y avisa con un toast «Surco se actualizó a 1.0.4». Nunca a media canción.
- Notas de la versión: el cuerpo del release (el flujo genera notas automáticas con `generate_release_notes: true`), mostrado como texto, recortado a 4000 caracteres.

---

## Complemento 2: Revisar metadatos

### Lo que ve el usuario

- Tarjeta en Complementos: «Revisar metadatos». Encendida, aparece la vista **Metadatos** junto a Estante, Pila, Listas y Novedades. La revisión local no usa internet. Dentro, una casilla aparte: **Comparar con MusicBrainz (usa internet)**, apagada.
- Vista Metadatos: arriba un resumen («37 discos con algo que revisar · 812 bien»). Lista de discos con problemas: portada pequeña, artista — disco, y chips con lo encontrado («3 sin número de pista», «título con [Explicit]»). Filtro: Todos / Con correcciones / Solo avisos.
- Al abrir un disco: tabla por pista con columnas Campo · Ahora · Propuesto y una casilla por cambio (marcadas por defecto las de la revisión local; las de MusicBrainz desmarcadas). Botones: **Aplicar seleccionados**, **Comparar con MusicBrainz** (si está encendido), **Otro resultado** (siguiente candidato de MB), **Ignorar este disco**.
- Avisos que no se corrigen solos aparecen sin casilla (p. ej. «sin portada», «números de pista repetidos»).
- En el disco abierto del estante, si tiene problemas: un chip «Revisar metadatos» que lleva a su revisión.
- Mientras escribe: «Guardando 4 de 12…». Al terminar: «Listo: 12 pistas corregidas · Deshacer». El historial («Cambios recientes») lista cada lote con **Deshacer**.

### Revisión local (sin internet)

Por disco (mismo agrupamiento que `build_library`), sobre las etiquetas crudas de la base:

| Problema | Propuesta |
| --- | --- |
| Sin título (Surco lo sacó del nombre del archivo) | El título deducido del nombre |
| Título con «01 - » o con el número de pista al inicio | Quitar el prefijo |
| Título con `[Explicit]`, `(Explicit)`, `**Bonus Track**`, espacios dobles o al borde | Limpio |
| Sin número de pista y el archivo empieza con número | Ese número |
| Números de pista repetidos en el mismo disco | Aviso (sin propuesta si no hay forma segura) |
| Sin disco/álbum | El que Surco dedujo de la carpeta |
| Artista del álbum distinto entre pistas, o vacío en algunas | El más común en el disco |
| Año distinto entre pistas, o vacío en algunas | El más común |
| Sin artista | El artista del álbum |
| Sin portada (ni incrustada ni en la carpeta) | Aviso |

La revisión corre en un hilo al encender el complemento y después de cada escaneo que cambie algo; el resultado se guarda en memoria (no se persiste), y los discos ignorados en una tabla.

### Comparar con MusicBrainz

- Solo con la casilla encendida y a pedido (botón por disco), nunca masivo; respeta el límite de MB (una consulta cada 2.5 s, como el complemento de lanzamientos).
- Busca releases por `artist` + `release` y pide hasta 5. Puntúa cada candidato: número de pistas igual (+), diferencia total de duraciones (−), similitud de títulos (+). Pide el mejor con `inc=recordings+artist-credits`.
- Propone diferencias en: título, artista de la pista, álbum, artista del álbum, número de pista, número de disco, año (fecha del release). Empareja pistas por posición si el número de pistas coincide; si no, por título normalizado + duración ±3 s; las que no empatan no reciben propuesta.
- Muestra «Coincidencia: alta/media/baja» y el enlace al release en musicbrainz.org.
- Lo único que sale: artista y nombre del disco.

### Escritura de etiquetas

Una función `write_tags(path, cambios)` con `cambios` = {campo: valor} sobre los campos `title, artist, album, albumartist, track, disc, year, genre`. Valor vacío = quitar el campo.

- **FLAC:** se generaliza `flac_set_lyrics` a un editor de comentarios Vorbis (reemplaza las claves pedidas, conserva todo lo demás, usa el relleno si alcanza).
- **MP3 / .aac (ID3v2.3 y v2.4):** reescribe la etiqueta conservando los marcos que no se tocan, byte por byte; los marcos tocados se escriben en UTF-8 (v2.4) o UTF-16 (v2.3). Si no tiene ID3v2, se crea v2.4. ID3v2.2, etiquetas con desincronización global o compresión: se rechaza con un mensaje. Usa el relleno si cabe; si no, copia con 2 KB de relleno nuevo. ID3v1 al final se deja igual.
- **M4A/MP4 (AAC, ALAC):** reconstruye `moov/udta/meta/ilst` (crea `udta`/`meta`/`ilst` si faltan); si `moov` está antes de `mdat` y cambia de tamaño, suma la diferencia a cada entrada de `stco`/`co64`. Archivos fragmentados (`moof`) se rechazan. Siempre vía copia.
- **Ogg Vorbis / Opus:** reemplaza el paquete de comentarios, repagina los paquetes de cabecera, renumera las páginas siguientes y recalcula el CRC de cada página. Solo un flujo lógico (encadenados o multiplexados se rechazan). Siempre vía copia.
- **WAV:** escribe dos bloques RIFF: `LIST/INFO` con lo que admite (INAM título, IART artista, IPRD álbum, ICRD año, IGNR género, ITRK pista) y un bloque `id3 ` con todos los campos (mismo escritor ID3v2.4). Reemplaza los que existan, conserva los demás bloques, ajusta el tamaño RIFF y el relleno a par. La lectura aprende el bloque `id3 ` (tiene prioridad sobre INFO). Limitación conocida: un programa que solo lee INFO no verá artista del álbum ni disco. Siempre vía copia; el audio a verificar es el contenido del bloque `data`. RF64 (>4 GB) se rechaza.
- **Seguridad, para todos:**
  1. Escribe en una copia `archivo.surco-tmp` junto al original (o en su lugar si FLAC/MP3 caben en el relleno, igual que hoy).
  2. Verifica que el audio quedó idéntico: FLAC → bytes después de los metadatos; MP3 → bytes después de la etiqueta ID3v2; M4A → contenido de `mdat`; WAV → contenido de `data`; Ogg → secuencia de paquetes de audio y granule positions. Compara SHA-256 antes/después.
  3. Relee la copia con `read_tags` y confirma los valores nuevos.
  4. Solo entonces `os.replace`, conservando permisos. Si algo falla, borra la copia y el original queda intacto.
  5. `reindex` la pista.
- **Deshacer:** antes de escribir, guarda los valores originales de los campos tocados en la tabla `meta_undo(batch, path, before_json, after_json, time)`. Deshacer escribe `before` con el mismo camino seguro, solo si el archivo todavía tiene `after` (si alguien lo cambió después, lo salta y lo dice). Se conservan 30 días.
- Las escrituras de un lote corren en un hilo, una por una, con progreso.

### API (servidor)

- `GET /api/update` estado; `POST /api/update/{config,check,download,apply}`.
- `GET /api/meta` resumen; `GET /api/meta/album/<id>` detalle; `POST /api/meta/{config,mb,apply,ignore,undo}`.

---

## Decisiones tomadas por quien construye (revisables)

- Revisión cada 12 h; instalación automática solo con nada sonando por 1 min.
- WAV se escribe en INFO e `id3 ` (aprobado tras discutirlo).
- Propuestas de MB desmarcadas por defecto; las locales marcadas.
- Sin botón «aplicar a toda la biblioteca»: se corrige disco por disco.
- El historial de deshacer dura 30 días.
- Versión siguiente: 1.1.0 (dos complementos nuevos).

## Pruebas

- Archivos de muestra generados en las pruebas (con ffmpeg en la máquina del desarrollador y en CI): FLAC con/sin relleno, MP3 v2.3/v2.4/sin etiqueta, M4A AAC y ALAC con `moov` antes y después de `mdat`, Ogg Vorbis, Opus, WAV con y sin LIST. Para cada uno: escribir, verificar audio idéntico (ffmpeg `-f md5` del audio decodificado además de la comparación por bytes), releer, deshacer.
- Actualización: servidor HTTP local que imita la API de GitHub (URL base configurable por variable de entorno solo para pruebas); probar huella buena, huella mala, sin huella, ZIP con rutas maliciosas, carpeta con git.
- `python -m unittest` en `tests/`, y el flujo de CI los corre antes de armar.
