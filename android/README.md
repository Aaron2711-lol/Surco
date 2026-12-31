# Surco para Android

Cómo instalarlas y usarlas está en el [manual](../README.md#parte-10--en-el-celular-y-en-el-reloj). Esto es para quien quiera cambiarlas.

La app muestra la misma página que el escritorio (`web/index.html`) dentro de un WebView. Lo que en Android tiene que ser nativo va en Kotlin: la reproducción (Media3), la biblioteca (MediaStore) y los permisos.

## Las partes

| Carpeta | Qué es |
| --- | --- |
| `../web/` | La página, la misma del escritorio. No hay otra copia |
| `core/` | Lo que `surco.py` hace en el escritorio, en Kotlin: leer etiquetas, armar los discos, las listas, las rutas de `/api/` y la cola. No usa nada de Android |
| `app/` | La app: el WebView, la música del teléfono (MediaStore) y la reproducción (Media3) |
| `reloj/` | La app para relojes con Wear OS. Es otra: con vistas de Android, porque un reloj no tiene WebView (ver abajo) |
| `icono/` | El icono, el mismo en las dos |
| `coche/` | Un coche de mentiras para las pruebas (ver abajo). No va dentro de la app |
| `inicio/` | Una pantalla de inicio de mentiras, para probar el widget. Tampoco va dentro |

`core/` tiene que llegar a lo mismo que `surco.py`, letra por letra: de ahí salen los identificadores y las claves con que se guardan las listas y las reproducciones. Lo comprueba `tests/contrato.py`, que inventa música en todos los formatos y apunta lo que entiende `surco.py`; Gradle lo corre antes de las pruebas de Kotlin. **Si cambias cómo se leen las etiquetas o se arman los discos en `surco.py`, corre también estas pruebas.**

## Construirla

Hacen falta un JDK 17 o más nuevo, Python 3, ffmpeg y el SDK de Android.

```bash
cd android
gradle :core:test            # el núcleo; no necesita el SDK
gradle :app:assembleDebug    # app/build/outputs/apk/debug/
gradle :reloj:assembleDebug  # reloj/build/outputs/apk/debug/
```

### Publicarlas

Las dos llevan el número de versión de `surco.py` y se firman con una llave que no está en el repositorio. Android solo actualiza una app si la nueva trae la misma firma: **si esa llave se pierde, todos tendrían que desinstalar la suya y perder lo que tengan guardado.**

```bash
gradle :app:assembleRelease :reloj:assembleRelease
apksigner sign --ks llave.p12 --out Surco-android.apk app/build/outputs/apk/release/app-release-unsigned.apk
apksigner sign --ks llave.p12 --out Surco-reloj.apk reloj/build/outputs/apk/release/reloj-release-unsigned.apk
gh release upload v1.6.0 Surco-android.apk Surco-reloj.apk
```

## Cómo se hablan la página y la app

- **Los `GET`** (`/api/library`, `/api/lyrics/…`, `/cover/…`) los intercepta la app y contesta con el mismo JSON que `surco.py`.
- **Los `POST` y la música** van por mensajes con `window.SurcoNative`, que la app agrega con `WebViewCompat.addWebMessageListener`, solo para su propio origen. Los `POST` no se pueden interceptar porque un WebView no entrega el cuerpo de la petición.

La música la reproduce la app, no la página, para que siga con la pantalla apagada. Por eso **la app lleva la cola**: pasa de pista sola, y la página se pone al día cuando despierta. Los audífonos, el coche y el reloj pueden pausarla, adelantarla o poner otra cosa de la biblioteca. El orden, la repetición y la velocidad son de la página, que no se enteraría si los cambiaran.

Todos los mensajes son JSON en texto.

### De la página a la app

| Mensaje | Qué pide |
| --- | --- |
| `{op:"hola", v}` | La página arrancó. La app contesta con un `estado`; si hay una cola, la incluye en `cola` |
| `{op:"abrir", v, ids, i, luego, ctx}` | Cambia la cola por `ids` y toca `ids[i]` desde el principio |
| `{op:"cola", v, ids, i, luego, ctx}` | Cambia la cola sin interrumpir la pista que suena, que en la cola nueva es `ids[i]` |
| `{op:"play", v}`, `{op:"pausa", v}`, `{op:"ir", v, t}` | Reproducir, pausar, ir al segundo `t` |
| `{op:"post", n, path, body}` | Un `POST` de la API. La app contesta `{n, data}`, siempre: si algo falla, `data` es `{error}` |
| `{op:"permiso"}` | Pedir permiso para leer la música. Cuando el usuario decide, la app manda `biblioteca` |
| `{op:"sonido", exacta?, parejo?, mezcla?}` | Cómo quiere el sonido el usuario: la salida USB exacta, el volumen parejo, y cuántos segundos mezclar entre canciones (0: nada). Trae solo lo que cambió. La app contesta con `sonido` y `salida` |
| `{op:"dormir", v, min?, fin?}` | Temporizador: pausar en `min` minutos, o al terminar la pista (`fin`). Sin ninguno de los dos, quitarlo |
| `{op:"camino", codec?}` | Preguntar por dónde sale el sonido. Con `codec:true`, pedirle al usuario lo que falte para saber con qué comprime el Bluetooth. La app contesta con `camino` |
| `{op:"isla", on?, ajustes?}` | La canción junto a la hora: encenderla o apagarla (`on`), o abrir los ajustes de Android donde se permite lo que falte. La app contesta con `isla` |
| `{op:"salir"}` | Se tocó «atrás» y no había nada que cerrar en la página |

- `ids` es la cola en el orden en que va a sonar. `luego` dice cuántas de las que siguen a `i` son de «Reproducir después». `ctx` es de dónde salió la cola (`{album}` o `{list}`); la app solo lo usa para saber si suena un disco completo.
- La app guarda el último `abrir` o `cola` tal cual llegó. Si Android cierra la página, al volver se lo devuelve en `cola` y la página se reconstruye.
- `/api/playlists` trae además las listas `.m3u8` y `.m3u` que haya en el teléfono, con `archivo` (su nombre), `faltan` (cuántas de sus pistas no están) y un `id` negativo. No se guardan: son lo que diga el archivo en ese momento, y por eso la página no deja cambiarlas. «Editar» hace una copia propia, que tapa a la del archivo mientras se llame igual.
- El permiso de música alcanza para leer los `.m3u8` y los `.lrc` que están junto a ella. Los `.txt` no: para Android son documentos.
- La primera de `/api/playlists` es «Más escuchadas», si ya se oyó algo. Trae `auto` y su `id` es 0: no se puede editar ni se sincroniza, porque cada aparato la arma con sus cuentas.
- `/api/status` trae además `permiso`, `false` mientras la app no pueda leer la música, y `apagadas`, cuántas canciones hay en carpetas que no cuentan.
- `/api/folders` y `/api/folders/<ruta>` dicen qué carpetas con música hay dentro de una, un nivel a la vez: `[{path, name, n, on, more}]`, con `n` canciones de las que cuentan `on`, y `more` si hay más carpetas adentro. `POST /api/folders` con `{path, on}` prende o apaga una con todo lo que tiene. Se guardan solo las reglas (`Folders.kt`): una carpeta nueva hace lo mismo que la de arriba. Lo apagado no se lee, y lo que ya se sabía de ello no se olvida.
- Importar y exportar listas (`/api/playlists/import` y `/api/playlists/<id>/export`) no llevan ruta: la app abre el selector de archivos de Android. Si el usuario lo cierra sin elegir, `data` es `{cancelado:true}`.
- `/api/sync` dice cómo va el complemento de sincronizar: `{enabled, url, last, busy, error}`. Se cambia con `POST /api/sync/config` (`enabled`, o `url` y `key`) y se pide con `POST /api/sync/now`. La contraseña entra, pero nunca sale.
- `/api/listenbrainz`, igual: `{enabled, user, waiting, busy, error}`, y `POST /api/listenbrainz/config` con `enabled` o `token`. Acepta también `url`, para otro servidor que hable igual (uno propio, por ejemplo); la página no lo pregunta.
- `v` numera las órdenes. La app contesta **cada orden** con un `estado` que lleva su número, y la página ignora los estados anteriores a su última orden. Así un aviso que venía en camino no deshace lo que el usuario acaba de tocar.

### De la app a la página

| Mensaje | Qué avisa |
| --- | --- |
| `{ev:"estado", v, i, suena, t, d, cola?, duerme?}` | La foto completa: posición en `ids`, si está sonando, segundo y duración. `cola` va al saludar, y cuando escogieron otra música en el coche o con la voz: es el `abrir` que habría mandado la página. `duerme`, los segundos que le faltan al temporizador, o `"fin"`. Se manda al contestar una orden, al cambiar de pista, al pausar o reanudar, y al volver a la app. No hace falta repetirla: la página calcula el tiempo |
| `{ev:"contada", id}` | La app contó una reproducción: sonó la mitad, o 4 minutos. La página solo actualiza lo que muestra |
| `{ev:"falla", id}` | No se pudo reproducir esa pista |
| `{ev:"atras"}` | Se tocó «atrás»: la página cierra lo que esté encima o contesta `salir` |
| `{ev:"muda"}` | Android no pudo abrir la salida de audio. No es culpa de la pista: la música se pausa en vez de saltársela |
| `{ev:"apagada"}` | Android no pudo abrir la salida USB exacta, y la app la apagó |
| `{ev:"salida", on, dac, estado, bits?, hz?}` | Si al DAC USB le llega la música tal cual (ver abajo). Se manda al saludar, al conectar o quitar un DAC y cuando cambia lo que recibe. Antes de Android 14 no se manda, y la página no muestra el interruptor |
| `{ev:"camino", sys, name?, kind, hz?, codec?, codecHz?, codecBits?, ask}` | Por dónde sale el sonido: el nombre del aparato, de qué tipo es (`bt`, `usb`, `cable`, `bocina`, `hdmi`, `red` o nada), a qué frecuencia junta Android los sonidos para él y el códec Bluetooth. Lo que Android no dice no viene. `ask`: el códec se sabría si el usuario vincula sus audífonos. Se manda al saludar, cuando lo pide la página y al cambiar de aparato o de códec |
| `{ev:"isla", on, estado}` | Si el usuario encendió la canción junto a la hora, y qué falta para que se vea: `"permiso"` (el de mandar notificaciones), `"ajustes"` (Android no la deja subir) o nada (`"lista"`). Se manda al saludar, al cambiarla y al volver a la app. Antes de Android 16 no se manda, y la página no muestra el interruptor |
| `{ev:"sonido", parejo, mezcla, medidas, pistas}` | Cómo quedó el sonido, y cuántas de las pistas traen su volumen medido. Se manda al saludar, al cambiarlo y cuando cambia la biblioteca |
| `{ev:"biblioteca"}` | Empezó un escaneo o cambió la biblioteca: la página vuelve a preguntar `/api/status` |
| `{ev:"ahorro", on}` | El teléfono está ahorrando batería: el disco y las barritas se quedan quietos. Se manda al saludar, al volver a la app y cuando cambia |
| `{ev:"complementos"}` | Cambió cómo va un complemento: la página lo vuelve a preguntar |
| `{ev:"conectar", url}` | Abrieron un enlace `surco://dirección/#contraseña`. La página pone los datos en el formulario; conectarse lo decide el usuario |
| `{ev:"pantalla", pliegue, camaras}` | Por dónde se dobla el teléfono, `{eje, de, a, separa}`, y qué tapan las cámaras de afuera, `[x, y, ancho, alto]`: en píxeles de la pantalla, contados desde la esquina de la página. `null` si no hay. Se manda al saludar y cuando cambia |

## Que gaste poca batería

Con la pantalla apagada, la app solo lee y decodifica. Con ella encendida lo caro es dibujar: cada cuadro cuesta casi lo mismo, aunque solo cambie un número. Por eso:

- **El reloj se pinta una vez por segundo** (`AppPlayer.tick`) y la letra, cuando le toca a la línea que sigue. Nada sigue a la música con `requestAnimationFrame` ni con `setInterval`.
- **El disco gira a 30 pasos por segundo**, aunque la pantalla dé 120, y sin `filter` a su alrededor: una sombra hecha así se vuelve a calcular en cada paso, y una con `box-shadow`, no. Se queda quieto si la letra lo tapa y con el ahorro de batería de Android.
- **Fuera de la vista, la página es prescindible** (`setRendererPriorityPolicy`). Si falta memoria, Android la cierra antes que la música, y la app la abre otra vez cuando se vuelve a ver.

Android puede dejarle la decodificación al chip de audio («audio offload»), pero no con FLAC, y no se lleva con el volumen parejo, la mezcla ni la salida exacta. No se usa.

Para medir, `dumpsys gfxinfo <paquete>` dice cuántos cuadros van («Total frames rendered») y `/proc/<pid>/task/*/schedstat`, cuánto procesador. Un celular virtual dibuja sin tarjeta gráfica: sirve para comparar dos versiones, no para saber cuánta batería se va. Y las pruebas lo dejan sin animaciones; para medirlas, `settings put global animator_duration_scale 1`.

## Tabletas y teléfonos anchos

La página decide por el tamaño y la forma de la ventana, así que lo mismo vale para una tableta, media pantalla o un teléfono extendido.

- **De pie** (600 dp de ancho o más, y claramente más alta que ancha): los discos siguen en la repisa de abajo y el estante se recorre hacia abajo; la letra va debajo del disco, donde están las pistas.
- **Acostada**, el diseño de la computadora, con el panel a la izquierda. Si tiene poco alto (hasta 640 dp, las de 8 pulgadas), el del celular acostado.
- **Un teléfono ancho** (de 3:5 en adelante: los de 16:10, o la pantalla de afuera de los que se abren como pasaporte), igual que uno acostado, tiene poco alto: la portada se achica y los datos del disco van en un renglón, para que se alcancen a ver las pistas.

Los textos no dicen «teléfono», salvo los del coche. `tests/test_tablet_page.py` prueba la página con medidas de 8, 11 y 14 pulgadas, y `test_46` de `tests/celular.py`, la app. En un celular virtual, `adb shell "wm size 1600x2560; wm density 320"` la vuelve una de 11; `wm size reset; wm density reset` la regresa.

## Teléfonos que se doblan

Ninguna regla mira el modelo: solo el tamaño de la página, por dónde se dobla y qué tapan las cámaras.

- **La pantalla de afuera** (hasta 600×500 dp). Con algo puesto, el reproductor la ocupa completa; «Ver el estante» o «atrás» lo bajan.
- **Las cámaras en una esquina de abajo.** Si Android le deja a la app esa franja, los controles van junto a ellas (`Screen.kt`). Si pone ahí su barra, la página termina arriba.
- **A medio doblar, como laptop.** Lo que se ve queda arriba del doblez y lo que se toca, abajo.
- **Abierto, como libro.** El disco de un lado y sus pistas del otro, partidos en el doblez; con una bisagra, nada queda debajo de ella.

El tamaño lo sabe la página. El doblez y las cámaras no: la app los pregunta (`androidx.window` y `DisplayCutout`) y se los dice en `pantalla`. Al doblarlo la ventana no se rehace, y la música ni se entera.

Las dos pantallas no siempre tienen la misma densidad, y en Android 11 y 12 el WebView a veces se queda con el ancho de la anterior. Por eso, cuando la densidad cambia, la app comprueba que la página llene la ventana.

Android no abre cualquier app en la pantalla de afuera. En un Samsung hay que agregarla con Good Lock (MultiStar); en un Motorola, permitirla en los ajustes de esa pantalla.

`tests/test_fold_page.py` prueba la página con medidas de varias marcas. En un celular virtual se simula así, con `flat` o `half-opened` al final:

```bash
adb shell "settings put global display_features 'fold-[0,1260,1080,1260]-half-opened'"
```

Lo usan `test_34` y `test_35` de `tests/celular.py`; se omiten si ese Android no tiene la tabla de posturas (`config_device_state_postures`; a redroid hay que ponérsela con un paquete de recursos, `0:3`). La clase `Outside` pide un celular con la pantalla chica y las cámaras en una esquina.

## Teléfonos que ya no se actualizan

Hace falta Android 11 y el WebView de 2024 o más nuevo (123), que se actualiza en Play Store aunque el teléfono ya no reciba Android. Con uno más viejo, la app lo dice en vez de abrirse a medias. Lo que no hay en los de antes:

- Canción junto a la hora: desde Android 16.
- Salida USB exacta: desde Android 14.
- Otro idioma solo para Surco: desde Android 13.
- El Android 11 no avisa cuando llega una lista suelta. La app se entera igual, porque ahí escucha todos los archivos y no solo la música.

Cuando Android enciende, o cuando le falta memoria, su servicio de archivos se reinicia, y por unos segundos cualquier pregunta sobre la música termina en un error. La app se queda con lo que ya sabía y vuelve a preguntar cuando Android avisa (`test_41` de `tests/celular.py`). **Nada que le pregunte a MediaStore puede dejar salir ese error.**

## ALAC

Android no trae con qué leer el formato sin pérdida de Apple, así que la app lleva su propio decodificador: `Alac.kt`, en el núcleo, adaptado del que publicó Apple. Entiende 16, 20, 24 y 32 bits, y hasta ocho canales.

- Entra en cuanto el paquete sale del archivo (`Alacs.kt`): lo cambia por lo que dice, sin comprimir, y de ahí en adelante la pista es igual que un WAV. La salida exacta, el volumen parejo y la mezcla no se enteran.
- Un paquete dañado suena como silencio y la canción sigue. Si van más de diez seguidos, el archivo no sirve y la app se lo salta.
- Las muestras de prueba las hace `tests/alac.py`: casi todas con ffmpeg, al momento. Las de `tests/alac/` las hizo el codificador de Apple, porque ffmpeg no escribe ni 20 ni 32 bits. `AlacTest.kt` comprueba que salga cada muestra que entró.

Cuando el teléfono no entiende otro formato (AC-3, por ejemplo), Media3 no avisa: «toca» la pista en silencio. `PhoneEngine.onTracksChanged` se da cuenta, y la app avisa y se la salta.

## Portadas

La de un disco es la primera que traiga adentro una de sus pistas, reducida a 800 píxeles. Si ninguna la trae, la imagen de su carpeta. Con el permiso de música una app no puede abrir imágenes, pero Android sí, y la presta como miniatura de la pista (`loadThumbnail`); así no hace falta pedir otro permiso. Sus límites, comprobados:

- Solo archivos `.jpg` y `.png`.
- No busca entre lo que está suelto en Download o en Music.
- No ve la de la carpeta de arriba, si el disco está partido en «CD 1» y «CD 2».
- Si cambian la imagen por otra, sigue prestando la de antes: Android guarda la suya en `Music/.thumbnails`.

La app pregunta una vez por carpeta, después de cada escaneo y sin detener nada (`Library.look`), y `cover` ya le llega a la página sabiendo si hay. Donde no había, pregunta otra vez en una semana o con «Volver a escanear».

## En inglés

Los textos van en español en el código, y `web/en.json` trae cada uno en inglés: el mismo archivo para la página, `surco.py` y la app (`English.kt`). El idioma sale del recurso `idioma`, que solo dice `es` en `values-es`; con el teléfono en cualquier otro, todo va en inglés, también la voz del coche. Si cambia con la app abierta, la página se vuelve a cargar y la música sigue. Desde Android 13 se puede escoger solo para Surco en los ajustes del teléfono. Ese se pregunta aparte (`LocaleManager`): cuando no queda una ventana, Android lo olvida, y el coche cambiaría de idioma a media canción.

Los nombres que Surco inventa cuando faltan etiquetas («Sin título»…) son parte de los identificadores: se guardan en español y se traducen al mostrarlos. `tests/test_english.py` revisa que en `en.json` no falte ni sobre ningún texto, tampoco los de Kotlin.

## Salida USB exacta («bit-perfect»)

Android mezcla todo lo que suena y lo convierte a una sola frecuencia. Desde la versión 14 una app puede pedir que a un DAC USB le lleguen las muestras del archivo sin tocarlas, pero **cada fabricante decide si lo permite**. Por eso la app se lo pregunta al teléfono y la página dice lo que contestó, en `estado`:

| `estado` | Qué pasa |
| --- | --- |
| `sin` | La música no está saliendo por un DAC USB. `dac` es `null` |
| `no` | El teléfono no lo permite con ese DAC |
| `lista` | Se puede. `bits` y `hz` son lo máximo que recibe el DAC |
| `si` | Lo que suena llega sin conversiones, a `bits` y `hz` |
| `pista` | El DAC no recibe una pista de `bits` y `hz`: Android la convierte |
| `fallo` | Android no lo permitió esta vez, por ejemplo durante una llamada |

Android tampoco puede bajar el volumen de lo que no toca: lo lleva el DAC, y si no tiene control propio suena al máximo. Por eso está apagada de fábrica, y la app pausa la música al encenderla y al conectar un DAC con ella encendida.

Tres cosas de Android que no se ven en su documentación, y lo que hace la app (`Sound.kt`):

- Abre la salida exacta cuando la pista empieza a sonar, no cuando se crea, y tira lo que ya le hubieran escrito. Lo que se decodifica antes se guarda hasta entonces.
- Al pausar la cierra, y se pierde lo que faltaba por sonar. La app retrocede 150 ms y lo decodifica otra vez.
- Si dijo que sí y a la hora de abrirla no puede, se queda sin salida hasta que reconectan el DAC. La app la apaga y lo avisa (`apagada`).

Los primeros 20 ms después de cada play suben de a poco: lo hace Media3 para que no truene. De ahí en adelante llega cada bit; la clase `Usb` de `tests/celular.py` lo comprueba con ruido al azar contra un DAC simulado que guarda lo que recibe, y se omite si no lo hay.

## Sonido con arreglos

Lo contrario de lo exacto: encender una cosa apaga la otra (`Taste.kt`), y con los arreglos apagados la música no pasa por aquí.

- **Volumen parejo.** Usa lo que ya traen medido los archivos (ReplayGain; en Opus, también `R128_*`). La app no lo mide. Si suena un disco completo se mueve completo, y lo que era más tranquilo lo sigue siendo. A las pistas que no lo traen se les aplica lo de la mayoría, para que no suenen de golpe más fuerte. Nunca sube tanto que se corte.
- **Mezclar canciones.** Los últimos segundos de una se oyen sobre los primeros de la siguiente, y juntas suenan igual de fuerte que una sola. No se mezclan las que van seguidas en el mismo disco. Al que mira, la canción nueva le aparece cuando empieza a oírse.

`Effects.kt` va entre el decodificador y la salida de Media3; lo que calcula está en `core` (`Mixer.kt`, `Resampler.kt`) y se prueba muestra por muestra. Lo que hay que saber para tocarlo:

- Media3 no puede tener dos pistas a la vez. Por eso los últimos segundos de la que suena se guardan hasta que llega la siguiente; si no llega a tiempo, salen solos.
- A la salida se le da un solo flujo con su propio reloj, y `Marks` dice qué segundo de qué pista es lo que se oye. La clase `Arranged` de `tests/celular.py` comprueba contra el DAC simulado que la barra no mienta.
- Para que haya con qué mezclar, la app carga la canción que sigue 20 segundos antes; lo normal en Media3 es uno.

## En la pantalla de inicio

El widget enseña lo que suena y una repisa con lo último que se puso. Tocar un lomo pone ese disco o esa lista, desde el principio; si es lo que ya estaba, lo pausa o lo sigue. Funciona con la app cerrada.

- **Qué cabe** lo decide `arrange` (`core/…/Widget.kt`) con la medida que da el lanzador, de 110×40 dp en adelante: todo en un renglón, la funda arriba o la funda a un lado.
- **La repisa** (`Recent.kt`): lo nuevo entra por la izquierda, y lo que ya estaba no cambia de lugar. Si faltan, la completan los discos que se oyeron al último y los más nuevos.
- **Los dibujos** (`Brush.kt`) son imágenes, porque un widget no admite vistas ni letras propias; encima va un botón transparente por lomo. Android no acepta más de pantalla y media de imágenes por widget: si uno se pasa, se dibuja a la mitad de fino.
- **Los toques** llegan como un aviso (`Widget.kt`), y al servicio se le manda lo mismo que el botón de unos audífonos. Después de eso algo tiene que sonar, o Android cierra la app con un error: primero va la cola y luego el botón (`Front.kt`).
- **Se dibuja** cuando cambia la canción, la biblioteca, una lista o un color, y cuando Android lo pide. Nunca por tiempo, y si no hay ninguno puesto, nada.
- **En la pantalla de afuera de un Galaxy Z Flip** va el mismo, declarado aparte como lo pide Samsung (`WidgetOutside`). Se enciende en los ajustes del teléfono: Pantalla de cubierta → Widgets. Los demás lanzadores no lo enseñan.

Las pruebas son la clase `Home` de `tests/celular.py`, y piden construir aparte `gradle :inicio:assembleDebug`. `widget_muestra.webp`, lo que se ve al escogerlo, es una captura con música inventada.

## En el coche

Android Auto se conecta al servicio de la app (`MediaLibraryService`), pide los renglones uno por uno y dibuja sus propias pantallas. Lo que se enseña y lo que se entiende al pedir algo hablando está en `Rack.kt`, sin nada de Android; `Car.kt` lo traduce.

- La biblioteca y las portadas son para quien Android considera de confianza (el coche, el sistema, quien puede leer las notificaciones). Otra app solo puede ver qué suena.
- Los mensajes entre apps tienen un tope de 256 KB y Media3 corta sin avisar lo que pase de ahí. Por eso no van más de 200 renglones: los discos y artistas se parten por letra, y lo demás de 200 en 200.
- Una app que no viene de Google Play no aparece en el coche hasta permitirlo: en los ajustes de Android Auto, tocar varias veces «Versión» para activar el modo de desarrollador, y en su menú, «Fuentes desconocidas».

Android Auto es de Google y no se puede instalar en un celular virtual cualquiera. Las pruebas usan `coche/`, que se conecta y pide las cosas igual (la clase `Car` de `tests/celular.py`); hay que construirlo aparte con `gradle :coche:assembleDebug`.

## En el reloj

`reloj/` lleva listas y discos de la computadora y los toca con audífonos, sin el teléfono. No usa nada de Google Play ni necesita la app del teléfono, y tiene su propio `applicationId`: con el mismo, abrir por error en un teléfono el archivo del reloj reemplazaría su app. Lo que decide está en `core` y se prueba contra el `surco.py` de verdad; en `reloj/` queda lo que es de Android.

- **Encontrar la computadora** (`Meeting.kt`): el reloj pregunta `surco?` por UDP en el puerto 4533 a todos los de la red, y cada Surco con el «Servidor para otras apps» encendido contesta cómo se llama y en qué puerto está. Siempre es ese puerto, aunque se cambie el del servidor. Si otro día tiene otra dirección, la vuelve a buscar.
- **Conectarse sin escribir la contraseña** (`POST /enlace`): los dos acuerdan una clave (Diffie-Hellman, grupo 14 del RFC 3526) y enseñan el mismo número de cuatro cifras. Quien está en la computadora dice que sí, y la contraseña viaja cifrada con esa clave. El reloj manda primero la huella de su parte: así nadie en medio puede buscar una que dé el mismo número. Solo se puede mientras «Agregar un reloj» está abierto, cinco minutos cuando mucho, y empezar diez veces: así tampoco sirve repetir hasta atinarle.
- **Qué se baja** (`Crate.kt`, `Haul.kt`): recién conectado, «Más escuchadas», sin preguntar; lo demás lo escoge el usuario. Las canciones llegan en Opus a 160 kbps; las que ya vienen comprimidas, igual. Un archivo existe completo o no existe. En cada vuelta manda lo que se escuchó y pone al día las listas; si allá borran una, el reloj la conserva. Hay una vuelta sola al día, mientras carga.
- **El Wi-Fi** (`Radio`, en `Loader.kt`): con el teléfono cerca, el reloj lo tiene apagado y su internet le llega por Bluetooth. Hay que pedirlo, esperar y soltarlo; todo lo de la app sale por ahí mientras tanto.
- **Sin audífonos no suena por la bocina:** Media3 lo detiene y abre la pantalla del reloj para conectarlos.
- **El dibujo:** el color de un lomo quiere decir que ya está en el reloj. Cada canción es una franja, así que un disco se va pintando mientras baja y una lista se ve como una caja de discos. El tocadiscos es el disco completo, y sus surcos se pintan hacia adentro como viaja la aguja.
- `targetSdk` se queda en 35: con 36, Wear OS 6 deja la app a la vista con la pantalla atenuada, y eso gasta batería.

Se prueba con `python3 -m unittest tests.reloj` en un Android virtual con pantalla redonda. Wear OS trae piezas de Google con su propia licencia, y por eso ahí no se usa. Lo que solo se puede ver en un reloj de verdad: que el Wi-Fi se encienda al pedirlo, los audífonos, el dibujo en la carátula y cuánta batería gasta.

**Para instalarla** hace falta una computadora con [`adb`](https://developer.android.com/tools/adb), en la misma red:

1. En el reloj, Ajustes → Información del reloj → Software: toca varias veces la versión, hasta que diga que ya eres desarrollador.
2. En Ajustes → Opciones de desarrollador, enciende **Depuración por ADB** y **Depuración inalámbrica**.
3. Ahí mismo, toca **Vincular dispositivo nuevo**. En la computadora, `adb pair` con la dirección que enseñe, y escribe el número.
4. `adb connect` con la dirección que enseña la pantalla de Depuración inalámbrica (no es la misma), y `adb install Surco-reloj.apk`.
5. Apaga la depuración inalámbrica: gasta batería.

## Complementos

Vienen apagados. Los dos primeros son lo único que usa la red: la página no puede salir a ella (`blockNetworkLoads`). Todo pasa por `Web.kt`, que sin cifrar solo habla con direcciones de la casa. Las contraseñas van en `noBackupFilesDir`, que Android no copia a la nube ni a otro teléfono.

### Sincronizar con la computadora

La app se conecta al «Servidor para otras apps» de `surco.py`, el mismo de Subsonic que usan otros reproductores (`Pc.kt`). La computadora no necesita nada nuevo: sirve desde la versión 1.2.0. Lo hace al abrir la app, 10 s después de cambiar una lista y cuando se pide. Cómo se decide (`Merge.kt`, `Sync.kt`):

- **Qué canción es cuál:** por su identificador, por su clave, o por artista, título y duración. No se copia música: de lo que el teléfono no tiene se guarda la clave, y aparece cuando llegue el archivo.
- **Listas:** cada lista recuerda cuál es su pareja y cómo quedaron las dos la última vez. Así se sabe quién agregó, quitó, reacomodó o cambió el nombre, y lo de un lado pasa al otro. Si las dos cambiaron se juntan, y el orden es el del teléfono. La primera vez se emparejan por nombre y se juntan.
- **Borrar:** si la borraron en un lado y nadie la cambió en el otro, se borra; si la cambiaron, se queda. Si faltan todas a la vez, quizá es otra computadora: no se borra ninguna, salvo que las reproducciones digan que es la misma.
- **Lo que un lado no encuentra** (un disco duro sin conectar, una canción que no tiene) no cuenta como quitado.
- **Reproducciones:** cada lado suma lo que se oyó en el otro, con su hora. Se apunta antes de mandarlo, para que una respuesta perdida no cuente doble. Lo que la computadora leyó de ListenBrainz llega aparte (tabla `heard`) y no se suma: ahí también está lo que sonó en Surco, así que se enseña lo que sea más de las dos.

`SyncTest.kt` lo prueba contra el `surco.py` de verdad, con dos bibliotecas que no son iguales.

### ListenBrainz

Apunta lo que se oye en la cuenta del usuario (`Listens.kt`), con las reglas de su documentación:

- Una canción cuenta a la mitad o a los 4 minutos, lo que pase primero, con la hora en que empezó. Se cuentan los segundos que sonaron: adelantarla no es oírla. Es la misma regla con que Surco cuenta sus reproducciones, aquí, en el reloj y en la computadora.
- Sin conexión se guardan y se mandan después, hasta 100 por petición y nunca más de una petición por segundo. Si no aceptan un grupo se parte a la mitad hasta dar con la que está mal, y solo esa se descarta.
- Solo va lo que dicen las etiquetas. Lo que Surco deduce de las carpetas no se manda, y sin artista tampoco.

Las pruebas usan un servicio de mentiras que contesta lo que dice la documentación.

### Canción junto a la hora

Una «notificación en vivo», desde Android 16 (`Isle.kt`): mientras suena algo, el título va en la barra de estado. Viene apagada porque hay marcas que ya enseñan ahí la música por su cuenta.

- La notificación de los controles, que pone Media3, no puede subir: Android no acepta las de ese estilo. Esta va aparte y solo está mientras suena. Sus botones hacen lo mismo que los de unos audífonos.
- Para que Android la suba hace falta el permiso `POST_PROMOTED_NOTIFICATIONS`, un título, `setOngoing` y el extra `android.requestPromotedOngoing`. El primer Android 16 pide además que sea «de color», y los que siguen, que no lo sea: `hasPromotableCharacteristics()` dice cuál de los dos es.
- Ahí caben unas diez letras. `chip` (`core/Text.kt`) quita lo que va entre paréntesis y corta el título donde acaba una palabra.
- El usuario tiene que permitirle a Surco mandar notificaciones; los controles de siempre no lo necesitan. Si Android no la deja subir, se manda igual: se ve entre las demás, y sube en cuanto lo permitan.
- Android tira los avisos que pasan de cinco por segundo, y saltando canciones rápido se perdía el último. Por eso, segundo y medio después de cada uno se comprueba que Android tenga ese.
- Si la quitan con el dedo, no vuelve hasta que la música empiece otra vez.

El primer Android 16 no sube ninguna de fábrica; `test_47` de `tests/celular.py` lo permite por la consola y mira que quede marcada (`PROMOTED_ONGOING` en `dumpsys notification`). Cómo se ve junto a la hora depende del teléfono.

`tests/app_simulada.js` es una versión mínima de este contrato y sirve de ejemplo; `tests/test_app_page.py` lo comprueba del lado de la página.

## Licencias

Surco es MIT, pero la app incluye trabajo de otros: el decodificador ALAC de Apple y las bibliotecas de Android y de Kotlin, todos con la licencia Apache 2.0, que pide conservar sus avisos y entregar una copia. Están en `../web/licencias.txt`, y en la app se leen en Configuración → Acerca de Surco → Licencias; la del reloj las lleva dentro, junto con las de las letras. **Si agregas una biblioteca, agrégala ahí.** `Alac.kt` conserva la licencia Apache 2.0.

## Recorrido del sonido

`Way.kt` cuenta por dónde sale la música y `core/Way.kt` entiende lo que dice Android. La computadora contesta lo mismo en `/api/output`. Lo que hay que saber:

- El códec Bluetooth lo da `BluetoothA2dp.getCodecStatus`, que no está en el SDK pero Android sí deja llamar. Pide el permiso `BLUETOOTH_CONNECT` y que el usuario haya vinculado la app con esos audífonos (`CompanionDeviceManager`): sin lo segundo lanza `SecurityException`.
- Se lee del texto del objeto y no de sus números: los códecs de fabricante, como el SSC de Samsung, no están en las listas de Android, y sus 24 bits tampoco.
- La vinculación la guarda Android. Se quita al desinstalar Surco.
- De una salida USB normal o HDMI, Android no dice a qué frecuencia trabaja. La página lo dice así, en vez de suponerla.
