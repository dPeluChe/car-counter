# Car Counter

Desarrollado por **Iteris Tech** ([iteris.tech](https://iteris.tech)), laboratorio de software en Guadalajara, México. Sin relación con Iteris, Inc. "Car Counter" es un nombre de trabajo: el nombre del producto está por definir.

Aforo vehicular desde video aéreo o fijo: detecta vehículos (YOLO o RF-DETR, con SAHI opcional), los sigue con un tracker persistente y reconstruye el recorrido de cada uno, desde el acceso por el que entra hasta la salida que toma. El resultado es una matriz origen-destino por grupo EPS (`ligeros`, `pesados`, `dos_ruedas`) en la que cada cifra se puede abrir vehículo por vehículo.

## Estado

| Parte | Estado |
|---|---|
| Detección, tracking y conteo por zonas, líneas o direcciones | Funcional |
| Recorridos por acceso: admisión, seguimiento, salida, pérdida o fin de video | Funcional; probado en el acceso oeste y, de forma exploratoria, en seis accesos de una glorieta |
| Replay sin inferencia desde cachés de detección u observaciones | Funcional; reproduce corridas idénticas |
| Recuperación de identidad entre fragmentos | Experimental y desactivada por defecto |
| Anotación humana ciega, verificación de pasadas y evaluador independiente | Listos; falta levantar la referencia humana |
| Organización por cliente, proyecto y vuelo | Funcional (`clients/`) |
| **Precisión contra conteo humano** | **Sin medir.** Ninguna cifra es todavía un aforo validado |

Detalle y evidencia: [VERIFIED_STATE.md](docs/GUIDES/VERIFIED_STATE.md). Pendientes y prioridades: [TASK_TODO.md](docs/TASK_TODO.md).

## Instalación

```bash
python -m venv env
env/bin/pip install -r requirements.txt
```

Opcionales según la función: `rfdetr` (detector RF-DETR), `trackers` (OC-SORT), `fastapi uvicorn httpx` (`--serve`), `libsql-experimental` (historial de corridas). Los pesos van en `models/` y no se versionan.

## Uso

Cada estudio se organiza como `clients/<cliente>/projects/<proyecto>/flights/<vuelo>/` ([PROJECTS.md](docs/GUIDES/PROJECTS.md)):

```bash
env/bin/python scripts/project.py list                                   # clientes, proyectos y vuelos
env/bin/python setup.py --project <cliente>/<proyecto>/<vuelo>           # calibrar; cada guardado es una versión nueva
env/bin/python main.py --project <cliente>/<proyecto>/<vuelo> \
  --replay-detections <cache>.sqlite --headless --no-save \
  --journey-admission-frames 1799 --journey-followup-frames 2701 \
  --output-journeys-csv recorridos.csv --output-od-group-csv od.csv     # salidas en runs/<fecha>/
```

Atajos (`make help` los lista todos):

```bash
make flights         # vuelos registrados
make sweep FLIGHT=<cliente>/<proyecto>/<vuelo>     # detectar todo el video una vez
make mark FLIGHT=...      # marcar entradas y salidas
make analyze FLIGHT=...   # recorridos y matriz origen-destino
make check           # pruebas en paralelo y páginas en Chrome
make setup           # configurador Tk: exclusiones, calibración, zonas y líneas -> config/config.json
make run             # pipeline en un clip corto
make replay-aerial   # demo de 300 cuadros desde caché, sin inferencia
make segment-video VIDEO=...   # tramos de cámara estable
make review-tracks RESULTS=... TRACKS=...   # tracks sin destino y posibles cambios de ID
make test
```

`env/bin/python main.py --help` muestra todas las opciones; `env/bin/python -m carcounter` abre el asistente gráfico. Las herramientas de recorridos, revisión y validación están en [scripts/README.md](scripts/README.md).

Los videos pesados pueden vivir en un disco externo: el vuelo guarda un enlace. Con el disco desconectado el enlace queda roto y el pipeline falla al abrir el video.

## Modos de conteo

| Modo | Perfil | Resultado |
|---|---|---|
| `zones` (por defecto) | `"zones": {"Norte": [...], "Sur": [...]}` | Rutas A→B y matriz origen-destino |
| `lines` | `"lines": [{"name": "L1", "points": [...]}]` | Cruces por línea y sentido |
| `directions` | `"directions": {"Norte": [[100,200],[100,0]]}` | Clasificación por vector de movimiento |

`settings.inference_roi` limita la inferencia a `[x1, y1, x2, y2]`; zonas, líneas y salidas siguen en coordenadas completas. Cada conteo se exporta en `counting_events` con cuadro, ID, clase, grupo y ruta ([alcance del aforo](docs/GUIDES/COUNTING_SCOPE.md)). Los recorridos por acceso (`--journey-*`) se exportan aparte: son la población admitida en una ventana, distinta de los eventos globales del tramo.

## Arquitectura

```
main.py                 CLI del pipeline
setup.py                configurador Tk (paneles en setup_panels/)
carcounter/
  runtime.py, detection*.py, detector.py, rfdetr_detector.py   inicialización, detección, SAHI y caché
  tracking.py, sort.py, ocsort_wrapper.py, track_*.py           trackers, vida y eventos de cada ID
  counting*.py, geometry*.py, camera_motion.py                  zonas, líneas, sentidos y deriva de cámara
  journeys.py, journey_*.py, access_*.py                        recorridos por acceso: admisión, replay, render y auditoría
  identity_*.py                                                 diagnóstico y recuperación de identidad
  annotation_*.py                                               anotación humana ciega y sello de cada pasada
  independent_evaluation.py, evaluation_*.py                    evaluación contra la referencia humana y procedencia
  projects.py, paths.py                                         clientes, proyectos, vuelos y rutas
  export.py, output_guard.py, run_metadata.py                   salidas, protección de evidencia y metadatos
  app*.py, app_steps/, wizard_actions.py                        asistente gráfico
  api.py, db.py                                                 REST/MJPEG y historial (opcionales)
scripts/                herramientas de línea de comandos (índice en scripts/README.md)
tests/                  pytest
```

## API opcional

`python main.py --serve --serve-port 8000 ...` expone en localhost, solo lectura: `/api/health`, `/api/stats`, `/api/runs?limit=N`, `/api/runs/{id}` y `/api/stream` (MJPEG).

## Pruebas

```bash
env/bin/python -m pytest -q
```

Las pruebas verifican el código, no la exactitud del aforo: esa solo la mide la comparación con una referencia humana ([INDEPENDENT_VALIDATION.md](docs/GUIDES/INDEPENDENT_VALIDATION.md)).

## Documentation

Structure declared in [`.doctos.yml`](./.doctos.yml), index in [docs/README.md](./docs/README.md).
