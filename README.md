# Surco

Tu biblioteca de música como una caja de discos: lomos en un estante, portadas al pasar el cursor, y el disco girando con el brazo encima mientras suena.

Surco es un reproductor para tu propia colección de archivos (FLAC, MP3, ALAC y más). No es un servicio de streaming ni descarga música: lee las carpetas que le indiques, arma un estante con tus discos y los reproduce en su calidad original. Funciona sin internet; solo se conecta si activas alguno de sus complementos opcionales.

## Descargar y abrir

La forma más fácil es el **ejecutable**: un solo archivo, no hace falta instalar Python ni nada más. Descarga el de tu sistema:

| Sistema | Descarga directa | Requisito |
| --- | --- | --- |
| Windows | [Surco-windows-x64.exe](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-windows-x64.exe) | Windows 10 u 11 de 64 bits |
| macOS (Apple Silicon: M1, M2…) | [Surco-macos-arm64](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-macos-arm64) | macOS 15 o más reciente |
| macOS (Intel) | [Surco-macos-intel](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-macos-intel) | macOS 15 o más reciente |
| Linux | [Surco-linux-x86_64](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-linux-x86_64) | x86_64 con glibc 2.35 o más reciente (Ubuntu 22.04, Fedora 36, Arch…) |

Los enlaces siempre bajan la versión más reciente. También están en la página [Releases](https://github.com/Aaron2711-lol/Surco/releases/latest), en la sección **Assets** (los archivos «Source code» son el código, no el programa).

Los ejecutables no están firmados, así que la primera vez el sistema desconfía. Es normal:

### Windows

1. Descarga `Surco-windows-x64.exe`. Si el navegador dice que «no se descarga con frecuencia», elige **Conservar** (en Edge: ⋯ → Conservar → Conservar de todos modos).
2. Haz doble clic. Si aparece «Windows protegió su PC», haz clic en **Más información** y luego en **Ejecutar de todas formas**.
3. Espera unos segundos (la primera vez tarda un poco en abrir). Te pregunta dónde está tu música y abre Surco en su propia ventana.

Puedes mover el `.exe` adonde quieras (al Escritorio, por ejemplo); tus datos se guardan aparte, en `%APPDATA%\Surco\`.

### macOS

1. Descarga el archivo de tu Mac (menú Apple → Acerca de esta Mac: «Chip Apple M…» es Apple Silicon; «Procesador Intel» es Intel).
2. En la Terminal, dentro de la carpeta de Descargas, dale permiso y ábrelo:
   ```bash
   cd ~/Downloads
   chmod +x Surco-macos-arm64
   xattr -d com.apple.quarantine Surco-macos-arm64
   ./Surco-macos-arm64
   ```
   (Cambia `arm64` por `intel` si tu Mac es Intel.)

### Linux

```bash
chmod +x Surco-linux-x86_64
./Surco-linux-x86_64
```

### Qué más necesita

- **Un navegador.** Surco se abre en su propia ventana si tienes Chrome, Chromium, Edge, Brave o Vivaldi; si no, en tu navegador predeterminado. En Windows siempre está Edge.
- **ffmpeg (opcional)**, solo para escuchar archivos ALAC. Lo demás no lo necesita.
- **Tu música en carpetas.** Sirve cualquier carpeta local, una unidad externa o una nube montada como carpeta (OneDrive con rclone, por ejemplo).

Si algo falla y no aparece ninguna ventana, Surco deja el error en `surco.log`, dentro de su carpeta de datos (ver [Dónde guarda sus datos](#dónde-guarda-sus-datos)).

## Desde el código

Solo si quieres el código en vez del ejecutable. Necesita **Python 3.9 o más reciente**; no usa paquetes externos.

**Windows:**

1. Instala Python desde [python.org](https://www.python.org/downloads/) (sirve con las opciones predeterminadas).
2. En esta página, **Code → Download ZIP**.
3. Haz clic derecho en el ZIP → **Extraer todo…** (no lo abras desde dentro del ZIP).
4. En la carpeta extraída, doble clic en `Surco.bat`. Si no encuentra Python, te lo dice y te ofrece bajar el ejecutable.

**macOS:** `python3 surco.py` en la terminal, dentro de la carpeta del proyecto.

**Linux:** instálalo con

```bash
./install.sh
```

Después ábrelo desde tu lanzador de apps (se llama **Surco**) o escribe `surco` en la terminal. La primera vez te pregunta dónde está tu música; también puedes indicarla con `surco --music ~/Música`.

## Cómo funciona

- **Indexa una sola vez.** La primera vez lee las etiquetas de toda tu biblioteca y las guarda en una base de datos local. Después solo revisa los archivos nuevos o modificados, así que abre en segundos aunque tengas cientos de GB.
- **Solo lee.** Nunca modifica tus archivos de música, salvo que tú lo apruebes en un complemento: «Guardar en el archivo» en el de letras, o «Aplicar seleccionados» en el de metadatos. Aun así solo toca las etiquetas, nunca el audio, y comprueba que el audio quedó idéntico antes de reemplazar el archivo.
- **Sin internet.** Mientras no actives ningún complemento, Surco no se conecta a ningún servicio ni API: las letras, las portadas y hasta las tipografías salen de tu computadora. La ventana solo puede hablar con Surco (`127.0.0.1`), y Chromium se abre con su tráfico de fondo desactivado. Si tu carpeta de música es una unidad en la nube montada (OneDrive con rclone, por ejemplo), ese programa sí usará la red para leer los archivos.
- **Calidad original.** Cada pista se reproduce desde el archivo tal cual, sin recomprimir. La barra inferior muestra la calidad real, por ejemplo "FLAC · 24 bit · 96 kHz".
- **Formatos:** FLAC, ALAC, WAV, MP3, AAC, Ogg Vorbis y Opus. Para ALAC necesitas `ffmpeg`: Surco convierte cada pista a FLAC la primera vez que la escuchas (también sin pérdida) y la guarda en caché.
- **Ventana propia.** Si tienes Chromium, Chrome, Brave, Vivaldi o Edge, Surco abre en su propia ventana; si no, en tu navegador. Surco sigue abierto mientras haya alguna ventana suya y se cierra solo unos segundos después de cerrar la última. Si lo abriste desde una terminal, cerrar la terminal no lo cierra; con `--no-window` se detiene con Ctrl+C.
- **Teclas multimedia.** Funcionan las teclas de reproducir, pausar, siguiente y anterior, y los controles de tu escritorio.

## Letras

El botón **Letra** de la barra de reproducción (y del disco abierto) muestra la letra de la pista que suena. Si la letra está sincronizada, la línea actual se resalta y el panel la sigue; haz clic en cualquier línea para saltar a ese momento. Con la rueda o el teclado puedes recorrerla libremente: el panel vuelve a seguir la canción a los pocos segundos.

Surco busca la letra en tu computadora, en este orden:

1. Un archivo `.lrc` o `.txt` con el mismo nombre que la pista, en su misma carpeta (`03 - Canción.lrc` junto a `03 - Canción.flac`).
2. La letra incrustada en las etiquetas: ID3 `SYLT` (sincronizada) y `USLT` en MP3, `LYRICS`/`UNSYNCEDLYRICS` en FLAC, Ogg y Opus, y `©lyr` en M4A. Si una letra incrustada viene en formato LRC, también se sincroniza.

## Listas de reproducción

La vista **Listas** (junto a Estante y Pila) muestra cada lista como una caja de discos armada con las portadas de sus pistas.

- **Agregar:** en un disco abierto, el menú **⋯** de cada pista tiene «Agregar a lista…»; el botón **Agregar a lista** junto a los datos del disco agrega el disco completo. Desde ahí también puedes crear una lista nueva.
- **Dentro de una lista:** Reproducir, Aleatorio, Renombrar, Exportar y Borrar. Haz clic en una pista para empezar desde ella; la ✕ la quita.
- **Reordenar:** arrastra una pista a su nuevo lugar, o enfoca su asa (⠿) con Tab y muévela con las flechas ↑ ↓.
- **Reproducir después:** desde el menú ⋯ de una pista, o el botón del disco, pone pistas en fila para que suenen al terminar la actual, sin perder el lugar en el disco o la lista que escuchas.
- **Sobreviven a los cambios.** Las listas guardan cada pista por artista, disco y título (no por su ruta), así que siguen funcionando si vuelves a escanear, renombras o mueves tus archivos.
- **Crear:** el botón **+ Nueva lista** en la vista Listas (y dentro de cualquier lista) crea una vacía.
- **Copia en tu carpeta de listas:** en la vista Listas, «Elegir carpeta…» indica dónde quieres un `.m3u8` de cada lista (por ejemplo `Música/Playlists`, la de tu DAP). Desde entonces Surco mantiene esas copias al día cada vez que creas, cambias, renombras o borras una lista. Si la carpeta está dentro de tu biblioteca, las rutas son relativas, así que siguen sirviendo si copias la música a otro aparato. Surco solo reescribe o borra los archivos que él mismo creó: si ya tenías una lista con el mismo nombre, la guarda como `.m3u8.antes-de-surco` antes de escribir la suya.
- **Exportar** guarda un `.m3u8` en `listas/` dentro de la carpeta de datos de Surco y muestra la ruta.
- **Importar:** escribe la ruta de un `.m3u` o `.m3u8` en la vista Listas. Surco empata cada pista primero por su ruta y, si no la encuentra (por ejemplo, porque la lista viene de otra computadora), por artista y título. Al terminar te dice cuántas encontró y cuáles no.

## Complemento: actualizaciones

Viene **apagado**, marcado como *Recomendado*. Encendido, Surco revisa en GitHub si hay una versión nueva al abrirse y luego cada 12 horas. Lo único que hace es pedir la lista de versiones; no envía nada tuyo.

- Cuando hay una versión nueva aparece un aviso arriba: «Ver novedades» muestra qué cambió y **Actualizar** la descarga, verifica que coincida con la huella (SHA-256) que publica GitHub, reemplaza Surco y lo vuelve a abrir. Si la huella no coincide, no instala nada.
- Funciona con el ejecutable y con el código (ZIP o `install.sh`). Si Surco está en una carpeta con git, solo avisa: actualízala con `git pull`. Si la carpeta no se puede escribir (por ejemplo, dentro de «Archivos de programa»), te da el enlace de descarga.
- **Instalar sin preguntar:** descarga sola la versión nueva y la instala cuando no esté sonando nada durante un minuto. Nunca reinicia a media canción.

## Complemento: revisar metadatos

Viene **apagado**. Encendido, aparece la vista **Metadatos** con los discos que tienen algo que revisar. La revisión **no usa internet**; busca:

- pistas sin título, sin número o sin artista, y discos sin nombre;
- títulos con el número de pista al inicio («01 - Canción») o con «[Explicit]», «(Explicit)» o «**Bonus Track**»;
- artista del álbum o año distintos entre pistas del mismo disco (propone el que más se repite);
- números de pista repetidos y discos sin portada (solo avisa).

Al abrir un disco ves una tabla *Ahora → Propuesto* con una casilla por cambio. **Nada se escribe hasta que eliges «Aplicar seleccionados».** También puedes abrirlo desde el disco, con el botón «Revisar metadatos».

- **Comparar con MusicBrainz** (casilla aparte, usa internet): busca el disco por artista y nombre, te dice qué tanto coincide y propone sus datos (título, artista, número, disco, año). Esas propuestas vienen desmarcadas. «Otro resultado» prueba con el siguiente disco de MusicBrainz. Solo envía el artista y el nombre del disco.
- **Formatos:** FLAC, MP3, M4A (AAC y ALAC), Ogg Vorbis, Opus y WAV. En WAV escribe dos bloques de etiquetas (`INFO` e `id3`): los programas que solo leen `INFO` no verán el artista del álbum ni el número de disco, porque ese bloque no los tiene.
- **Seguro:** cada cambio se escribe primero en una copia; Surco comprueba que el audio quedó idéntico byte por byte y que las etiquetas se leen como pediste, y solo entonces reemplaza el archivo. Conserva las etiquetas que no toca (ReplayGain, portadas, letras…).
- **Deshacer:** «Cambios recientes» guarda cada lote 30 días. Deshacer no pisa una pista que hayas cambiado después con otro programa.
- «Ignorar este disco» lo saca de la revisión.

## Complemento: lanzamientos nuevos

Viene **apagado**. Mientras siga así, Surco no usa internet para nada.

Si lo activas en **Complementos**, eliges qué artistas seguir (tu biblioteca ordenada por lo que más escuchas, o cualquier nombre que escribas) y Surco revisa cada 6 horas en MusicBrainz y Deezer si sacaron o anunciaron algo en los últimos 45 días. Lo nuevo aparece en la vista **Novedades** con un aviso del sistema, y te marca lo que ya tienes en tu biblioteca. Al empezar a seguir a un artista solo te avisa de lo que salió en esos 45 días, no de toda su discografía.

- Lo único que sale de tu computadora son los nombres de los artistas que elegiste. No se descarga música.
- Apagarlo detiene las revisiones al momento. «Borrar datos del complemento» lo apaga y borra los artistas y lanzamientos guardados.

## Complemento: letras de internet

También viene **apagado**. Encendido, cuando una pista no trae letra, Surco la busca en [LRCLIB](https://lrclib.net), un catálogo libre de letras (muchas sincronizadas), enviando solo el artista, el título, el disco y la duración de esa pista.

- **Guardar en el archivo:** en FLAC la letra se incrusta en la etiqueta `LYRICS` (si es sincronizada, en formato LRC, que Surco y otros reproductores sincronizan). Solo se reescriben los metadatos; el audio queda idéntico. En MP3, M4A, Ogg y Opus se guarda como `.lrc` o `.txt` junto a la pista.
- Con la opción automática apagada, el panel de letra muestra «Guardar en el archivo» para hacerlo pista por pista.
- «Buscar y guardar las que faltan en este disco» recorre el disco que suena.

## Opciones

| Opción | Qué hace |
| --- | --- |
| `--music RUTA` | Usa esta carpeta de música (se puede repetir). |
| `--scan-only` | Escanea la biblioteca y termina; útil para la primera indexación. |
| `--no-window` | Solo inicia el servidor en `http://127.0.0.1:8642`. |
| `--port N` | Usa otro puerto. |

## Dónde guarda sus datos

- Linux: `~/.local/share/surco/` (base de datos con tus listas, caché de ALAC, listas exportadas y la ventana)
- Windows: `%APPDATA%\Surco\`
- macOS: `~/Library/Application Support/Surco/`

Borrar esa carpeta reinicia Surco por completo (también borra tus listas); tu música no se toca.

## Tipografías

`web/fonts/` incluye Archivo y Courier Prime, ambas con licencia SIL Open Font License (`OFL-Archivo.txt`, `OFL-CourierPrime.txt`).

## Publicar una versión nueva

Sube una etiqueta (`git tag v1.1 && git push --tags`): el flujo **Ejecutables** arma los cuatro archivos y los publica en Releases. También se puede correr a mano desde Actions (ahí quedan como artefactos, solo visibles con sesión iniciada).

## Licencia

Surco se distribuye bajo la [licencia MIT](LICENSE): puedes usarlo, copiarlo, modificarlo y redistribuirlo, también con fines comerciales, siempre que conserves el aviso de copyright. Se ofrece tal cual, sin garantía. Las tipografías incluidas tienen su propia licencia (SIL Open Font License), indicada arriba.
