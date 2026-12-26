# Surco para Android

> En desarrollo. Todavía no hay una versión para descargar.

La app muestra la misma página que el escritorio (`web/index.html`) dentro de un WebView. Lo que en Android tiene que ser nativo va en Kotlin: la reproducción (Media3), la biblioteca (MediaStore) y los permisos.

## Las partes

| Carpeta | Qué es |
| --- | --- |
| `../web/` | La página, la misma del escritorio. No hay otra copia |
| `core/` | Lo que `surco.py` hace en el escritorio, en Kotlin: leer etiquetas, armar los discos, las listas, las rutas de `/api/` y la cola. No usa nada de Android |
| `app/` | La app: el WebView, la música del teléfono (MediaStore) y la reproducción (Media3) |

`core/` tiene que llegar a lo mismo que `surco.py`, letra por letra: de ahí salen los identificadores y las claves con que se guardan las listas y las reproducciones. Lo comprueba `tests/contrato.py`, que inventa música en todos los formatos y apunta lo que entiende `surco.py`; Gradle lo corre antes de las pruebas de Kotlin. **Si cambias cómo se leen las etiquetas o se arman los discos en `surco.py`, corre también estas pruebas.**

## Construirla

Hacen falta un JDK 17 o más nuevo, Python 3, ffmpeg y el SDK de Android.

```bash
cd android
gradle :core:test            # el núcleo; no necesita el SDK
gradle :app:assembleDebug    # app/build/outputs/apk/debug/
```

## Cómo se hablan la página y la app

- **Los `GET`** (`/api/library`, `/api/lyrics/…`, `/cover/…`) los intercepta la app y contesta con el mismo JSON que `surco.py`.
- **Los `POST` y la música** van por mensajes con `window.SurcoNative`, que la app agrega con `WebViewCompat.addWebMessageListener`, solo para su propio origen. Los `POST` no se pueden interceptar porque un WebView no entrega el cuerpo de la petición.

La música la reproduce la app, no la página, para que siga con la pantalla apagada. Por eso **la app lleva la cola**: pasa de pista sola, y la página se pone al día cuando despierta.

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
| `{op:"salir"}` | Se tocó «atrás» y no había nada que cerrar en la página |

- `ids` es la cola en el orden en que va a sonar. `luego` dice cuántas de las que siguen a `i` son de «Reproducir después». `ctx` es de dónde salió la cola (`{album}` o `{list}`); la app no lo interpreta.
- La app guarda el último `abrir` o `cola` tal cual llegó. Si Android cierra la página, al volver se lo devuelve en `cola` y la página se reconstruye.
- `/api/status` trae además `permiso`: `false` mientras la app no pueda leer la música.
- Importar y exportar listas (`/api/playlists/import` y `/api/playlists/<id>/export`) no llevan ruta: la app abre el selector de archivos de Android. Si el usuario lo cierra sin elegir, `data` es `{cancelado:true}`.
- `v` numera las órdenes. La app contesta **cada orden** con un `estado` que lleva su número, y la página ignora los estados anteriores a su última orden. Así un aviso que venía en camino no deshace lo que el usuario acaba de tocar.

### De la app a la página

| Mensaje | Qué avisa |
| --- | --- |
| `{ev:"estado", v, i, suena, t, d, cola?}` | La foto completa: posición en `ids`, si está sonando, segundo y duración. Se manda al contestar una orden, al cambiar de pista, al pausar o reanudar, y al volver a la app. No hace falta repetirla: la página calcula el tiempo |
| `{ev:"contada", id}` | La app contó una reproducción (a los 30 s o al final). La página solo actualiza lo que muestra |
| `{ev:"falla", id}` | No se pudo reproducir esa pista |
| `{ev:"atras"}` | Se tocó «atrás»: la página cierra lo que esté encima o contesta `salir` |
| `{ev:"biblioteca"}` | Empezó un escaneo o cambió la biblioteca: la página vuelve a preguntar `/api/status` |

`tests/app_simulada.js` es una versión mínima de este contrato y sirve de ejemplo; `tests/test_app_page.py` lo comprueba del lado de la página.
