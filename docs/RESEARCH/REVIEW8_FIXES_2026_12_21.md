# Correcciones del octavo review (commit a5eb4d3)

Índice para el re-review. Las regresiones están en `tests/test_review9_regressions.py`.

| Hallazgo | Corrección | Código |
|---|---|---|
| Alta 1 Pasada sustituida | El registro `.clip.json` sella el contenido del CSV. El anotador lo actualiza en cada guardado (primero el sello, después el CSV) y lo cierra con `q`. El verificador exige sesión cerrada, contenido igual al sellado, al menos un vehículo legible y contenidos distintos entre las dos pasadas | `annotation_seal.py`, `annotation_store.py`, `verify_annotation_passes.py` |
| Alta 2 Empates fundidos | Cada clave en disputa conserva solo los recorridos que recibe en algún óptimo de igual coste; los empates se agrupan con esas parejas. Una pareja compatible que sube el coste ya no une dos empates | `evaluation_matching.py` |
| Media 1 ID ajeno en el reporte | `track_id` y `ended_track` de cada decisión, también rechazada, deben ser el ID que la base registra para ese recorrido. Candidato y alternativas deben aparecer en las observaciones base | `evaluation_report_check.py` |
| Media 2 Candidato con ID 0 | Solo falta un candidato nulo o vacío; el 0 se aplica. También en el CSV de asociaciones y en el video de auditoría | `identity_apply.py`, `recover_identities.py`, `journey_audit_video.py` |
| Media 3 Dos salidas iguales | Todas las salidas del pipeline deben ser archivos distintos antes de abrir ninguno | `journey_runtime.py` |
| Media 4 Registro de eventos | `--output-track-events-csv` es evidencia: sin `--overwrite-outputs` no se pisa, y con ella tampoco puede caer sobre un insumo | `journey_runtime.py` |
| Baja Publicación parcial | Se rechazan destinos que no son archivos antes de escribir. Si un reemplazo falla se restauran los anteriores. El JSON de la evaluación se publica al final | `output_guard.py`, `evaluate_independent_minute.py` |

## Estados de una pasada

| Situación | Al reabrir con el anotador | Verificador |
|---|---|---|
| Cerrada con `q`, sin cambios | Continúa | Acepta |
| Cierre interrumpido (ventana cerrada, fallo) | Continúa | Rechaza hasta cerrar con `q` |
| Guardado interrumpido entre sello y CSV | Reconoce el contenido anterior y lo cuenta en `guardados_interrumpidos` | Rechaza hasta reabrir y cerrar |
| CSV copiado o editado fuera | Rechaza salvo `--migrate-clip-record "quién y por qué"`; queda `declarada` | Rechaza; con migración, acepta con aviso |
| Registro de a5eb4d3 sin sello | Con vehículos exige `--migrate-clip-record` | Rechaza hasta reabrir |

El verificador no prueba que anotaran dos personas distintas; eso lo firma el revisor.

## Comprobación

- Las seis correcciones de código se revirtieron una a una: cada regresión falla sin
  su corrección. El caso de 7 px ya funcionaba.
- 4 200 escenarios aleatorios renumerados: todo lo publicado es invariante.
- Datos reales sobre copias: el ID 999999 y el 1048 en el recorrido 28 se rechazan;
  el control válido sigue en aceptación con criterios ficticios y el primer minuto
  conserva sus cuatro enlaces. Con el manifiesto real, la pasada sustituida, la otra
  del AVI y las de solo encabezado se rechazan.
- Replay de 4 500 cuadros: `recorridos.csv` idéntico, 33 recorridos, 32 eventos y
  963 145 observaciones iguales salvo `run_id`.

## Límites

- Una decisión aceptada cambiada por rechazada en un reporte coherente sigue sin
  detectarse sin repetir el análisis con el video.
- Nada de esto mide precisión; falta la referencia humana.
