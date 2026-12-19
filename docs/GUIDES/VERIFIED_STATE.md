# Estado verificado del flujo

Revisión: 2026-12-18. Fuentes: código local, suite de pruebas y artefactos indicados. Implementado no significa validado en producción.

Actualización 2026-10-30: contrato BGR/RGB corregido en SAHI, con invalidación de sus cachés anteriores y cuatro regresiones nuevas (399 pruebas aprobadas). Replay sin SAHI: eventos y CSV idénticos. Comparación real de tres frames y límites en [TODO-039](../TASK_COMPLETED/2610.md). Los resultados SAHI de septiembre corresponden al preprocesamiento anterior; no acreditan precisión del flujo corregido.

Segunda actualización 2026-10-30: `make run`/`run-full` conservan el video del perfil salvo override explícito; SAHI omitido equivale a desactivado en GUI, CLI, evaluación y replay. Suite completa: 416 pruebas aprobadas. Esto no valida automáticamente el encuadre geométrico; ese punto sigue pendiente en TODO-040.

Actualización 2026-10-31: extractor con muestreo temporal por defecto, manifiesto de procedencia y rechazo de carpetas no vacías. 431 pruebas aprobadas. En el clip de referencia conserva 30/30 muestras frente a 1/30 con pHash opcional. El tiempo exportado es nominal por FPS, no PTS. La revisión humana de imágenes y rutas sigue pendiente; procedimiento en [DETECTION_VALIDATION.md](DETECTION_VALIDATION.md).

Segunda actualización 2026-10-31: la lectura LabelMe rechaza formas incompatibles y cajas inválidas con archivo/forma identificables, en vez de omitir objetos silenciosamente. Mantiene referencias explícitamente vacías y etiquetas originales. Suite completa: 461 pruebas aprobadas. No acredita nueva precisión humana.

Actualización 2026-12-18: seguimiento automático de recorridos por acceso integrado en `main.py`, con exportación de observaciones, replay de observaciones fijas y comparación contra la muestra oeste. La regresión local reprodujo 30/30 eventos con el perfil inicial y 38/38 con el ajustado; la corrida automática desde caché emparejó 42/42 entradas y 38 salidas exactas. Son mediciones sobre caché, no validación humana. Detalles en [ACCESS_JOURNEY_REGRESSION.md](ACCESS_JOURNEY_REGRESSION.md) y [el informe fechado](../RESEARCH/ACCESS_JOURNEY_REGRESSION_2026_12_18.md).

Segunda actualización 2026-12-18: render numerado de recorridos en corrida y regeneración offline sin inferencia. La regresión ajustada produjo un MP4 reproducible de 4,500 cuadros leídos/2,250 escritos a velocidad real, con 42 recorridos, 38 salidas y 4 interrupciones en el panel final. Activar o desactivar el dibujo dejó idénticos cinco eventos de salida y los tres archivos de recorridos byte por byte en una ventana de 1,900 cuadros. Cancelación Ctrl+C verificada con código 130 y MP4 parcial legible; escritura inválida diagnosticada con código 2. Sigue siendo evidencia sobre caché, no validación humana.

Tercera actualización 2026-12-18: calibración de accesos por carril con roles `transit`, carril y vector de sentido, superposición de trayectorias/últimos puntos en el configurador, diagnóstico de cobertura y comparación antes/después sin inferencia. El perfil inicial contra el ajustado produjo 30 → 38 eventos de muestra: ocho salidas ganadas, cero perdidas, cero destinos cambiados y ocho cambios solo de cuadro. La comparación se invalida si cambian video, modelo, ROI, filtros de inferencia, exclusiones o SAHI. La interfaz Tk queda implementada pero sin validación visual de escritorio en este entorno; los comandos y la regresión sí están verificados.

Cuarta actualización 2026-12-18: diagnóstico y recuperación opcional de fragmentos de identidad en `scripts/recover_identities.py`. Sobre la misma caché, sin recuperación y solo sugerencias conservaron 38 eventos; con recuperación se agregaron los recorridos 14, 17, 30 y 36 hasta 42, sin pérdidas ni empates. El recorrido 20 mantuvo su hueco de 18 cuadros con aviso de flujo de 18.65 px. La recuperación automática sigue apagada por defecto y no es validación humana. Detalles en [IDENTITY_RECOVERY_2026_12_18.md](../RESEARCH/IDENTITY_RECOVERY_2026_12_18.md).

Quinta actualización 2026-12-18: auditoría por recorrido en `scripts/review_access_journeys.py`, invocable también desde `scripts/review_incomplete_tracks.py` con `--journey-package`. Ordenó 42 recorridos por riesgo (10 altos, 17 medios, 15 sin alertas), exportó recortes limpios y marcados de antes, durante y después, reconcilió panel, eventos y OD con `results.json`, y contrastó contra `comparativa-42.csv`, `cortes.csv` y `huecos-42.csv` sin ocultar diferencias. Las decisiones humanas se guardan aparte en `decisiones.json` con revisor, fecha, motivo, versión de corrida y deshacer; el reporte automático dejó 0 de 42 con `reviewed=true`. Detalles en [JOURNEY_AUDIT_2026_12_18.md](../RESEARCH/JOURNEY_AUDIT_2026_12_18.md).

Sexta actualización 2026-12-18: correcciones del review de `00065b6` en la auditoría y los datos (TODO-046). El foco de auditoría es el corte de identidad y no el hueco más largo (autos 14/17/30/36 enfocados en 1824/1942/2418/2381 con una ficha por incidente); las marcas solo dibujan observaciones exactas del cuadro y rotulan las ausencias; los clips cubren ambos extremos del corte, incluido el candidato del 30 cuarenta y un cuadros después. La procedencia se verifica antes de calcular, exportar o decidir (run_id, desplazamiento, video por sha256, derivación del candidato); el formato histórico exige `--allow-unprovenanced`. La copia calibrada no puede sobrescribir el perfil original y se valida en temporal antes de reemplazar. La reconciliación externa detecta destinos alterados; el cruce de referencias usa identidad de entrada (los números 15/16 intercambiados se emparejan correctamente); los 54 huecos tienen cobertura temporal completa y la numérica queda separada (23 comparaciones de flujo, 31 datos ausentes informados). 621 pruebas aprobadas, 21 de ellas regresiones nuevas por hallazgo.

Séptima actualización 2026-12-18: correcciones del review en el conteo base (TODO-047). El sentido de circulación es tri-valorado: un vehículo lento o detenido mantiene el destino pendiente hasta reunir desplazamiento fiable y el caso del review (1 px/cuadro en sentido contrario) ya no suma salida; perfiles sin vector conservan la política anterior. La caducidad de IDs se comparte entre ejecución y replay (purge cada 120 cuadros, 200 de ausencia): el caso del review produce ahora cero eventos en ambos modos. La comparación de calibración clasifica cambios que exigen inferencia, repetir tracker o solo contar, verifica el perfil contra el manifiesto de la corrida, detecta salidas prematuras ya contadas y no bloquea el hilo de Tk. La regresión real conserva 38 eventos base y 42 con recuperación. 640 pruebas aprobadas, 11 de ellas regresiones nuevas por hallazgo.

Octava actualización 2026-12-18: recuperación de identidad aislada del conteo global (TODO-048). Un candidato con entrada independiente o salida registrada en la corrida completa se excluye antes de decidir: en la regeneración real 12 candidatos quedaron excluidos por esta vía y los cuatro enlaces históricos (14, 17, 30, 36) se mantienen sin colisión; el caso sintético del review conserva el evento del segundo ID y deja al primero sin salida. Resumen, auditoría y render se calculan sobre la misma secuencia canónica acotada: las observaciones de los recuperados concuerdan con el CSV derivado (1476/1496/843/1303), el hueco de 40 cuadros del auto 30 es visible como incidente (2418 a 2459) y los 512 puntos aceptados después de la salida ya no se dibujan. El CSV derivado conserva grupo y procedencia en sus 932,990 filas; la re-lectura reproduce los mismos 42 eventos. Una proyección fuera de la imagen, la ROI o una exclusión avisa y deriva el caso a revisión humana. La recuperación automática sigue apagada por defecto y los cuatro enlaces requieren validación humana. 652 pruebas aprobadas, 12 de ellas regresiones nuevas por hallazgo.

Novena actualización 2026-12-18: cierre del ciclo de correcciones (TODO-049). El panel en vivo se rotula provisional y los errores degradados (dibujo, lectura, escritura) se propagan al manifiesto y al reporte; el flujo óptico distingue error de lectura de ausencia legítima y deriva a revisión. `pytest.ini` convierte en fallo toda excepción de hilo: las cinco advertencias `KeyError: cross_class_iou` quedaron en cero y el test de concurrencia espera resultados válidos. Cada hallazgo A1-A7 y M1-M8 tiene su regresión versionada. Paquete de validación independiente preparado en `output/validacion-independiente/` (local): minuto reservado sin solapamiento (cuadros fuente 10,800-15,299), clip limpio verificado cuadro a cuadro, plantillas de anotación en dos pasadas, criterios congelados propuestos y corrida base con inferencia real (`run-44136300b4f1`: 33 recorridos, 32 con salida, un incompleto cuyo único candidato quedó rechazado por velocidad incompatible). El replay desde caché reprodujo `recorridos.csv` byte por byte y las 963,145 observaciones idénticas salvo `run_id`, que difiere por diseño porque la semilla incluye el origen de detecciones. El evaluador (`scripts/evaluate_independent_minute.py`) compara base y recuperación contra la misma referencia con omitidos, duplicados, uniones, limítrofes, indeterminados, aforo por ruta y veredicto por enlace; la ventana de entrada es asimétrica porque la admisión precede al cruce físico humano entre 6 y 57 cuadros. La anotación humana en dos pasadas sigue pendiente por definición: es trabajo del revisor, no del sistema. 682 pruebas aprobadas.

## Capacidades y evidencia

| Área | Implementación existente | Evidencia y límite |
|---|---|---|
| Detección | YOLO, SAHI y RF-DETR entregan cajas globales al tracker; clases resueltas desde el modelo | Pruebas de integración; ejecución real con YOLO VisDrone. No hay comparación humana que demuestre un detector ganador. SAHI reescala cada tile a `imgsz` (1600 por defecto), lo que cuesta 61.6 s por frame completo y 73.6 s por el tramo de 300 frames con la ROI de referencia; bajarlo acelera 3.7x pero cambia clases y aforo ([TODO-038](../TASK_TODO.md)) |
| Calibración | Perfil compartido, muestras por frame, correspondencia IoU y filtros explícitos desde cinco muestras; ROI de inferencia editable desde la GUI | Funciones probadas; prueba dinámica con ventanas ocultas (16 comprobaciones, incluida la ida y vuelta de la ROI por perfil y checkpoint). GUI Tk sin validar en escritorio (no abrió en el entorno del agente). Las pruebas de calibración y el preview con detecciones infieren en un hilo (las pruebas se pueden cancelar y descartan el resultado si cambia video, frame, modelo o perfil). El preview con detecciones infiere en un hilo: el tick de Tk baja de 1186-1653 ms a 3.6 ms de mediana y las cajas van uno o dos segundos atrasadas |
| Tracking | ByteTrack, BoT-SORT, SORT y wrapper opcional OC-SORT | ByteTrack y BoT-SORT se ejecutaron con la misma caché. El wrapper rechaza `with_reid=true`; BoT-SORT aquí no implica ReID de apariencia. Fragmentación alta: en el replay de 300 frames, 150 de 282 tracks tienen 10 observaciones o menos y hay 83 posibles cambios de ID, 38 con cambio de clase (`make review-tracks`) |
| Conteo | Zonas, líneas finitas con confirmación y direcciones | Pruebas sintéticas y replay de una línea. Zonas A→B todavía sin demostración humana del aforo completo |
| Clase de vehículo | Mayoría por track hasta el primer conteo, conservada después | Pruebas de ruido de clase. Cambiaron 44 clases de tracks en el replay; no se han revisado como correcciones humanas |
| Eventos | `counting_events` con frame, ID, clase, ruta y geometría | Seis eventos del video real y pruebas de conservación tras purga |
| Evaluación | Cajas por IoU/clase; eventos por ruta, clase y tiempo | Pruebas con errores controlados. Emparejar eventos no prueba identidad física del auto |
| Cámara | ORB/RANSAC opcional; detiene si hay deriva excesiva o estimación no fiable. `segment_video.py` divide el video en tramos estables | Tramo estable de 60 frames aprobado; otra ejecución detenida en frame 228. Tramos de `glorieta_normal.mp4` medidos con 10 px ([detalle](COUNTING_SCOPE.md#tramos-de-cámara-estable)). No estabiliza video ni geometría |
| Replay | Caché SQLite de cajas previas a filtros/tracking, firma y cierre completo | Comparaciones de eventos y trayectorias. Evita inferencia; sus FPS no son FPS del detector |
| Wizard | `python -m carcounter` elige video, modelo y perfil, abre el configurador como subproceso, valida el perfil con `AppConfig.validate()` antes de correr y deja carpeta por corrida (video, JSON, tracks, OD, log) | Prueba dinámica con ventanas ocultas y subproceso simulado; los subprocesos se lanzan con `start_new_session=True` y "Cancelar" cierra el grupo. Sin validar en escritorio; no expone todavía las opciones de corrida de `main.py` (TODO-036) |
| Recorridos por acceso | Admisión automática por zona/grupo, numeración estable, observaciones por cuadro, resumen de huecos/término y comparación uno a uno contra muestra fija | Regresión oeste sobre caché: 42/42 entradas, 38/38 salidas exactas y cuatro sin salida en ambos lados; admisión automática 6-57 cuadros antes del cruce físico anotado. No es exactitud humana ni una unión de fragmentos |
| Video de recorridos | Render opcional en corrida y regeneración offline con puntos numerados, estelas, X de ausencias, panel de estados y estilos de capas; admite recorte, escala, reducción de cuadros y panel lateral | MP4 local de la regresión ajustada: 42 recorridos, 38 salidas y 4 interrupciones finales; equivalencia de eventos/exportaciones con dibujo encendido/apagado; cancelación y error de escritura comprobados. En vivo una ausencia se ve como tránsito sin señal hasta conocer el cierre; no es validación humana |
| Calibración por carril | Roles `entry`/`exit`/`transit`, carril, vectores de sentido, incidencias de cobertura, comparación antes/después por recorrido y guardado confirmado de una copia | Perfil inicial contra ajustado: 30 → 38 eventos, ocho ganados, cero perdidos/cambiados de destino; replays 30/30 y 38/38 exactos. Pruebas sintéticas de sentido contrario, anillo sin salida, cruce parcial y solape de tránsito. La GUI de calibración no tuvo validación visual de escritorio |
| Identidad y fragmentos | Búsqueda de continuaciones antes/después del corte, proyección, velocidad, dirección, tamaño, carril, solapes, flujo óptico local y apariencia; competencia uno a uno, modo diagnóstico, sugerencias y recuperación opcional | Regresión sobre la misma caché: 38 eventos sin recuperación y con sugerencias; 42 con recuperación (14, 17, 30 y 36), sin pérdidas ni empates; aviso de flujo en el hueco de 18 cuadros del recorrido 20. Recuperación apagada por defecto; no es validación humana |
| Auditoría de recorridos | Casos por recorrido con filtros, riesgo, recortes antes/durante/después en limpio y marcado, clips opcionales, reportes por caso, reconciliación con referencias y decisiones humanas separadas con deshacer | 42 casos auditados, panel y OD consistentes con `results.json`; 4 diferencias base/candidato (38 a 42 eventos); 54/54 huecos y 4/4 cortes emparejados con diferencias documentadas; 0 revisados por humano. La GUI Tk general sigue en TODO-037 |
| Automatización | Instalador de cron y consulta de cuota | Pruebas simuladas de condiciones. Cron no instalado; consulta real bloqueada al iniciar estado local de Codex |

## Caso reproducible local

Perfil: [aerial_counting.example.json](aerial_counting.example.json).

| Campo | Valor comprobado |
|---|---|
| Video | `assets/glorieta_test1min.mp4`, 1920×1080, 1799 frames |
| SHA-256 | `92f2dac20caedb03a36704a60080e260fea13a6b4b691cc8760accffb2708c8a` |
| Modelo | `models/yolo/yolov8l-visdrone.pt` |
| Tramo de demo | Frames 1-300, unos diez segundos |
| Región de inferencia | `[680,350,960,750]`, en coordenadas originales |
| Resolución de inferencia | `imgsz=640` |
| Piso de confianza | `0.10` |
| Tracker de referencia | ByteTrack; umbral alto/nuevo `0.25`, bajo `0.10`, buffer `30`, `fuse_score=false` |
| SAHI | Desactivado en el perfil de referencia |
| Línea | Anillo oeste, `(750,550)` a `(865,550)`, dos observaciones de confirmación |
| Resultado del sistema | Seis cruces: cinco autos y un bus. No es referencia humana |

La caché `output/aerial_low_conf.sqlite` cubre esos 300 frames; sus límites de reutilización están en [DETECTION_TUNING.md](DETECTION_TUNING.md#grabar-una-vez-y-repetir-sin-inferencia).

## Artefactos existentes

| Archivo local | Uso |
|---|---|
| `output/aerial_demo_20260914.mp4` | Video de 300 frames; se revisó visualmente el último frame, no se hizo conteo humano integral |
| `output/aerial_demo_20260914.json` | Resultado asociado al video |
| `output/aerial_events_consensus.json` | Resultado del replay final, con eventos |
| `output/aerial_events_consensus_tracks.csv` | Trayectorias y clases del replay final |
| `output/aerial_events_truth_template.json` | Plantilla vacía con `reviewed=false`; no es ground truth |
| `output/camera_normal.json`, `output/camera_fast.json` | Muestreo de movimiento del fondo; puntos de control distintos entre videos |

Los máximos estimados de deriva fueron 7.8113 px en el normal y 85.2845 px en el acelerado. No son velocidades de autos ni porcentajes de error. El umbral de 5 px se usó como experimento, no como tolerancia aprobada del proyecto.

## Validación automática y límites

La última ejecución de `env/bin/python -m pytest -q --ignore=tests/test_wizard.py` (2026-12-18, rama `fix/review-evaluator-hardening`, tras `3dd3cd8`) aprobó 752 pruebas; las 17 de `tests/test_wizard.py` suman 769 en entornos donde Tk no cuelga el proceso. Conteos históricos rotulados por commit: 682 sin wizard y 699 con wizard en `d6e8671` (punta del PR #39, verificados por el segundo reviewer), 662 al inicio de TODO-049, 580 en la rama `feat/journey-audit`, 600 en `main` tras la integración `00065b6`, 621 con TODO-046, 640 con TODO-047 y 652 con TODO-048. Además aprobaron las 10 pruebas no gráficas de `tests/test_wizard.py`; al entrar en las pruebas Tk ocultas el proceso quedó colgado en este entorno, limitación ya conocida y pendiente en el trabajo de UI. Las de API usan `TestClient`: no validan el servicio durante un procesamiento real. `pytest.ini` convierte las excepciones de hilos en fallos de la suite.

No hay porcentaje de precisión humana confirmado, nueva calibración de todas las entradas/salidas, estabilización automática, entrenamiento de pesos, benchmark de ONNX/TensorRT ni despliegue verificado. Sus criterios están en el backlog.


### Referencia geométrica

Los perfiles guardados por el configurador incluyen `geometry_reference`: SHA-256 del video, frame base 1 y dimensiones. Al migrar un perfil antiguo, confirma que la geometría corresponde al frame visible. El mismo contenido puede cambiar de nombre; otro video requiere otro perfil. La referencia se comprueba antes de ejecutar. Si está habilitado el monitor de cámara, compara contra ese frame; esto no compensa movimiento ni acredita precisión humana.


### Diagnóstico de continuidad

El wizard exporta `track_events.csv`; CLI usa `--output-track-events-csv RUTA`. Es un registro de observaciones, no una certificación de identidad física. Una ausencia no demuestra que el vehículo salió de la glorieta. Los cambios de clase son los devueltos por tracking, antes del consenso de clase del contador. Comprueba que la corrida terminó correctamente antes de usar un CSV que puede quedar parcial.

`frame` sigue siendo relativo al tramo. `source_frame` en eventos y `*_source_frame` en tracks son absolutos (base 1): relativo + `start_frame` - 1.
