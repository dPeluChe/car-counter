# scripts/

Herramientas de línea de comandos. Cada una acepta `--help`; se corren con `env/bin/python scripts/<nombre>.py`.

## Estudios

| Script | Uso |
|---|---|
| `project.py` | Crear clientes, proyectos y vuelos en `clients/`; registrar videos, perfiles, cachés y revisiones ([PROJECTS.md](../docs/GUIDES/PROJECTS.md)) |
| `check_take.py` | Revisar una toma antes de procesarla: cámara, inclinación y tamaño de los vehículos (`make check-take`) |
| `sweep_video.py` | Barrido: detectar los vehículos de todo el video una sola vez; se pausa y continúa (`make sweep`) |
| `analyze_flight.py` | Recorridos y matriz origen-destino desde el barrido (`make analyze`) |
| `mark_streets.py` | Página local (servidor en `carcounter/street_server.py`) para trazar entradas (O) y salidas (D) de cada calle y generar el perfil del vuelo ([guía](../docs/GUIDES/PROJECTS.md#marcador-de-calles)) |
| `viewer.py` | Visor de estudios (servidor en `carcounter/viewer_server.py`): ubicar el proyecto en OpenStreetMap, relacionar el video con el mapa y ver los recorridos (`make viewer`, [guía](../docs/GUIDES/PROJECTS.md)) |
| `measure_queues.py` | Filas de cada calle más allá del área de conteo, con dos cuadros por segundo (`make queues`) |
| `simulate_signals.py` | Comprobar el modelo de semáforos contra el video y probar otros verdes (`make simulate`, [guía](../docs/GUIDES/SIGNAL_SIMULATION.md)) |

## Recorridos por acceso

| Script | Uso |
|---|---|
| `replay_access_observations.py` | Reproducir el contador desde observaciones grabadas y comparar eventos |
| `compare_access_journeys.py` | Comparar la selección automática contra la muestra fija de un acceso |
| `compare_access_profiles.py` | Comparar eventos de dos perfiles sobre las mismas observaciones |
| `analyze_access_coverage.py` | Clasificar últimos puntos sin destino para calibrar cobertura por carril |
| `render_access_journeys.py` | Regenerar el video numerado de recorridos sin inferencia |
| `review_access_journeys.py` | Auditoría por recorrido: filtros, video, reconciliación y decisiones humanas |
| `recover_identities.py` | Diagnóstico y recuperación opcional de fragmentos de identidad |

## Validación humana independiente

| Script | Uso |
|---|---|
| `build_validation_package.py` | Armar el paquete congelado de una entrada desde las líneas marcadas (`make package`, [guía](../docs/GUIDES/INDEPENDENT_VALIDATION.md)) |
| `render_annotator_map.py` | Plano neutral del anotador: línea, sentido y código de cada entrada y salida (`--project`, `--review`) |
| `count_cars.py` | Contar autos en el navegador: clic al entrar y número al salir (`make count`, [instrucciones](../docs/GUIDES/INSTRUCCIONES_ANOTADOR.md)) |
| `compare_counts.py` | Comparar una pasada cerrada con el sistema, auto por auto sobre el video; guarda veredictos y correcciones aparte (`make compare`) |
| `annotate_minute.py` | Anotación ciega cuadro a cuadro del minuto reservado ([instrucciones](../docs/GUIDES/INSTRUCCIONES_ANOTADOR.md)) |
| `verify_annotation_passes.py` | Comprobar que las dos pasadas están cerradas y son del clip oficial |
| `verify_validation_package.py` | Verificar la integridad del paquete congelado |
| `evaluate_independent_minute.py` | Evaluar base y recuperación contra la referencia reconciliada |

## Detección y conteo

| Script | Uso |
|---|---|
| `review_incomplete_tracks.py` | Tracks sin destino y posibles cambios de ID, con recortes (`make review-tracks`) |
| `validate_routes.py` | Conteo por ruta contra referencia humana (`make validate-routes`) |
| `extract_validation_frames.py` | Paso 1 de validación de detección: muestras y manifiesto (`make val-extract`) |
| `pre_label_frames.py` | Paso 2: pre-etiquetado LabelMe con un modelo maestro (`make val-prelabel`) |
| `evaluate_pipeline.py` | Paso 4: detecciones contra ground truth LabelMe (`make val-evaluate`) |
| `compare_cross_class_nms.py` | Comparar umbrales de supresión entre clases sobre una caché |
| `audit_camera_motion.py` | Medir deriva de cámara respecto del cuadro calibrado |
| `segment_video.py` | Dividir un video en tramos de cámara estable (`make segment-video`) |

## Rendimiento y mantenimiento

| Script | Uso |
|---|---|
| `run_tests.py` | Suite completa repartida en procesos (`make test-fast`) |
| `check_pages.py` | Páginas de conteo, comparación y visor en Chrome, con datos inventados (`make check-pages`) |
| `benchmark_follower.py` | Marcador del conteo contra el sistema en un paquete de calibración (`make benchmark-follower`) |
| `benchmark_pipeline.py` | ms por cuadro y por etapa (`make benchmark`) |
| `export_model.py` | Exportar el modelo a ONNX |
| `recurring_review.py` | Revisión periódica de código con Codex; inactiva ([TODO-034](../docs/TASK_TODO.md)). Usa `recurring_review_prompt.md` |
