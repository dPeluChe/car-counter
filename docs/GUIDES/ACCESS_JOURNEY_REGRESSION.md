# Seguimiento por acceso y regresión del acceso oeste

Guía para numerar recorridos desde una entrada, exportar sus observaciones y comparar la corrida automática contra la muestra fija de 42 ligeros. El resultado mide reproducción del sistema; no es una validación humana de exactitud. Medición de respaldo: [../RESEARCH/ACCESS_JOURNEY_REGRESSION_2026_12_18.md](../RESEARCH/ACCESS_JOURNEY_REGRESSION_2026_12_18.md).

## Qué significa la admisión automática

Un recorrido se admite cuando el contador ya confirmó su origen: el track pasa de `origin` a `transit` en una zona con rol `entry`. La regla de permanencia sigue siendo la del perfil (`min_origin_frames`). Los ingresos simultáneos se numeran de forma determinista por cuadro, `y`, `x` e ID.

- `--journey-access` elige el acceso declarado en `zone_roles`; sin esa opción se admiten todas las entradas.
- `--journey-entry-zone` limita la medición a una zona de entrada concreta. Usa esa zona para representar el sentido o carril cuando un acceso tiene más de uno.
- `--journey-group` filtra por grupo EPS (`ligeros`, `pesados`, `dos_ruedas`) con la clase consolidada del contador al admitir.
- `--journey-admission-frames N` cierra la admisión en el cuadro relativo `N`, inclusive. Quienes ya fueron admitidos se siguen hasta el final; las entradas posteriores quedan fuera de la muestra y se contabilizan en `excluded_after_admission`.
- `--journey-followup-frames M` representa el tiempo posterior reservado para encontrar salidas. Si falta `--max-frames`, el comando usa `N + M`; si `--max-frames` es menor, la corrida se rechaza antes de gastar recursos.
- `--start-frame` y `--max-frames` fijan el tramo procesado. Los eventos conservan `frame` relativo y `source_frame` absoluto: `source_frame = frame + start_frame - 1`.

La admisión automática usa la geometría del perfil. No afirma que ese cuadro sea el cruce físico exacto de la bocacalle; la calibración por carril corresponde a TODO-043.

## Corrida normal desde la caché del acceso oeste

El material local de la regresión está en `output/validacion-42-Ie8Sjs/`. No se versiona. Convención de esta guía: `validacion-42-Ie8Sjs` es el paquete de evidencia histórica y solo se lee; todo lo que generan los comandos del ejemplo queda bajo una sola raíz, `output/access-west/`, y los pasos posteriores consumen esa raíz. La corrida de abajo reproduce el tramo del prototipo: original desde el cuadro 5396, 4,500 cuadros procesados, un minuto de admisión (1,799 cuadros) y 2,701 cuadros posteriores. La caché se rechaza si cambian video, modelo, ROI, resolución, SAHI, confianza o cuadro inicial.

```bash
env/bin/python main.py \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --replay-detections output/validacion-42-Ie8Sjs/detecciones.sqlite \
  --start-frame 5396 --max-frames 4500 \
  --headless --no-save \
  --journey-access Oeste --journey-group ligeros \
  --journey-admission-frames 1799 --journey-followup-frames 2701 \
  --output-journey-observations-csv output/access-west/observaciones.csv \
  --output-journeys-csv output/access-west/recorridos.csv \
  --output-journey-events-json output/access-west/recorridos.json \
  --output-json output/access-west/results.json
```

Para otro tramo o perfil, cambia los archivos y límites. Para medir un solo carril/sentido añade por ejemplo `--journey-entry-zone oeste` (o repite la opción con las zonas que correspondan).

### Salidas

- `results.json` mantiene los eventos de todo el video en `counting_events`. No se filtra por la ventana de admisión.
- `recorridos.json` contiene solo los eventos de la muestra, la selección efectiva, metadatos de corrida y el resumen por recorrido.
- `observaciones.csv` escribe cada observación del tracker en coordenadas del video original, incluidos IDs fuera de la muestra (`journey_number` vacío) para buscar continuaciones. Campos: corrida, cuadros relativo/absoluto, tiempos, ID, número de recorrido, centro, caja, clase y grupo. `run_id` es un resumen determinista del video, modelo, perfil, tracker, versiones, tramo y selección: dos corridas con las mismas entradas efectivas producen el mismo identificador y el mismo CSV byte por byte; cambiar una entrada efectiva cambia el identificador.
- `recorridos.csv` resume cada recorrido: admisión, `present_at_start`, destino, huecos, salto máximo, último punto y motivo de término (`exit_registered`, `track_lost`, `video_end`).

En la corrida local de integración se obtuvieron 42 recorridos, 38 salidas y cuatro recorridos incompletos. Eso reproduce la regresión ajustada; no demuestra exactitud física ni descarta intercambios de identidad.

### Reconstruir el identificador de corrida

`run_id` es el SHA-256 acortado de la semilla canónica. Para que dos corridas produzcan el mismo identificador deben coincidir todas las entradas efectivas:

- contenido del perfil completo (`config_snapshot`), incluidos umbrales y geometría;
- `video_sha256` y `model_sha256` (o ruta si el archivo no existe), detector, variante RF-DETR y dispositivo;
- SAHI efectivo (`sahi_enabled`): combina perfil y `--no-sahi`; el flag crudo no basta porque un perfil puede desactivarlo;
- tracker y sus parámetros, confianza efectiva, `imgsz`, origen de detecciones y versiones de Python/OpenCV/NumPy/SciPy/Ultralytics;
- fps fuente, cuadro inicial, máximo de cuadros y la selección del recorrido (acceso, zonas, grupo, admisión y seguimiento).

Una versión distinta de cualquiera de estas piezas produce otro identificador aunque las trayectorias coincidan. Las corridas históricas anteriores a este registro no incluían `sahi_enabled` efectivo, por lo que su identificador no se reconstruye con la semilla actual.

## Video numerado sin repetir inferencia

Hay dos modos. Para dibujar durante la corrida, quita `--no-save`, elige `--output` y añade `--journey-render`; `--journey-render-style` acepta `full` (render normal completo), `boxes`, `zones` o `clean`, y `--journey-trail-length` controla la estela. El dibujo se hace después de actualizar contador y monitor, por lo que no participa en detección, tracking ni conteo. Sin `--journey-render` el render actual se mantiene igual.

Para regenerar el video después, usa las observaciones y el paquete de la misma corrida. No vuelve a inferir ni a ejecutar tracking:

```bash
env/bin/python -m scripts.render_access_journeys \
  --video assets/glorieta_normal.mp4 \
  --observations output/access-west/observaciones.csv \
  --journey-package output/access-west/recorridos.json \
  --output output/access-west/recorridos-render.mp4 \
  --output-json output/access-west/render-reporte.json \
  --start-frame 5396 --max-frames 4500 \
  --crop 600,150,1450,900 --scale 1.0 \
  --frame-step 2 --style zones --side-panel
```

- `--start-frame` es absoluto, base 1, y no puede preceder la corrida. El reporte conserva `frame_offset` y la equivalencia `relative_frame = source_frame - frame_offset`.
- `--frame-step 2` escribe un cuadro de cada dos y baja el FPS de salida a la mitad, por lo que la velocidad de reproducción se conserva. El overlay se actualiza también en los cuadros no escritos.
- `--crop` y `--scale` se aplican en coordenadas originales a video, puntos, cajas, estelas y zonas. `--side-panel` reserva el panel fuera del video; el área de video sigue midiendo recorte por escala y la salida total se amplía a la derecha. Sin esa opción el panel queda superpuesto.
- Cada recorrido usa un color estable solo como ayuda visual. Las ausencias cortan la estela sin interpolar y marcan una X en el último punto observado. Los tramos originales se limitan a admisión/fin de la comparativa; una salida registrada o un fin de tramo no se marcan como pérdida.
- Una asociación `candidato`/`association_proposed` se dibuja hueca y con estela discontinua; una `association_accepted`/`aceptada` usa trazo sólido con anillo claro. Las series simultáneas no se mezclan aunque compartan número de recorrido.
- El panel muestra acceso, cuadro relativo/absoluto, tiempo original, recorridos en orden de entrada, estado y destino una vez que ocurre la salida. Los estados son `transito`, `salida`, `interrupcion`, `fin tramo` y `pendiente`. Cuando varios vehículos se juntan, las etiquetas se separan y una línea las conecta con el punto real.
- Ctrl+C devuelve 130, cierra el MP4 parcial y escribe el reporte con `status=cancelled`. La interrupción se aplica al terminar el cuadro que ya se estaba escribiendo, por lo que el conteo del reporte y el sondeo del MP4 no quedan desfasados. Un error de entrada, recorte incompatible o escritura devuelve 2 con salida, codec, tamaño y FPS cuando corresponde. El reporte incluye sondeo del archivo (`fps`, cuadros y legibilidad) y los totales del paquete/panel.

El comando valida que el `run_id` de observaciones y paquete coincida cuando ambos lo traen. Las filas del prototipo sin `run_id` también se aceptan; en ese caso el paquete debe representar la misma numeración y el mismo tramo.

## Nivel 1: reproducir el contador desde observaciones fijas

Este modo no corre tracker ni inferencia. Repite las filas originales del CSV contra la geometría de cada perfil. Sirve para aislar cambios de zonas de cambios de tracking.

Perfil inicial:

```bash
env/bin/python -m scripts.replay_access_observations \
  --observations output/validacion-42-Ie8Sjs/observaciones.csv \
  --correspondences output/validacion-42-Ie8Sjs/correspondencias.csv \
  --config output/validacion-42-Ie8Sjs/perfil-completo.json \
  --expected-events output/validacion-42-Ie8Sjs/salidas-base.json \
  --output-json output/access-west/replay-base.json \
  --max-frame 4500 --frame-width 1920 --frame-height 1080
```

Perfil ajustado:

```bash
env/bin/python -m scripts.replay_access_observations \
  --observations output/validacion-42-Ie8Sjs/observaciones.csv \
  --correspondences output/validacion-42-Ie8Sjs/correspondencias.csv \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --expected-events output/validacion-42-Ie8Sjs/salidas-ajustadas.json \
  --output-json output/access-west/replay-ajustado.json \
  --max-frame 4500 --frame-width 1920 --frame-height 1080
```

Cada comando devuelve distinto de cero si cambia un destino, un cuadro de salida, aparece un evento inesperado, falta uno esperado o hay un empate. En la integración local ambos reportaron 30/30 y 38/38 eventos exactos, respectivamente.

El comando también acepta el `observaciones.csv` nuevo exportado por `main.py`. En ese caso toma los números de `journey_number`; las correspondencias son opcionales. Las filas anteriores a la admisión del mismo ID se conservan para reproducir la confirmación de origen.


## Calibración por carril sin repetir inferencia

TODO-043 añade una capa de análisis sobre el configurador. No cambia el detector ni el tracker: usa las observaciones ya exportadas para ver dónde terminaron los recorridos y para comparar dos geometrías.

### Modelo del perfil

Cada zona puede guardar en `zone_roles`:

- `role`: `entry`, `exit` o `transit`. Las entradas y salidas requieren `access`; el tránsito no cuenta como origen ni destino, pero permanece visible para seguir el anillo.
- `lane`: texto libre para separar carriles o sentidos de una misma bocacalle.
- `direction`: nombre de un vector guardado en `directions`. El vector se dibuja en el Paso 2 con "Dibujar vector de sentido" y representa el sentido esperado dentro de la salida. Si la referencia no existe, el perfil no se guarda.

El esquema no limita el mapa a una sola relación: un acceso puede tener varias entradas o salidas y una salida puede recibir vehículos de varios orígenes. Las zonas `transit` no generan rutas; si se solapan con una entrada o salida, la zona de conteo tiene prioridad y el solape queda como aviso geométrico. Dos zonas de entrada/salida solapadas siguen siendo ambiguas.

Cuando una salida tiene `direction`, el contador mide el desplazamiento local del track dentro de esa zona. Solo rechaza la salida si el movimiento es claramente contrario al vector; si no hay vector, movimiento suficiente o evidencia clara, conserva el comportamiento geométrico anterior. Esto evita que un carril adyacente en sentido contrario sume una salida indebida sin convertir una trayectoria curva en rechazo automático.

### Vista de calibración

En el Paso 2 del configurador:

1. Dibuja las zonas de entrada/salida y los tramos de anillo que sean necesarios como `transit`. Mantén la ROI y las exclusiones fuera de esta comparación si no quieres invalidarla.
2. Define roles, acceso, carril y sentido en "Definir entradas y salidas por acceso".
3. Pulsa "Cargar recorridos para calibrar" y elige `recorridos.json`. Si `observaciones.csv` está en la misma carpeta se usa automáticamente; ambos deben pertenecer al mismo `run_id` cuando ese identificador existe.
4. La vista superpone las trayectorias numeradas de los últimos 120 cuadros y una X por incidencia. "Siguiente X" salta al cuadro original y muestra motivo, recorrido y distancia.
5. Edita la copia del perfil y pulsa "Comparar". El diálogo compara el perfil cargado contra la geometría actual con las mismas observaciones, sin inferencia. "Guardar copia calibrada" exige confirmación, escribe una copia, la reabre y comprueba que la comparación tras reabrir no cambie. El perfil original no se sobrescribe.

La capa se recalcula cuando cambian zonas, roles, direcciones o `min_dest_frames`. Las observaciones se indexan por cuadro absoluto para no recorrer todo el CSV en cada redraw.

### Incidencias reportadas

| Motivo | Interpretación operativa |
|---|---|
| `omitted_lane` | El último punto queda fuera de la salida, pero a una distancia menor o igual que el margen configurado; sospecha de carril o polígono omitido |
| `outside_coverage` | El último punto queda lejos de cualquier salida y fuera de las zonas de tránsito definidas |
| `premature_exit` | El track entra en la salida menos cuadros consecutivos que `min_dest_frames` o termina ahí sin registrar salida |
| `reverse_direction` | El desplazamiento local dentro de la salida va claramente contra el vector de sentido asignado |
| `interrupted_in_transit` | El track se pierde dentro de una zona de tránsito; apunta más a continuidad de identidad que a cobertura de salida |

El margen de carril omitido es configurable en CLI (`--lane-margin-px`, 30 por defecto). Las incidencias son hipótesis de inspección, no correcciones automáticas. Si el monitor de cámara reporta deriva o una estimación no fiable, primero aplica el diagnóstico por tramos/referencia de TODO-029: un punto "fuera de cobertura" puede ser geometría desplazada y no una zona faltante.

### Comparación y cobertura por CLI

```bash
env/bin/python -m scripts.compare_access_profiles   --observations output/validacion-42-Ie8Sjs/observaciones.csv   --correspondences output/validacion-42-Ie8Sjs/correspondencias.csv   --before-config output/validacion-42-Ie8Sjs/perfil-completo.json   --after-config output/validacion-42-Ie8Sjs/perfil-ajustado.json   --output-json output/access-west/comparacion-perfiles.json   --frame-width 1920 --frame-height 1080 --fail-on-regression
```

Devuelve 1 con `--fail-on-regression` si desaparece una salida anterior, cambia un destino, hay empate/eventos múltiples o la comparación es inválida. Las salidas nuevas se reportan como ganadas y los cambios solo de cuadro se muestran aparte porque el cierre permite que varíen.

```bash
env/bin/python -m scripts.analyze_access_coverage   --observations output/access-west/observaciones.csv   --journey-package output/access-west/recorridos.json   --config output/validacion-42-Ie8Sjs/perfil-ajustado.json   --output-json output/access-west/cobertura-incidencias.json   --lane-margin-px 30
```

La comparación se invalida cuando cambian video, modelo, modo, ROI, `imgsz`, confianza/filtros, exclusiones o SAHI. Esas entradas ya están horneadas en las observaciones, así que repetir el contador no representaría el perfil nuevo. Cambiar zonas, roles, carriles o vectores de sentido sí es comparable.

### Evidencia de cierre local

Con las observaciones fijas de la regresión oeste, perfil inicial contra ajustado:

- eventos de muestra: 30 → 38;
- ocho salidas ganadas: recorridos 7, 12, 13, 18, 20, 26, 38 y 39;
- cero salidas perdidas, cero cambios de destino y cero empates;
- ocho recorridos conservaron destino pero cambiaron el cuadro de salida (3, 4, 22, 25, 28, 31, 32 y 42), permitido por el criterio;
- comparación no invalidada y `--fail-on-regression` devolvió 0.

Los replays independientes posteriores al cambio de contador siguieron exactos: 30/30 con el perfil inicial y 38/38 con el ajustado. Las pruebas sintéticas cubren carril en sentido contrario, tránsito solo por el anillo, cruce parcial y prioridad de entrada/salida sobre tránsito; ninguno suma una salida indebida.

El análisis de cobertura con el perfil ajustado vigente clasificó cuatro recorridos incompletos como `outside_coverage` (14, 17, 30 y 36). Eso no prueba que falte un carril físico: esos casos también son los fragmentos de identidad de TODO-044 y el perfil no tenía zonas de tránsito del anillo. Sirven como puntos de inspección, no como corrección automática.

## Nivel 2: comparar el tracker desde la caché completa

Después de la corrida normal, este comando compara la muestra fija contra las observaciones automáticas. El emparejamiento es uno a uno por cuadro y posición en el acceso, por lo que no depende de que el ID del tracker se conserve. Reporta entradas faltantes, adicionales y empates sin forzar el total.

```bash
env/bin/python -m scripts.compare_access_journeys \
  --reference-observations output/validacion-42-Ie8Sjs/observaciones.csv \
  --correspondences output/validacion-42-Ie8Sjs/correspondencias.csv \
  --candidate-observations output/access-west/observaciones.csv \
  --reference-events output/validacion-42-Ie8Sjs/salidas-ajustadas.json \
  --candidate-events output/access-west/recorridos.json \
  --output-json output/access-west/comparacion-tracker.json
```

El comando devuelve distinto de cero si falta una entrada, hay empate o adicionales, una entrada no fue admitida, cambian cuadro/destino/existencia de salida o un recorrido tiene varios eventos. Los adicionales se reportan completos; el comparador nunca recorta la muestra automática para forzar 42 parejas. Los eventos múltiples quedan como `multiple_events` para revisarlos en vez de usar el primero en silencio.

Criterios por defecto: ventana de ±10 cuadros y distancia máxima de 6 px en el acceso. Se pueden ajustar con `--frame-tolerance` y `--position-tolerance`. Para cada pareja el reporte conserva error mediano/máximo de posición en los cuadros comunes, estado de admisión, cuadro físico de acceso, cuadro de admisión automática y comparación de destino/cuadro. `admission_frame_difference` es acceso físico menos admisión automática: positivo significa que la zona confirma antes del cruce anotado. `entry_not_admitted` significa que el vehículo existe en el video procesado pero la regla automática no lo incorporó a la muestra.

En la corrida local de integración el reporte fue 42/42 entradas, 38 salidas exactas, cuatro sin salida en ambos lados, sin faltantes, adicionales ni empates. La admisión automática ocurrió entre 6 y 57 cuadros antes del cuadro físico de acceso anotado (mediana aproximada: 12; media: 14.98), conservando exactamente el mismo orden. Es una regresión sobre la misma caché; no es evidencia independiente de exactitud.

## Recuperación opcional de identidad

TODO-044 evalúa fragmentos sin destino contra inicios cercanos sin tocar el aforo. La búsqueda usa ventanas configurables (`--before-frames`, `--after-frames`), mínimo de observaciones, proyección de los últimos cuadros y comparación de velocidad, dirección, tamaño, grupo, carril, solapes, flujo óptico local y apariencia. El flujo y el color se registran como señales auxiliares: no deciden solos.

```bash
env/bin/python -m scripts.recover_identities \
  --observations output/access-west/observaciones.csv \
  --journey-package output/access-west/recorridos.json \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --output-dir output/access-west/recuperacion \
  --mode diagnostic
```

- `--mode diagnostic` es el valor por defecto: evalúa y reporta sin modificar el conteo.
- `--mode suggestions` conserva el aforo original y escribe `propuestas-observaciones.csv` con las continuaciones propuestas en estilo `proposed`.
- `--mode recovery` aplica solo enlaces aceptados, escribe `observaciones-recuperadas.csv` y `recorridos-recuperados.json` sin sobrescribir los archivos originales. Una sugerencia pendiente nunca suma una ruta.
- El reporte incluye `variants` para comparar sin recuperación, solo sugerencias y recuperación habilitada sobre la misma caché, además de asociaciones, alternativas, motivos de rechazo y huecos del mismo ID.

En la regresión local con la misma caché se obtuvieron 38 eventos sin recuperación y con sugerencias, y 42 con recuperación. Los cuatro recorridos recuperados fueron 14, 17, 30 y 36; no se perdieron eventos ni aparecieron empates. Los recorridos 14, 17 y 36 tienen candidatos que inician 1, 8 y 1 cuadros antes del corte; el 30 inicia 41 cuadros después. El recorrido 20 conserva un hueco de 18 cuadros del mismo ID con aviso de desacuerdo de flujo (18.65 px). Evidencia y límites en [IDENTITY_RECOVERY_2026_12_18](../RESEARCH/IDENTITY_RECOVERY_2026_12_18.md).

## Auditoría de recorridos y decisiones humanas

TODO-045 amplía `scripts/review_incomplete_tracks.py`: cuando recibe `--journey-package` delega en `scripts/review_access_journeys.py`, que abre una corrida, filtra, ordena por riesgo y exporta reportes por recorrido. El modo anterior de tracks sin destino sigue funcionando con `--results` y `--tracks-csv`.

```bash
env/bin/python -m scripts.review_access_journeys \
  --journey-package output/access-west/recorridos.json \
  --observations output/access-west/observaciones.csv \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --identity-report output/access-west/recuperacion/report.json \
  --candidate-package output/access-west/recuperacion/recorridos-recuperados.json \
  --reference-dir output/validacion-42-Ie8Sjs \
  --results-json output/access-west/results.json \
  --video assets/glorieta_normal.mp4 \
  --output-dir output/access-west/auditoria
```

Filtros disponibles: `--access`, `--lane`, `--destination`, `--cause`, `--journey-number` y `--track-id` (estos dos repetibles). Sin filtros se muestran también los recorridos sin alertas. Cada caso incluye `risk_score` y `risk_reasons`, incidentes separados por tipo (corte de identidad, hueco, salida, fin), asociación de identidad, candidatos, resultado candidato si se entrega, y momentos `antes`, `durante` y `despues` por incidente con cuadro relativo y original.

Desde las correcciones del review de `00065b6`:

- El foco de un recorrido sin salida es el corte de identidad (último cuadro original e inicio del candidato), no el final del hueco más largo; los huecos quedan como incidentes separados. El clip del incidente principal cubre ambos extremos del corte aunque el candidato aparezca decenas de cuadros después, y distingue al ID original (rojo) del candidato (naranja) con leyenda.
- Las marcas solo dibujan observaciones exactas del cuadro mostrado; dentro de un hueco o después del último punto el recorte se centra en la última posición previa y se rotula "sin observacion".
- La procedencia se verifica antes de calcular, exportar o decidir: `run_id` de observaciones y paquete, desplazamiento e intervalo de cuadros, sha256 del video, insumos del reporte de identidad y derivación del paquete candidato (corrida madre, parámetros y asociaciones). Un cruce incompatible termina en error con código 2. Los archivos históricos sin firma requieren `--allow-unprovenanced` y el reporte queda rotulado `legacy`. El paquete recuperado debe regenerarse con esta versión para que lleve derivación.
- La reconciliación con `results.json` compara cuadro, origen y destino por recorrido y alimenta `consistent`; se separan `internal_consistent` y `external_consistent`.
- El cruce con `comparativa-42.csv`, `cortes.csv` y `huecos-42.csv` usa la identidad de entrada (correspondencias y posiciones de la referencia) y reporta intercambios de admisión con ambos números; los huecos recorren la unión de claves con cobertura temporal y numérica separadas.
- Registrar una decisión exige que el recorrido exista en la variante y el candidato en las observaciones; deshacer exige revisor.

Salidas:

- `report.json` y `report.md`: panel, eventos, matriz OD, reconciliación, diferencias base/candidato y tabla de casos.
- `casos.csv`: resumen filtrado y ordenado por riesgo.
- `casos/<N>/reporte.json` y `reporte.md`: reporte por recorrido.
- `casos/<N>/*-limpio.jpg` y `*-marcado.jpg`: recortes de antes, durante y después. Con `--export-clips` se agregan `clip-limpio.mp4` y `clip-marcado.mp4`.
- `reconciliacion.csv` y `diferencias-candidato.csv` cuando hay referencias o paquete candidato.

Las decisiones humanas se guardan aparte en `decisiones.json` (o `--decisions`). Solo se crean al registrar una acción explícita con revisor y motivo; `reviewed=true` exige `--reviewed` y nunca se activa automáticamente en el reporte. Se puede reabrir el directorio sin perder decisiones ni sobrescribir la corrida original:

```bash
env/bin/python -m scripts.review_access_journeys --journey-package ... --observations ... --config ... \
  --output-dir output/access-west/auditoria --record-journey 14 --record-decision confirmed \
  --reviewer "Nombre del revisor" --motive "Revisado en video limpio y marcado" --reviewed --decisions-only

env/bin/python -m scripts.review_access_journeys --journey-package ... --observations ... --config ... \
  --output-dir output/access-west/auditoria --undo-decision d0001 --reviewer "Nombre del revisor" --decisions-only
```

Deshacer una decisión reactiva la anterior si existía y conserva el historial. El archivo de decisiones registra `run_id`, versión de corrida, revisor, fecha, motivo y `reviewed`; rechaza mezclar corridas o versiones distintas. La referencia ciega de TODO-028 y los archivos de la corrida no se modifican.

Evidencia local en [JOURNEY_AUDIT_2026_12_18](../RESEARCH/JOURNEY_AUDIT_2026_12_18.md).

## Qué no está cubierto

- La recuperación automática está apagada por defecto; los enlaces aceptados en la regresión no fueron validados por un revisor humano.
- Las sugerencias pendientes no suman rutas.
- El color o la apariencia no deciden solos; el flujo solo agrega avisos y no bloquea una asociación geométricamente compatible.
- Una salida exacta en la regresión no implica que el destino físico sea correcto. La aceptación requiere la referencia humana de TODO-028 y las métricas de TODO-030/TODO-031.
