# Regresión de recorridos del acceso oeste — 2026-12-18

## Alcance

Medición de reproducción del sistema sobre la caché `output/validacion-42-Ie8Sjs/detecciones.sqlite`. No hubo inferencia nueva ni revisión humana. El resultado no acredita exactitud física, ausencia de intercambios de identidad ni validez de los destinos; esa aceptación sigue en TODO-028, TODO-030 y TODO-031.

## Insumos

- Video: `assets/glorieta_normal.mp4`, SHA-256 `290dec1c6073bf7a3465b0c83a85b0d5324e2d13d2e179fd4c6437695aced22e`.
- Modelo: `models/yolo/yolov8l-visdrone.pt`, SHA-256 `df453572c92593ae7123c6296e36a3ce557d3c15a2c9c1c4aa7f95d307d5cc0c`.
- Tramo: `--start-frame 5396`, 4,500 cuadros procesados; `source_frame = frame + 5395`.
- Detector registrado en la caché: YOLOv8l VisDrone, ByteTrack, `imgsz=896`, confianza 0.10, ROI `[656,216,1376,840]`, SAHI apagado, `cross_class_nms_iou=0.7`.
- Muestra: acceso `Oeste`, zona `oeste`, grupo `ligeros`, admisión hasta el cuadro relativo 1799 y 2701 cuadros posteriores.
- Versiones de la corrida integrada: Python 3.10.20, OpenCV 4.10.0.84, NumPy 2.2.6, SciPy 1.15.3, Ultralytics 8.4.21.

Comandos completos: [../GUIDES/ACCESS_JOURNEY_REGRESSION.md](../GUIDES/ACCESS_JOURNEY_REGRESSION.md). La corrida integrada usó exactamente el modo “corrida normal desde la caché del acceso oeste”.

## Resultados

### Nivel 1: contador reproducido desde observaciones fijas

`replay_access_observations.py` leyó `output/validacion-42-Ie8Sjs/observaciones.csv` y `correspondencias.csv`, sin tracker ni inferencia:

| Perfil | Eventos exactos | Destino distinto | Cuadro distinto | Faltantes | Adicionales | Empates |
|---|---:|---:|---:|---:|---:|---:|
| `perfil-completo.json` contra `salidas-base.json` | 30/30 | 0 | 0 | 0 | 0 | 0 |
| `perfil-ajustado.json` contra `salidas-ajustadas.json` | 38/38 | 0 | 0 | 0 | 0 | 0 |

Una mezcla deliberada del perfil ajustado contra `salidas-base.json` devolvió código 1 y reportó 22 exactos, 8 diferencias de cuadro y 8 adicionales. Esto comprueba que la regresión falla cuando cambian los eventos.

### Nivel 2: tracker desde la caché completa

La corrida integrada produjo:

- 42 recorridos admitidos automáticamente; 8 tracks ya estaban presentes en el primer cuadro procesado.
- 38 salidas registradas y 4 recorridos incompletos por pérdida del track; ninguno terminó por fin del video.
- 35 entradas automáticas posteriores al cierre de admisión, excluidas de la muestra.
- 57 eventos en todo el video procesado. Ese total incluye IDs fuera de la muestra y no debe compararse con los 38 eventos de la muestra.
- 933,000 filas de observaciones, incluidos los IDs no admitidos.
- Al repetir esas observaciones exportadas contra el mismo perfil se reprodujeron los 38 eventos de muestra sin diferencias; el conteo total también volvió a ser 57.

Comparación contra la muestra fija:

| Métrica | Resultado |
|---|---:|
| Entradas emparejadas y admitidas | 42/42 |
| Entradas faltantes / empates / adicionales | 0 / 0 / 0 |
| Salidas exactas en destino y cuadro | 38 |
| Diferencias de destino o cuadro | 0 / 0 |
| Sin salida en ambos lados | 4 |
| Error de posición en cuadros comunes de los 42 recorridos | mediana 0 px, máximo 0 px, 61,375 cuadros |

La admisión automática ocurrió antes del cuadro físico anotado de acceso: diferencia mínima 6, mediana 12, media 14.98 y máxima 57 cuadros. El orden de las 42 entradas fue el mismo. Esta diferencia es esperada porque la admisión usa la confirmación de zona del perfil, no el punto manual de cruce; calibrarla corresponde a TODO-043.

La demo aérea existente también se repitió sin inferencia (`make replay-aerial`): mismos 282 IDs y mismas 6 rutas. Esto controla que la integración opcional no alterara el conteo previo.

### Repetición determinista

Dos corridas de 800 cuadros con admisión hasta el cuadro 600 produjeron byte por byte el mismo `observaciones.csv`, `recorridos.csv` y paquete JSON. La muestra corta admitió el recorrido 1 (`track_id=368`, admisión 499) y excluyó una llegada posterior. `run_id` es determinista para esa combinación de video, modelo, perfil, tracker, versiones, tramo y selección. La numeración simultánea sintética está cubierta en `tests/test_journeys.py`.

## Límites

- La comparación usa la misma caché que produjo las observaciones candidatas. Detecta regresiones de integración, selección, tracking reproducido y geometría; no mide cambios del detector.
- Una salida exacta respecto al prototipo no demuestra que el destino físico sea correcto.
- Las continuaciones candidatas del prototipo no se usaron para unir fragmentos ni alteraron el aforo.
- El CSV completo es grande porque conserva todos los IDs del tramo; en esta corrida fueron unas 79 MB.
