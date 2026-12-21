# Correcciones del tercer review (`4e7843d`): evidencia y reproducción

> **Nota 2026-12-21.** Las salidas en `output/` que cita este documento se borraron en la limpieza de esa fecha; el texto queda como registro histórico y sus cifras no se pueden reabrir.

2026-12-18. Índice de verificación de la sexta entrega (TODO-052), sobre los hallazgos del tercer informe (`output/review-4e7843d/INFORME.md`, local no versionado; evidencias en `output/review-4e7843d/evidencias.zip`). Cada reproducción del reviewer tiene aquí su corrección y su regresión versionada. Suite: 820 pruebas en `fix/review-evaluator-hardening`.

## Estado por hallazgo

| Hallazgo | Corrección | Regresión versionada |
|---|---|---|
| Evaluador pierde vehículos recuperados | `trajectory_index` indexa posiciones por número de recorrido a través de filas originales y `association_accepted`; la trayectoria evaluable cubre el cambio de identidad | `tests/test_independent_evaluation.py` + verificación real abajo |
| Captura reutiliza clics | Ciclo de vida del clic: `set_pending_position` lo amarra a cuadro y vehículo, se consume al guardar, se invalida al navegar o cambiar de vehículo; corrección de un control en el mismo cuadro permitida | `tests/test_annotation_session.py` (secuencia exacta del reviewer) |
| Anotaciones incompletas contaminan | Importación con cierre obligatorio en tres formas (salida, sin salida con fin de visibilidad, indeterminado con motivo); entradas tras el cierre de admisión quedan limítrofes automáticamente; cuadros fuera del tramo son error | reglas de borde en `test_independent_evaluation.py` (cuadros 1, 1799, 1800, 4500, 4501) |
| Emparejamiento con asignaciones forzadas | Asignación por niveles sin forzado: parejas verificadas primero, las fallidas o sin evidencia nunca sacrifican una verificada; empates declarados como ambigüedad `no_evaluable`; resultado invariante a permutar filas | `tests/test_review3_regressions.py` con `tests/fixtures/review3_casos.json` (casos exactos del ZIP) |
| Proximidad espacial inventa anomalías | Duplicado/unión confirmado solo cuando un recorrido sin mejor explicación verifica los controles; verificaciones cruzadas entre parejas verificadas se reportan como `spatial_compatibilities`, nunca como anomalía | caso `cercanos` del ZIP: 0 duplicados, 0 uniones, compatibilidades informadas |
| Enlace consistente con identidad contradicha | El enlace exige identidad verificada a ambos lados: base contradicha (`vehiculo_distinto`) o sin evidencia pre-enlace nunca acredita; continuidad posterior exige un control verificado después del enlace; candidatos refutados por controles no cuentan como ambigüedad; enlace y destino se publican por separado | 10 casos de enlaces en `test_review3_regressions.py`, caso `contradiccion` incluido |
| Mezcla de evidencias | Manifiesto de la evaluación con sha256, conteos de filas y asociaciones aceptadas; el reporte debe corresponder a los tramos aceptados de las observaciones derivadas; CSV recortados rechazados por cobertura de recorridos y llegada a la salida | casos de integridad en `test_review3_regressions.py` |
| Referencia vacía y criterios vacíos verificados | Referencia sin filas es error salvo `--allow-empty-reference` explícito; documento de criterios incompleto nunca se marca verificado y degrada el resultado a simulación (`provisional` con la lista de campos faltantes) | casos de niveles en `test_review3_regressions.py` |

## Verificaciones clave con datos reales

**Los cuatro enlaces recuperados del primer minuto quedan acreditados.** Con la referencia sintética S14/S17/S30/S36 del ZIP del reviewer (controles exactos de `controles-derivados.json`), la evaluación de punta a punta sobre `output/agent-check-final` + `output/agent-identity-recovery-v3` produce:

| Recorrido | Enlace | Veredicto | Destino |
|---|---|---|---|
| 14 | 664 → 951 | `consistente` | correcto, mejorado |
| 17 | → 1000 | `consistente` | correcto, mejorado |
| 30 | → 1180 | `consistente` | correcto, mejorado |
| 36 | → 1155 | `consistente` | correcto, mejorado |

La variante de recuperación empareja los cuatro vehículos con destino correcto y cobertura 2/2 (antes 1/2 `no_evaluable`); la base queda `no_evaluable` por interrupción, que es su estado correcto. El reporte real pasa la verificación de correspondencia contra las observaciones derivadas.

**Casos sintéticos exactos del ZIP.** `asignacion_forzada`: la pareja perfecta queda emparejada y la forzada sin pareja (antes ambas `vehiculo_distinto`). `orden_AB` vs `orden_BA`: métricas idénticas, empate declarado como ambigüedad en vez de destino al azar. `cercanos` (5 px con tolerancia 6): dos emparejados, cero duplicados, cero uniones, cuatro compatibilidades espaciales informadas. Un duplicado real sin explicación sigue confirmándose (negativo versionado).

## Decisiones de diseño frente al informe

**La refutación es por punto, la confirmación por agregado.** Un candidato con un solo control cubierto fuera de tolerancia queda refutado (el vehículo humano estaba en el control y ese recorrido en otra parte), aunque el umbral de dos puntos para confirmar no se alcance. La refutación usa el margen de tolerancia ya decidido en la evidencia; lo que no se puede refutar se declara ambigüedad, nunca se resuelve por orden de archivo.

**La base interrumpida acredita por su tramo.** Exigir cobertura total en la variante base sería contradictorio: el recorrido base está interrumpido por naturaleza. La identidad previa al enlace se acredita con un control anterior verificado dentro de tolerancia; la continuidad posterior con uno posterior verificado en la recuperación.

**La evaluación es evidencia y no se pisa.** `evaluacion.json` existente rechaza reescritura sin `--overwrite`; el manifiesto registra sha256 de cada insumo, conteos de filas y los pares recorrido-candidato aceptados, de modo que cualquier mezcla o recorte posterior se detecta comparando contra él.

**Simulación y aceptación son niveles explícitos.** El resultado es `aceptacion` solo con criterios completos (tolerancias, regla de grupo, video y cuadro inicial del tramo), acuerdo humano firmado y la referencia reconciliada registrada por sha256; cualquier eslabón ausente degrada a `provisional` con la razón exacta, y los criterios incompletos se rotulan simulación.
