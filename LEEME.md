# Surco

Tu biblioteca de música como una caja de discos: lomos en un estante, portadas al pasar el cursor, y el disco girando con el brazo encima mientras suena.

## Instalar (Linux)

```bash
./install.sh
```

Después ábrelo desde tu lanzador de apps (se llama **Surco**) o escribe `surco` en la terminal. La primera vez te pregunta dónde está tu música.

También puedes indicarla desde la terminal:

```bash
surco --music ~/Música
```

## Windows

Doble clic en `Surco.bat`. Necesita Python 3.9 o más reciente.

## Cómo funciona

- **Indexa una sola vez.** La primera vez lee las etiquetas de toda tu biblioteca y las guarda en una base de datos local. Después solo revisa los archivos nuevos o modificados, así que abre en segundos aunque tengas cientos de GB.
- **Solo lee.** Nunca modifica tus archivos de música.
- **Calidad original.** Cada pista se reproduce desde el archivo tal cual, sin recomprimir. La barra inferior muestra la calidad real, por ejemplo "FLAC · 24 bit · 96 kHz".
- **Formatos:** FLAC, ALAC, WAV, MP3, AAC, Ogg Vorbis y Opus. Para ALAC necesitas `ffmpeg`: Surco convierte cada pista a FLAC la primera vez que la escuchas (también sin pérdida) y la guarda en caché.
- **Ventana propia.** Si tienes Chromium, Chrome, Brave, Vivaldi o Edge, Surco abre en su propia ventana; al cerrarla, Surco se cierra. Si no, abre en tu navegador y se cierra con Ctrl+C en la terminal.
- **Teclas multimedia.** Funcionan las teclas de reproducir, pausar, siguiente y anterior, y los controles de tu escritorio.

## Opciones

| Opción | Qué hace |
| --- | --- |
| `--music RUTA` | Usa esta carpeta de música (se puede repetir). |
| `--scan-only` | Escanea la biblioteca y termina; útil para la primera indexación. |
| `--no-window` | Solo inicia el servidor en `http://127.0.0.1:8642`. |
| `--port N` | Usa otro puerto. |

## Dónde guarda sus datos

- Linux: `~/.local/share/surco/` (base de datos, caché de ALAC y la ventana)
- Windows: `%APPDATA%\Surco\`

Borrar esa carpeta reinicia Surco por completo; tu música no se toca.
