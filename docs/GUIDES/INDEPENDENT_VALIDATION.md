# Validación independiente del minuto reservado

Procedimiento para medir el sistema contra una referencia humana independiente, sin recalibrar. Preparación de TODO-049; la aceptación sigue en TODO-028, TODO-030 y TODO-031. La medición no empieza hasta que la referencia humana esté reconciliada; ningún resultado de esta página acredita precisión todavía.

## Paquetes por entrada con líneas marcadas

El paquete vigente usa las líneas O/D trazadas en el [marcador de calles](PROJECTS.md#marcador-de-calles). El original `validacion-independiente` (tres salidas y una entrada mal clasificada como salida) queda intacto como evidencia de su corrida; no se anota con él.

```bash
env/bin/python scripts/build_validation_package.py --project <cliente>/<proyecto>/<vuelo> \
  --name validacion-oeste-v2 --access Oeste \
  --cache reservado-10800 --clip-review validacion-independiente
```

Crea `reviews/<nombre>/` con el perfil congelado, la corrida base, el clip, el plano, los criterios propuestos y `manifiesto.json`, y lo registra en el vuelo. Reutiliza la caché: no repite inferencia. Cuenta todos los tipos de vehículo; `--group ligeros` lo limita, como en `validacion-oeste-v2`. Sin `--clip-review`, recorta el tramo de la caché del video original y comprueba que ningún cuadro se desplace. Para seguir a cada auto hasta el final del video, graba la caché desde el inicio del tramo hasta el último cuadro. Otra entrada es el mismo comando con otro `--access` y otro nombre. Mover una línea exige otro paquete.

**Cruce y tolerancia.** Con líneas marcadas, el sistema admite un vehículo solo cuando su centro cruza la línea en el sentido de la flecha; salir de la zona por detrás o por un lado, como pasa con el temblor de un auto detenido en la fila, no es entrar. Por eso la tolerancia propuesta de entrada es ±15 cuadros y no −60/+10. Se midió en el tramo de calibración, nunca en el reservado. Al evaluar este paquete agrega `--entry-before 15 --entry-after 15`.

Las secciones siguientes describen el tramo y el procedimiento, comunes a ambos. Sus rutas son las del paquete original: para el vigente, cambia la carpeta por la de `reviews/`.

## El minuto reservado

| Campo | Valor |
|---|---|
| Video | `assets/glorieta_normal.mp4` (23,472 cuadros a 30000/1001 fps) |
| Tramo fuente | cuadros 10,800 a 15,299 inclusive (4,500 cuadros) |
| Admisión | cuadros relativos 1 a 1,799 (un minuto) |
| Seguimiento | cuadros relativos 1,800 a 4,500 |
| Separación del tramo de calibración | 905 cuadros sin uso entre el 9,895 y el 10,800; no hay solapamiento |
| Clip limpio para anotar | `output/validacion-independiente/minuto-reservado.mp4` |

El cuadro `N` del clip es el cuadro relativo `N` de la corrida y el cuadro fuente `10800 + N - 1` del video largo. El clip es solo una comodidad de anotación: la referencia puede levantarse sobre el original con el mismo desplazamiento. La extracción usó ffmpeg con `select='between(n,10799,15298)'`, `-fps_mode passthrough` y x264 crf 18; el conteo de cuadros se verificó contra el esperado (4,500).

Reglas del tramo, fijadas antes del ensayo:

- Perfil congelado: copia del ajustado del primer minuto, sin recalibrar con este material. Si se recalibra con este material, el tramo deja de ser independiente y hay que reservar uno nuevo.
- Modelo `models/yolo/yolov8l-visdrone.pt`, SHA-256 `df453572c92593ae7123c6296e36a3ce557d3c15a2c9c1c4aa7f95d307d5cc0c` (verificado en la corrida de caché).
- Misma inferencia, tracker y reglas de asociación que la regresión del primer minuto.
- Las entradas limítrofes (vehículo ya dentro del encuadre en el cuadro 1 o entrando después del cierre de admisión) se anotan y se reportan aparte; no cuentan en el denominador principal ni se borran.

## Corrida base desde la caché

La primera ejecución grabó la caché con inferencia real y escribió el paquete congelado **una sola vez**. Nunca se repite contra las mismas rutas: `main.py` rechaza sobrescribir salidas de evidencia existentes sin `--overwrite-outputs`, y repetir la creación invalida la comparación. Toda verificación posterior corre en una carpeta nueva y contrasta contra el manifiesto.

Verificación de integridad antes y después de cualquier replay (solo lectura):

```bash
env/bin/python -m scripts.verify_validation_package \
  --package-dir output/validacion-independiente
```

Replay de verificación en carpeta nueva (determinista, desde caché):

```bash
mkdir -p output/replay-validacion
env/bin/python main.py \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --replay-detections output/validacion-independiente/detecciones.sqlite \
  --start-frame 10800 --max-frames 4500 \
  --headless --no-save \
  --journey-access Oeste --journey-group ligeros \
  --journey-admission-frames 1799 --journey-followup-frames 2701 \
  --output-journey-observations-csv output/replay-validacion/observaciones.csv \
  --output-journeys-csv output/replay-validacion/recorridos.csv \
  --output-journey-events-json output/replay-validacion/recorridos.json \
  --output-json output/replay-validacion/results.json
```

El replay es correcto si `recorridos.csv` es idéntico byte a byte al congelado y las observaciones solo difieren en la columna `run_id` (la semilla incluye el origen de detecciones por diseño). Si la carpeta de replay ya tiene archivos, el comando se rechaza: cada verificación estrena carpeta o declara el pisado con `--overwrite-outputs`.

Las variantes se generan con `scripts/recover_identities.py` en modos `diagnostic`, `suggestions` y `recovery` sobre las mismas observaciones, igual que en [ACCESS_JOURNEY_REGRESSION.md](ACCESS_JOURNEY_REGRESSION.md). La recuperación sigue apagada por defecto y sus enlaces son hipótesis hasta la revisión humana. La recuperación y la evaluación verifican la procedencia igual que el auditor: observaciones y paquete de la misma corrida, derivación contra la corrida base; insumos históricos sin firma solo con `--allow-unprovenanced` explícito.

## Referencia humana en dos pasadas

Sobre el clip limpio, sin overlay del sistema ni acceso a los resultados automáticos. La herramienta de anotación recorre el clip cuadro a cuadro y guarda cada marca al instante; las dos pasadas son archivos separados y ninguna ve la otra ni predicciones del detector:

```bash
env/bin/python scripts/annotate_minute.py --project <cliente>/<proyecto>/<vuelo> \
  --review validacion-oeste-v2 --pass 1
```

Teclas: `a`/`d` retrocede/avanza un cuadro (`A`/`D` de a diez), clic sobre el vehículo fija la posición, `e` marca la entrada, `c` registra un punto de control en el cuadro y posición actuales, `1` a `6` marcan la salida según el número del plano ([instrucciones](INSTRUCCIONES_ANOTADOR.md)), `0` deja constancia de vehículo sin salida, `b` el fin de visibilidad, `n` crea vehículo, `[`/`]` cambian de vehículo, `u` quita el último control, `x` borra (dos pulsaciones), `g`/`v` cambian grupo y clase, `k` cicla el carril, `t` edita las notas, `m` limítrofe, `i` indeterminado, `q` sale. La pantalla rotula la fase `[admision]` o `[seguimiento]` con el corte del paquete (1799). Las coordenadas se guardan a resolución completa aunque la ventana se vea escalada; reabrir el mismo archivo continúa donde quedó.

1. **Pasada 1** y **pasada 2** independientes (dos sesiones o dos personas). Cada pasada produce su `referencia-pasada-N.csv`. Ninguna pasada copia eventos predichos; quien conoce los resultados del sistema no debe ser el único anotador ciego.
2. **Reconciliación**: se cruzan las dos pasadas, toda diferencia de entrada, destino o cuadro se resuelve mirando el video, y el resultado queda en `referencia-humana.csv` con revisor, fecha y alcance. Solo entonces puede marcarse `reviewed=true` en el manifiesto.
3. Los casos que no se pueden resolver se marcan `indeterminado=si` con el motivo y se reportan aparte en todos los denominadores.

Formato por vehículo (una fila por auto, clave humana propia):

| Columna | Contenido |
|---|---|
| `clave` | Clave humana estable (H1, H2, ...); no es el ID del tracker |
| `grupo_eps` | `ligeros`, `pesados` o `dos_ruedas`; motos y pesados se evalúan aparte del ensayo de ligeros |
| `clase_visible` | auto, van, combi, pickup, remolque u otro tipo visible |
| `acceso` | Acceso de entrada (en este ensayo, Oeste) |
| `carril` | Carril dentro del acceso si se distingue |
| `cuadro_entrada` | Cuadro relativo del cruce físico de entrada |
| `puntos_control` | Al menos dos, `cuadro:x:y` separados por `;` dentro del anillo |
| `destino` | Zona de salida o vacío si no se observa salida |
| `cuadro_salida` | Cuadro relativo de salida o vacío |
| `cuadro_fin` | Último cuadro en que el vehículo es visible en el tramo |
| `entrada_limitrofe` | `si` si ya estaba dentro al inicio o entra tras el cierre |
| `indeterminado` | `si`/`no` y motivo en `notas` |
| `notas` | Oclusiones, dudas, comportamiento inusual |

Hay vehículos que el detector nunca verá: también se anotan. Son los omitidos del sistema y entran en el denominador de cobertura.

Los puntos de control no son un extra: en el primer minuto tres vehículos entraron en pelotón a menos de diez cuadros de distancia (admisiones 964, 971 y 973) y la sola entrada no puede saber cuál es cuál. Sin puntos de control esos casos quedan como duplicados o uniones indesligables y no permiten aceptar ni rechazar nada. Anota al menos dos puntos separados dentro del anillo por vehículo, en cuadros donde no esté ocluido.

## Límites acordados antes de evaluar

Los valores de esta tabla se congelan antes de correr la evaluación y se copian al manifiesto del reporte. Cambiarlos después invalida la comparación.

| Parámetro | Valor propuesto | Uso |
|---|---|---|
| Ventana de cuadro de entrada | −60/+10 | La admisión precede al cruce físico humano (mediana 12, máximo 57 en el primer minuto); el desfase se mide y reporta |
| Tolerancia de posición en control | 6 px mediana | Confirmar que el recorrido sigue al mismo vehículo |
| Tolerancia de cuadro de salida | ±15 | Diferencia aceptable de `cuadro_salida` una vez emparejado |
| Grupo del ensayo principal | `ligeros` | Pesados y dos ruedas se reportan aparte |
| Tratamiento de limítrofes | aparte | Fuera del denominador principal, contados en su propia línea |
| Tratamiento de indeterminados | aparte | No suman acierto ni error; se listan |
| Duplicados del sistema | error | Dos recorridos del sistema para un mismo vehículo humano |
| Uniones erróneas | error | Un recorrido del sistema que mezcla dos vehículos humanos |
| Intercambio de identidad | error | El recorrido cambia de vehículo humano dentro del anillo |

## Evaluación

La evaluación de aceptación verifica las tolerancias y el tramo contra los criterios congelados; un desacuerdo la detiene antes de calcular:

```bash
env/bin/python -m scripts.evaluate_independent_minute \
  --reference output/validacion-independiente/referencia-humana.csv \
  --base-package output/validacion-independiente/recorridos.json \
  --base-observations output/validacion-independiente/observaciones.csv \
  --frozen-criteria output/validacion-independiente/criterios-congelados.json \
  --origin-manifest output/validacion-independiente/manifiesto.json \
  --output-dir output/validacion-independiente/evaluacion
```

El `--origin-manifest` verifica huellas y conteos de los insumos contra el
manifiesto congelado **antes de calcular**; sin él la integridad no está
probada y el resultado queda provisional aunque todo lo demás esté firmado.
El reporte de recuperación debe registrar el run_id y las huellas de sus
insumos (las versiones nuevas de `recover_identities.py` lo hacen); un
reporte sin esa procedencia se rechaza porque no puede acreditar de qué
corrida nació. Cuando hay enlaces aceptados el reporte también registra las
huellas de las salidas derivadas y el evaluador las contrasta: una variante
alterada después de la derivación no coincide con lo que la herramienta
escribió. Cada salida del paquete concilia con su evento individual (destino
y cuadro), nunca solo con totales por destino. El modelo declarado se contrasta
contra `run.cache_signature.model_sha256`, el perfil contra `run.config_snapshot`
llave por llave y las ventanas de admisión y seguimiento por ambos extremos,
contiguas y dentro del clip, incluido el último cuadro.

**Clip anotado.** El evaluador usa la pieza de video del paquete o la copia que
indique `--clip`; la identidad es la huella, no la ruta ni las dimensiones. Cada
pasada deja `<pasada>.csv.clip.json` al empezar. Al reconciliar, comprueba ambas:

```bash
env/bin/python -m scripts.verify_annotation_passes \
  clients/<cliente>/projects/<proyecto>/flights/<vuelo>/reviews/pasadas-validacion-oeste-v2/referencia-pasada-1.csv \
  clients/<cliente>/projects/<proyecto>/flights/<vuelo>/reviews/pasadas-validacion-oeste-v2/referencia-pasada-2.csv \
  --origin-manifest clients/<cliente>/projects/<proyecto>/flights/<vuelo>/reviews/validacion-oeste-v2/manifiesto.json
```

Registra el valor que imprime como `referencia.clip_sha256` en los criterios
firmados: sin él, o si falta una pieza del manifiesto, el resultado es provisional.
Una pasada con vehículos y sin registro no se retoma hasta confirmar el clip con
`--migrate-clip-record "quién y por qué"`; esa huella queda como declarada.

El registro también sella el contenido del CSV en cada guardado. Cierra siempre la
sesión con `q`: una sesión abierta, un CSV copiado o editado fuera del anotador, una
pasada vacía o dos pasadas con el mismo contenido no se verifican. Un cambio externo
legítimo se declara al reabrir con `--migrate-clip-record`, igual que una pasada
empezada antes del sello. Guarda cada CSV junto con su `.clip.json`; no los copies
por separado. Salir con avisos pendientes (`q` dos veces) guarda el trabajo como
borrador: el verificador no lo acepta hasta reabrir, resolverlos y cerrar. Estados y casos en `docs/RESEARCH/REVIEW8_FIXES_2026_12_21.md`.

**Manifiestos.** El complementario entra solo. Repetir `--origin-manifest` sirve
para auxiliares del mismo `paquete`; no pueden aportar otro video.

**Recálculo de la variante.** La variante se vuelve a derivar con el código actual.
Si cambia la lógica de conteo o de enlaces, regenera la variante.

**Caso sin enlaces aceptados.** Cuando la recuperación no acepta ningún enlace no existen `recorridos-recuperados.json` ni `observaciones-recuperadas.csv`; la variante recuperada es la corrida base y no hay nada que confrontar. El comando anterior es suficiente y correcto. Si se quiere dejar constancia explícita, se admite el reporte solo:

```bash
  # argumentos adicionales, sin paquete ni observaciones derivadas
  --recovery-report output/validacion-independiente/recuperacion-v2/report.json
```

El reporte queda registrado como variante `identica_a_base` con sus enlaces rechazados contados; un reporte **con** enlaces aceptados exige el paquete derivado real y nunca se declara idéntico.

**Caso con enlaces aceptados.** Si una recuperación futura acepta enlaces, la evaluación agrega la variante real:

```bash
  # argumentos adicionales al comando base
  --recovery-report output/validacion-independiente/recuperacion-v2/report.json \
  --recovery-package output/validacion-independiente/recuperacion-v2/recorridos-recuperados.json \
  --recovery-observations output/validacion-independiente/recuperacion-v2/observaciones-recuperadas.csv
```

Las rutas `recuperacion-v2/` y `output/agent-identity-recovery-v5/` son las copias regeneradas con procedencia completa: run_id, huellas de insumos y huellas de las salidas derivadas. Los reportes históricos (`recuperacion/`, `agent-identity-recovery-v3/`) se conservan sin tocar como evidencia de su corrida, pero no pasan la verificación estricta. Una variante derivada exige además su reporte: la derivación declarada en el paquete es autoafirmada y el evaluador compara el diff base-variante contra las asociaciones aceptadas — cualquier cambio de destino, cuadro o estado sin enlace que lo explique se rechaza. Además recalcula la variante desde las observaciones base con los enlaces del reporte y exige el mismo resultado; si la corrida no guarda `config_snapshot`, el resultado queda provisional.

El reporte compara base y recuperación contra las mismas etiquetas y desglosa (no hay variante de solo sugerencias porque las propuestas no alteran el conteo; su juicio va enlace por enlace en `recovery_links`):

- aforo por ruta (acceso → destino) y por grupo: humano contra sistema;
- entradas admitidas, omitidas y espurias;
- destinos correctos, incorrectos y ausentes con el desfase de cuadro;
- intercambios de identidad, uniones erróneas y duplicados por vehículo;
- enlaces de recuperación confirmados o refutados por la referencia: la referencia manda;
- limítrofes e indeterminados en líneas separadas, nunca escondidos en el total.

`reviewed=true` en cualquier artefacto solo lo produce el revisor humano reconciliado. El reporte automático usa `reviewed=false` y declara qué pasadas entraron.

## Ciclo de vida de los criterios y la referencia

El documento de criterios nace como propuesta (`propuesto_pendiente_de_acuerdo_humano`) y esa versión se conserva: es la evidencia de qué se propuso antes del acuerdo. Cuando el revisor humano firma, se registra **otra versión** del documento — nunca se edita la propuesta — con `estado: acordado`, el bloque `acuerdo_humano` completo (revisor, fecha y alcance sin espacios vacíos) y, una vez reconciliadas las dos pasadas, la huella de la referencia definitiva en `referencia.sha256`. Una evaluación con criterios firmados pero con otra referencia queda provisional: la medición oficial usa exactamente la referencia registrada. El modelo y el perfil del documento se contrastan contra lo que la corrida ejecutó de verdad (firma de caché y snapshot de configuración del paquete), así que declarar otros archivos con sus propias huellas no valida nada.
