# Estado verificado del flujo

Revisión: 2026-12-21. Fuentes: código local, suite de pruebas y evidencia citada. Implementado no significa validado en producción. Notas de cada ciclo anterior: [ARCHIVED/VERIFIED_STATE_UPDATES_2026.md](../ARCHIVED/VERIFIED_STATE_UPDATES_2026.md).

## Resumen al 2026-12-21

- **Precisión del aforo: sin medir.** El evaluador independiente, el anotador ciego y la verificación de pasadas están listos y endurecidos tras nueve rondas de review externo; falta la referencia humana de dos pasadas reconciliadas (TODO-028).
- **Recorridos del acceso oeste** (tramo de calibración, 4,500 cuadros): 42 admitidos y 38 salidas; con recuperación de identidad, 42 salidas. Los cuatro enlaces recuperados son consistentes con una referencia sintética, no con una confirmación humana.
- **Tramo reservado** (cuadros fuente 10,800–15,299): el replay reproduce el paquete congelado con recorridos idénticos y 963,145 observaciones iguales salvo `run_id`; 33 recorridos y 32 eventos. El paquete conserva sus nueve piezas íntegras.
- **Seis accesos exploratorios** sobre el tramo de calibración (perfil provisional del revisor externo): 121 ligeros admitidos y 94 con salida; reproducido idéntico vehículo por vehículo desde la estructura de vuelos. Las zonas y sentidos están sin confirmar.
- **Estructura de estudios**: `clients/<cliente>/projects/<proyecto>/flights/<vuelo>` con `main.py --project` ([PROJECTS.md](PROJECTS.md)).
- Suite: 1,080 pruebas aprobadas (2026-12-21, rama `docs/validacion-visual-aforo`).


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
| Validación independiente | Anotador ciego con sello por pasada y borradores, verificador de pasadas, evaluador con manifiestos congelados, criterios firmados, matching uno a uno y comprobación del reporte de recuperación | Nueve reviews externos (detalle en `RESEARCH/REVIEW*_FIXES_*`); cada corrección tiene una regresión que falla al revertirla. Sin referencia humana todavía: los resultados que produce hoy son provisionales |
| Estudios | `clients/<cliente>/projects/<proyecto>/flights/<vuelo>`, `scripts/project.py` y `main.py --project` | 16 pruebas; el piloto de seis accesos reproducido idéntico desde un vuelo |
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

## Artefactos de septiembre

Los videos, resultados y muestreos de cámara de la demo de septiembre (`output/aerial_*`, `output/camera_*`) se borraron en la limpieza del 2026-12-21; se regeneran con `make run-aerial` y `scripts/audit_camera_motion.py`. Queda la caché `output/aerial_low_conf.sqlite` de `make replay-aerial`.

Los máximos estimados de deriva fueron 7.8113 px en el normal y 85.2845 px en el acelerado. No son velocidades de autos ni porcentajes de error. El umbral de 5 px se usó como experimento, no como tolerancia aprobada del proyecto.

## Validación automática y límites

Última ejecución completa: `env/bin/python -m pytest -q` aprobó 1,080 pruebas el 2026-12-21 (rama `docs/validacion-visual-aforo`), incluidas las de `tests/test_wizard.py`. Conteos anteriores por ciclo: [ARCHIVED/VERIFIED_STATE_UPDATES_2026.md](../ARCHIVED/VERIFIED_STATE_UPDATES_2026.md).

No hay porcentaje de precisión humana confirmado, nueva calibración de todas las entradas/salidas, estabilización automática, entrenamiento de pesos, benchmark de ONNX/TensorRT ni despliegue verificado. Sus criterios están en el backlog.


### Referencia geométrica

Los perfiles guardados por el configurador incluyen `geometry_reference`: SHA-256 del video, frame base 1 y dimensiones. Al migrar un perfil antiguo, confirma que la geometría corresponde al frame visible. El mismo contenido puede cambiar de nombre; otro video requiere otro perfil. La referencia se comprueba antes de ejecutar. Si está habilitado el monitor de cámara, compara contra ese frame; esto no compensa movimiento ni acredita precisión humana.


### Diagnóstico de continuidad

El wizard exporta `track_events.csv`; CLI usa `--output-track-events-csv RUTA`. Es un registro de observaciones, no una certificación de identidad física. Una ausencia no demuestra que el vehículo salió de la glorieta. Los cambios de clase son los devueltos por tracking, antes del consenso de clase del contador. Comprueba que la corrida terminó correctamente antes de usar un CSV que puede quedar parcial.

`frame` sigue siendo relativo al tramo. `source_frame` en eventos y `*_source_frame` en tracks son absolutos (base 1): relativo + `start_frame` - 1.
