# Correcciones del séptimo review (commit b28c1e1)

Índice para el re-review. Las regresiones están en `tests/test_review8_regressions.py`.

| Hallazgo | Corrección | Código |
|---|---|---|
| P0 Salida sobre el video verificado | Primero se resuelven manifiestos y clip; después se comparan las dos salidas con todo lo que la evaluación lee o verifica, incluidas piezas sin huella, perfil y modelo. Además se escribe en temporales y se reemplaza el nombre, así que un enlace nunca deja pasar la escritura a otro archivo | `output_guard.py`, `evaluate_independent_minute.py` |
| Alta 1 Manifiestos adicionales | El paquete es el primer manifiesto y su complementario, que entra siempre. Un auxiliar debe acreditar el mismo paquete; si entre todos registran dos videos, se rechaza. `origin_manifest.piezas` dice qué manifiesto acredita cada huella | `evaluation_manifests.py`, `evaluation_clip.py` |
| Alta 2 Reporte contradictorio | Lista de asociaciones obligatoria; resumen, variantes, conteos y eventos se recalculan desde las asociaciones y la base. La hipótesis de diagnóstico o sugerencias se repite con las observaciones base | `evaluation_report_check.py` |
| Alta 3 Indicador según numeración | El excedente de un empate entre grupos es `mixto`, en `indicators.mixed`; tabla, JSON y texto parten del mismo conteo | `evaluation_anomalies.py`, `evaluation_report.py` |
| Media 1 Huella retroactiva | La huella se crea sola únicamente si la pasada no tiene filas. Con filas exige `--migrate-clip-record` y queda como `declarada` | `record_annotation_clip` |
| Media 2 Colisión de IDs | Un ID reutilizado es negativo, `-(ID × 10000 + periodo)`; los trackers solo emiten IDs no negativos | `track_lifetimes.py` |
| Baja Tiempo de salida | Se compara como cualquier otro campo. `--fps` ya solo escala las ventanas de búsqueda; los tiempos usan los FPS de la corrida | `evaluation_rederivation.py`, `recover_identities.py` |

## Encontrado al validar

- Renumerar también cambiaba el desfase de admisión, el registro del ganador y del
  perdedor de un empate, y la lista de duplicados. Duplicados y uniones en disputa
  solo se confirman si se cumplen en cualquier óptimo: cuando hay más opciones que
  parejas verificadas posibles.
- La copia de un insumo dentro del paquete no se verificaba si el insumo evaluado
  estaba en otra carpeta.
- `render_access_journeys`, `main.py --overwrite-outputs`, `audit_camera_motion`,
  `compare_access_profiles` y `replay_access_observations` podían escribir sobre el
  video. Ahora lo rechazan.

## Cambios de contrato

- Un reporte sin `associations`, `summary`, `variants`, `gap_incidents`,
  `recovered_events` o conteos se rechaza. Los que escribe `recover_identities.py`
  los traen todos.
- `annotate_minute` compara el clip con el `manifiesto.json` que esté junto a
  `--journey-package`, o con `--origin-manifest`.
- `scripts/verify_annotation_passes.py` comprueba las dos pasadas e imprime el valor
  de `referencia.clip_sha256`.

## Límites

- Un reporte coherente que cambie una decisión aceptada por rechazada no se detecta:
  haría falta repetir el análisis con el video.
- Nada de esto mide precisión; falta la referencia humana.
