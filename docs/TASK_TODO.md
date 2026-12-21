# Tareas pendientes: detección de autos y rutas

Única lista de pendientes. Lo ya comprobado está en [VERIFIED_STATE.md](GUIDES/VERIFIED_STATE.md); lo completado, por mes, en [TASK_COMPLETED/](TASK_COMPLETED/). Pruebas manuales: [MANUAL_VALIDATION.md](GUIDES/MANUAL_VALIDATION.md).

Las tareas sin `added:` son heredadas, de fecha desconocida.

## Antes del ciclo de validación visual: orden y limpieza · 2026-12-21

Decisión del responsable: primero ordenar carpetas, salidas y documentos; después retomar la herramienta del operador (TODO-060 a TODO-063) sobre una base estable.

## TODO-064 · Estructura por cliente, proyecto y vuelo, y limpieza `added: 2026-12-21`

**P0 · Rama `docs/validacion-visual-aforo` (PR #43).** Antes todo caía en `output/` plano (113 entradas, 2.4 GB) y los videos sueltos en `assets/`.

- [x] Limpieza de `output/` aprobada por el responsable: de 113 entradas a 16, 2.4 GB → 1.0 GB, más 87 MB de renders en la raíz. Quedan la evidencia congelada, las cachés, los reportes de review y `aerial_low_conf.sqlite` (`make replay-aerial`).
- [x] `clients/<cliente>/projects/<proyecto>/flights/<vuelo>` con `scripts/project.py` y `main.py --project`; perfiles por proyecto; videos, cachés, corridas y revisiones por vuelo. Guía: [PROJECTS.md](GUIDES/PROJECTS.md).
- [x] Videos registrados como vuelos sin duplicarlos: los del disco externo se enlazan y los locales se trasladaron. Los de prueba ajenos al cliente van en `demos`. `assets/` conserva `mask.png` y enlaces de compatibilidad. Se retiraron del repositorio `traffic_cam.mp4` y `graphics*.png`, y se borraron `archive/` y cinco perfiles de `config/` sin uso.
- [x] Documentación al día: README, [VERIFIED_STATE.md](GUIDES/VERIFIED_STATE.md) con resumen vigente y notas anteriores archivadas, índice de reviews, `scripts/README.md`.
- [ ] Que el configurador Tk, el asistente y el anotador lean y guarden en el vuelo.
- [ ] Nombre definitivo del proyecto piloto (hoy `glorieta-piloto`) y fechas de cada vuelo.

## TODO-065 · Revisión de pruebas automatizadas `added: 2026-12-21`

**P1.** 81 archivos en `tests/`, varios por ronda de review (`test_review*_regressions.py`). Agrupar por módulo, quitar las que solo cubren comportamiento retirado, mantener cada regresión que todavía atrapa un fallo (comprobado revirtiendo el cambio). La suite no puede bajar su cobertura funcional.

## TODO-066 · Medición sobre la duración real del video y calles simples `added: 2026-12-21`

**P0 · Criterio del responsable.** Nunca habrá ciclos completos largos: el sistema toma el video que se entregue, con su duración.

- [ ] Por zona, registrar el cuadro y hora del primer vehículo observado como inicio de medición y el último como fin. El informe declara la ventana efectiva de cada acceso.
- [ ] Mismo flujo para una calle (dos sentidos, carriles, giros) además de glorieta. El tipo de sitio decide la plantilla de zonas y de reporte.

## TODO-067 · Ubicación con OpenStreetMap `added: 2026-12-21`

**P2 · Diferenciador.** Ubicar el sitio del video en OpenStreetMap: nombres reales de calles, avenidas y sentidos. Asociar cada acceso del perfil a una vía OSM y georreferenciar el cuadro (puntos de control imagen → mapa). Respetar licencia y atribución de OSM.

## TODO-068 · Visualización 3D de recorridos `added: 2026-12-21`

**P2 · Diferenciador, después de TODO-067.** Escena three.js sobre la base OSM con los recorridos detectados reproducidos en el tiempo, conteos por acceso y filtros por origen, destino y grupo. Datos solo desde los paquetes exportados; marcar qué está verificado por humano.

## TODO-069 · Reportes de resultados por estudio `added: 2026-12-21`

**P1.** Informe compartible por proyecto y análisis: calles, entradas, salidas, matriz origen-destino, ventana efectiva, cobertura, pendientes y nivel de verificación (automático, corregido, referencia humana). HTML/PDF más CSV/JSON. Base: exportaciones de TODO-063.

## Ciclo de validación visual del aforo · 2026-12-21

**Primera entrega para el operador.** Desde la interfaz, elegir una entrada y un intervalo, contar sobre el video limpio y comprobar cada diferencia con el sistema. Empezar con ligeros de Oeste. Conservar la [validación independiente](GUIDES/INDEPENDENT_VALIDATION.md) y el tramo reservado. Mantener estables detector, tracker y reglas de recuperación durante la medición.

| Orden | Entrega | Demostración que debe poder hacer el operador |
|---|---|---|
| 1 · TODO-060 | Contar y revisar una calle | Abrir un total, ver cada paso y registrar también un vehículo omitido |
| 2 · TODO-061 | Reconciliar y medir | Resolver las dos pasadas a ciegas y comparar con el sistema por vehículo |
| En paralelo sobre calibración · TODO-062 | Configurar más calles | Elegir otro acceso y todos sus destinos con el mismo video |
| 3 · TODO-063 | Analizar la glorieta | Consultar ambos sentidos de la matriz y conocer qué quedó sin verificar |

Las dos pasadas de TODO-028 pueden avanzar con el anotador existente. Reutilizar sus archivos. La revisión asistida muestra predicciones y sirve para corregir un aforo operativo. La validación independiente mide el error de la versión original contra una referencia humana cerrada. Identificar el modo y la procedencia en pantalla y en cada exportación.

## TODO-060 · Contar y verificar una calle desde el video `added: 2026-12-21`

**P0 · Primera demostración funcional.** Reutilizar `scripts/annotate_minute.py`, `scripts/review_access_journeys.py` y los recorridos exportados de TODO-041 y TODO-045. Diseñar el flujo para operar sin terminal ni edición de CSV.

- [ ] Abrir un paquete y comprobar clip, perfil, corrida y límites. Mostrar acceso, grupo, intervalo de admisión, seguimiento posterior y cuadro original. Alternar reproducción lenta, pausa, avance y retroceso por cuadro, zoom y salto a una marca. Conservar las coordenadas originales.
- [ ] En **conteo ciego**, mostrar solo video y geometría neutra. Un botón o tecla registra cada entrada con clave propia y cuadro. Permitir deshacer, cambiar grupo, marcar controles, destino o último avistamiento y continuar una sesión. Ocultar predicciones, recuentos automáticos y la otra pasada. Distinguir conteo simple de entradas y referencia de trayectorias con controles suficientes.
- [ ] En **revisión asistida**, mostrar total original, revisados, pendientes y total corregido por separado. Abrir un total para recorrer sus casos. Un clic salta al video antes del cruce, con accesos directos a entrada, controles, huecos y cierre. Permitir ocultar trazos y ver el clip continuo, incluidos intervalos sin detecciones.
- [ ] Confirmar, descartar un falso positivo, señalar duplicado o cambio de identidad, corregir clase o destino y **agregar un omitido desde un cuadro cualquiera**. Guardar motivo, autor, fecha, cuadro y valor anterior y nuevo. Permitir deshacer y reanudar sin duplicar cambios. Conservar intactos las predicciones, la evidencia y las pasadas ciegas.
- [ ] Distinguir salida observada, visible al corte, pérdida de seguimiento y destino indeterminado. Mostrar último punto, cuadro y motivo aun cuando el destino sea desconocido. No inferir una salida por proximidad o dirección. Separar presentes al inicio y entradas tardías. Alargar el seguimiento en una versión nueva sin extender la admisión ni alterar la original.

**Prueba de aceptación.** En un ejemplo sintético, tres entradas automáticas incluyen un duplicado y falta un vehículo real. Al quitar el duplicado y agregar el omitido, el total sigue en tres. Deben quedar visibles ambas diferencias. Uno de los tres sigue en la fila al corte. La matriz acredita dos destinos y muestra un pendiente. Al prolongar el video, resolver ese caso sin contar otra entrada. Cerrar, reabrir y deshacer conserva los originales.

## TODO-061 · Reconciliar las pasadas y explicar las diferencias de aforo `added: 2026-12-21`

**P0 · Completa el flujo de TODO-028 y TODO-030.** Reutilizar `scripts/verify_annotation_passes.py`, `carcounter/independent_evaluation.py` y `scripts/evaluate_independent_minute.py`.

- [ ] Aplicar al verificar las mismas dimensiones, cuadros y corte de admisión que al evaluar. Rechazar en modo oficial el paquete incompleto, las coordenadas fuera de imagen y las sesiones pendientes. Incluir la regresión de un control con X igual o mayor al ancho.
- [ ] Comparar A y B sin predicciones. Mostrar ambas marcas sobre el video sincronizado, diferencias en cuadros, controles, clase y destino, entradas sin pareja y empates. Sugerir correspondencias uno a uno sin usar destino ni exigir claves iguales. Permitir corregir el emparejamiento, conservar dos vehículos próximos o dejar el caso indeterminado con motivo.
- [ ] Generar una tercera referencia con historial reversible y vínculo a ambas fuentes. El revisor resuelve o justifica cada discrepancia y firma alcance, fecha y huellas. Solo una acción humana puede establecer `reviewed=true`. Conservar A y B. Una referencia modificada requiere nueva versión y firma.
- [ ] Después del cierre, abrir la comparación humano, base y recuperación con las mismas tolerancias y filtros. Mostrar aciertos, omisiones, sobrantes, errores de destino o identidad y casos sin evidencia. Abrir el video desde cualquier diferencia. Separar entradas, continuidad de identidad y aforo por ruta. Publicar numeradores, denominadores, exclusiones y criterios acordados de TODO-031.

**Prueba de aceptación.** Dos autos cercanos con destinos intercambiados conservan los totales por salida, pero se ven los dos errores individuales. Un vehículo presente solo en B puede recuperarse en la referencia. Una revisión asistida no puede firmarse como pasada ciega. Sin controles verificables, la identidad queda sin evaluar.

## TODO-062 · Compartir la configuración de accesos entre mapa, anotador y conteo `added: 2026-12-21`

**P0 · Extiende TODO-033 y TODO-043.** Preparar un segundo acceso en calibración mientras se valida Oeste. Condicionar la aceptación de nuevas calles a la revisión de TODO-031.

- [ ] Usar un perfil versionado común para zonas, nombres, carriles, sentidos, retornos y movimientos permitidos. Reutilizar el editor y la validación geométrica. Generar el plano neutro y las opciones de salida desde el perfil, sustituyendo los tres destinos fijos. Admitir destino observado fuera del catálogo con nota para revisión.
- [ ] Comprobar el sentido al entrar y salir, el tránsito esperado y las salidas prematuras. Probar cola detenida, arranque, roce de zona, sentido contrario, retorno y vuelta completa. Señalar recorridos incompatibles para revisar. Acordar cuándo un reingreso constituye un viaje nuevo.
- [ ] Empezar por Derecha superior y contrastar con Derecha inferior. Confirmar sobre el video los límites y sentidos físicos, incluidos los posibles accesos laterales. Conservar el anillo visible. Reutilizar la caché compatible y comparar la corrida conjunta con el filtro de cada origen. Registrar diferencias por recorrido.

**Prueba de aceptación.** Configurar otra entrada y un cuarto destino sin modificar código. El mismo cruce se puede anotar, reproducir y consultar en la matriz. El perfil anterior sigue abriendo los paquetes congelados. Cualquier cambio de geometría queda identificado y se valida en otro tramo.

## TODO-063 · Explorar y verificar el aforo de la glorieta por intervalo `added: 2026-12-21`

**P1 · Integra TODO-029, TODO-031 y TODO-032.** Usar el mismo criterio de selección en mapa, tabla, lista de vehículos y exportación.

- [ ] Filtrar por horario de entrada, acceso, destino, carril, grupo, estado y versión. Seleccionar una fila para ver hacia dónde salieron o una columna para saber de dónde llegaron. Cada celda abre los recorridos de TODO-060. Mantener accesibles las entradas con destino desconocido.
- [ ] Separar eventos globales del tramo y recorridos admitidos en la ventana. Para cada selección conciliar admitidos con salidas y cierres sin destino, cada recorrido una sola vez. Mostrar aparte exclusiones y discrepancias. Tratar de forma explícita los límites entre intervalos consecutivos y las salidas posteriores a la admisión.
- [ ] Registrar por acceso los intervalos de circulación observados y si el ciclo semafórico se vio completo, parcial o es desconocido. Distinguir cero observado, tramo sin visibilidad y muestra insuficiente. Evitar extrapolar una fase parcial a una hora. Probar varios ciclos cuando haya material y revisar deriva de cámara y cortes entre tramos.
- [ ] Exportar matriz y detalle en CSV y JSON más un informe legible con filtros, huellas, decisiones, cobertura y resultados por grupo. Separar conteo original, corregido y referencia humana. Probar en material independiente con parámetros congelados y señalar rutas sin evidencia suficiente.

**Prueba de aceptación.** En dos ventanas consecutivas una calle permanece detenida en la primera y circula en la segunda. Un auto entra al final de la primera y sale en la segunda. Se acredita una vez en su ventana de entrada al consultar recorridos. El evento de salida conserva su hora real. Los totales por fila y columna coinciden con los casos visibles y exportados. Una fase parcial queda identificada en el informe.

## Orden del ciclo

**Ciclo de recorridos del 2026-12-18.** Integrar el seguimiento desde un acceso hasta las salidas de la glorieta. Empezar con ligeros del oeste y hacer visible cada pérdida. La primera entrega debe reproducir los recorridos desde el proyecto, sin scripts temporales ni correcciones manuales.

| Orden | Tarea | Resultado necesario |
|---|---|---|
| Previo | TODO-040 | Verificar el mismo video, perfil, ROI y SAHI en vista previa y ejecución |
| 1 | TODO-041 → TODO-042 | Reproducir la muestra fija, exportar sus observaciones y generar el video con OpenCV |
| 2 | TODO-043 con TODO-033 y TODO-031 | Calibrar accesos y comparar zonas sobre trayectorias idénticas |
| 3 | TODO-044 con TODO-030 | Proponer continuaciones y evaluar la recuperación sin duplicar recorridos |
| 4 | TODO-045 | Revisar incidencias y rastrear cada decisión hasta el cuadro original |
| En paralelo desde el inicio | TODO-028 | Preparar la referencia humana independiente y reservar un segundo tramo |
| Antes de aceptar | TODO-030 y TODO-031 | Medir identidad y origen/destino y entregar el paquete de revisión |
| Según errores observados | TODO-032 | Medir omisiones del detector y probar cambios aislados con referencia humana |
| Condicional P0 | TODO-029 | Geometría coherente cuando se mueve la cámara |
| En paralelo con pruebas humanas | TODO-033 | Configurador utilizable y parámetros persistentes |
| Después de TODO-033 | TODO-037 | Rediseño del flujo de configurador y wizard (fase B) |
| Después de TODO-028 | TODO-038 | Costo de SAHI por tile sin cambiar clases ni aforo |
| Después de exactitud | TODO-023 / TODO-024 | Rendimiento y formatos con beneficio medido |
| Operación opcional | TODO-034 | Cron activado y verificado desde entorno permitido |
| Opcional | TODO-036 | Replay y control de cámara desde el wizard |

La [propuesta de aceptación del aforo](GUIDES/COUNTING_SCOPE.md#criterio-de-aceptación-propuesta) se confirma con la primera referencia humana. La cobertura de destinos y la continuidad de identidad se miden aparte. Se difieren la separación de frontend y API, el procesamiento remoto, el cambio de modelo y la identificación por color hasta tener esta comparación.

## Ciclo de correcciones del review de `00065b6` `added: 2026-12-18`

El review completo de los PR #31 a #35 reprodujo los resultados declarados (42 recorridos, 38 salidas ajustadas, 4 interrupciones, 42 con recuperación, 600 pruebas) y dictaminó **solicitar cambios antes del cierre**: 7 hallazgos de severidad alta (A1–A7) y 8 de severidad media (M1–M8), cada uno con reproducción y criterio de corrección. El informe y las evidencias quedaron en `output/review-00065b6/` (local, no versionado). Orden de corrección:

| Orden | Tarea | Resultado necesario |
|---|---|---|
| 1 | TODO-046 | Auditoría y decisiones confiables: foco correcto, marcas con observación real, corridas aisladas, perfil protegido |
| 2 | TODO-047 | Conteo base corregido: sentido lento, caducidad de IDs consistente, validez de calibración completa |
| 3 | TODO-048 | Recuperación aislada: sin apropiación de eventos ajenos, resúmenes consistentes, proyecciones acotadas |
| 4 | TODO-049 | Regresiones por hallazgo, cierre del panel en vivo y paquete para la validación independiente |

Mantener la recuperación automática apagada por defecto. No usar llegar a 42 como criterio de éxito; una duda queda pendiente de revisión. En paralelo se puede seleccionar el minuto reservado y levantar la referencia humana ciega (TODO-028), pero sin activar la recuperación por defecto ni acreditar precisión hasta cerrar este ciclo.

## Prueba de regresión del acceso oeste

El prototipo usó YOLOv8l VisDrone, ByteTrack, filtros y contador del proyecto. La selección, el registro por cuadro, el video y la auditoría se ejecutaron fuera de la aplicación. El segundo perfil se calibró viendo el mismo tramo. **38/42 (90.5 %) mide cobertura de salida en una muestra seleccionada por entrada.** Queda pendiente medir vehículos omitidos, intercambios de identidad y destinos erróneos con referencia independiente.

| Comprobación sobre las mismas observaciones | Perfil inicial | Perfil ajustado |
|---|---:|---:|
| Ligeros de referencia | 42 | 42 |
| Derecha superior | 11 | 19 |
| Derecha inferior | 8 | 8 |
| Norte | 9 | 9 |
| Diagonal izquierda | 2 | 2 |
| Con destino / sin destino | 30 / 12 | 38 / 4 |

El único cambio fue ampliar la cobertura de un carril en la salida superior derecha. De los 38 con destino, 15 tienen observación en cada cuadro, 14 presentan huecos máximos de 1 a 9 cuadros y 9 de 10 a 18. Hay 54 huecos en el conjunto de 42. Los cuatro cortes conservan el estado de incompletos aunque exista un candidato.

**Material local de prueba.** En `output/validacion-42-Ie8Sjs/`, abrir `informe.md` y `recorridos-42.mp4`. El paquete `datos-42.zip` incluye perfiles, observaciones, comparativa, correspondencias, eventos y recortes. La caché `detecciones.sqlite` y el video original son insumos separados. Quien trabaje desde otro equipo necesita acceso privado a estos archivos. Mantener datos, videos, pesos y cachés fuera de Git. Usar ejemplos sintéticos en las pruebas versionadas.

## TODO-041 · Reproducir y exportar recorridos por cuadro `added: 2026-12-18`

**P0 · Primera entrega.** Partir de `main.py`, `carcounter/detection_cache.py`, `carcounter/track_events.py` y `carcounter/export.py`. El registro de cambios de estado de `TrackObservationLog` no contiene todas las posiciones.

- [x] Separar ventana de admisión y tiempo adicional de seguimiento. Elegir acceso, sentido, grupo y tramo. Admitir una vez por entrada confirmada, con orden estable para cruces simultáneos. Conservar a quienes aún circulan al cerrar la admisión y excluir nuevas llegadas del informe de la muestra. Distinguir presente al inicio, pérdida y fin del video.
- [x] Conservar dos modos de evaluación. Para la regresión, fijar los 42 por `correspondencias.csv` y comprobar el cruce por cuadro y posición si cambian los IDs. Para uso normal, seleccionar todas las entradas automáticamente sin depender de esa lista ni conocer el destino. Reportar faltantes, adicionales y empates sin forzar el total.
- [x] Exportar opcionalmente las observaciones a medida que se procesan, en coordenadas originales. Incluir corrida, cuadro relativo y `source_frame`, tiempo, ID del tracker, número de muestra, centro, caja, clase y grupo. Conservar también IDs fuera de la muestra para buscar continuaciones. Mantener compatibles los CSV actuales y calcular por separado el resumen por recorrido, sus huecos y el motivo de término.
- [x] Registrar versiones, firmas de video/modelo, perfil efectivo, FPS, límites del tramo y opciones. Repetir con `--replay-detections`, `--start-frame 5396` y `--max-frames 4500` sobre el original, con un minuto de admisión y unos 90 s adicionales. Verificar `source_frame = frame + 5395`. La prueba usó `imgsz=896`, confianza 0.10, SAHI apagado y `cross_class_nms_iou=0.7`. Rechazar cachés incompatibles.
- [x] Automatizar la comparación de dos niveles. Primero reproducir el contador desde `observaciones.csv` con las filas originales desde su inicio y ambos perfiles. Después correr el tracker desde la caché completa y explicar cualquier diferencia por vehículo. Distinguir ambos resultados de una inferencia nueva.

**Cierre técnico.** Un comando documentado por modo, sin depender de archivos temporales. Sobre observaciones fijas, cotejar por vehículo, destino y cuadro con `salidas-base.json` y `salidas-ajustadas.json`. Probar empates, bordes temporales y repetición determinista. Separar los eventos de todo el video de los de la muestra.

Implementación y comandos: [GUIDES/ACCESS_JOURNEY_REGRESSION.md](GUIDES/ACCESS_JOURNEY_REGRESSION.md). La admisión sigue la máquina de estados del perfil; la calibración fina del cruce físico quedó en TODO-043 y sus correcciones del review en TODO-047.

## TODO-042 · Video de recorridos con OpenCV `added: 2026-12-18`

**P0 · Depende de TODO-041.** Extender el dibujo de `carcounter/drawing.py` y la ejecución desde `main.py`. Compartir la lectura de resultados con el wizard de TODO-037.

- [x] Ofrecer una opción de render en la corrida y otra para regenerar el video desde observaciones, eventos y video original sin volver a inferir. Permitir ejecución sin ventana. Mantener el render actual disponible.
- [x] Dibujar un punto o círculo numerado, estela reciente y color estable por recorrido. El color solo identifica visualmente la trayectoria. Permitir mostrar cajas, zonas o imagen limpia para contrastar. Respetar BGR/RGB, escala, recorte y desplazamiento de la ROI.
- [x] Mostrar acceso, cuadro, tiempo original, lista por orden de entrada, estado y destino. Separar en tránsito, salida registrada, interrupción y fin del tramo. Interrumpir el trazo durante una ausencia, marcar con X el último punto perdido y distinguir una asociación propuesta de una aceptada.
- [x] Conservar velocidad y sincronía al reducir cuadros de presentación. Reportar inicio del render y equivalencia con el original. Verificar legibilidad con autos juntos, cancelación, archivo reproducible y diagnóstico cuando falle la escritura.

**Cierre técnico.** El panel final concuerda por vehículo con CSV y JSON. Activar o desactivar el dibujo deja idénticos los eventos. En la regresión ajustada se ven los 42, incluidas las cuatro interrupciones, sin posiciones inventadas.

## TODO-043 · Calibrar la cobertura por carril `added: 2026-12-18`

**P0 · Usa TODO-041 y los controles de TODO-033.** Ampliar `setup_panels/step2_zones.py` y `carcounter/geometry_validation.py` sobre las validaciones existentes de TODO-031.

- [x] Permitir planear un origen con una o varias salidas, o varios orígenes hacia una salida. Guardar exclusiones, sentido, accesos y destinos del análisis. Mantener visible el anillo necesario para conservar identidad. Filtrar rutas en el reporte sin eliminar el tránsito necesario para seguirlas.
- [x] Superponer en la vista de calibración trayectorias y últimos puntos sin destino sobre varios cuadros. Avisar de carriles omitidos, salida prematura, zonas en sentido contrario y puntos fuera de cobertura. Mostrar el motivo y el cuadro para inspección. Si la cámara desplaza la geometría, aplicar el diagnóstico de TODO-029.
- [x] Editar una copia del perfil, guardar, reabrir y comparar los eventos antes/después por recorrido con las mismas observaciones. Exigir confirmación para aplicar cambios. Si cambia la ROI o la inferencia, invalidar la comparación que requiera otra caché.

**Cierre técnico.** Reproducir los ocho destinos adicionales sin perder ni cambiar los otros 30 destinos. Comparar también sus cuadros de salida, que pueden variar. Probar carril adyacente en sentido contrario, vehículo que solo circula por el anillo y cruce parcial. Ninguno debe sumar una salida indebida.

## TODO-044 · Evaluar y recuperar fragmentos de identidad `added: 2026-12-18`

**P0 · Extiende TODO-030 después de fijar la geometría.** En `carcounter/track_review.py`, `find_id_switch_candidates` solo busca inicios posteriores al último cuadro y hasta 10 cuadros después por defecto. Los cuatro casos observados quedan fuera de esa búsqueda.

- [x] Diferenciar hueco con el mismo ID, dos IDs simultáneos, fragmento posterior, cambio de vehículo bajo el mismo ID, salida fuera del polígono y fin del tramo. Usar el registro de `carcounter/tracking.py` junto con las observaciones y conservar la causa desconocida cuando falte evidencia.
- [x] Evaluar por separado solapamientos y ausencias. Como referencia experimental, la búsqueda exploró inicios desde 15 cuadros antes hasta 50 después, al menos 20 observaciones del candidato y distancia menor de 15 px a la proyección de los últimos 20 cuadros. Hacer configurables las ventanas según FPS y escala. Medir sensibilidad antes de elegir valores por defecto.
- [x] Comparar posición proyectada, velocidad, dirección, tamaño, grupo y carril. En solapamientos contrastar cajas y trayectorias simultáneas. Evaluar flujo óptico local de OpenCV y apariencia como señales adicionales. Registrar desacuerdo o falta de textura y evitar que el color o el flujo decidan solos.
- [x] Resolver competencia uno a uno, impedir ciclos, reutilización de fragmentos y mezcla de trayectorias incompatibles. Si varias opciones son plausibles, enviar a revisión. Guardar IDs originales, candidato, evidencia, alternativas y motivo de aceptación o rechazo.
- [x] Empezar en modo diagnóstico sin tocar el aforo. Implementar la recuperación como opción desactivable, con ID de recorrido separado de los IDs originales. Reprocesar las observaciones asociadas en orden, resolver cuadros solapados una sola vez y preservar origen y reglas de permanencia. Conservar resultados originales y derivados. Una sugerencia pendiente nunca suma una ruta.
- [x] Probar los autos 14, 17 y 36 con inicio del candidato 1, 8 y 1 cuadros antes del corte, y el 30 con inicio 41 cuadros después. En el 20, comprobar que un hueco de 18 cuadros con el mismo ID y desacuerdo de flujo de unos 20 px genera aviso. Añadir negativos con fila detenida, autos similares, cambio de carril, doble candidato y destino ya contado.

**Cierre técnico.** Comparar sin recuperación, solo sugerencias y recuperación habilitada sobre la misma caché. Las dos primeras variantes conservan exactamente el aforo. Medir enlaces correctos, falsos y ambiguos, pérdidas y duplicados. Mantener la recuperación automática apagada por defecto hasta validar sus efectos en el tramo reservado. Encontrar cuatro candidatos no acredita cuatro recuperaciones.

## TODO-045 · Auditoría de recorridos y entrega para revisión `added: 2026-12-18`

**P0 · Integra TODO-042 a TODO-044.** Ampliar `scripts/review_incomplete_tracks.py` y conectar la revisión con los resultados del flujo actual. El rediseño general sigue en TODO-037.

- [x] Abrir una corrida y filtrar por acceso, carril, destino, número, ID y causa. Incluir casos con destino pero con huecos o indicios de intercambio. Ordenar por riesgo y permitir inspeccionar también recorridos sin alertas.
- [x] Mostrar antes, durante y después en video limpio y con marcas. Poder ir al cuadro original, comparar candidatos e identificar el hueco más largo. Exportar recortes y reporte por recorrido. Contrastar con `cortes.csv`, `huecos-42.csv` y `comparativa-42.csv`.
- [x] Guardar decisiones humanas por separado con revisor, fecha, motivo, versión de corrida y opción de deshacer. Reabrir sin perder decisiones ni sobrescribir los datos de origen. Solo el revisor humano puede marcar `reviewed=true`. Mantener independiente la referencia ciega de TODO-028.
- [x] Entregar instrucciones reproducibles, versiones, perfiles, resultados base y candidato, diferencias por auto, MP4, incidencias abiertas y ejemplos de errores. Ejecutar `env/bin/python -m pytest -q`, pruebas de escritorio y replay sobre la misma caché. Verificar compatibilidad con líneas, direcciones, zonas, grupos EPS y exportaciones anteriores.

**Cierre para revisión.** Otra persona puede reproducir la corrida, ubicar cada incidente y reconciliar panel, eventos y matriz origen/destino. Documentar aparte resultados de regresión, validación humana y limitaciones pendientes. La aceptación de exactitud corresponde a TODO-028, TODO-030 y TODO-031.

## TODO-046 · Proteger la revisión visual y los datos de auditoría `added: 2026-12-18`

**P0 · Primera entrega del ciclo de correcciones.** Hallazgos A1, A2, A3, A7, M2, M3, M4 y M6 del review de `00065b6`. Archivos: `carcounter/journey_audit.py`, `carcounter/journey_audit_video.py`, `carcounter/journey_audit_compare.py`, `carcounter/journey_review_store.py`, `scripts/review_access_journeys.py`, `scripts/recover_identities.py`, `setup_panels/access_calibration_ui.py`.

- [x] Enfocar el incidente correcto (A1). Separar el mayor hueco del corte de identidad: con asociación, el foco es el corte (último cuadro original e inicio del candidato), no el final del hueco más largo. Una ficha por incidente. Exportar desde antes del primero de ambos extremos hasta después del último, con marcas distintas para ID original y candidato. Los cuatro pares reales (14, 17, 30, 36) deben verse completos en su clip; el del 30 cubre el inicio del candidato 41 cuadros después del corte.
- [x] Dibujar solo posiciones observadas (A2). La posición anterior centra el recorte pero no se dibuja como si fuera del cuadro mostrado. Caja únicamente con observación exacta; rotular ausencias, predicciones y candidatos. Verificar JPG y cada cuadro del clip dentro de un hueco y después del último punto.
- [x] Verificar procedencia antes de calcular, generar medios o guardar decisiones (A3). Cruzar run_id de observaciones contra paquete, intervalo, desplazamiento, video y perfil efectivo, reutilizando la comprobación del render. Rechazar cruces incompatibles con error explícito. El formato histórico sin firma solo en un modo explícito y trazable. Las decisiones del original y del recuperado no comparten versión: la derivación registra corrida madre, parámetros y asociaciones.
- [x] Proteger el perfil original al guardar la copia calibrada (A7). Impedir el mismo archivo incluidas rutas equivalentes y enlaces. Validar primero en un temporal y reemplazar solo el destino permitido tras la verificación. Distinguir guardar un perfil pendiente de comprobar de certificar una comparación válida; no certificar cuando la comparación está invalidada. Probar cancelación, ruta original, fallo de validación y cambio de ROI.
- [x] Reconciliación externa real (M2). Comparar destino, origen y cuadro con `results.json` por recorrido; detectar eventos huérfanos y totales incompletos; distinguir consistencia interna y externa. Un destino alterado nunca reporta `consistent=true`.
- [x] Cruzar referencias por identidad, no por número de admisión (M3). Los números 15/16 intercambian IDs entre muestras; consumir el mapa de correspondencias y el emparejamiento por entrada, preservar ambos números y separar cambio de admisión de cambio de vehículo.
- [x] Revisar todos los huecos (M4). Recorrer la unión de claves de ambos archivos, informar datos ausentes y separar cobertura temporal y numérica; hoy solo 19 de 54 pares comparan flujo. Probar dos huecos en un auto y un hueco nuevo en un auto que no tenía.
- [x] Decisiones sin huérfanos (M6). Validar existencia del recorrido y del candidato en la variante antes de registrar; exigir revisor al deshacer; impedir registros en la carpeta de otra corrida.

**Cierre técnico.** Los cuatro clips contienen los dos extremos; cero cajas atribuidas a cuadros sin observación; errores explícitos ante archivos incompatibles; el perfil original no puede sobrescribirse; una regresión versionada por hallazgo.

## TODO-047 · Corregir el conteo base direccional y la caducidad `added: 2026-12-18`

**P0 · Segunda entrega del ciclo de correcciones.** Hallazgos A5, M1 y M7. Archivos: `carcounter/access_routes.py`, `carcounter/counting.py`, `carcounter/runtime.py`, `carcounter/journey_replay.py`, `carcounter/access_calibration.py`. Comparar sobre la misma caché con la recuperación apagada; explicar cualquier cambio por vehículo y conservar las referencias históricas.

- [x] Sentido lento (A5). Mantener pendiente el destino con vector calibrado hasta tener dirección fiable; separar indeterminado de compatible. Un vehículo a 1 px/cuadro en sentido contrario no suma salida. Probar lento en ambos sentidos, detenido, reanudación y oscilación. Conservar la política de perfiles sin vector.
- [x] Caducidad consistente (M1). Replay y ejecución conservan el ID durante el mismo tiempo; compartir el avance de cuadro y rechazar modos no soportados. Unificar el orden de deduplicación (y/x del replay directo contra ID primario de `identity_apply`). Prueba combinada de `directions` e `identity_map` con sentido inverso, solapamiento y caducidad.
- [x] Validez de calibración completa (M7). Diferenciar cambios que requieren inferencia, repetir tracker o solo contar; `tracker.match_thresh` invalida la comparación porque las observaciones traen IDs del tracker anterior. Verificar el perfil contra el manifiesto, detectar salidas prematuras ya contadas y no bloquear el hilo de Tk durante los dos replays.

**Cierre técnico.** Los casos lentos y de caducidad reproducidos en pruebas; la comparación de perfiles declara qué invalidez aplica; mismos 38 eventos de la regresión o explicación por vehículo.

## TODO-048 · Aislar la versión recuperada `added: 2026-12-18`

**P0 · Tercera entrega del ciclo de correcciones.** Hallazgos A4, A6 y M5. Archivos: `carcounter/identity_recovery.py`, `carcounter/identity_apply.py`, `carcounter/identity_signals.py`, `scripts/recover_identities.py`, `carcounter/journeys.py`, `carcounter/journey_video.py`. Comprobar cada recorrido por cuadro, señal, destino, grupo y tiempo.

- [x] Sin apropiación de eventos ajenos (A4). Excluir antes de decidir todo candidato con entrada independiente o destino registrado en la corrida completa, no solo en la muestra: hoy el conjunto de IDs contados procede de los recorridos seleccionados pero el contador completo se reproduce después (57 eventos globales contra 38 seleccionados). El caso sintético del review conserva el evento del segundo ID y deja al primero sin salida.
- [x] Resúmenes consistentes (A6). Calcular resumen, auditoría y render sobre la misma secuencia canónica acotada; preservar procedencia y grupo en el CSV derivado (hoy 932,990 filas con `group` vacío); mantener separado el original; rechazar derivados incompletos. Equivalencia de todos los campos y del último punto, no solo del número de eventos. Los puntos aceptados después de la salida no pasan al render (512 en los cuatro recorridos).
- [x] Proyecciones acotadas (M5). Comprobar límites de imagen, ROI y exclusiones antes de aceptar; derivar situaciones dudosas a revisión. Medir por separado el error de flujo antes de habilitarlo como criterio; la apariencia se registra pero no decide sola.

**Cierre técnico.** La versión derivada registra corrida madre, parámetros y asociaciones con versión propia. Un candidato con evento ajeno nunca se apropia de otra entrada. Las filas derivadas conservan grupo y procedencia, y los resúmenes de los cuatro recuperados concuerdan con sus CSV.

## TODO-049 · Regresiones por hallazgo y preparación de la validación independiente `added: 2026-12-18`

**P0 · Cuarta entrega del ciclo de correcciones.** Hallazgo M8 y cierre del ciclo. Prepara TODO-028, TODO-030 y TODO-031 sin sustituir la revisión humana.

- [x] Cierre del panel en vivo (M8). Presentar el cierre a partir del resumen final o etiquetar el panel como provisional; el render offline define el estado final. Hoy una pérdida queda en "tránsito sin señal" en el video en vivo.
- [x] Errores degradados explícitos (M8). Propagar fallo de dibujo, cuadro ilegible, falta de espacio y escritura fallida; el resultado incompleto se comunica en el manifiesto. Completar los parámetros de `tests/test_calibration_background.py` y fallar ante excepciones de hilos (`KeyError: cross_class_iou` en `setup_panels/calib_tests.py`).
- [x] Una regresión versionada por hallazgo A1–A7 y M1–M8: cada prueba sintética falla antes de la corrección y pasa después.
- [x] Documentar los comandos con sus manifiestos para la nueva revisión; rotular resultados históricos por rama o commit; unificar la raíz de ejemplo de la guía de regresión; registrar las opciones necesarias para reconstruir la semilla de IDs.
- [x] Preparar el paquete de validación independiente: minuto reservado sin solapamiento ni reutilización para ajustes, etiquetado en dos pasadas sobre imagen limpia, límites acordados antes de evaluar (intercambios de identidad, uniones erróneas, aforo por ruta y grupo) y comparación de base/sugerencias/recuperación contra las mismas etiquetas, incluidos omitidos, duplicados, entradas limítrofes e indeterminados.

**Cierre técnico.** Suite completa sin excepciones silenciosas; comandos reproducibles entregados con manifiestos; el sistema queda listo para la validación humana en video nuevo sin recalibrar.

## TODO-050 · Compatibilidad de velocidad en tráfico detenido `added: 2026-12-18`

**P1 · Encontrado verificando el minuto reservado; no bloquea la validación, la informa.** La recuperación de identidad mide la compatibilidad de velocidad con un ajuste lineal sobre los últimos 20 cuadros. En tráfico que se detiene y arranca — el caso normal de esta glorieta — el ajuste del track terminado queda dominado por ruido de posición y la razón de velocidades divide ruido entre números pequeños.

Caso real documentado en el minuto reservado (`run-44136300b4f1`): el recorrido 28 (track 410) permaneció detenido 35 segundos en la fila dentro del anillo, arrancó y se perdió en el cuadro 2,359. El track 1048 aparece en el cuadro 2,350 y durante diez cuadros simultáneos ambos registran posiciones a 2-5.4 píxeles de distancia (mediana 3.08, IoU medio 0.559) — proximidad que respalda un duplicado probable pero no establece la identidad física ni justifica unir automáticamente; la confirmación corresponde a la revisión humana. El ajuste del 410 da 0.056 px/cuadro (apenas sobre el mínimo de 0.05) contra 0.189 del candidato; la razón 3.4x supera el tope de 2.5 y el enlace quedó rechazado por `velocidad_incompatible` pese a la evidencia de solape. La dirección conservadora es la correcta (la duda quedó para revisión humana, riesgo 100 en la auditoría), pero por la razón equivocada: la velocidad no informa cuando el vehículo arranca desde detención.

- [ ] Cuando el track terminado queda bajo el mínimo de velocidad o cerca de él, la razón y el ángulo de velocidad no son medibles: no deben rechazar; registrar `arranque_desde_detencion` y derivar a revisión.
- [ ] Valorar el solape simultáneo consistente (posiciones a pocos píxeles en varios cuadros compartidos) como evidencia positiva en la decisión, no solo su ausencia como no-rechazo. Hoy el solape que coincide no suma nada.
- [ ] Regresión versionada con el caso 410/1048: ventana de ajuste, umbrales y evidencia de solape documentados.
- [ ] No aplicar retroactivamente al minuto reservado ni a la regresión del primer minuto: sus paquetes quedan congelados con la lógica vigente al generarse; la comparación documenta la versión de reglas usada.

**Cierre técnico.** La velocidad solo decide cuando ambos extremos se mueven de forma medible; los casos de arranque se resuelven por solape, apariencia y flujo, o quedan pendientes.

## TODO-051 · Correcciones del evaluador independiente (segundo review) `added: 2026-12-18`

**P0 · Quinta entrega del ciclo.** Hallazgos R1-R6 del segundo review (`output/review-d6e8671/INFORME.md`, local). El evaluador medirá si el sistema funciona: sus propios errores invalidarían la medición. El reviewer reproduce cada caso con datos sintéticos; cada corrección exige su regresión versionada.

- [x] R1: emparejamiento global uno a uno por entrada, acceso y controles, sin usar destino para elegir. Un recorrido se usa una sola vez. Separar coincidencia potencial de evidencia real de duplicado, unión o intercambio. Casos del reviewer: dos vehículos separados por controles dan dos aciertos y cero anomalías; dos humanos a un píxel con un solo recorrido nunca dan dos aciertos.
- [x] R2: matrices de aforo humano y sistema construidas independientemente con origen, destino y grupo propios. Discrepancias de clasificación reportadas aparte. Regla de borde acordada antes de emparejar: `present_at_start` es limítrofe siempre. Reconciliación entre matriz, eventos únicos, excluidos y limítrofes.
- [x] R3: exigir evidencia suficiente. Dos controles distintos y válidos para acreditar continuidad; validar orden, rango de cuadros, coordenadas, grupo, acceso y salida de la referencia; tiempo de salida no evaluable sin cuadro humano; enlaces solo se acreditan para la misma clave humana en ambas variantes, con control suficiente y sin ambigüedad; datos faltantes producen veredicto no evaluable; impedir sobrescritura de registros con el mismo número.
- [x] R4: procedencia unificada antes de calcular o escribir en recuperación y evaluación. Manifiesto con firmas y completitud vinculando paquete, CSV, perfil, video, intervalo y variante; reporte de enlaces verificado contra la misma derivación; pruebas sintéticas claramente rotuladas; verificación de versión y acuerdo de criterios para resultados de aceptación; ningún proceso automático marca validaciones humanas.
- [x] R5: decisiones humanas restringidas a candidatos del incidente, o propuesta humana nueva explícita con evidencia y motivo. Incluir IDs de filas aceptadas de una recuperación.
- [x] R6: comandos de reproducción corregidos: replay a carpeta nueva sin sobrescribir congelados con verificación de hashes antes y después; evaluación admite recuperación con cero enlaces como variante idéntica explícita; auditoría del derivado documentada con `--identity-report` y `--candidate-package`; conteos de VERIFIED_STATE rotulados por commit.

**Cierre técnico.** Los casos del reviewer pasan como regresiones versionadas; la evaluación del minuto no corre hasta tener referencia reconciliada con el evaluador corregido. TODO-050 queda posterior a la línea base, con negativos de dos vehículos en cola, carriles contiguos y fragmentos con otra entrada; si se usa el recorrido 28 para ajustar la regla, se reserva otro tramo para aceptarla.

## Auditoría de código y video: 2026-10-30

395 pruebas aprobadas. Replay de 300 frames: 282 IDs y seis cruces; 150 tracks tienen diez observaciones o menos. Las medianas de ancho y alto de las cajas por track son 13 y 16.85 px: describen predicciones, no todos los vehículos ni su precisión. El recorte de la demo cubre un sector del anillo, no rutas completas. No hay un porcentaje humano de exactitud acreditado.

Se conserva la arquitectura detector → tracker → eventos/OD. [SAHI](https://arxiv.org/abs/2202.06934) es pertinente para objetos pequeños; [ByteTrack](https://arxiv.org/abs/2110.06864) aprovecha cajas débiles para mantener identidad. Esos artículos no validan nuestros pesos ni videos. BoT-SORT aquí rechaza ReID y su compensación no transforma zonas. El zoom de pantalla no cambia la inferencia; recortar conserva escala pero no recupera detalle perdido.

El [orden del ciclo vigente](#orden-del-ciclo) incorpora la prueba posterior del acceso oeste. Entrenar pesos o cambiar captura solo si los errores medidos lo justifican.

## TODO-040: Coherencia de video, perfil y activación de SAHI `added: 2026-10-30`

**Prioridad:** P0. **Estado:** video, SAHI y referencia geométrica corregidos; ver avance técnico en el archivo mensual. Evidencia en [2610](TASK_COMPLETED/2610.md).

`make run` fuerza por defecto `glorieta_test1min.mp4`, mientras el perfil local `config/config.json` referencia `glorieta_fast.MP4`, con otro encuadre. Además, sin `sahi.enabled`, GUI carga `false`, runtime y `AppConfig` asumen `true`. Un mismo perfil puede producir geometría incorrecta o distinta inferencia según el punto de entrada.

- [x] Perfil vinculado por SHA-256 al video y al frame calibrado; rechaza otra escena aunque tenga igual resolución. El monitor usa ese frame cuando está habilitado.

**Cierre:** mismas opciones efectivas para el mismo perfil y ninguna sustitución implícita del video calibrado. La validación de encuadre requiere metadatos de referencia adicionales.

## TODO-028: Referencias humanas de detección y rutas

**Prioridad:** P0. **Estado:** herramientas implementadas (ver [2609](TASK_COMPLETED/2609.md)), dataset humano no completado. Es requisito de aceptación para TODO-031, TODO-032 y TODO-030.

**Objetivo:** medir detección y aforo por separado sobre el mismo material, con procedencia verificable. Una predicción del modelo nunca es automáticamente verdad humana.

Muestreo temporal, manifiesto de procedencia y protección de anotaciones implementados: [avance 2026-10-31](TASK_COMPLETED/2610.md). Tiempo nominal por FPS; no equivale a PTS en video de FPS variable. La referencia humana continúa pendiente.
El parser rechaza formas incompatibles y cajas inválidas en vez de omitirlas: [avance 2026-10-31](TASK_COMPLETED/2610.md). La conversión de polígonos requiere revisión humana en el editor.
- [ ] Seleccionar escenas con autos pequeños, tráfico denso, oclusiones, bordes de ROI, fondo sin autos y vehículos estacionados; incluir más de un tramo.
- [ ] Separar tramos usados para ajustar parámetros de los usados para aceptar el cambio; evitar usar imágenes casi iguales como validación independiente.
- [ ] Reservar otro minuto de admisión fuera de los 4500 cuadros ya analizados, con margen posterior suficiente para seguir las salidas. Fijar antes del ensayo el tramo, perfil, geometría, modelo, tracker, reglas de asociación y tolerancias. Si se recalibra con ese material, reservar un tramo nuevo para aceptar.
- [ ] Sobre el original sin marcas, asignar una clave humana por auto y anotar acceso, carril, cuadro de entrada, puntos de control dentro del anillo, salida y cuadro final. Incluir omitidos, autos sobre el borde inicial y salidas posteriores al minuto. Separar casos indeterminables y explicar su tratamiento en los denominadores. Evaluar motos y pesados aparte del ensayo de ligeros.
- [ ] Corregir todas las cajas/clases del alcance en LabelMe u otro editor compatible; añadir también autos omitidos. Registrar revisor, fecha y alcance antes de marcar `flags.reviewed=true`.
- [ ] Contar eventos humanos independientemente del overlay: frame, ruta/sentido, clase y casos incompletos; no copiar eventos predichos a la referencia.
- [ ] Acordar márgenes al inicio/final del tramo y el trato de vehículos que ya están dentro del encuadre.
- [ ] Contar eventos humanos con grupos EPS en dos pasadas o por dos personas y reconciliar diferencias antes de `reviewed=true`.
- [ ] Confirmar o ajustar con esa referencia la [propuesta de aceptación](GUIDES/COUNTING_SCOPE.md#criterio-de-aceptación-propuesta) y fijar la tolerancia temporal según FPS y confirmación.
- [ ] Guardar ejecución de evaluación real con perfiles y reportes; no usar porcentajes de ejemplo como resultado.

**Archivos relevantes:** `scripts/extract_validation_frames.py`, `scripts/pre_label_frames.py`, `scripts/evaluate_pipeline.py`, `carcounter/validation.py`, `scripts/validate_routes.py`. **Entregable:** imágenes, anotaciones revisadas, manifiesto, referencia de eventos y reporte. `data/` y `output/` están ignorados por Git; acordar copia de respaldo del dataset sin subir videos ni datos por defecto.

**Pruebas manuales:** PRUEBA-02, PRUEBA-04 y PRUEBA-08. La integración visual con LabelMe y funciones opcionales de asistencia no se ha verificado. No se promete tiempo de anotación ni ganancia de precisión por usar un asistente.

## TODO-032: Calidad de detección de autos `added: 2026-09-14`

**Prioridad:** P0. **Depende de:** TODO-028. **Estado:** detector compartido implementado; mejora de precisión real sin acreditar.

**Especificación:** separar falsos positivos del fondo, autos omitidos, cajas duplicadas y clase errónea. Revisar autos pequeños/ocluídos, vehículos estacionados y bordes de ROI. El modelo de referencia es VisDrone y no debe interpretarse con IDs de clase COCO. Medir en especial los cruces entre grupos EPS: combi detectada como `van`, pickup como `truck`, remolques y patines sin clase ([COUNTING_SCOPE.md](GUIDES/COUNTING_SCOPE.md#donde-el-modelo-y-el-criterio-eps-no-coinciden)).

**Archivos relevantes:** `carcounter/detection.py`, `carcounter/detector.py`, `carcounter/constants.py`, `carcounter/calibration.py`, `scripts/evaluate_pipeline.py`, `tests/test_detection.py`, `tests/test_pipeline_profile.py`.

- [ ] Revisar primero errores concretos sobre datos humanos; no elegir configuración por máximo número de cajas.
- [ ] Comparar confianza global/por clase, filtros geométricos, `imgsz`, ROI y SAHI variando un factor cada vez.
- [ ] Medir precisión, recall y F1 de `car` y de las demás clases del alcance, separando localización de clasificación y mostrando TP/FP/FN.
- [ ] Probar autos próximos y límites de tiles antes de aceptar NMS más agresivo; documentar si elimina autos distintos.
- [ ] Probar consenso de clase contra etiquetas humanas. La clase se congela tras el primer conteo; documentar errores persistentes y decidir si hace falta otro criterio.
- [ ] Hacer configurable por perfil el mapeo clase → grupo (`settings.class_groups`, con `CLASS_GROUPS` como valor por defecto).
- [ ] En la referencia humana anotar también el tipo visible (auto, van, combi, pickup, remolque) y, con la matriz de confusión, decidir con datos a qué grupo van `van` y `truck`.
- [ ] Evaluar pesos alternativos o entrenamiento solo cuando los errores medidos justifiquen el costo, con tramos reservados de validación.

**Entregable:** perfil candidato, matriz de experimentos, imágenes de errores y reporte contra referencia revisada. Qué cambios exigen otra caché: [DETECTION_TUNING.md](GUIDES/DETECTION_TUNING.md#grabar-una-vez-y-repetir-sin-inferencia).

**Prueba manual:** PRUEBA-02. **Cierre:** mejora en las métricas acordadas sin ocultar vehículos válidos mediante recortes/exclusiones. Un auto estacionado detectado no es por sí mismo falso positivo.

## TODO-033: Validación del configurador y calibración `added: 2026-09-14`

**Prioridad:** P0 para que el revisor pueda probar. **Estado:** lógica probada, GUI sin validar en escritorio. La auditoría del 2026-09-15 encontró defectos de pérdida de datos, dibujo, autosave y lanzamiento desde el wizard; fase A y ronda 2 corregidas y verificadas con ventanas ocultas (ver [2609](TASK_COMPLETED/2609.md)), falta la verificación visual. El rediseño del flujo queda en TODO-037.

**Archivos relevantes:** `setup.py`, `setup_panels/calib_tests.py`, `setup_panels/step1_calibration.py`, `setup_panels/step2_preview.py`, `setup_panels/step3_sahi.py`, `carcounter/app_config.py`.

- [ ] Abrir el configurador en el escritorio y confirmar carga del video/modelo del perfil, controles visibles y desplazamiento lateral.
- [ ] Verificar en escritorio lo corregido en la fase A de UI (2026-09-15): zoom ajustado al abrir, ROI visible con zoom y pan, espacio dentro de nombres sin activar pan, pausar el preview y dibujar sobre ese frame, rangos de filtros visibles en la barra lateral, mensajes de validación al guardar, diálogo de checkpoint después de cargar el perfil.
- [ ] Verificar el wizard en escritorio: "Configurar zonas" abre el configurador con el perfil elegido y al volver informa si se guardó; "Ejecutar" crea la carpeta de corrida, "Cancelar" detiene el proceso y un error muestra las últimas líneas del log; los botones caben en la ventana.
- [ ] Verificar en escritorio lo corregido en la ronda 2 (2026-09-15): dibujar y quitar la ROI de inferencia arrastrando sobre el video y confirmar que se guarda y se relee; abrir con `--model` explícito y comprobar que el perfil no lo pisa; cargar un perfil sin `sahi.enabled` y confirmar que SAHI queda apagado; guardar un perfil sin tocar el tracker y comparar que no cambió ningún campo.
- [ ] Verificar en escritorio el preview corregido: muestra cajas sobre el frame inferido, espera sin avanzar mientras calcula y descarta resultados de sesiones canceladas. Un error detiene la reproducción y conserva el diagnóstico.
- [ ] Verificar en escritorio el wizard de la ronda 2: "Ejecutar" con un perfil inválido avisa qué corregir en vez de lanzar la corrida; sin perfil preseleccionado; el resumen del Paso 3 muestra modo, geometría, video, modelo y ROI; "Cancelar" cierra un configurador abierto tras confirmar.
- [x] Pruebas de calibración (Probar YOLO, Vista Global, Probar muestras) en segundo plano: la ventana responde, el mismo botón pasa a "Cancelar prueba" y el resultado se descarta si se cancela o cambia video, frame, modelo o perfil. Probe con ventana oculta: peor ciclo de Tk 11 ms con una inferencia simulada de 2.5 s ([avance](TASK_COMPLETED/2610.md)).
- [ ] Verificar en escritorio las pruebas de calibración en segundo plano: cancelar, cambiar de frame durante la prueba y repetir sin que se pierda el aviso de estado.
- [ ] Verificar muestras de distintos frames, correspondencia uno a uno y aplicación explícita de filtros desde cinco muestras.
- [ ] Guardar/reabrir una copia y comparar modelo, ROI, muestras, confianza, clases, SAHI y parámetros de tracker; registrar cualquier campo perdido.
- [ ] Verificar limpieza de muestras/filtros y cambio de modelo sin reutilizar resultados visuales de otro detector.
- [x] Registrar y restaurar el frame calibrado; el monitor habilitado compara contra esa referencia. Compensación de movimiento sigue en TODO-029.
- [ ] Contrastar preview y ejecución con idéntico perfil y frames, sin confundir una muestra parcial con recall de toda la escena.

**Prueba manual:** PRUEBA-05. **Cierre:** recorrido visual reproducible, persistencia comprobada y perfil usado en runtime identificable. No se afirma que haya controles GUI para todos los flags de CLI.

## TODO-034: Activación controlada del cron local `added: 2026-09-14`

**Prioridad:** secundaria; no bloquea pruebas de detección/rutas.

- [ ] Ejecutar consulta real de cuota desde terminal permitida y confirmar cuenta/modelo utilizados sin exponer credenciales.
- [ ] Instalar conservando otros trabajos, comprobar `crontab -l` y registrar la fecha efectiva de inicio.
- [ ] Observar una ejecución real enfocada en detección/rutas y comprobar informe, exclusión mutua, omisión por falta de cuota y pausa de futuras ejecuciones.
- [ ] Confirmar que el sandbox `workspace-write` de Codex permite `git push` y `gh pr create`; si no, que el script cree rama, push y PR tras la ejecución.

**Límite actual:** cron no instalado. El entorno del agente bloqueó `crontab` y el estado SQLite de Codex bajo `~/.codex`. No asumir autoactivación, cuota disponible o encendido del equipo. Procedimiento: [RECURRING_CODE_REVIEW_CRON.md](GUIDES/RECURRING_CODE_REVIEW_CRON.md).

## TODO-030: Validación de eventos y continuidad de IDs `added: 2026-09-07`

**Prioridad:** P0. **Estado:** exportación y evaluador temporal implementados; comparación humana de trackers pendiente. **Depende de:** TODO-028.

**Archivos relevantes:** `carcounter/counting.py`, `carcounter/tracking.py`, `carcounter/export.py`, `scripts/validate_routes.py`, `tests/test_route_validation.py`, `tests/test_counting_regressions.py`.

- [ ] Revisar pérdidas de ID en oclusiones, cambios de ID cerca de líneas/zonas y IDs duplicados del mismo auto.
- [ ] Con zonas del tramo oficial, correr `make review-tracks` y clasificar a mano la causa de cada track perdido y de los primeros candidatos a cambio de ID (oclusión, imagen poco clara, geometría o tracker).
- [ ] Reducir la fragmentación ([cifra actual](GUIDES/VERIFIED_STATE.md)): comparar `track_buffer`, umbrales y BoT-SORT midiendo fragmentación y rutas completas con `make review-tracks`.
- [x] NMS sin clase: `settings.cross_class_nms_iou` (apagado por defecto) quita la caja de menor confianza de otra clase sobre el mismo vehículo, con pruebas y `scripts/compare_cross_class_nms.py`. Replay de 300 frames: 282 a 120 tracks, 150 a 5 cortos, 83 a 0 candidatos de cambio de ID y los mismos seis eventos con umbrales de 0.2 a 0.8. Sin referencia humana no demuestra exactitud; candidato 0.7 pendiente de TODO-028 ([informe](RESEARCH/CROSS_CLASS_NMS_2026_10_31.md)).
- [ ] Registrar desde `UltralyticsTracker` los tracks perdidos, removidos y creados por frame, para detectar cambios de ID sin heurística de distancia.
- [x] Exportar `source_frame` en eventos y campos `*_source_frame` en tracks; conservar los frames relativos para compatibilidad.
- [ ] Comparar ByteTrack y BoT-SORT sobre una caché común; variar un parámetro por experimento y registrar parámetros efectivos. `with_reid=true` no está soportado en el wrapper actual.
- [ ] Añadir referencia de identidad física por auto para casos ambiguos; el evaluador actual solo empareja ruta/clase/tiempo, no valida identidad.
- [ ] Comparar las variantes de TODO-044 con la misma referencia, emparejando entradas uno a uno sin usar el destino para decidir la pareja. Medir fragmentaciones, intercambios, uniones erróneas, duplicados y rutas correctas por identidad. Inspeccionar desacuerdos aunque los totales por salida coincidan.
- [ ] Distinguir con evidencia duplicación, falso positivo, clase errónea y desfase temporal; no llamar duplicado a toda predicción sin pareja.
- [ ] Revisar el fallback de clase `car` de SORT cuando no hay asociación con una detección; definir y probar tratamiento de clase desconocida.
- [ ] Acordar tratamiento de repetición de una misma ruta, vuelta completa y reingreso antes de ampliar el conteo actual por ID.

**Entregable:** tabla por variante con video/hash/tramo, FP/FN/F1, cambios de ID revisados, eventos sin pareja y casos visuales. **Pruebas manuales:** PRUEBA-03, PRUEBA-04 y PRUEBA-08. **Cierre:** mejora sobre casos humanos reservados para validación, sin regresión en rutas o clases relevantes.

## TODO-031: Rutas completas para la presentación `added: 2026-09-14`

**Prioridad:** P0. **Estado:** la integración de TODO-041 a TODO-045 quedó en `main` (`00065b6`); persisten las correcciones del review (TODO-046 a TODO-049) y la validación humana. **Depende de:** TODO-028, TODO-030 y TODO-029 si la cámara desplaza el encuadre.

**Objetivo:** contar origen y destino de autos que completan el trayecto visible, sin confundir un cruce de línea con una ruta completa.

**Especificación:** definir bocacalles y sentidos del alcance; guardar un perfil separado en modo `zones`; ubicar zonas donde entrar/salir sea inequívoco, sin invadir el anillo. La ROI debe cubrir observaciones de origen, tránsito y destino. Documentar las zonas solapadas, autos presentes al inicio/final, retornos y vueltas múltiples. Regla actual del contador en [ROUNDABOUT_GUIDE.md](GUIDES/ROUNDABOUT_GUIDE.md#ubicar-zonas-de-origen-y-destino); cualquier cambio de política requiere implementación y pruebas explícitas.

**Archivos relevantes:** `setup_panels/step2_zones.py`, `carcounter/config_io.py`, `carcounter/runtime.py`, `carcounter/counting.py`, `tests/test_counting_regressions.py`.

- [ ] Guardar mapa de rutas permitidas, ROI y zonas en un perfil distinto al ejemplo de una línea.
- [x] Validación geométrica (`carcounter/geometry_validation.py`): zonas y líneas fuera de la ROI (las direcciones solo validan coordenadas), coordenadas inválidas, cubiertas por exclusiones y zonas solapadas, con qué corregir; los casos sin salida bloquean `validate()`, los parciales avisan ([avance](TASK_COMPLETED/2610.md)).
- [ ] Destinos prematuros: detectar una zona de salida que se alcanza antes de completar el tránsito esperado; la validación geométrica actual no lo cubre.
- [x] Probar sintéticamente A→B, salida sin permanencia suficiente y trayectoria incompleta; falta contrastar con video revisado.
- [x] Entradas y salidas por acceso mediante `zone_roles`, editor en configurador y pruebas de retorno entre polígonos distintos del mismo acceso.
- [ ] Comparar eventos y matriz origen/destino contra revisión humana del mismo video y tramo.
- [ ] Reportar por separado entradas detectadas sobre entradas humanas, destinos registrados sobre entradas seleccionadas y recorridos correctos de principio a fin sobre recorridos humanos evaluables. Mostrar numeradores, denominadores, FP/FN y casos sin resolver por ruta y grupo. Aplicar el criterio de aforo acordado y documentar por separado los límites aceptables de identidad antes del ensayo.
- [ ] Repetir la evaluación en el minuto reservado con perfil congelado. Entregar al review la comparación por vehículo de la base y la variante, fallos abiertos y recomendación de mantener, desactivar o ampliar la recuperación. Condicionar la expansión a más accesos a esta revisión.
- [x] Matriz origen/destino por grupo EPS en CSV (`--output-od-group-csv`, `od_by_group.csv` en el wizard), derivada de los mismos eventos que `routes_by_group` ([avance](TASK_COMPLETED/2610.md)).
- [ ] Entregar video, JSON con eventos, CSV de tracks/OD y reporte de rutas revisadas, sin presentar IDs como autos.

**Pruebas manuales:** PRUEBA-04 y PRUEBA-06. **Cierre:** rutas del alcance revisadas, incidentes clasificados y umbrales acordados alcanzados; no basta conservar los cruces de una sola línea.

## TODO-029: Movimiento de cámara y geometría del conteo `added: 2026-09-07`

**Prioridad:** P0 cuando afecta el tramo presentado. **Estado:** monitor implementado (ver [2609](TASK_COMPLETED/2609.md)); corrección geométrica pendiente. Mediciones de deriva en [VERIFIED_STATE.md](GUIDES/VERIFIED_STATE.md). En el video completo, contra el frame de las 3:00: estable (casi siempre 5 px o menos) entre 1:30 y 9:30; 0.1 a 9 px dentro del tramo oficial; de 19 bajando a 5.5 px antes de 1:15 y 5 a 13 px después de 9:44 ([detalle](GUIDES/COUNTING_SCOPE.md#estabilidad-del-dron-en-el-video-completo)).

**Especificación:** elegir un sistema de referencia único para imagen, cajas, ROI, exclusiones y zonas/líneas. Comparar estabilizar imágenes antes de inferencia frente a transformar coordenadas; documentar qué se hace en bordes sin cobertura y cómo afecta la firma de caché. No reutilizar una caché incompatible ni aplicar dos compensaciones inconsistentes. La compensación del tracker BoT-SORT no mueve las zonas de conteo.

- [ ] Pedir a EPS o al operador los archivos originales del dron (`DJI_*.MP4` y `.SRT`) de cada vuelo: los videos actuales perdieron la telemetría por frame al exportarse ([detalle](GUIDES/COUNTING_SCOPE.md#metadatos-del-video)).
- [ ] Perfil con varios tramos: guardar en un solo perfil el rango de frames, el frame de referencia y la geometría de cada tramo, y que `main.py` cambie de geometría al pasar de tramo, para contar el video completo en una sola pasada sin perder los tracks en los cortes.
- [ ] Una sola geometría para todo el video: transformar zonas, líneas y exclusiones por frame con la similitud estimada respecto al frame donde se dibujaron, y rechazar los frames sin estimación fiable.
- [ ] Mantener sincronizados detección, tracking y geometría durante la corrección elegida.
- [ ] Rechazar cambios de escena, correspondencias insuficientes y regiones sin cobertura; explicar el motivo en la salida.
- [ ] Calibrar tolerancia con casos revisados, no elevarla para ocultar el fallo.
- [ ] Comparar FP/FN y eventos antes/después sobre el mismo tramo humano, incluyendo estabilidad de los puntos físicos de entrada/salida.

**Prueba manual:** PRUEBA-07. **Cierre:** mejora medida de las rutas afectadas y rechazo verificable cuando no se puede mantener el encuadre. El control de 5 px es experimental y está desactivado por defecto.

## TODO-036: Replay y control de cámara desde el wizard `added: 2026-09-14`

**Prioridad:** P2. El resto del trabajo heredado se cerró (ver [2609](TASK_COMPLETED/2609.md)).

- [ ] `python -m carcounter` no expone `--record-detections`/`--replay-detections` ni `--camera-max-drift-px` (este último sí se toma de `settings.camera_max_drift_px` del perfil) y solo muestra el código de salida de `main.py`, no el motivo del fallo.

## TODO-037: Rediseño del flujo de configurador y wizard (fase B) `added: 2026-09-15`

**Prioridad:** P1, después de corregir los defectos de fase A y de la revisión en escritorio (TODO-033). **Evidencia:** auditoría de UI del 2026-09-15 (configurador, wizard y prueba dinámica con ventanas ocultas).

- [ ] Configurador en pasos EPS: perfil y fuente, exclusiones, zonas de entrada/salida por acceso, validar detección (opcional), tracking y reglas de conteo, resumen y guardar. La región de inferencia ya se dibuja y se edita desde el Paso 1 (ronda 2).
- [ ] Controles para campos que hoy solo se copian del perfil: `camera_max_drift_px`, `min_origin_frames`, `min_dest_frames`, `min_crossing_frames`, `match_thresh`, tolerancia por línea.
- [ ] Confianza por clase generada desde las clases del modelo cargado (incluye bicycle, tricycle) en vez de sliders fijos car/moto/bus/truck/van.
- [x] Prueba global muestra descartes por clase, confianza, tamaño y exclusión, con motivo y contador. Fuera de ROI no hay inferencia ni cajas que mostrar.
- [ ] Verificar visualmente la cuadrícula SAHI calculada sobre la ROI.
- [ ] Sidebar con scroll de rueda y acciones principales fijas fuera del scroll; seleccionar un elemento carga su nombre y permite renombrar; deshacer también en exclusiones y `Command-z` en macOS.
- [ ] Wizard: paso de perfil al inicio con resumen y `AppConfig.validate()`; paso de resultados con resumen, "Abrir carpeta", "Revisar tracks" (`review_incomplete_tracks.py`) y "Validar rutas" (`validate_routes.py`).
- [ ] Wizard: opciones de corrida faltantes (inicio y máximo de frames, SAHI, dispositivo, sin ventana, grabar o repetir caché, deriva de cámara); cubre también TODO-036.

## TODO-038: Costo de SAHI por tile y su efecto en las clases `added: 2026-09-15`

**Prioridad:** P1, después de la referencia humana (TODO-028). **Estado:** medido, sin cambio aplicado. **Depende de:** TODO-028 para tener contra qué comparar que no sea la configuración actual.

**Hallazgo:** SAHI reescala cada tile a `settings.imgsz` (1600 por defecto), así que un tile de 512 se amplía 3.1x. `carcounter/detection.py:detect_objects` reasigna `sahi_model.image_size` en cada frame y le gana a lo que fija `carcounter/runtime.py:load_sahi`.

Auditoría 2026-10-30: el perfil local principal usa tiles 256 e `imgsz=1920` (7.5x por lado). Las mediciones históricas anteriores a TODO-039 usaron el contrato de color incorrecto: conservan valor como tiempos de aquella ejecución, no como validación de la precisión del flujo corregido.

**Medido** (`glorieta_test1min`, VisDrone, tile 512, overlap 0.2, conf 0.10, una corrida por configuración, las tres seguidas en la misma sesión). Detalle, método y límites: [SAHI_IMAGE_SIZE_2026_09_15.md](RESEARCH/SAHI_IMAGE_SIZE_2026_09_15.md).

| `image_size` | Frame completo | Tramo de 300 frames con ROI | Eventos | Ligeros | Pesados |
|---|---|---|---|---|---|
| 1600 (actual) | 61 602 ms/frame | 73.6 s (4.08 FPS) | 5 | 3 | 2 |
| 640 | 9 316 ms/frame | 19.8 s (15.12 FPS) | 6 | 5 | 1 |
| 512 | 6 805 ms/frame | 17.1 s (17.53 FPS) | 6 | 5 | 1 |

**Por qué no se cambió:** bajar `image_size` no solo detecta menos, reasigna clases. Con 640 el `truck` del frame 187 sale como `car` y cambia de grupo, de modo que el aforo del tramo pasa de 3 ligeros y 2 pesados a 5 y 1. La clase es justo lo que define el grupo EPS. Además en 1600 salen 245 cajas `motor`, 11 `bicycle`, 6 `tricycle` y 5 `awning-tricycle`; con 640 quedan 99 `motor` y ninguna `bicycle` ni `tricycle`, o sea que el grupo `dos_ruedas` se borra casi entero (en este tramo no hubo eventos de ese grupo, así que no alteró el resultado).

La comparación a frame completo no decide: de las 1022 cajas que 640 pierde contra 1600 (conf ≥ 0.25), solo 68 caen dentro de la ROI, y el resto ocurre en zonas que nunca llegan a evento.

- [ ] Repetir sobre varios tramos y contra referencia humana revisada, no contra la salida de 1600, antes de mover el valor.
- [ ] Separar el `imgsz` del frame completo del tamaño con que se infiere cada tile: hoy es el mismo campo y por eso el costo escala con una resolución que el tile no tiene.
- [ ] Medir el efecto sobre los grupos EPS, no solo sobre el total de eventos (`routes_by_group`).

## Fuera del foco de la presentación

### TODO-023: Rendimiento del flujo real

**Prioridad:** P1 después de la referencia humana. **Depende de:** TODO-028 y exactitud estable de detección/rutas.

**Hallazgo:** `scripts/benchmark_pipeline.py` no carga el perfil del aforo: usa zonas vacías, parámetros propios, una copia de frame como visualización y JPEG como aproximación de escritura. No representa el pipeline real completo. `main.py --benchmark` sí ejecuta el perfil, pero agrupa detección y tracking en la etapa `detection`.

- [ ] Hacer que el benchmark comparta perfil, ROI, clases, filtros y tracker con producción.
- [ ] Separar inferencia, asociación, conteo, control de cámara, dibujo y escritura; reportar además tiempo total, carga de pesos/hashes y dispositivo.
- [ ] Medir memoria y tiempos en el tramo objetivo sin mezclar varias corridas que compitan por CPU/GPU.
- [ ] Si el cuello medido lo justifica, probar prelectura, batching de detección o escritura asíncrona manteniendo orden de frames y semántica del tracker.
- [ ] Comparar eventos y métricas antes/después; distinguir FPS de replay de FPS con inferencia.

**Cierre:** reducción medida de tiempo/memoria con exactitud conservada en los casos revisados. No asumir que GPU, más resolución o batches mejorarán esta máquina.

### TODO-024: Evaluar formatos ONNX y TensorRT

**Prioridad:** P2, después de TODO-023.

- [ ] Verificar que un modelo exportado carga y conserva nombres de clases, cajas, filtros, tracking y eventos sobre el perfil revisado.
- [ ] Comparar `.pt` y `.onnx` con el mismo `imgsz`, video, dispositivo y métricas humanas, incluyendo tiempo de carga y errores numéricos.
- [ ] Añadir `--half` u otros formatos solo si el backend/hardware lo soporta y una prueba muestra beneficio; el script actual solo tiene `--model` e `--imgsz`.
- [ ] Evaluar TensorRT únicamente con CUDA disponible y después de ONNX; registrar versiones y compatibilidad.

**Cierre:** mejora medida con precisión aceptada. No se promete aceleración 2x/3x ni equivalencia automática de FP16.

### TODO-019: Persistencia local libSQL

**Prioridad:** secundaria. **Estado:** pruebas con el backend real pasan (incluye eventos y migración); falta contrastar con un run real.

- [ ] Verificar valores guardados contra JSON/OD del mismo run, sin almacenar un proceso fallido como completado.

**Cierre:** pruebas del backend real, datos consistentes y evidencia de lectura posterior. Embeddings y búsqueda de vehículos por similitud quedan como idea futura.

### TODO-025: Verificación visual de vectores de dirección

**Prioridad:** secundaria; el foco de presentación son rutas origen/destino.

- [ ] Revisar visualmente en escritorio que guardar/reabrir conserve puntas, nombres y orientación de las flechas.
- [ ] Comprobar con un movimiento conocido que la dirección asignada coincide con lo dibujado, sin confundirla con una ruta A→B.

**Prueba manual:** PRUEBA-05, con copia de perfil en modo `directions`. **Cierre:** prueba visual registrada; no volver a implementar un dibujado que ya existe.

### TODO-026: Verificar API local opcional

**Prioridad:** secundaria.

- [ ] Ejecutar con `fastapi`, `uvicorn` y dependencias de prueba; verificar respuestas, errores y stream durante procesamiento real.
- [ ] Comparar conteo/frames de la API con JSON del mismo run; comprobar historial solo cuando la DB esté disponible.

Desde 2026-09-14 `tests/test_api.py` corre completo con `TestClient` (incluye `events_count` y `recent_events`); eso no prueba el servicio durante un procesamiento real.

**Cierre:** evidencia con backend instalado. No publicar el servicio ni cambiar su exposición.

### TODO-022: Evaluación de supervision

**Prioridad:** investigación diferida. El [informe](RESEARCH/SUPERVISION_EVAL_2026_04_15.md) propone descartar la migración completa.

- [ ] Si se retoma una migración, contrastar la API que se vaya a instalar y medir contra el mismo perfil/video; el informe no ejecutó benchmark ni prototipo.
- [ ] Registrar decisión con evidencia de mantenimiento o comportamiento, sin tratar estimaciones de milisegundos como tiempos medidos.

No se reabre antes de validar detección y rutas; cambiar de biblioteca no es un resultado de producto por sí mismo.

## TODO-052 · Correcciones del evaluador y la captura (tercer review) `added: 2026-12-18`

**P0 · Sexta entrega del ciclo.** Hallazgos del tercer review sobre `4e7843d` (`output/review-4e7843d/INFORME.md`, local). El reviewer separa: bloque A (desbloquear la anotación humana) y bloque B (medición confiable). R5 quedó cumplido; R1, R2, R3, R4 y R6 parciales.

**Bloque A — antes de las pasadas oficiales.**
- [x] Un clic no puede crear varios controles: consumirlo al guardar, invalidarlo al navegar o cambiar de vehículo, exigir clic nuevo por control; dos clics independientes sí pueden compartir coordenadas (vehículo detenido).
- [x] Borrador con autoguardado y cierre explícito para exportar; diferenciar salida, sin salida observada e indeterminado con motivo; una anotación incompleta no puede contabilizarse como salida falsa del sistema.
- [x] Mostrar la fase (admisión/seguimiento) alrededor del cuadro 1799; validar entradas limítrofe automáticamente al importar (1, 1799, 1800, 4500, 4501); el cierre afecta nuevas entradas, nunca el seguimiento iniciado.
- [x] Restaurar cuadro y selección al reabrir; motivo de indeterminación y carril desde el teclado.

**Bloque B — antes de medir o aceptar.**
- [x] Trayectoria evaluable por recorrido: incorporar las identidades recuperadas en su intervalo sin perder las posiciones aceptadas (los 4 casos del primer minuto deben dar 2/2), resolver solapes, no arrastrar todo el historial del candidato; negativos: candidato rechazado e ID reutilizado.
- [x] Emparejamiento sin asignaciones forzadas: maximizar parejas verificadas, permitir sin pareja, empates declarados como ambigüedad, resultados invariantes a permutar filas, cercanía espacial no es evidencia de duplicado/unión.
- [x] Enlace consistente exige evidencia de la misma identidad a ambos lados; una base contradicha o sin evidencia no acredita; veredictos de enlace y destino por separado; controles solo anteriores al enlace no acreditan la continuidad posterior.
- [x] Manifiesto con versión, corrida, derivación, huellas, filas y asociaciones aplicadas; rechazar reporte ajeno, CSV recortados y paquete con insumos sustituidos con código distinto de cero, también para cero enlaces.
- [x] Simulación separada de aceptación: plantilla vacía falla sin confirmación explícita; criterios vacíos no verifican; aceptación exige acuerdo firmado, referencia reconciliada vinculada y campos obligatorios.
- [x] P1: proteger `--output-json` contra sobrescritura; ampliar el manifiesto (clip, criterios, CSV de recorridos, reporte) conservando el original; corregir la referencia de `docs/RESEARCH/REVIEW2_FIXES_2026_12_18.md:13` a `tests/test_r5_decision_restrictions.py`.

**Cierre técnico.** Regresiones versionadas de cada caso del ZIP (`tests/test_review3_regressions.py`, `tests/fixtures/review3_casos.json`), suite completa en 820, replay inalterado. Los cuatro enlaces reales del primer minuto (14, 17, 30, 36) quedan `consistente` con destino correcto y manifiesto verificado de punta a punta. Pendiente: re-review del evaluador corregido antes de evaluar la referencia reconciliada una sola vez.

## TODO-053 · Correcciones del evaluador y la captura (cuarto review) `added: 2026-12-18`

**P0 · Séptima entrega del ciclo.** Hallazgos del cuarto review sobre `482543d` (`output/review-482543d/INFORME.md`, local). El reviewer confirma reproducibilidad completa, los cuatro enlaces 2/2 y desbloquea la anotación con tres ajustes pequeños; mantiene seis P0 del evaluador y un P1.

**Captura — antes de las pasadas oficiales.**
- [x] Indicador de fase: la herramienta toma el corte de admisión del paquete (la misma fuente que la importación) y las guías ya no llevan `--admission-end` manual; teclas T/K documentadas.
- [x] Entrada desconocida con motivo importa como indeterminado fuera del denominador; validación de toda la pasada al cerrar con clave y motivo.
- [x] Criterio de cruce congelado: primer cuadro en que el centro del vehículo cruza el borde de la bocacalle en el sentido de marcha; plano regenerado con bordes gruesos y flechas, sin predicciones.

**Evaluador — antes de aceptar resultados.**
- [x] P0.1 aceptación sin acuerdo válido: estado `acordado` exacto, revisor/fecha/alcance no vacíos, cuadros procesados/ventana/perfil/modelo verificados; contradicciones rechazan, faltantes degradan a provisional.
- [x] P0.2 integridad: `--origin-manifest` verifica huellas y conteos antes de calcular; el recorte a 33 filas se rechaza; cobertura del paquete ampliada de 4 a 9 piezas con manifiesto complementario.
- [x] P0.3 procedencia de reportes: run_id y huellas de insumos en el reporte, verificados en ambos flujos; el reporte ajeno de cero enlaces se rechaza; el reporte real regenerado con decisiones idénticas.
- [x] P0.4 recuperación por segmento: la continuidad posterior exige controles sobre filas aceptadas del candidato; el solape del ID original no valida.
- [x] P0.5 empates globales: análisis de sensibilidad por nivel; parejas cambiantes declaradas ambiguas; invariante a renombrar claves y renumerar recorridos; empate local con solución única no es ambiguo.
- [x] P0.6 controles fuera del recorrido: acotados a entrada/salida al importar y marcar; filas sin número tras el fin son IDs reutilizados; S30 corregido según la nota del reviewer conserva 2/2.
- [x] P1: `--output-json` y CSV del pipeline protegidos contra sobrescritura; el centinela del reviewer ya no se sustituye.

**Cierre técnico.** Regresiones versionadas en `tests/test_review4_regressions.py` con fixtures del ZIP4, suite completa en 850. Verificado de punta a punta con los paquetes reales: procedencia estricta superada, cuatro enlaces `consistente` con destino correcto, integridad del minuto verificada contra el manifiesto congelado. Pendiente: re-review del evaluador y las dos pasadas oficiales de anotación, ya desbloqueadas.

## TODO-054 · Correcciones del evaluador y la captura (quinto review) `added: 2026-12-19`

**P0 · Octava entrega del ciclo.** Hallazgos del quinto review sobre `172c6d8` (`output/review-172c6d8/INFORME.md`, local). El reviewer desbloquea las dos pasadas oficiales y prepara los paquetes ciegos; mantiene tres bloqueos P0 y tres ajustes P1. Índice de verificación en `docs/RESEARCH/REVIEW5_FIXES_2026_12_19.md`.

**Bloqueos.**
- [x] B1 alteración de destino en la variante: derivación explícita obligatoria, reporte obligatorio con huellas de insumos y salidas, conciliación por evento individual y diff base-variante explicado por las asociaciones aceptadas. El ataque fuerte con reporte fabricado se rechaza.
- [x] B2 modelo/perfil sustitutos: modelo contra `cache_signature.model_sha256`, perfil contra `config_snapshot` llave por llave, ventanas por ambos extremos, contiguas y con el último cuadro exacto; metadatos ausentes degradan; manifiesto complementario sumado en la misma evaluación (9 piezas).
- [x] B3 controles antes de la entrada: la acreditación exige evidencia dentro del anillo en captura, importación y cálculo; `tempranos.csv` exacto rechazado; las posiciones de preadmisión siguen sirviendo para la búsqueda de candidatos sin acreditar.

**Ajustes.**
- [x] Cierre e importación comparten validación (fin anterior a la entrada, controles fuera del intervalo); el indeterminado válido ya no muestra aviso de entrada faltante.
- [x] Empate rectangular: ambos participantes sin asignación firme, déficit agregado en `counts.deficit_empates`, invariante a permutar claves; también un humano frente a dos recorridos.
- [x] Reportes regenerados con procedencia completa en rutas versionadas (`agent-identity-recovery-v5`, `recuperacion-v2`) sin pisar los históricos; guía actualizada con la cadena estricta y el ciclo de vida de criterios.

**Cierre técnico.** Suite completa en 865. Verificación real de punta a punta: primer minuto con cadena estricta completa exit 0, los cuatro enlaces `consistente` con destino correcto, decisiones bit-idénticas; minuto reservado con variante `identica_a_base` y nivel provisional correcto por criterios aún sin firmar. Pendiente: re-review del evaluador y las dos pasadas oficiales, ya en manos del equipo de anotación.

## TODO-055 · Validación cruzada del quinto review `added: 2026-12-19`

**P0 · Novena entrega del ciclo.** Contraste del informe del reviewer con `5f565c4`, sobre código y datos reales. Detalle en `docs/RESEARCH/REVIEW5_FIXES_2026_12_19.md`, sección "Validación cruzada".

- [x] B1 seguía abierto: grupo, acceso, posiciones, destino de un recorrido enlazado y evento duplicado se podían alterar. La variante se recalcula desde la base.
- [x] B2: el perfil se compara en todas sus llaves y los metadatos de corrida ausentes impiden la aceptación.
- [x] Empates: el perdedor podía salir `omitido` o `vehiculo_distinto` según el orden; ahora es invariante.
- [x] Cierre de la sesión: usa el mismo lector que la importación.
- [x] Ocho pruebas dependían de archivos locales no versionados; usan fixtures.
- [ ] Re-review externo del evaluador.
- [ ] Dos pasadas de anotación humana y su reconciliación (TODO-028).

## TODO-056 · Correcciones del sexto review `added: 2026-12-19`

**P0 · Décima entrega del ciclo.** Hallazgos del sexto review sobre `46e33a5`. Detalle en `docs/RESEARCH/REVIEW6_FIXES_2026_12_19.md`.

- [x] Contrato único de asociaciones y derivación incrustada igual al reporte.
- [x] Clip identificado por huella en evaluación, anotación y criterios.
- [x] Vidas separadas de un ID purgado y una caja por ID y cuadro.
- [x] Dirección sin evidencia anterior a un hueco.
- [x] Ninguna salida sobre un insumo.
- [x] Empates sin identidad arbitraria e indicadores por grupo.
- [x] Re-review externo: séptimo review, sigue en TODO-057.
- [ ] Dos pasadas humanas y reconciliación; copiar `sha256` del clip desde los `.clip.json` a `referencia.clip_sha256`.

## TODO-057 · Correcciones del séptimo review `added: 2026-12-20`

**P0 · Undécima entrega del ciclo.** Hallazgos del séptimo review sobre `b28c1e1`. Detalle en `docs/RESEARCH/REVIEW7_FIXES_2026_12_20.md`.

- [x] Las salidas se comparan con todo insumo, también los implícitos, y se publican por reemplazo.
- [x] El complementario siempre se verifica y ningún auxiliar autoriza otro video.
- [x] El reporte de recuperación se contrasta consigo mismo y con la base.
- [x] Todo lo publicado es invariante a renumerar recorridos y claves.
- [x] Huella del clip solo en pasadas nuevas; migración declarada.
- [x] IDs reutilizados sin colisión posible y tiempo de salida recalculado.
- [x] Re-review externo: octavo review, sigue en TODO-058.
- [ ] Dos pasadas humanas; comprobar con `scripts/verify_annotation_passes.py` y firmar criterios.

## TODO-058 · Correcciones del octavo review `added: 2026-12-21`

**P0 · Duodécima entrega del ciclo.** Hallazgos del octavo review sobre `a5eb4d3`. Detalle en `docs/RESEARCH/REVIEW8_FIXES_2026_12_21.md`.

- [x] Cada pasada sella su contenido; el verificador exige sesión cerrada y CSV sellado.
- [x] Empates independientes sin fundirse: solo cuentan parejas de algún óptimo.
- [x] El reporte de recuperación usa los IDs de la base en cada decisión.
- [x] Candidato con ID 0, salidas del pipeline distintas, registro de eventos protegido y publicación todo o nada.
- [x] Re-review externo: el noveno review aprobó y #41 está en main; seguimiento en TODO-059.
- [ ] Dos pasadas humanas; cerrar cada sesión con `q`, comprobar con `scripts/verify_annotation_passes.py` y firmar criterios.

## TODO-059 · Seguimiento del noveno review `added: 2026-12-21`

**P1 · Antes de firmar la evaluación oficial.** Detalle en `docs/RESEARCH/REVIEW9_FIXES_2026_12_21.md`.

- [x] Un cierre forzado con pendientes queda como borrador y el verificador usa el lector del evaluador.
- [x] IDs de origen obligatorios y enteros exactos en el reporte.
- [x] Un CSV ausente no borra el sello de su registro.
- [ ] Re-review externo.
