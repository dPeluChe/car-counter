# Tareas pendientes: detección de autos y rutas

Única lista de pendientes. Lo ya comprobado está en [VERIFIED_STATE.md](GUIDES/VERIFIED_STATE.md); lo completado, por mes, en [TASK_COMPLETED/](TASK_COMPLETED/). Pruebas manuales: [MANUAL_VALIDATION.md](GUIDES/MANUAL_VALIDATION.md).

Las tareas sin `added:` son heredadas, de fecha desconocida.

## Auditoría 25 dic 2026 `added: 2026-12-25`

Salió de una auditoría de solo lectura: no se arregló nada, y las líneas son del estado de ese día.

- [ ] **BUG-31 · Una corrida sin resultados deja los conteos de la anterior.** Si no hay datos, `export_tracks_csv` y `export_od_matrix_csv` regresan sin escribir (`carcounter/export.py:110-126`). `make run` y `make run-full` escriben siempre en la misma carpeta (`Makefile:90-98`), y las dos demos aéreas también para el CSV de tracks: `results.json` sale con 0 rutas y al lado queda `od_matrix.csv` con los números viejos. Reproducido llamando las dos funciones con un CSV previo. `make analyze` no lo sufre: usa carpeta nueva. Arreglo: escribir siempre el encabezado, como ya hace `export_od_by_group_csv`. Listo cuando: una prueba exporta datos vacíos sobre un CSV previo y solo queda el encabezado.
- [ ] **K-2 · Con SAHI, un modelo con clases en mayúscula da 0 detecciones sin error.** `carcounter/detector.py:128` usa el nombre de la clase tal cual y `carcounter/detection.py:65` descarta lo que no esté en la lista en minúsculas; los otros detectores sí normalizan. Medido con objetos simulados: "car" da 1 detección y "Car" da 0. El modelo por defecto no se ve afectado; uno propio sí, y el barrido se marca como completo. Arreglo: `.strip().lower()` en esa línea. Listo cuando: una prueba con "Car" devuelve la misma detección que con "car".
- [ ] **T-1 · Nada corre las pruebas antes de un push.** El repo no tiene CI ni una comprobación local, y `make test-fast` tarda unos 15 s (una corrida registrada). Arreglo: declararlo en `.repokit.yml` para que corra en cada push. Listo cuando: un push con una prueba en rojo se rechaza.
- [ ] **T-2 · `make test-fast` puede pedir muchos más hilos que núcleos.** Abre 4 procesos (`scripts/run_tests.py:24`) y cada uno deja a OpenCV usar todos los núcleos; solo `scripts/count_cars.py` lo limita. Arreglo: 2 procesos por defecto y un `tests/conftest.py` con `cv2.setNumThreads(1)`. Listo cuando: la suite pasa igual y se anota el tiempo antes y después.
- [ ] **Decidir antes de tocar: alcance de red de `--serve`** (`carcounter/runtime.py:237`, `carcounter/api.py:135`). Propuesta: que escuche solo en el equipo local por defecto y que abrirlo a la red sea una opción explícita. TODO-026 pide no cambiar su exposición, así que lo decide el responsable. Listo cuando: la decisión está escrita en TODO-026 y, si cambia, una prueba comprueba el valor por defecto.

## Antes del ciclo de validación visual: orden y limpieza · 2026-12-21

Decisión del responsable: primero ordenar carpetas, salidas y documentos; después retomar la herramienta del operador (TODO-060 a TODO-063) sobre una base estable.

## TODO-064 · Estructura por cliente, proyecto y vuelo, y limpieza `added: 2026-12-21`

**P0 · Rama `docs/validacion-visual-aforo` (PR #43).** Antes todo caía en `output/` plano (113 entradas, 2.4 GB) y los videos sueltos en `assets/`.

- [x] Limpieza de `output/` aprobada por el responsable: de 113 entradas a 16, 2.4 GB → 1.0 GB, más 87 MB de renders en la raíz. Quedan la evidencia congelada, las cachés, los reportes de review y `aerial_low_conf.sqlite` (`make replay-aerial`).
- [x] `clients/<cliente>/projects/<proyecto>/flights/<vuelo>` con `scripts/project.py` y `main.py --project`; perfiles por proyecto; videos, cachés, corridas y revisiones por vuelo. Guía: [PROJECTS.md](GUIDES/PROJECTS.md).
- [x] Videos registrados como vuelos sin duplicarlos: los del disco externo se enlazan y los locales se trasladaron. Los de prueba ajenos al cliente van en `demos`. `assets/` conserva `mask.png` y enlaces de compatibilidad. Se retiraron del repositorio `traffic_cam.mp4` y `graphics*.png`, y se borraron `archive/` y cinco perfiles de `config/` sin uso.
- [x] Documentación al día: README, [VERIFIED_STATE.md](GUIDES/VERIFIED_STATE.md) con resumen vigente y notas anteriores archivadas, índice de reviews, `scripts/README.md`.
- [x] El configurador (`setup.py --project`), el asistente y el anotador (`--project --review --pass`) leen y guardan en el vuelo mediante `carcounter/flight_workspace.py`. Cada guardado es una versión nueva del perfil; las pasadas quedan fuera del paquete congelado.
- [ ] Fechas de cada vuelo.

## TODO-065 · Revisión de pruebas automatizadas `added: 2026-12-21`

**P1.** 81 archivos en `tests/`, varios por ronda de review (`test_review*_regressions.py`). Agrupar por módulo, quitar las que solo cubren comportamiento retirado, mantener cada regresión que todavía atrapa un fallo (comprobado revirtiendo el cambio). La suite no puede bajar su cobertura funcional.

## TODO-066 · Medición sobre la duración real del video y calles simples `added: 2026-12-21`

**P0 · Criterio del responsable.** Nunca habrá ciclos completos largos: el sistema toma el video que se entregue, con su duración.

- [ ] Por zona, registrar el cuadro y hora del primer vehículo observado como inicio de medición y el último como fin. El informe declara la ventana efectiva de cada acceso.
- [ ] **La demora no es un límite.** Con tráfico, un vehículo puede tardar minutos en salir. El seguimiento posterior a la admisión continúa hasta que salgan todos los admitidos o termine el video entregado, no un tramo fijo (hoy 4500 cuadros en los paquetes de validación).
- [ ] Separar en el reporte «no salió antes de terminar el video» (inconcluso, revisión manual) de «se perdió el rastro» (error del sistema), y mostrar cuánto tardó cada recorrido.
- [ ] Mismo flujo para una calle (dos sentidos, carriles, giros) además de glorieta. El tipo de sitio decide la plantilla de zonas y de reporte.

## TODO-067 · Ubicación con OpenStreetMap `added: 2026-12-21`

**P2 · Diferenciador.** Ubicar el sitio del video en OpenStreetMap: nombres reales de calles, avenidas y sentidos. Asociar cada acceso del perfil a una vía OSM y georreferenciar el cuadro (puntos de control imagen → mapa). Respetar licencia y atribución de OSM. Punto de partida: `street_marks` ya guarda calle, línea y sentido; el nombre OSM se propone por cercanía y el operador confirma.

- [x] Visor (`make viewer`): ubicar el proyecto, relacionar video y mapa, proponer nombres y ver los recorridos en 2D.
- [ ] Validar el ajuste con los puntos del operador en el primer sitio.

## TODO-068 · Visualización 3D de recorridos `added: 2026-12-21`

**P2 · Diferenciador, después de TODO-067.** Escena three.js sobre la base OSM con los recorridos detectados reproducidos en el tiempo, conteos por acceso y filtros por origen, destino y grupo. Datos solo desde los paquetes exportados; marcar qué está verificado por humano.

- [x] Vista 3D en el visor con modelos low poly (auto, camioneta, camión, autobús y moto) y el color medido del vehículo.
- [ ] Alturas reales de edificios donde OpenStreetMap no las tiene.

## TODO-069 · Reportes de resultados por estudio `added: 2026-12-21`

**P1.** Informe compartible por proyecto y análisis: calles, entradas, salidas, matriz origen-destino, ventana efectiva, cobertura, pendientes y nivel de verificación (automático, corregido, referencia humana). HTML/PDF más CSV/JSON. Base: exportaciones de TODO-063.

- [x] Reporte HTML editable con identidad, desde el visor (`carcounter/study_report.py`).
- [ ] Aprobar el diseño y decidir si el PDF se genera solo.
- [ ] Incluir la verificación humana cuando cierren las tres entradas contadas.
- [ ] Fecha y hora del vuelo en `flight.json`.

## TODO-072 · Tiempos, velocidades y semáforos `added: 2026-12-23`

**P1 · Idea del usuario; primera versión en el visor.**

- [x] Tiempo de traslado por ruta, origen y destino, con el mejor y el peor caso; velocidad por vehículo; semáforos estimados en cada entrada (`carcounter/viewer_times.py`).
- [x] Método documentado en [SPEED_AND_SIGNALS.md](GUIDES/SPEED_AND_SIGNALS.md).
- [ ] **Semáforos que pasó cada vehículo.** Marcar en `make mark` los semáforos interiores, como las líneas O y D, y contar en cuáles se detuvo. Se puede hacer con las tomas actuales; hoy solo se cuentan paradas.
- [ ] **Tiempo de espera completo antes de entrar.** La toma actual sí ve entre 60 y 130 m de cada calle; quien la cortaba era el área de detección. `make queues` ya mide esas filas; falta sumarlas a la espera de cada vehículo y revisar en `make check-take` cuánto alcanza a verse.
- [ ] Comparar algunos tiempos y cambios de fase contra el video, con revisión humana.
- [x] Los semáforos van solo en los orígenes (O), confirmado por el usuario.
- [x] Tiempos, velocidad y semáforos en el reporte del estudio.

## TODO-071 · Procesar otras tomas: ángulos, niveles y calles `added: 2026-12-22`

**P0 · Después del demo.** El piloto es una toma cenital. Los siguientes videos traen más movimiento de cámara, árboles y sombras, y uno es inclinado, de 480p, con puentes y tres niveles. Hecho: `make check-take` (revisión previa), parámetros aéreos por defecto y tope de 1500 vehículos por cuadro (antes 300, que cortaba el barrido completo de una toma alta).

- [x] Líneas que siguen a la cámara en `make analyze` (`carcounter/camera_path.py`, TODO-029).
- [ ] Líneas que siguen a la cámara en el conteo humano, la comparación y los paquetes: la página aún las dibuja fijas sobre el video. Guardar en la corrida la matriz de cada cuadro (sin redondear, marcando los cuadros sin estimación) y leerla desde ahí por número de cuadro; así también se podría repetir una corrida que siguió a la cámara, que hoy se rechaza.
- [ ] Barrer solo el encuadre útil: usar `same_until` de la revisión y dividir en tramos cuando el encuadre cambia.
- [ ] Marcador del conteo: su plantilla (`CAR_BOX`) y sus tolerancias están en píxeles del piloto; escalarlas con el tamaño medido en la revisión.
- [ ] Lista de revisión manual para rastros perdidos por árboles, sombras y puentes (TODO-060).
- [x] Áreas que no se cuentan y salidas permitidas por entrada, desde el marcador.
- [ ] Niveles: el seguimiento aún puede pasar el ID de un auto del puente a uno que cruza debajo; medirlo en la toma inclinada antes de agregar más reglas.
- [ ] Nombre propio para la entrada y la salida de un mismo número: hoy O1 y D1 comparten calle, y en un cruce a desnivel pueden ser distintas.
- [ ] Encadenar una salida intermedia con la siguiente cuando un puente corta el rastro (hoy el recorrido cierra en la primera salida permitida).
- [ ] Conteo por calle, sentido y carril sin exigir origen y destino (TODO-066).
- [ ] Ajustar los límites de la revisión con cada toma que sí se haya podido contar.

## TODO-070 · Detección en un equipo remoto con GPU `added: 2026-12-22`

**P1 · Retomar al cerrar el segundo acceso.** El equipo remoto detecta y devuelve la caché; el conteo, la revisión y la comparación siguen en la máquina local. Medido el 2026-12-22 en Apple Silicon (MPS): unos 2.4 cuadros por segundo al detectar y unos 250 al leer el video. El límite es la GPU, no el disco.

- [ ] Hay un equipo con GPU disponible: identificar tarjeta, memoria, sistema operativo y espacio. El cliente autorizó procesar el video fuera de la máquina local (2026-12-22). Instalar ahí un clon del repo, los pesos y `requirements.txt`.
- [x] Barrido único del video sin calles marcadas, con pausa y reanudación: `make sweep` (`scripts/sweep_video.py`). Guarda el dispositivo en la caché.
- [ ] Elegir el área del barrido. La caché no depende de las líneas, pero sí del área (`inference_roi`) y de la resolución (`imgsz`): decidir si se barre todo el cuadro a mayor resolución o un rectángulo elegido antes, y medir qué autos pequeños se pierden.
- [ ] Medir con el mismo tramo de 300 cuadros antes de contratar: cuadros por segundo, memoria y costo por hora de video.
- [ ] Comparar las detecciones de CUDA con las de MPS en el tramo de calibración: cajas, clases, entradas y salidas. No mezclar equipos dentro de una misma validación hasta conocer la diferencia.
- [ ] Un comando que envíe el tramo y el modelo, muestre el avance, permita reanudar, compruebe huellas y registre la caché en el vuelo.
- [ ] Acceso por SSH con llave, sin servicios abiertos a internet. Borrar el video del equipo remoto al terminar.

**Cierre:** un video completo se detecta en el equipo remoto y se cuenta en la máquina local sin pasos manuales intermedios, con las diferencias entre equipos medidas.

## TODO-073 · Investigación legal, normativa y de mercado `added: 2026-12-24`

**P2 · Para después; notas del usuario, sin empezar.** Cada tema se documenta con fuentes oficiales, fecha de consulta y enlace. Lo legal es para entender y preparar preguntas, no sustituye a un abogado.

- [ ] **Legislación para grabar.** Tomas de video en vía pública y de elementos públicos, incluido el vuelo de drones.
- [ ] **Legislación para contar vehículos en zonas públicas.** Permisos y manejo de datos, por ejemplo si se ven placas o personas.
- [ ] **Normas de aforo y sistemas viales, mexicanas e internacionales.** Analizarlas y documentar qué piden (duración, intervalos, clases de vehículo, exactitud) y qué cumple hoy el sistema.
- [ ] **Competencia en México y otros países.** Precios y funciones de cada una, comparadas con las nuestras.
- [ ] Definir el nombre del producto y revisar que no se confunda con Iteris, Inc., empresa de movilidad sin relación con Iteris Tech.
- [ ] Los resultados se guardan fuera de este repositorio mientras sea público. Primera revisión de competencia hecha el 2026-12-24.

## TODO-074 · Detectar un cuadro sí y otros no `added: 2026-12-24`

**P2 · Idea para después.** Hoy el barrido detecta todos los cuadros y un video de minutos tarda más de una hora. Detectar cada 2 o 3 y dejar que el seguimiento cubra los intermedios bajaría el tiempo casi en esa proporción.

- [ ] Medir sin inferencia nueva: quitar cuadros de las cachés que ya existen y comparar conteos, salidas y rastros perdidos contra la corrida completa y los conteos humanos cerrados.
- [ ] Separar el resultado de motos y de tráfico rápido, que son los que más pueden perder.
- [ ] Si conviene, hacerlo opción de `make sweep`, con el valor registrado en la corrida.

## TODO-075 · Simular cambios de semáforos con datos medidos `added: 2026-12-24`

**P1 · Herramienta lista; el modelo aún no se acepta.** Reproduce los flujos en video que no vio, pero no los autos acumulados, y por eso no propone cambios ([informe](RESEARCH/SIGNAL_SIMULATION_2026_12_24.md)). Método, criterios de aceptación y límites en [SIGNAL_SIMULATION.md](GUIDES/SIGNAL_SIMULATION.md). SUMO se probó y se descartó para este tipo de glorieta; la razón está en el informe.

- [x] Medir filas de cada calle más allá del área de conteo (`make queues`).
- [x] Modelo de filas con ritmo, tiempos, cupo, destinos y llegadas medidos (`carcounter/signal_model.py`, `signal_measure.py`, `signal_study.py`).
- [x] Predecir cada ciclo sin haberlo usado para medir; si no se parece, no se prueban cambios (`make simulate`).
- [x] Cambios de verde con el mismo ciclo, varias versiones posibles de la calle y un rango como resultado.
- [ ] Medir con más ciclos: el vuelo completo (cerca de 6) cuando se cierre el conteo humano pendiente, y otro vuelo del mismo lugar como prueba independiente.
- [ ] Revisión humana de las líneas interiores, carriles y ejes de calle en `semaforos.json`.
- [ ] Marcar líneas interiores y ejes en `make mark`, en vez de escribir el archivo a mano.
- [ ] Comparar los verdes estimados con el programa real del controlador y agregar los tiempos de peatones.
- [ ] Al describir el segundo sitio, pasar a `semaforos.json` los valores que hoy son fijos: verdes mínimos, velocidad libre y márgenes en píxeles.
- [ ] Mostrar antes y después en el visor 3D, siempre con la palabra "simulado".

## TODO-076 · Ambulancias, vehículos oficiales y taxis `added: 2026-12-24`

**P2 · Primera parte lista: a mano.** En tomas altas un auto mide unos 17 píxeles: no se leen letreros ni torretas, así que decide una persona.

- [x] Etiqueta manual en la ficha del vehículo, con tres fotos del video para decidir, letra en la vista 2D, filtro, lista en Resultados y nota en el reporte. No cambia el grupo ni el conteo (`carcounter/vehicle_tags.py`).
- [x] Guardar los recortes de cada etiqueta como ejemplos.
- [ ] Mostrar la letra también en la vista 3D.
- [ ] Conservar las etiquetas al repetir un análisis: hoy pertenecen a esa corrida, porque los números de rastro cambian.
- [ ] Probar sugerencias por color y tamaño, que confirma una persona.
- [ ] Entrenar solo con ejemplos suficientes de varios vuelos, separando vuelos completos para evaluar.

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
- [x] Conteo ciego en el navegador: `scripts/count_cars.py` corre el video, registra entradas con un clic, sigue cada auto con un marcador visual propio (`carcounter/visual_follower.py`, sin datos del sistema) y pide confirmar la salida. Mismo CSV y sello que el anotador.
- [ ] En **conteo ciego**, mostrar solo video y geometría neutra. Un botón o tecla registra cada entrada con clave propia y cuadro. Permitir deshacer, cambiar grupo, marcar controles, destino o último avistamiento y continuar una sesión. Ocultar predicciones, recuentos automáticos y la otra pasada. Distinguir conteo simple de entradas y referencia de trayectorias con controles suficientes.
- [ ] En **revisión asistida**, mostrar total original, revisados, pendientes y total corregido por separado. Abrir un total para recorrer sus casos. Un clic salta al video antes del cruce, con accesos directos a entrada, controles, huecos y cierre. Permitir ocultar trazos y ver el clip continuo, incluidos intervalos sin detecciones.
- [ ] Confirmar, descartar un falso positivo, señalar duplicado o cambio de identidad, corregir clase o destino y **agregar un omitido desde un cuadro cualquiera**. Guardar motivo, autor, fecha, cuadro y valor anterior y nuevo. Permitir deshacer y reanudar sin duplicar cambios. Conservar intactos las predicciones, la evidencia y las pasadas ciegas.
- [ ] Distinguir salida observada, visible al corte, pérdida de seguimiento y destino indeterminado. Mostrar último punto, cuadro y motivo aun cuando el destino sea desconocido. No inferir una salida por proximidad o dirección. Separar presentes al inicio y entradas tardías. Alargar el seguimiento en una versión nueva sin extender la admisión ni alterar la original.

**Prueba de aceptación.** En un ejemplo sintético, tres entradas automáticas incluyen un duplicado y falta un vehículo real. Al quitar el duplicado y agregar el omitido, el total sigue en tres. Deben quedar visibles ambas diferencias. Uno de los tres sigue en la fila al corte. La matriz acredita dos destinos y muestra un pendiente. Al prolongar el video, resolver ese caso sin contar otra entrada. Cerrar, reabrir y deshacer conserva los originales.

## TODO-061 · Reconciliar las pasadas y explicar las diferencias de aforo `added: 2026-12-21`

**P0 · Completa el flujo de TODO-028 y TODO-030.** Reutilizar `scripts/verify_annotation_passes.py`, `carcounter/independent_evaluation.py` y `scripts/evaluate_independent_minute.py`.

- [ ] Aplicar al verificar las mismas dimensiones, cuadros y corte de admisión que al evaluar. Rechazar en modo oficial el paquete incompleto, las coordenadas fuera de imagen y las sesiones pendientes. Incluir la regresión de un control con X igual o mayor al ancho.
- [ ] Comparar A y B sin predicciones. Mostrar ambas marcas sobre el video sincronizado, diferencias en cuadros, controles, clase y destino, entradas sin pareja y empates. Sugerir correspondencias uno a uno sin usar destino ni exigir claves iguales. Permitir corregir el emparejamiento, conservar dos vehículos próximos o dejar el caso indeterminado con motivo.
- [x] Comparar una pasada humana con la corrida base en el navegador: `scripts/compare_counts.py` (`carcounter/count_comparison.py`). Cuenta los autos visibles en el cuadro 1 que cruzaron la línea después, igual que la página de conteo.
- [ ] Llevar esa regla al evaluador oficial, que todavía aparta los recorridos `present_at_start` y los reporta como omitidos.
- [x] Incluir motos y pesados: los paquetes nuevos cuentan todos los tipos y la comparación indica cuando el sistema clasificó otro.
- [ ] Generar una tercera referencia con historial reversible y vínculo a ambas fuentes. El revisor resuelve o justifica cada discrepancia y firma alcance, fecha y huellas. Solo una acción humana puede establecer `reviewed=true`. Conservar A y B. Una referencia modificada requiere nueva versión y firma.
- [ ] Después del cierre, abrir la comparación humano, base y recuperación con las mismas tolerancias y filtros. Mostrar aciertos, omisiones, sobrantes, errores de destino o identidad y casos sin evidencia. Abrir el video desde cualquier diferencia. Separar entradas, continuidad de identidad y aforo por ruta. Publicar numeradores, denominadores, exclusiones y criterios acordados de TODO-031.

**Prueba de aceptación.** Dos autos cercanos con destinos intercambiados conservan los totales por salida, pero se ven los dos errores individuales. Un vehículo presente solo en B puede recuperarse en la referencia. Una revisión asistida no puede firmarse como pasada ciega. Sin controles verificables, la identidad queda sin evaluar.

## TODO-062 · Compartir la configuración de accesos entre mapa, anotador y conteo `added: 2026-12-21`

**P0 · Extiende TODO-033 y TODO-043.** Preparar un segundo acceso en calibración mientras se valida Oeste. Condicionar la aceptación de nuevas calles a la revisión de TODO-031.

- [ ] El configurador Tk conserva `zone_roles` pero pierde `street_marks`: el conteo seguiría con las líneas y el plano no. Guardar línea y calle en cada rol, de entrada y de salida, y leerlas de ahí.
- [x] Marcador O/D por calle (`scripts/mark_streets.py`); el plano y el anotador usan sus códigos y la entrada se cuenta al cruzar la línea.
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

| Orden | Tarea | Resultado necesario |
|---|---|---|
| Primero | TODO-064 | Estructura de carpetas y herramientas dentro del vuelo |
| Desde ya | TODO-028 | Dos pasadas humanas ciegas y su reconciliación |
| P0 | TODO-060 a TODO-062 | Conteo, revisión y configuración de accesos operables sin terminal |
| Antes de aceptar | TODO-030 y TODO-031 | Medir identidad y origen/destino con referencia humana |
| Después de la validación humana | TODO-050 | Velocidad en tráfico detenido; parámetros congelados hasta entonces |
| Según errores observados | TODO-032 | Omisiones del detector |
| Condicional P0 | TODO-029 | Geometría cuando se mueve la cámara |
| En paralelo con pruebas humanas | TODO-033 y TODO-037 | Configurador y asistente |
| Después de TODO-028 | TODO-038 | Costo de SAHI por tile |
| Después de exactitud | TODO-023 / TODO-024 | Rendimiento y formatos |
| Opcional | TODO-034 y TODO-036 | Cron local; replay desde el asistente |

La [propuesta de aceptación del aforo](GUIDES/COUNTING_SCOPE.md#criterio-de-aceptación-propuesta) se confirma con la primera referencia humana. La cobertura de destinos y la continuidad de identidad se miden aparte. Se difieren la separación de frontend y API, el procesamiento remoto, el cambio de modelo y la identificación por color hasta tener esta comparación.

## TODO-050 · Compatibilidad de velocidad en tráfico detenido `added: 2026-12-18`

**P1 · Encontrado verificando el minuto reservado; no bloquea la validación, la informa.** La recuperación de identidad mide la compatibilidad de velocidad con un ajuste lineal sobre los últimos 20 cuadros. En tráfico que se detiene y arranca — el caso normal de esta glorieta — el ajuste del track terminado queda dominado por ruido de posición y la razón de velocidades divide ruido entre números pequeños.

Caso real documentado en el minuto reservado (`run-44136300b4f1`): el recorrido 28 (track 410) permaneció detenido 35 segundos en la fila dentro del anillo, arrancó y se perdió en el cuadro 2,359. El track 1048 aparece en el cuadro 2,350 y durante diez cuadros simultáneos ambos registran posiciones a 2-5.4 píxeles de distancia (mediana 3.08, IoU medio 0.559) — proximidad que respalda un duplicado probable pero no establece la identidad física ni justifica unir automáticamente; la confirmación corresponde a la revisión humana. El ajuste del 410 da 0.056 px/cuadro (apenas sobre el mínimo de 0.05) contra 0.189 del candidato; la razón 3.4x supera el tope de 2.5 y el enlace quedó rechazado por `velocidad_incompatible` pese a la evidencia de solape. La dirección conservadora es la correcta (la duda quedó para revisión humana, riesgo 100 en la auditoría), pero por la razón equivocada: la velocidad no informa cuando el vehículo arranca desde detención.

- [ ] Cuando el track terminado queda bajo el mínimo de velocidad o cerca de él, la razón y el ángulo de velocidad no son medibles: no deben rechazar; registrar `arranque_desde_detencion` y derivar a revisión.
- [ ] Valorar el solape simultáneo consistente (posiciones a pocos píxeles en varios cuadros compartidos) como evidencia positiva en la decisión, no solo su ausencia como no-rechazo. Hoy el solape que coincide no suma nada.
- [ ] Regresión versionada con el caso 410/1048: ventana de ajuste, umbrales y evidencia de solape documentados.
- [ ] No aplicar retroactivamente al minuto reservado ni a la regresión del primer minuto: sus paquetes quedan congelados con la lógica vigente al generarse; la comparación documenta la versión de reglas usada.

**Cierre técnico.** La velocidad solo decide cuando ambos extremos se mueven de forma medible; los casos de arranque se resuelven por solape, apariencia y flujo, o quedan pendientes.

## Auditoría de código y video: 2026-10-30

395 pruebas aprobadas. Replay de 300 frames: 282 IDs y seis cruces; 150 tracks tienen diez observaciones o menos. Las medianas de ancho y alto de las cajas por track son 13 y 16.85 px: describen predicciones, no todos los vehículos ni su precisión. El recorte de la demo cubre un sector del anillo, no rutas completas. No hay un porcentaje humano de exactitud acreditado.

Se conserva la arquitectura detector → tracker → eventos/OD. [SAHI](https://arxiv.org/abs/2202.06934) es pertinente para objetos pequeños; [ByteTrack](https://arxiv.org/abs/2110.06864) aprovecha cajas débiles para mantener identidad. Esos artículos no validan nuestros pesos ni videos. BoT-SORT aquí rechaza ReID y su compensación no transforma zonas. El zoom de pantalla no cambia la inferencia; recortar conserva escala pero no recupera detalle perdido.

El [orden del ciclo vigente](#orden-del-ciclo) incorpora la prueba posterior del acceso oeste. Entrenar pesos o cambiar captura solo si los errores medidos lo justifican.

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
- [x] Líneas y salidas: el responsable trazó las doce líneas (seis entradas O, seis salidas D) y las dio por definitivas para esta serie (2026-12-21). "Norte lateral" era una entrada. Las pasadas ciegas cubren la entrada Oeste y sus seis salidas.
- [ ] Después de validar Oeste, repetir con las demás entradas y reunirlas en un solo análisis e informe (`scripts/build_validation_package.py`, TODO-063 y TODO-069).
- [ ] Hacer las dos pasadas independientes, cerrar cada sesión con `q`, comprobarlas con `scripts/verify_annotation_passes.py`, copiar el `sha256` del clip a `referencia.clip_sha256` y firmar los criterios.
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
- [ ] Posterior a validar Oeste: contar peatones como grupo propio y medir las motos, que ya se cuentan como `dos_ruedas`. El modelo actual distingue `pedestrian` y `people`, pero hoy se descartan. No hay medida de precisión de ninguno.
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
- [x] Una sola geometría para el mismo encuadre: el punto del vehículo se lleva al cuadro donde se dibujaron las calles, y las exclusiones al cuadro actual; se detiene si no hay estimación fiable (`carcounter/camera_path.py`).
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
