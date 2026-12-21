# Auditoría de recorridos y entrega para revisión — 2026-12-18

> **Nota 2026-12-21.** Las salidas en `output/` que cita este documento se borraron en la limpieza de esa fecha; el texto queda como registro histórico y sus cifras no se pueden reabrir.

## Alcance

Corrida de auditoría sobre la misma caché del acceso oeste, sin inferencia nueva y sin revisión humana. El resultado sirve para ubicar incidentes y reconciliar panel, eventos y matriz OD; no acredita exactitud física ni sustituye la referencia ciega de TODO-028.

## Insumos y versiones

- Paquete base: `output/agent-check-final/recorridos.json` y `output/agent-check-final/observaciones.csv` (4,500 cuadros, 933,000 filas).
- Perfil: `output/validacion-42-Ie8Sjs/perfil-ajustado.json`.
- Reporte de identidad: `output/agent-identity-diagnostic/report.json`.
- Paquete candidato: `output/agent-identity-recovery/recorridos-recuperados.json`.
- Referencias: `output/validacion-42-Ie8Sjs/comparativa-42.csv`, `cortes.csv` y `huecos-42.csv`.
- Video: `assets/glorieta_normal.mp4`.
- Resultados base: `output/agent-check-final/results.json`.
- Versiones de la corrida integrada: Python 3.10.20, OpenCV 4.10.0.84, NumPy 2.2.6, SciPy 1.15.3, Ultralytics 8.4.21; `run_id` `run-9a5542e30498`.

Comando completo en [ACCESS_JOURNEY_REGRESSION](../GUIDES/ACCESS_JOURNEY_REGRESSION.md#auditoría-de-recorridos-y-decisiones-humanas).

## Resultado de la auditoría

- 42 recorridos auditados, ordenados por riesgo: 10 de riesgo alto, 17 de riesgo medio y 15 sin alertas.
- Revisión humana: 0 de 42 con `reviewed=true`; todos quedaron pendientes. El reporte automático no marcó ninguno como revisado.
- Panel: 42 recorridos, 38 `exit_counted`, 4 incompletos, 38 eventos, 0 recorridos con eventos múltiples. Consistente.
- Contraste con `results.json`: los eventos filtrados por los 42 IDs de la muestra coinciden en recorrido, cuadro y destino; la matriz OD calculada coincide.
- Resultado base contra candidato: 4 recorridos cambiaron (14, 17, 30 y 36); eventos de 38 a 42.
- Media: 42 casos con recortes `antes`, `durante` y `despues` en limpio y marcado (252 imágenes JPG locales en `output/agent-journey-audit/casos/`). El caso 14 se exportó además con clips `clip-limpio.mp4` y `clip-marcado.mp4` de 41 cuadros a 240x240, legibles con OpenCV. Los videos locales no se versionan.

## Reconciliación con las referencias de la regresión

| Fuente | Filas | Emparejadas | Diferencias | Faltantes | Extra |
|---|---:|---:|---:|---:|---:|
| `comparativa-42.csv` | 42 | 42 | 42 | 0 | no aplica |
| `cortes.csv` | 4 | 4 | 4 | 0 | no aplica |
| `huecos-42.csv` | 54 | 54 | 14 | 0 | 0 |

Ejemplos de diferencias registradas, no ocultadas:

- `comparativa-42.csv`: los 42 recorridos difieren en número de observaciones. La causa es la admisión automática calibrada en TODO-043, que confirma 6-57 cuadros antes que la muestra fija; por ejemplo el auto 1 tiene 2,356 observaciones en la corrida y 2,338 en la referencia.
- Dos casos (15 y 16) tienen los IDs 602 y 619 intercambiados respecto a la referencia porque el orden de admisión cambió con esa misma calibración. El destino y los cuadros de salida siguen la pareja del ID actual.
- `cortes.csv`: los cuatro candidatos coinciden en ID y cuadro de inicio. Cambian el error de proyección (3.03 contra 4.12 px en el 14; 7.00 contra 10.08 px en el 30) y el cuadro de zona recuperado en 1-2 cuadros, por el perfil ajustado y el algoritmo de proyección.
- `huecos-42.csv`: los 54 huecos coinciden en recorrido, desde, hasta y tamaño. En 14 de ellos cambia el error de flujo en 0.85-3.0 px; el caso 20 reporta 18.65 px contra 20.27 px de la referencia. El aviso de flujo se mantiene.

## Decisiones humanas y límites

- Las decisiones se guardan en `decisiones.json`, separadas de la corrida. Cada registro incluye revisor, fecha, motivo, `run_id`, versión de corrida y `reviewed`. El comando rechaza mezclar corridas o versiones distintas y permite deshacer reactivando la decisión anterior.
- Las pruebas verifican que el reporte automático deja `reviewed=false`, que solo el comando explícito con revisor y motivo puede marcarlo, que deshacer conserva el historial y que reabrir el directorio no pierde decisiones.
- No se ejecutó una revisión humana real ni se crearon decisiones en la salida de evidencia. La aceptación de exactitud sigue en TODO-028, TODO-030 y TODO-031.
- La interfaz Tk de escritorio no se rediseñó; eso corresponde a TODO-037. Las pruebas de escritorio disponibles son las de la suite y la exportación/lectura de recortes y clips con OpenCV. Las pruebas Tk ocultas siguen colgadas en este entorno.
- `env/bin/python -m pytest -q --ignore=tests/test_wizard.py` aprobó 580 pruebas en la rama `feat/journey-audit` (600 en `main` tras la integración en `00065b6`), incluidas 4 nuevas de `tests/test_journey_audit.py`. Las 10 pruebas no gráficas del wizard mantienen su estado previo.
