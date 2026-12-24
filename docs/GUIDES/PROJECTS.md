# Clientes, proyectos y vuelos

Todo lo que se mide vive en `clients/`, ignorado por Git: contiene videos y datos del cliente. Para guardarlo en otro disco, define `CARCOUNTER_CLIENTS_DIR`.

- **Cliente**: quien encarga los estudios; `demos` agrupa videos de prueba ajenos a clientes.
- **Proyecto**: un sitio medido, de tipo `roundabout` (glorieta) o `street` (calle o intersección). Guarda sus perfiles de zonas e informes.
- **Vuelo**: una captura de video del sitio (fecha, altura, encuadre). Guarda videos, cachés de detección, corridas y revisiones.

```
clients/<cliente>/
  client.json
  projects/<proyecto>/
    project.json            nombre, tipo, ubicación, perfiles y perfil activo
    profiles/               zonas y accesos; copias versionadas, nunca se reemplazan
    reports/                entregables del estudio
    flights/<vuelo>/
      flight.json           fecha, notas, videos, video principal y perfil del vuelo
      videos/               enlaces a los originales o el archivo local trasladado
      cache/                cachés de detecciones (.sqlite) para replay
      runs/<AAAAMMDD-HHMMSS>[-etiqueta]/   una carpeta por ejecución, con run.json
      reviews/              anotaciones, evaluaciones y reportes de review
```

## Datos locales

El inventario real (clientes, sitios y vuelos) no se documenta aquí porque el repositorio es público: `env/bin/python scripts/project.py list` lo muestra.

`assets/` conserva solo `mask.png` y enlaces de compatibilidad para el Makefile, los valores por defecto y los paquetes congelados (`glorieta_normal.mp4`, `glorieta_test1min.mp4`, `glorieta_fast.MP4`). Un video nuevo entra a su vuelo, no a `assets/`.

`output/` guarda solo la evidencia congelada anterior a esta estructura; sus manifiestos citan esas rutas, por eso se enlaza desde `reviews/` y no se mueve.

## Procesar un video con `make`

`make flights` lista los vuelos. Cada paso usa `FLIGHT=<cliente>/<proyecto>/<vuelo>`:

| Paso | Comando | Se repite si |
|---|---|---|
| 0. Revisión | `make check-take FLIGHT=...` | llega un video nuevo |
| 1. Barrido | `make sweep FLIGHT=...` | cambian el video, el modelo, la resolución o el área |
| 2. Calles | `make mark FLIGHT=...` | cambia una entrada o salida |
| 3. Análisis | `make analyze FLIGHT=...` | cambian las calles |
| 4. Paquete | `make package FLIGHT=... ACCESS=Norte CACHE=completo NAME=conteo-norte` | se cuenta otra entrada |
| 5. Conteo humano | `make count FLIGHT=... REVIEW=conteo-norte` | se hace otra pasada (`PASS=2`) |
| 6. Comparación | `make compare FLIGHT=... REVIEW=conteo-norte` | se corrige la pasada |

El barrido solo busca vehículos: no necesita calles marcadas. Se pausa con Ctrl+C y el mismo comando continúa. Sin perfil en el vuelo usa `carcounter/aerial.json` (modelo entrenado con tomas de dron) y cubre todo el cuadro; con perfil usa su `inference_roi`, y una calle fuera de esa área no tiene detecciones. `START=10800` empieza en ese cuadro y `ARGS="--max-frames 300"` hace una prueba corta. La caché guarda en qué equipo se grabó.

Un valor con espacios va entre comillas: `ACCESS="Derecha superior"`.

Antes de un PR: `make check`.

### Líneas que siguen a la cámara

`make analyze` mueve calles y áreas con la cámara: compara cada cuadro con el que se usó para marcar (`street_marks.frame`) y ajusta una homografía. `ARGS="--fixed-lines"` las deja fijas. En `main.py` es `--follow-camera`, apagado por defecto.

- **Coordenadas:** las cajas y `observaciones.csv` quedan en el cuadro del video. La posición de los eventos de conteo queda en el encuadre marcado.
- **Cambio de encuadre:** si pasa un segundo sin poder relacionar los cuadros, la corrida se detiene; hay que barrer y marcar cada encuadre por separado.
- **Resultado:** `results.json` guarda en `run.camera_path` el movimiento máximo y los cuadros sin estimación.
- **Límites:** un puente alto y la calle de abajo no se mueven igual en la imagen. Los paquetes, el conteo humano y la recuperación de identidad todavía usan líneas fijas.

### Revisar una toma

`make check-take` tarda menos de un minuto: mide la cámara en varios momentos y detecta vehículos en 6 cuadros. Deja `revision-toma.json` y `revision-toma.jpg` en el vuelo y responde **bien**, **con reservas** o **no alcanza** por tema.

- **Cámara:** movimiento en 30 s y contra el inicio, y hasta cuándo dura el encuadre inicial. Más de 5 px ya cambió conteos en el piloto.
- **Tamaño:** raíz del área de cada caja. En el piloto, que sí se pudo contar, el valor típico es de unos 15 px; los límites de 14 y 9 px son provisionales.
- **Inclinación:** cuánto más grandes se ven los vehículos del frente que los del fondo. Los límites son provisionales.
- **Lo que no mide:** árboles, sombras, puentes ni si las entradas y salidas quedaron completas. Eso se revisa a ojo en la imagen.

## Comandos

```bash
env/bin/python scripts/project.py client cliente-a --name "Cliente A"
env/bin/python scripts/project.py project cliente-a/cruce-norte --name "Cruce norte" --site-type street
env/bin/python scripts/project.py flight cliente-a/cruce-norte/vuelo-02 --date 2027-01-15
env/bin/python scripts/project.py add cliente-a/cruce-norte/vuelo-02 video /Volumes/<disco>/video.mp4
env/bin/python scripts/project.py add cliente-a/cruce-norte profile config/config.json --name v1
env/bin/python scripts/project.py use cliente-a/cruce-norte/vuelo-02 profile v1
env/bin/python scripts/project.py list
env/bin/python scripts/project.py info cliente-a/cruce-norte/vuelo-02
```

`add ... video` enlaza el archivo; con `--move` lo traslada al vuelo (para archivos locales, así no se duplican).

Con `main.py --project <cliente>/<proyecto>/<vuelo>`:

- sin `--config` usa el perfil del vuelo o, si no tiene, el activo del proyecto; `--config <nombre>` elige otro perfil del proyecto;
- sin `--video` usa el video principal; `--video <nombre>` elige otro del vuelo;
- `--replay-detections <archivo>` busca en `cache/` del vuelo y `--record-detections <archivo>` graba ahí;
- toda salida con ruta relativa va a la corrida nueva; las absolutas se respetan;
- `--run-label` nombra la corrida; dos corridas en el mismo segundo reciben sufijo `-2`.

Ejemplo: el piloto de seis accesos sobre el tramo de calibración.

```bash
env/bin/python main.py --project cliente-a/glorieta-x/vuelo-01 --run-label piloto-6-accesos \
  --config exploratorio-6-accesos --replay-detections calibracion-5396.sqlite \
  --start-frame 5396 --max-frames 4500 --headless --no-save \
  --journey-admission-frames 1799 --journey-followup-frames 2701 \
  --output-journeys-csv recorridos.csv --output-journey-events-json recorridos.json \
  --output-od-group-csv od.csv
```

## Configurador, asistente y anotador

```bash
env/bin/python setup.py --project cliente-a/glorieta-x/vuelo-01
env/bin/python -m carcounter
env/bin/python scripts/annotate_minute.py --project cliente-a/glorieta-x/vuelo-01 \
  --review <paquete> --pass 1
```

**Configurador.** Abre el video principal y el perfil del vuelo; `--video` y `--config` eligen otros por nombre. Cada guardado crea `profiles/<vuelo>-vN.json` y lo deja como perfil del vuelo; guardar sin cambios no crea otra versión. Si el vuelo no tiene perfil propio empieza vacío: no hereda el activo del proyecto porque puede ser de otro encuadre.

**Asistente.** El paso 2 lista los videos de cada vuelo junto a los de `assets/`. Al elegir uno del vuelo carga su perfil, y la ejecución va a `runs/` con su `run.json`. Un video en un disco desconectado aparece como no disponible.

**Anotador.** `--review` es un paquete enlazado en `reviews/` con `manifiesto.json` y `recorridos.json`. De ahí salen el clip, la ventana, el acceso y las salidas del perfil: con calles marcadas la tecla es el número de la calle; en paquetes anteriores, 1, 2 y 3 conservan su significado y las demás siguen desde 4. La pasada se guarda en `reviews/pasadas-<paquete>/`, nunca dentro del paquete.

## Marcador de calles

```bash
env/bin/python scripts/mark_streets.py --project cliente-a/glorieta-x/vuelo-01
```

Abre una página local (solo en esta computadora) para trazar sobre el video las entradas (`O1`, `O2`…) y salidas (`D1`, `D2`…) de cada calle. El mismo número es la misma calle; una calle puede tener solo una de las dos.

- **Línea y flecha.** La línea cubre el ancho de los carriles y la flecha es el sentido de marcha. De cada línea sale una zona automática: la entrada queda antes de la línea y la salida después. La entrada cuenta al cruzar la línea, no al salir de la zona por atrás; una salida no cuenta autos en sentido contrario. Mueve estas líneas solo en el marcador: `setup.py` no conserva `street_marks`.
- **Comprobación.** Si el vuelo tiene una caché de detecciones, cada marca muestra si los autos cruzan como la flecha y qué parte pasa a menos de 30 px de un extremo. No usa cachés cuyo nombre empiece con `reservad`: ajustar líneas con el tramo reservado invalida la validación.
- **Borrador y versiones.** Los cambios se guardan solos en `marcas-borrador.json` del vuelo. "Guardar para el análisis" crea `profiles/<vuelo>-vN.json` y lo deja como perfil del vuelo. Conserva detección, seguimiento, área de inferencia y exclusiones del perfil anterior; sin perfil, toma los parámetros del activo del proyecto sin su encuadre.
- **Áreas que no se cuentan.** Polígonos en los que toda detección se descarta antes del seguimiento, según su centro. Sirven para estacionamientos, el fondo u otro nivel. No separan un puente de la calle que pasa debajo: en la imagen son el mismo lugar.
- **Salidas permitidas.** Cada entrada acepta todas las salidas o solo las elegidas (`exits` en `zone_roles`); el auto ignora las demás y sigue hasta una permitida. Así un auto del puente no termina en una salida a nivel de calle. El recorrido se cierra en la primera salida permitida que cruza.
- **Área analizada.** Solo avisa si la línea misma sale del área con detecciones; la zona automática se recorta a esa área.
- **Formato.** `street_marks` guarda el cuadro de referencia, los nombres y las líneas; `zones`, `zone_roles` y `directions` se derivan de ahí.

`setup.py` queda para lo avanzado: calibrar el detector y SAHI.

## Visor de estudios

El reporte sale de **Resultados → Generar reporte**: un HTML con todo incluido en `runs/<corrida>/reportes/`, editable en el navegador y listo para guardarse como PDF tamaño carta. Lleva la identidad de `carcounter/web/brand/` y los totales de `carcounter/study_tally.py`.

`make viewer` muestra resultados ya procesados; nunca cambia un análisis ni un conteo. Tres pasos:

1. **Proyecto.** Alta o edición (nombre, tipo) y ubicación: se busca la dirección o se pega la coordenada. Al guardar se descargan una vez las calles y edificios de la zona (`mapa-osm.json` en el proyecto). A OpenStreetMap solo se envía el texto buscado o la coordenada.
2. **Calles.** El mapa aparece encima de la foto: se gira, se mueve y se cambia de tamaño hasta empatar (`align`). Si hace falta más precisión, se marcan puntos que se vean en ambos, con la foto ya girada al norte; con 3 o más, los puntos reemplazan al empate a mano. **Empatar con los recorridos** lo afina solo con la posición y el sentido de los autos (`viewer_fit.py`). Al final se confirma el nombre de cada calle; la página compara entrada y salida por separado con OpenStreetMap, que a veces les da nombres distintos. Queda en `ubicacion.json` del vuelo, porque cada captura tiene otro encuadre. Con 3 puntos se relaciona; con 4 o más se mide el error de cada uno sin usarlo en el ajuste; con 6 o más se corrige también la perspectiva.
3. **Ver.** Vehículos en movimiento sobre la foto sin autos o sobre el mapa, con filtros y matriz origen-destino en la que cada número abre sus vehículos.

- **3D** usa los mismos vehículos, reloj y filtros que la 2D. El tipo es aproximado: el sistema solo distingue ligeros, pesados y dos ruedas; camioneta y autobús salen del largo medido. El color se mide en el techo. Los edificios vienen de OpenStreetMap; sin altura registrada se dibujan de 7 m. Requiere internet para cargar three.js.
- **4. Resultados** muestra la matriz y las entradas por calle hasta el momento de la línea de tiempo, o de todo el análisis.
- La ficha sobre cada vehículo lleva el color de su entrada; aparece al cruzarla. Un clic en un vehículo dibuja su recorrido y otro clic lo quita; se pueden dejar varios. El último elegido es el activo: lleva un aro neón y es el que sigue la cámara. Las motos y bicis van siempre en magenta.
- Los estacionados se ocultan solos (casilla **Estacionados**): vehículos sin entrada que nunca avanzaron y están donde casi nadie circula. Para el resto se dibujan zonas en el paso 2 (`zones`). Ambas cosas afectan solo la vista; las exclusiones que cambian la detección siguen en el perfil.
- **Exportar video** guarda la vista actual en `runs/<corrida>/videos/` (1920×1080, 30 cuadros por segundo). Requiere ffmpeg.
- Solo aparecen corridas con `observaciones.csv`; `make analyze` ya lo genera. Las anteriores hay que repetirlas.
- **Tiempos de traslado** (paso Resultados): mejor, promedio y peor por ruta, por origen o por destino, de la línea O a la línea D. Un clic en el mejor o el peor lleva a ese vehículo. Solo cuentan los que salieron: los que seguían ahí al terminar el video no aparecen, así que el peor caso real puede ser mayor.
- **Ficha del vehículo elegido** (pasos Ver y Resultados): ID, origen, destino, tiempo de traslado, paradas de 3 segundos o más, espera visible antes de entrar y velocidad actual, promedio, mínima y máxima. Una parada no siempre es un semáforo. La velocidad se mide en ventanas de un segundo y es aproximada: depende del empate con el mapa o, sin él, del tamaño típico de un auto.
- Método y límites de tiempos, velocidad y semáforos: [SPEED_AND_SIGNALS.md](SPEED_AND_SIGNALS.md).
- **Ambulancias, vehículos oficiales y taxis** (`carcounter/vehicle_tags.py`): los identifica una persona. En la ficha, **Ver en el video** muestra tres fotos del vehículo y **Tipo especial** guarda la etiqueta en `runs/<corrida>/etiquetas.json`, con recortes en `etiquetas/` como ejemplos para un modelo futuro. No cambian el grupo ni el conteo; aparecen con una letra en la vista 2D, en Resultados y en el reporte. Pertenecen a esa corrida: al repetir el análisis los números de rastro cambian. Sin el disco del video se guarda la etiqueta, sin recortes.
- **Semáforos estimados** (`carcounter/viewer_times.py`): se deducen de los autos, no de la luz. Rojo es fila detenida antes de la línea O sin nadie cruzando; verde, tres cruces o más seguidos; gris, sin autos suficientes. Un bloqueo largo puede verse como rojo. El número es la cuenta regresiva al siguiente cambio; no aparece si ese cambio no se vio. "Más de" indica una fase que ya había empezado o que no se vio terminar.
- La primera vez se lee el video para preparar `runs/<corrida>/visor/` (escena, foto y color de cada vehículo). Después no hace falta el video.
- Las posiciones se compensan por el movimiento de la cámara y se suavizan solo para dibujar. Origen, destino y cierre salen de `recorridos.json`. Un rastro perdido se muestra como perdido.
- Las librerías y el mapa de fondo del paso 1 y 2 necesitan internet; el paso 3 no.

## Reglas

1. Un perfil agregado no se edita: una geometría nueva es otro perfil con otro nombre.
2. Las revisiones congeladas se enlazan, no se mueven.
3. Sin `--project`, `main.py`, el configurador y el anotador conservan su comportamiento anterior.
