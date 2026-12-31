# Surco

Tu música, como una caja de discos. Ves tus álbumes como lomos en un estante, sacas uno, y gira en un tocadiscos mientras suena.

![Surco reproduciendo un disco](docs/img/05-sonando.webp)

Surco es un reproductor para **la música que ya tienes en tu computadora**: archivos FLAC, MP3, M4A y otros. No es Spotify ni descarga canciones. Lee tus carpetas, arma un estante con tus discos y los reproduce tal cual, sin perder calidad. **Funciona sin internet.**

> Las imágenes de este manual usan discos inventados.
>
> *Surco also speaks English: it follows the language of your system.*

## Índice

1. [Descargar Surco](#parte-1--descargar-surco)
2. [Abrirlo por primera vez](#parte-2--abrirlo-por-primera-vez)
3. [Conocer el estante](#parte-3--conocer-el-estante)
4. [Escuchar un disco](#parte-4--escuchar-un-disco)
5. [Ver la letra](#parte-5--ver-la-letra)
6. [La pila](#parte-6--la-pila)
7. [Listas de reproducción](#parte-7--listas-de-reproducción)
8. [Configuración](#parte-8--configuración): tema claro u oscuro, carpetas de música, copia de tus listas e idioma
9. [Complementos](#parte-9--complementos): actualizaciones, revisar metadatos, servidor para otras apps, música de otro servidor, lanzamientos nuevos, letras de internet, ListenBrainz y Last.fm
10. [En el celular y en el reloj](#parte-10--en-el-celular-y-en-el-reloj): las apps para Android y Wear OS
11. [Teclas](#parte-11--teclas)
12. [Si algo sale mal](#si-algo-sale-mal)
13. [Para curiosos](#para-curiosos): cómo funciona por dentro, el código, opciones

---

## Parte 1 · Descargar Surco

Surco es **un solo archivo**. No hay que instalar nada más.

**Paso 1.** Haz clic en el enlace de tu sistema. La descarga empieza sola y siempre baja la versión más nueva.

| Tu computadora | Haz clic aquí |
| --- | --- |
| **Windows** 10 u 11 | [⬇ Surco-windows-x64.exe](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-windows-x64.exe) |
| **Mac** con chip Apple (M1, M2, M3, M4…) | [⬇ Surco-macos-arm64](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-macos-arm64) |
| **Mac** con procesador Intel | [⬇ Surco-macos-intel](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-macos-intel) |
| **Linux** (Ubuntu 22.04 o más nuevo, Fedora, Arch…) | [⬇ Surco-linux-x86_64](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-linux-x86_64) |

> ¿Tu Mac es Apple o Intel? Menú  → **Acerca de esta Mac**. Si dice «Chip Apple M…», es Apple; si dice «Procesador Intel», es Intel. Los Mac necesitan macOS 15 o más nuevo.

> ¿Tienes un celular, una tableta o un reloj con Android? Sus apps están en la [Parte 10](#parte-10--en-el-celular-y-en-el-reloj).

**Paso 2.** Sigue las instrucciones de tu sistema. Surco no está firmado (firmarlo cuesta dinero), así que la primera vez tu computadora va a desconfiar. Es normal y solo pasa una vez.

### En Windows

1. Si el navegador dice que el archivo «no se descarga con frecuencia», elige **Conservar**.
   En Edge: pasa el cursor sobre la descarga → **⋯** → **Conservar** → **Conservar de todos modos**.
2. Abre tu carpeta **Descargas** y haz doble clic en **Surco-windows-x64.exe**.
3. Si aparece una ventana azul que dice **«Windows protegió su PC»**:
   haz clic en **Más información** (el texto pequeño) → **Ejecutar de todas formas**.
4. Espera unos segundos. La primera vez tarda un poco más. Surco se abre en su propia ventana.

> **Consejo:** puedes mover el archivo `.exe` al Escritorio o a donde quieras. Tus listas y ajustes se guardan aparte y no se pierden.

### En Mac

1. Abre la app **Terminal** (búscala con ⌘ + espacio).
2. Copia y pega estas líneas, una por una, y presiona Enter después de cada una:
   ```bash
   cd ~/Downloads
   chmod +x Surco-macos-arm64
   xattr -d com.apple.quarantine Surco-macos-arm64
   ./Surco-macos-arm64
   ```
   Si tu Mac es Intel, cambia `arm64` por `intel` en las tres últimas líneas.

### En Linux

En una terminal, dentro de la carpeta donde se descargó:

```bash
chmod +x Surco-linux-x86_64
./Surco-linux-x86_64
```

### Lo que necesitas tener

- **Un navegador.** Surco se ve dentro de una ventana de navegador. Si tienes Chrome, Edge, Brave, Vivaldi, Chromium o Firefox, se abre en una ventana propia, sin barra de direcciones. Windows ya trae Edge. En Linux sin ninguno de ellos, Surco usa el motor web del sistema (WebKitGTK), si está instalado. En una Mac que solo tenga Safari, se abre en una pestaña.
- **Tu música en carpetas.** En tu disco, en un disco externo o en una nube que aparezca como carpeta (por ejemplo OneDrive).
- **ffmpeg (opcional).** Todos los formatos suenan sin él, menos ALAC (el de Apple). También sirve para mandar canciones más ligeras y portadas reducidas a [otras apps](#servidor-para-otras-apps).

---

## Parte 2 · Abrirlo por primera vez

![Pantalla de bienvenida: ¿Dónde vive tu música?](docs/img/01-inicio.webp)

**Paso 1.** Haz clic en **Elegir carpeta**. Se abre la ventana normal de tu sistema para escoger carpetas.

**Paso 2.** Elige la carpeta donde está tu música (por ejemplo **Música**) y acepta.
Si prefieres, escribe la ruta en el recuadro de abajo y haz clic en **Usar**.

**Paso 3.** Espera. La primera vez, Surco lee **todas** tus canciones, y con una biblioteca grande puede tardar unos minutos. Las siguientes veces abre en segundos, porque solo revisa lo que cambió.

---

## Parte 3 · Conocer el estante

Cada barra de color es **un disco**, visto de lado como en un estante de verdad.

![El estante con sus partes numeradas](docs/img/02-estante.webp)

| # | Qué es | Para qué sirve |
| --- | --- | --- |
| **1** | Volver a escanear | Si agregaste canciones nuevas y no aparecen, haz clic aquí. |
| **2** | Buscar | Escribe el nombre de un disco, un artista o una canción. Los acentos no importan. |
| **3** | Ordenar | Agrupa los discos por **Género**, **Artista**, **A–Z** o **Más escuchados**. |
| **4** | Vistas | **Estante** (esta), **Pila** ([Parte 6](#parte-6--la-pila)) y **Listas** ([Parte 7](#parte-7--listas-de-reproducción)). |
| **5** | Configuración | El tema, tus carpetas de música y los complementos ([Parte 8](#parte-8--configuración)). El punto rojo indica que hay una recomendación. |
| **6** | Un disco | Pasa el cursor para ver la portada; haz clic para sacarlo. |

> Los lomos se hacen **más gruesos** con más canciones y con las veces que escuchas el disco. Una canción cuenta cuando ya sonó la mitad, o 4 minutos.

---

## Parte 4 · Escuchar un disco

**Paso 1.** Pasa el cursor sobre un lomo: el disco sale un poco del estante y arriba aparece su portada.

![El cursor sobre un disco muestra su portada](docs/img/03-portada.webp)

**Paso 2.** Haz clic en el lomo. El disco sale de su funda y se pone en el tocadiscos.

![Un disco abierto, con sus botones numerados](docs/img/04-disco.webp)

| # | Botón | Qué hace |
| --- | --- | --- |
| **1** | ▶ | Reproduce el disco desde la primera canción. |
| **2** | Letra | Muestra la letra ([Parte 5](#parte-5--ver-la-letra)). |
| **3** | Reproducir después | Pone el disco en fila: suena al terminar lo que estás escuchando. |
| **4** | Agregar a lista | Guarda el disco completo en una lista de reproducción. |
| **5** | Revisar metadatos | Revisa los datos de este disco (con el [complemento](#revisar-metadatos) encendido). |
| **6** | ✕ | Regresa el disco al estante. También con la tecla **Esc**. |
| **7** | Canciones | Haz clic en una para empezar desde ahí. El **⋯** de cada una tiene más opciones, como agregarla a una lista. |

**Mientras suena, en la computadora:** la barra de avance tiene la forma de la canción, así que se ve dónde está quedita y dónde fuerte. Debajo del disco, dos agujas se mueven con el lado izquierdo y el derecho. Si no las quieres, apágalas en **Configuración → Tocadiscos**.

La primera vez, Surco lee la canción completa para sacar su forma, y la guarda. Si tu música está en la red tarda un poco más en aparecer. Lo que oyes no pasa por ahí: suena igual que siempre. Las canciones muy largas se quedan con la barra sencilla.

**Paso 3.** Mientras suena, el disco gira y abajo aparece la barra de reproducción.

![La barra de reproducción, con sus partes numeradas](docs/img/05-sonando.webp)

| # | Qué es | Qué hace |
| --- | --- | --- |
| **1** | ⏮ ⏯ ⏭ | Anterior, pausa o reproducir, y siguiente. |
| **2** | Barra de tiempo | Tiene la forma de la canción. Arrástrala para adelantar o regresar. |
| **3** | Calidad | La calidad real del archivo que suena, por ejemplo «FLAC · 24 bit · 96 kHz». Si sale por Bluetooth, dice eso. Haz clic para ver el recorrido del sonido. |
| **4** | Volumen | Arrastra para subir o bajar. |
| **5** | Letra | Abre la letra de la canción que suena. |

> Las teclas multimedia de tu teclado (▶ ⏸ ⏭ ⏮) también funcionan.

### Recorrido del sonido

La misma canción no llega igual a unos audífonos Bluetooth que a unos de cable. El recorrido dice por dónde pasa, del archivo a tus oídos, y si algo la convierte o la comprime:

- **En la computadora:** haz clic en la calidad, en la barra de reproducción.
- **En el celular:** abre el disco y toca el botón que dice por dónde sale, por ejemplo **Bluetooth**.

Surco solo dice lo que tu sistema le cuenta:

| | Aparato y tipo de salida | Frecuencia | Códec Bluetooth |
| --- | --- | --- | --- |
| **Linux** | Sí | Sí | Sí |
| **Windows** | Sí | Sí | No |
| **Mac** | Sí | Sí | No |
| **Android** | Sí | Según la salida | Sí, desde Android 12 |

En Android, para ver el códec toca **Ver el códec**: Android pide permiso y vincula Surco con tus audífonos. Se hace una vez.

---

## Parte 5 · Ver la letra

Haz clic en **Letra**. Si la letra está **sincronizada**, la línea que se está cantando se resalta y el panel la sigue sola. Haz clic en cualquier línea para saltar a ese momento de la canción.

![El panel de letra siguiendo la canción](docs/img/06-letra.webp)

**¿De dónde saca Surco las letras?** De tu computadora:

- De un archivo `.lrc` o `.txt` con **el mismo nombre** que la canción, en la misma carpeta.
  Ejemplo: `03 - Canción.lrc` junto a `03 - Canción.flac`.
- De la letra guardada **dentro** del archivo de audio, si la trae.

Si una canción no tiene letra, el complemento [Letras de internet](#letras-de-internet) puede buscarla.

---

## Parte 6 · La pila

La vista **Pila** muestra los mismos discos acostados, uno sobre otro, con su nombre a la vista. Es más fácil de leer cuando tienes muchos discos.

![La vista Pila](docs/img/07-pila.webp)

---

## Parte 7 · Listas de reproducción

En la vista **Listas**, cada lista es una caja con las portadas de sus canciones asomándose.

![La vista Listas, con sus partes numeradas](docs/img/08-listas.webp)

| # | Qué es | Qué hace |
| --- | --- | --- |
| **1** | + Nueva lista | Crea una lista vacía. |
| **2** | Una lista | Haz clic para abrirla. Dentro puedes reproducirla, ponerla en aleatorio, renombrarla, exportarla o borrarla. |
| **3** | Importar | Escribe la ruta de un archivo `.m3u` o `.m3u8` y Surco lo convierte en lista. |

**Para agregar canciones a una lista:**

1. Abre un disco.
2. Para el disco completo, usa **Agregar a lista**. Para una sola canción, usa su **⋯** → **Agregar a lista…**
3. Elige la lista, o crea una nueva desde ahí.

**Para ordenar una lista:** arrastra una canción a su nuevo lugar. Con el teclado: **Tab** hasta su asa (⠿) y muévela con **↑ ↓**. La **✕** la quita de la lista.

**Más escuchadas** se arma sola: son las 30 canciones que más has oído, de la primera a la última. Aparece antes que tus listas en cuanto Surco cuenta la primera.

### Sugerencias para completar una lista

Las listas con 10 canciones o más reciben **sugerencias**: canciones de tu biblioteca que van con ellas y que no están en ninguna otra lista. Debajo de cada caja dice cuántas hay; ábrela para verlas.

| Botón | Qué hace |
| --- | --- |
| La portada | La reproduce, para que decidas. |
| **✓** | La agrega, lejos de otras del mismo artista y sin mover el orden de las demás. |
| **✕** | No la vuelve a sugerir. |
| **Agregar las 15** · **Ver otras** | Para ir más rápido. |
| **Deshacer** | Regresa lo último que hiciste. |

Surco aprende de lo que ya pusiste en cada lista: artistas, géneros y décadas. Todo se calcula en tu computadora. Si tienes varias canciones de un artista que no está en ninguna lista, te **pregunta una vez** a cuál va, y lo recuerda.

No reciben sugerencias los favoritos, las listas de casi puro un artista ni las que repiten lo que ya está en otras. En el celular no se ven las sugerencias, pero las canciones que agregues llegan al sincronizar.

> Tus listas **no se rompen** si mueves o renombras tus archivos: Surco recuerda cada canción por su artista, disco y título.
>
> ¿Usas un reproductor portátil? Surco puede guardar una [copia de tus listas](#copia-de-tus-listas) para pasarlas.

---

## Parte 8 · Configuración

Haz clic en **Configuración**, arriba a la derecha. Para volver a tus discos, haz clic otra vez o presiona **Esc**.

![La Configuración, con sus partes numeradas](docs/img/09-configuracion.webp)

| # | Qué es | Para qué sirve |
| --- | --- | --- |
| **1** | Tema | Claro, oscuro, o el mismo de tu sistema. |
| **2** | Tocadiscos | Las agujas de volumen, por si no las quieres. |
| **3** | Carpetas de música | Dónde busca Surco tus canciones. |
| **4** | Copia de tus listas | Para llevarlas a otro reproductor. |
| **5** | Acerca de Surco | Qué versión tienes y **Qué cambió** en cada una. |
| **6** | Complementos | Funciones extra que vienen apagadas ([Parte 9](#parte-9--complementos)). |

### Tema

**Auto** es como viene: Surco se pone oscuro cuando tu sistema está oscuro. Si prefieres que siempre se vea igual, elige **Claro** u **Oscuro**.

![El estante con el tema oscuro](docs/img/10-oscuro.webp)

### Carpetas de música

- **Agregar carpeta** abre la ventana de tu sistema para elegir otra carpeta. Puedes tener varias.
- La **✕** junto a una carpeta la quita de Surco. Tus archivos **no se borran**.
- También puedes escribir la ruta y hacer clic en **Agregar**.

### Copia de tus listas

Haz clic en **Elegir carpeta**. Surco guarda ahí una copia `.m3u8` de cada lista y la mantiene al día. Sirve para pasar tus listas a un reproductor portátil.

### Idioma

Surco usa el idioma de tu sistema: se ve en español si tu computadora está en español, y en inglés si está en cualquier otro. No hay nada que elegir. Si cambias el idioma de tu sistema, cierra Surco y vuelve a abrirlo.

---

## Parte 9 · Complementos

Los complementos son funciones extra. **Todos vienen apagados** y ninguno usa internet mientras siga así. Están en **Configuración**, a la derecha: enciende los que quieras con su interruptor.

### Actualizaciones

*Recomendado.* Con este complemento, Surco se actualiza solo y no tienes que volver a descargarlo.

**Paso 1.** Enciende **Actualizaciones**. Surco revisa si hay una versión nueva al abrirse y luego cada 12 horas.

![El complemento de actualizaciones encendido](docs/img/11-actualizaciones.webp)

- **Instalar sin preguntar:** si lo marcas, Surco descarga e instala solo la versión nueva, cuando no esté sonando nada. Nunca te corta una canción.
- **Revisar ahora:** revisa en ese momento.

**Paso 2.** Cuando haya una versión nueva, aparece este aviso abajo a la derecha:

![Aviso de versión nueva](docs/img/12-aviso.webp)

**Paso 3.** Si quieres, haz clic en **Ver novedades** para leer qué cambió:

![El aviso mostrando las novedades](docs/img/13-novedades.webp)

**Paso 4.** Haz clic en **Actualizar**. Surco descarga la versión nueva, revisa que llegó completa y sin alteraciones, se cierra y se vuelve a abrir solo. Tarda unos segundos.

> **¿Qué envía?** Nada tuyo. Solo pregunta a GitHub cuál es la última versión.
> **¿Y si algo falla?** Si la descarga llega dañada o incompleta, Surco no instala nada y sigues con tu versión.

### Revisar metadatos

Los **metadatos** son los datos guardados dentro de cada archivo: título, artista, disco, número de canción. A veces vienen mal: «01 - Canción [Explicit]», canciones sin número, un artista escrito de dos formas… Este complemento los encuentra y te propone cómo arreglarlos.

**Paso 1.** Enciende **Revisar metadatos** en Configuración. Aparece una vista nueva, **Metadatos**, con los discos que tienen algo que revisar.

![La vista Metadatos](docs/img/14-metadatos.webp)

**Paso 2.** Haz clic en un disco para ver qué propone Surco.

![Las correcciones propuestas para un disco](docs/img/15-metadatos-disco.webp)

| # | Qué es | Qué hace |
| --- | --- | --- |
| **1** | Casillas | Cada cambio tiene la suya. Desmarca los que no quieras. |
| **2** | Ahora → Propuesto | A la izquierda lo que hay ahora (tachado), a la derecha cómo quedaría. |
| **3** | Aplicar seleccionados | Guarda los cambios marcados en tus archivos. |
| **4** | Ignorar este disco | Lo quita de la revisión si está bien así. |

**Paso 3.** Haz clic en **Aplicar seleccionados**. Si te arrepientes, usa **Deshacer**:

![Cambios aplicados, con el botón Deshacer](docs/img/16-metadatos-listo.webp)

> **Nada cambia hasta que aplicas.** Surco solo toca los datos y nunca el sonido: antes de guardar comprueba que el audio quedó idéntico. Puedes deshacer cada cambio durante 30 días desde **Cambios recientes**.

**Qué revisa** (sin usar internet):

- canciones sin título, sin número o sin artista, y discos sin nombre;
- títulos con el número al principio («01 - Canción») o con «[Explicit]» o «Bonus Track»;
- canciones del mismo disco con distinto artista del álbum o distinto año;
- números repetidos y discos sin portada (de estos solo avisa).

**Herramientas**, al final de la vista:

- **Buscar duplicados** encuentra archivos idénticos. Solo te dice dónde están; Surco nunca borra tu música.
- **Exportar revisión a CSV** guarda la lista de lo que falta corregir para abrirla en una hoja de cálculo.

**Comparar con MusicBrainz** (opcional, usa internet): busca tu disco en [MusicBrainz](https://musicbrainz.org), una enciclopedia libre de música, y te propone sus datos. Esas propuestas vienen **desmarcadas**: tú decides. Solo envía el nombre del artista y del disco.

<details>
<summary>Detalles técnicos de este complemento</summary>

- **Formatos:** FLAC, MP3, M4A (AAC y ALAC), Ogg Vorbis, Opus y WAV.
- En WAV escribe dos bloques de etiquetas (`INFO` e `id3`). Los programas que solo leen `INFO` no verán el artista del álbum ni el número de disco, porque ese bloque no los tiene.
- Cada cambio se escribe primero en una copia. Surco comprueba que el audio quedó idéntico byte por byte y que las etiquetas se leen como pediste; solo entonces reemplaza el archivo.
- Conserva las etiquetas que no toca: ReplayGain, portadas, letras, identificadores de MusicBrainz…
- Si una canción tiene varios valores en un mismo campo (por ejemplo, dos artistas guardados por separado), Surco no cambia ese campo, para no perder ninguno.
- Deshacer no pisa una canción que hayas cambiado después con otro programa.

</details>

### Servidor para otras apps

Escucha tu biblioteca desde el celular, una tableta u otra computadora **de tu misma red**, con cualquier app compatible con **Subsonic** (por ejemplo Tempo o Symfonium en Android, Amperfy en iPhone o Feishin en la computadora). También es lo que usan las [apps de Surco](#parte-10--en-el-celular-y-en-el-reloj) para conectarse con tu computadora.

**Paso 1.** Enciende **Servidor para otras apps** en Configuración. Aparecen la dirección, el usuario y la contraseña.

**Paso 2.** Escanea el **código QR** con la cámara del celular. Se abre una página con esos tres datos y un botón para copiar cada uno.

**Paso 3.** En tu app, agrega un servidor **Subsonic** o **Navidrome** y pégalos. Si tu app es la de Surco, toca **Abrir en la app de Surco**: los pone sola.

- Funciona **mientras Surco esté abierto**. Para dejarlo siempre disponible, corre `surco --no-window`.
- Se envía el archivo original, sin bajar la calidad. Para gastar menos datos, pon un límite de calidad en tu app (por ejemplo, Opus o MP3 a 128 kbps): Surco convierte la canción y guarda la versión ligera, hasta 2 GB. Esto necesita ffmpeg.
- Lo que escuchas en el celular cuenta en tus reproducciones. También puedes ver las letras y **crear, editar y borrar tus listas**.
- Las canciones que marcas con estrella o corazón se guardan en la lista **Favoritos**, que también ves en Surco. En la computadora, usa el menú **⋯** de una pista.
- Las apps no pueden cambiar ni borrar tus **archivos de música**. **Cambiar contraseña** desconecta todas las apps.
- **Agregar un reloj** conecta la [app para relojes](#en-el-reloj-wear-os) sin escribir la contraseña.
- Si no conecta, revisa que los dos aparatos estén en la misma red y que el firewall de la computadora permita el puerto 4533 (TCP, y también UDP para que el reloj la encuentre).

> **Solo para tu casa.** La conexión no va cifrada: no abras ese puerto en tu módem. Para escuchar fuera de casa usa una red privada como Tailscale.

### Música de otro servidor

¿Ya tienes tu música en **Navidrome** u otro servidor compatible con **Subsonic**? Sus discos salen en tu estante, junto a los de tus carpetas. También sirve para oír la música de otro Surco que tenga encendido **Servidor para otras apps**.

1. Enciende **Música de otro servidor** en Configuración.
2. Escribe la dirección (por ejemplo `http://192.168.1.20:4533`), tu usuario y tu contraseña, y haz clic en **Conectar**.

- La música no se descarga: suena desde el servidor, con la calidad original. Solo los archivos ALAC se bajan para convertirlos, y para eso hace falta ffmpeg.
- Si un disco está completo en tus carpetas y también en el servidor, sale una vez: el de tus carpetas.
- Tus listas pueden mezclar canciones de los dos lados. Las reproducciones se cuentan en Surco; al servidor no se le avisa.
- Surco no cambia nada en el servidor. Las etiquetas de esos discos se corrigen allá.
- Para que aparezca lo que agregues al servidor, haz clic en **Buscar música nueva**; también se revisa cada vez que abres Surco.

> Tu contraseña se guarda en la configuración de Surco, en un archivo que solo tu usuario puede leer. Si el servidor está fuera de tu casa, usa una dirección `https://` o una red privada como Tailscale.

### Lanzamientos nuevos

Te avisa cuando los artistas que sigues sacan un álbum, EP o sencillo.

1. Enciéndelo en Configuración.
2. Elige qué artistas seguir. Te sugiere los que más escuchas, o escribe cualquier nombre.
3. Cada 6 horas, Surco revisa en MusicBrainz y Deezer. Lo nuevo aparece en una vista **Novedades** y te marca lo que ya tienes.

> Solo envía los nombres de los artistas que elegiste. No descarga música. **Borrar datos del complemento** lo apaga y olvida todo.

### Letras de internet

Cuando una canción no trae letra, la busca en [LRCLIB](https://lrclib.net), un catálogo libre de letras, muchas de ellas sincronizadas.

- Solo envía el artista, el título, el disco y la duración de la canción.
- **Guardar en el archivo:** guarda la letra para tenerla sin internet. En FLAC la mete dentro del archivo sin tocar el sonido; en los demás formatos crea un `.lrc` o `.txt` junto a la canción.
- **Buscar y guardar las que faltan en este disco** lo hace con todo el disco de una vez.

### ListenBrainz

Guarda tu historial en [ListenBrainz](https://listenbrainz.org), un servicio libre y gratuito parecido a Last.fm. Necesitas una cuenta ahí.

**Paso 1.** Enciende **ListenBrainz** en Configuración.

**Paso 2.** Haz clic en **Copia tu token de la página de ListenBrainz**. Se abre en tu navegador; copia el texto que dice «User token».

**Paso 3.** Pégalo en Surco y haz clic en **Conectar**.

- Surco también lee de ahí lo que oíste en otras apps y lo cuenta en tus reproducciones: así, **Más escuchadas** toma en cuenta todo lo que oyes. Si dos programas apuntaron lo mismo, cuenta una sola vez.
- Sin internet, lo que oyes se guarda y se manda después.

> **¿Qué envía?** El artista, el título, el disco, el número y la duración de cada canción que oyes, y a qué hora. Tu historial de ListenBrainz **es público**.

### Last.fm

Apunta lo que oyes en tu cuenta de [Last.fm](https://www.last.fm). Se conecta desde la computadora; lo que oyes en el celular se apunta cuando se sincroniza.

Necesitas una **clave (API key)**. Desde el 1 de diciembre de 2026, Last.fm [pide una cuenta Pro para crear una nueva](https://support.last.fm/t/121188). Las que ya existían siguen apuntando sin Pro.

**Paso 1.** Enciende **Last.fm** en Configuración y pega tu clave y tu secreto.

**Paso 2.** Haz clic en **Conectar**. Se abre la página de Last.fm: dale permiso a Surco.

**Paso 3.** Regresa a Surco y haz clic en **Ya le di permiso**.

- Las canciones de 30 segundos o menos no se apuntan.
- Sin internet, lo que oyes se guarda y se manda después.
- Surco no lee tu historial de Last.fm, porque eso también pide una cuenta Pro.

> **¿Qué envía?** El artista, el título, el disco, el número y la duración de cada canción que oyes, y a qué hora.

---

## Parte 10 · En el celular y en el reloj

### En el celular o la tableta (Android)

Es el mismo estante, con **la música que tienes en tu teléfono**. No necesita computadora ni internet. Funciona con Android 11 o más nuevo, también en tabletas y teléfonos que se doblan.

![La app en el teléfono: tus discos, uno sonando y el widget](docs/img/17-android.webp)

**Paso 1.** Desde tu celular, descarga **[⬇ Surco-android.apk](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-android.apk)** y ábrelo.

**Paso 2.** La primera vez, Android te pide permiso para instalar apps desde tu navegador, porque Surco no viene de Play Store. Acéptalo y toca **Instalar**.

**Paso 3.** Abre Surco y dale permiso para leer tu música.

**Lo que tiene de más:**

- **Widget:** lo que suena y una repisa con tus últimos discos y listas. Mantén presionada la pantalla de inicio → **Widgets** → **Surco**.
- **Android Auto:** tus listas, discos, artistas y géneros en la pantalla del coche. En los ajustes de Android Auto, toca varias veces la versión para activar el modo de desarrollador y, en su menú, enciende **Fuentes desconocidas**.
- **Temporizador** para dormir, **volumen parejo** entre canciones y **mezcla** de una con otra.
- **USB bit-perfect:** con un DAC USB, la música le llega tal cual está en el archivo. Necesita Android 14, y que el fabricante de tu teléfono lo permita.

**Para que quede igual que tu computadora:** enciende el [Servidor para otras apps](#servidor-para-otras-apps) en la computadora, escanea su código QR con el celular y toca **Abrir en la app de Surco** → **Conectar**. Desde entonces, cada vez que abras la app en tu casa se pasan solos tus listas, tus favoritos y tus reproducciones. Las canciones no se copian.

> Para actualizarla, descarga la versión nueva y ábrela: se instala encima y no pierdes nada.

### En el reloj (Wear OS)

Lleva tu música en el reloj y óyela con audífonos, **sin el teléfono**. Las canciones salen del Surco de tu computadora, por Wi-Fi. Necesita Wear OS 3 o más nuevo, como el de los Galaxy Watch4 y posteriores.

![La app en el reloj: la música que llevas, un disco sonando y el número para conectarlo](docs/img/18-reloj.webp)

**Paso 1.** Instálala. Los relojes no abren archivos descargados, así que se hace desde una computadora con `adb`: los pasos están [aquí](android/README.md#en-el-reloj). El archivo es **[⬇ Surco-reloj.apk](https://github.com/Aaron2711-lol/Surco/releases/latest/download/Surco-reloj.apk)**; en un celular no sirve.

**Paso 2.** En tu computadora, enciende **Servidor para otras apps** y haz clic en **Agregar un reloj**.

**Paso 3.** En el reloj, abre Surco y toca **Conectar mi computadora**. Los dos enseñan el mismo número: di que sí en la computadora.

El reloj se lleva solo tus **Más escuchadas** y las pone al día una vez al día, mientras carga. Desde **Agregar música** puedes bajar también cualquier lista o disco.

---

## Parte 11 · Teclas

| Tecla | Qué hace |
| --- | --- |
| **Espacio** | Pausa o continúa. |
| **Esc** | Regresa el disco al estante y cierra ventanas. |
| **Tab** | Recorre los botones sin mouse. |
| **▶ ⏸ ⏭ ⏮** del teclado | Funcionan aunque Surco no esté al frente. |

---

## Si algo sale mal

**Hice doble clic y no pasa nada (Windows).**
Espera 10 segundos: la primera vez tarda. Si aun así no aparece nada, abre la carpeta `%APPDATA%\Surco`. Para llegar, pega eso en la barra de direcciones del Explorador de archivos. Ahí hay un archivo **surco.log** con el error: mándaselo a quien te pasó Surco.

**Windows dice que el archivo es peligroso.**
Es porque Surco no está firmado. Sigue los pasos de [En Windows](#en-windows): **Más información** → **Ejecutar de todas formas**.

**Mi Mac dice que no puede abrirlo.**
Repite el paso 2 de [En Mac](#en-mac): la línea `xattr` quita ese bloqueo.

**Agregué canciones y no aparecen.**
Haz clic en **Volver a escanear**.

**Un disco sale partido en dos, o con el artista mal escrito.**
Casi siempre son los metadatos. Enciende [Revisar metadatos](#revisar-metadatos).

**Un archivo ALAC no suena.**
Instala [ffmpeg](https://ffmpeg.org/download.html) y vuelve a abrir Surco.

**Quiero empezar de cero.**
Cierra Surco y borra su carpeta de datos (ver [Dónde guarda sus datos](#dónde-guarda-sus-datos)). Tu música **no se toca**, pero sí se pierden tus listas.

---

## Para curiosos

<details>
<summary><b>Cómo funciona por dentro</b></summary>

- **Lee una sola vez.** La primera vez lee las etiquetas de toda tu biblioteca y las guarda en una base de datos local. Después solo revisa los archivos nuevos o modificados, así que abre en segundos aunque tengas cientos de GB.
- **Solo lee.** Nunca modifica tus archivos, salvo que tú lo apruebes en un complemento: «Guardar en el archivo» en el de letras, o «Aplicar seleccionados» en el de metadatos. Aun así, solo toca las etiquetas y nunca el audio.
- **Sin internet.** Mientras no actives ningún complemento, Surco no se conecta a ningún servicio: las letras, las portadas y hasta las tipografías salen de tu computadora. La ventana solo puede hablar con Surco (`127.0.0.1`), y Chromium se abre con su tráfico de fondo desactivado. Si tu música está en una nube montada como carpeta, ese programa sí usará la red para leer los archivos.
- **Calidad original.** Cada canción suena desde el archivo tal cual, sin recomprimir.
- **Formatos:** FLAC, ALAC, WAV, MP3, AAC, Ogg Vorbis y Opus. Para ALAC, Surco usa `ffmpeg` y convierte cada canción a FLAC (también sin pérdida) la primera vez que la escuchas; la guarda para la próxima.
- **Ventana propia.** Surco sigue abierto mientras haya alguna ventana suya, y se cierra solo unos segundos después de cerrar la última.
- **Letras dentro del archivo:** ID3 `SYLT` (sincronizada) y `USLT` en MP3; `LYRICS`/`UNSYNCEDLYRICS` en FLAC, Ogg y Opus; `©lyr` en M4A. Una letra incrustada en formato LRC también se sincroniza.
- **Mover la música no rompe nada.** Cada canción y cada disco tienen un identificador que sale de sus etiquetas (artista del disco, disco, número y título), no de dónde está el archivo. Puedes mover o renombrar archivos y carpetas, o mudar la biblioteca entera a otro disco o a un servidor, y solo cambias la carpeta en **Configuración**. Si cambias las etiquetas de una canción, su identificador también cambia; tus listas y conteos no se pierden, porque se guardan aparte.
- **Listas:** se guardan por artista, disco y título, no por ruta. Al importar un `.m3u8`, Surco busca cada canción primero por su ruta y luego por artista y título, y al final te dice cuáles no encontró. Si en la carpeta de copias ya tenías una lista con el mismo nombre, la guarda como `.m3u8.antes-de-surco` antes de escribir la suya.

</details>

<details>
<summary><b>Por qué está hecho así</b></summary>

- **La ventana es de tu navegador, no de Electron.** Electron mete un Chromium completo en cada app, y la mayoría pasa de [100 MB](https://www.electronjs.org/docs/latest/why-electron). Surco pesa entre 10 y 24 MB porque usa el navegador que ya tienes, que además recibe sus parches de seguridad por su cuenta. **Lo que se pierde:** si no hay ninguno de los compatibles (una Mac con solo Safari, por ejemplo), se abre en una pestaña.
- **Una página para todo.** La computadora y el celular muestran la misma, así que un arreglo llega a los dos. El reloj tiene su propia pantalla, porque ahí no se pueden mostrar páginas.
- **Python, sin paquetes externos.** Hay menos que actualizar y menos que se rompa con los años. A cambio, cosas como leer las etiquetas de cada formato están escritas aquí.
- **SQLite para guardar tus datos.** Es un solo archivo en tu computadora: no hay que instalar ni configurar un servidor de base de datos.
- **Los formatos los abre el navegador, y ffmpeg es opcional.** Así la canción llega tal cual está en el archivo, y solo hay que instalar ffmpeg si tienes ALAC o quieres mandar versiones ligeras a otras apps.
- **Subsonic, y no un protocolo propio.** Es el que ya entienden muchas apps de música y servidores como Navidrome.
- **Todo lo que usa internet viene apagado.** Nada sale de tu computadora hasta que enciendas un complemento.

</details>

<details>
<summary><b>Usar el código en vez del ejecutable</b></summary>

Necesita **Python 3.9 o más nuevo**; no usa paquetes externos.

**Windows:**

1. Instala Python desde [python.org](https://www.python.org/downloads/) con las opciones que trae.
2. En esta página: **Code → Download ZIP**.
3. Clic derecho en el ZIP → **Extraer todo…** No lo abras desde dentro del ZIP.
4. En la carpeta extraída, doble clic en `Surco.bat`. Si no encuentra Python, te lo dice y te ofrece bajar el ejecutable.

**Mac:** `python3 surco.py` en la Terminal, dentro de la carpeta del proyecto.

**Linux:** `./install.sh`. Después ábrelo desde tu lanzador de apps (**Surco**) o escribe `surco`.

El complemento de actualizaciones también funciona así: baja el código nuevo y lo reemplaza. Si la carpeta es un repositorio de git, solo avisa, y actualizas con `git pull`.

</details>

<details>
<summary><b>Opciones de la línea de comandos</b></summary>

| Opción | Qué hace |
| --- | --- |
| `--music RUTA` | Usa esta carpeta de música (se puede repetir). |
| `--scan-only` | Escanea la biblioteca y termina; útil para la primera lectura. |
| `--no-window` | Solo inicia el servidor en `http://127.0.0.1:8642`. |
| `--port N` | Usa otro puerto. |

</details>

### Dónde guarda sus datos

Tu base de datos con listas y ajustes, la caché de ALAC, las listas exportadas y el registro de errores (`surco.log`) están en:

- **Windows:** `%APPDATA%\Surco\`
- **Mac:** `~/Library/Application Support/Surco/`
- **Linux:** `~/.local/share/surco/`

Borrar esa carpeta reinicia Surco por completo. Tu música no se toca.

Cuando una versión nueva de Surco cambia la forma de la base de datos, primero guarda una copia de la anterior en esa misma carpeta, como `library-respaldo-v0.db`. Si algo saliera mal, cierra Surco, borra `library.db` (y `library.db-wal` y `library.db-shm`, si están) y renombra esa copia a `library.db`. Cuando todo funcione bien, puedes borrarla.

<details>
<summary><b>Para quien publica versiones nuevas</b></summary>

1. Cambia `VERSION` en `surco.py`.
2. Sube una etiqueta con el mismo número: `git tag v1.7.0 && git push origin v1.7.0`.
3. El flujo **Ejecutables** corre las pruebas (`python -m unittest discover -s tests`, necesita ffmpeg), comprueba que la etiqueta coincida con `VERSION`, arma los cuatro ejecutables y `Surco-codigo.zip`, y los publica en Releases. De ahí los toma el complemento de actualizaciones.
4. Arma, firma y agrega las dos apps de Android a esa misma versión ([cómo](android/README.md#publicarlas)): sin ellas, sus enlaces de este manual no bajan nada.

</details>

## Licencia

Surco se distribuye bajo la [licencia MIT](LICENSE): puedes usarlo, copiarlo, modificarlo y compartirlo, también con fines comerciales, siempre que conserves el aviso de copyright. Se ofrece tal cual, sin garantía.

Las tipografías incluidas en `web/fonts/` (Archivo y Courier Prime) tienen su propia licencia, la SIL Open Font License (`OFL-Archivo.txt`, `OFL-CourierPrime.txt`). La app de Android, en `android/`, incluye además código con licencia Apache 2.0: sus avisos están en `web/licencias.txt`.
