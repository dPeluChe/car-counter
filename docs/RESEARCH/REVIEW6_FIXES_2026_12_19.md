# Correcciones del sexto review (commit 46e33a5)

Índice para el re-review. Las regresiones están en `tests/test_review7_regressions.py`.

| Hallazgo | Corrección | Código |
|---|---|---|
| P0-1 Asociaciones contradictorias | Un solo lector de enlaces exige que `mode`, `decision`, `applied` y `status` coincidan, sin duplicados. Diff, tramos, veredictos y manifiesto leen de ahí. Un reporte auténtico de sugerencias no aplica nada y se declara `identica_a_base` con `accepted_not_applied` | `evaluation_associations.py` |
| P0-2 Clip ajeno | Manda la huella: `--clip` debe ser la pieza del manifiesto, en cualquier ruta; sin la opción se usa esa pieza. La huella, las dimensiones y los cuadros quedan en `manifest.clip` | `evaluation_clip.py` |
| Alta 1 Derivación incrustada | Modo, ajustes y enlaces (recorrido, ID terminado, candidato) iguales a los del reporte | `verify_embedded_derivation` |
| Alta 2 ID reutilizado | La purga cierra la vida del ID; si reaparece recibe `ID + 1 000 000 × periodo`, y evento, recorrido, CSV y replay quedan separados. Un CSV antiguo que mezcle dos vidas se rechaza | `track_lifetimes.py` |
| Alta 3 Dirección tras un hueco | Solo cuentan las posiciones contiguas desde el último hueco; la estela dibujada no cambia | `counting.py`, `access_routes.py` |
| Alta 4 Salida sobre insumo | Se comparan salidas e insumos antes de escribir, con enlaces simbólicos y duros; también en el evaluador, los comparadores y el replay | `output_guard.py` |
| Media 1 Empate en nivel fallido | Sin identidad firme se publica `journey_number: null` y `journey_candidates`, nunca un número ni un destino | `evaluation_matching.py`, `evaluation_variant.py` |
| Media 2 Déficit de otro grupo | `indicators.main` e `indicators.total`, más `tie_deficit_by_group`. Un empate entre grupos se cuenta como `mixto` porque quién pierde es arbitrario | `evaluation_anomalies.py` |
| Media 3 ID duplicado en un cuadro | Contador, monitor y exportador reciben una caja por ID, con el mismo criterio que el replay | `TrackLifetimes.resolve_boxes` |
| P2 Recálculo incompleto | También compara `totals`, `recovery`, `run_id` y los tiempos de cada fila | `evaluation_rederivation.py` |

## Cambios de contrato

- La aceptación exige además el clip verificado, todas las piezas con huella del
  manifiesto presentes y `referencia.clip_sha256` en los criterios firmados.
- Cada pasada de anotación deja `<pasada>.csv.clip.json` con la huella del clip y
  no se puede retomar con otro.
- El recálculo supone que el código actual reproduce la derivación: si cambia la
  lógica de conteo hay que regenerar la variante, no relajar la comprobación.

## Verificación con datos reales

| Prueba | Resultado |
|---|---|
| Replay de 4 500 cuadros desde la caché congelada | `recorridos.csv` idéntico byte a byte; 963 145 observaciones iguales salvo `run_id`; 33 recorridos y 32 eventos iguales |
| Primer minuto, variante auténtica | exit 0; enlaces 14, 17, 30 y 36 consistentes, destino correcto |
| Siete alteraciones de esa variante (incluye `applied=false` y 951→368) | exit 2 las siete |
| Minuto reservado con acuerdo ficticio y clip resuelto | aceptación, 9 piezas |
| Mismo caso con video negro de 4 500 cuadros | exit 2 |
| Propuesta sin firmar, o firmada sin `clip_sha256` | provisional |
| Mutaciones: quitar cada corrección por separado (11) | fallan las 11 |

La referencia y el acuerdo usados son sintéticos: prueban el evaluador, no miden la
precisión del sistema. Eso sigue pendiente de las dos pasadas humanas. La reutilización
de un ID no se observó en los CSV reales; se cubre con casos sintéticos.
