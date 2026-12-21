# Seguimiento del noveno review (sobre 7bd0c60, ya en main)

Dev 1 aprobó el PR #41 y pidió llevar tres observaciones en una entrega corta. Las
regresiones están en `tests/test_review10_regressions.py`.

| Observación | Corrección | Código |
|---|---|---|
| Media · Cierre forzado con `q q` | El anotador guarda igual, pero si quedan pendientes la pasada se cierra como `borrador` con la lista en `pendientes`. El verificador rechaza borradores y además pasa cada CSV por el lector del evaluador con los cuadros y el corte de admisión del paquete antes de imprimir la huella | `annotation_seal.py`, `annotate_minute.py`, `verify_annotation_passes.py` |
| Media · IDs omitidos o fraccionarios | Si la base identifica el recorrido, `track_id` y `ended_track` son obligatorios. Un ID debe ser entero exacto: 0 y negativos valen; 410.9, `"410.9"` y booleanos no | `evaluation_report_check.py` |
| Baja · CSV ausente al reabrir | Solo un guardado realmente pendiente (`guardado_pendiente`) se reconoce como interrumpido. Si falta el CSV de un registro sellado, el anotador se detiene y deja el registro intacto hasta restaurar la pareja | `annotation_seal.py` |

## Comprobación

- Cada corrección se revirtió por separado y su regresión falla.
- Anotador sobre el clip real con teclas simuladas: `n q q` deja borrador y el
  verificador lo rechaza; corregido y cerrado con `q`, verifica con la huella oficial.
- Copias reales del reporte del minuto reservado: sin `track_id`/`ended_track`, sin
  `ended_track` o con 410.9 se rechazan. El control y los cuatro enlaces del primer
  minuto siguen igual.
- Sin cambios de tracking ni conteo: no hizo falta replay.
