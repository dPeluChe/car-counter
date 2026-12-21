# Correcciones del review de `00065b6`: evidencia y reproducción

> **Nota 2026-12-21.** Las salidas en `output/` que cita este documento se borraron en la limpieza de esa fecha; el texto queda como registro histórico y sus cifras no se pueden reabrir.

2026-12-18. Índice de verificación de las cuatro entregas del ciclo de correcciones (TODO-046 a TODO-049). Cada hallazgo del informe del reviewer (`output/review-00065b6/INFORME.md`, local no versionado) tiene aquí su corrección, su regresión versionada y su verificación en datos reales. Los conteos de pruebas corresponden a `env/bin/python -m pytest -q --ignore=tests/test_wizard.py` en la rama de cada entrega.

## Estado por hallazgo

| Hallazgo | Corrección | Regresión versionada | Evidencia real |
|---|---|---|---|
| A1 foco equivocado | Foco en el corte de identidad, una ficha por incidente, clips de ambos extremos | `tests/test_audit_review_regressions.py` (test_a1) | Focos 1824/1942/2418/2381 en los autos 14/17/30/36 |
| A2 marcas de otro cuadro | Caja solo con observación exacta; ausencias rotuladas; candidato con color y leyenda | test_a2 | Verificado visualmente dentro del hueco del 30 |
| A3 mezcla de corridas | `journey_provenance.py` verifica run_id, desplazamiento, video y derivación antes de calcular | test_a3 | Rechazo verificado con CSV de otra corrida; legacy exige `--allow-unprovenanced` |
| A4 apropiación de evento ajeno | Exclusión de candidatos con entrada independiente o salida registrada en la corrida completa | `tests/test_a4_a6_m5_recovery_isolation.py` | 12 candidatos excluidos en la regeneración real; los 4 enlaces históricos se mantienen |
| A5 lento en sentido contrario | Estado tri-valorado: destino pendiente hasta dirección fiable | `tests/test_access_routes.py` (7 casos del reviewer) | Regresión real intacta: 38 eventos base |
| A6 resúmenes contradictorios | Resumen, auditoría y render sobre la misma secuencia canónica acotada; grupo y procedencia preservados | test_a6 (incluye equivalencia de campos y último punto) | Observaciones concuerdan con el CSV derivado (1476/1496/843/1303); hueco de 40 del auto 30 visible; 932,990 filas con grupo |
| A7 perfil sobrescrito | Copia calibrada validada en temporal; el original no se puede elegir | test_a7 | Casos de cancelación, ruta original y validación fallida |
| M1 caducidad dispareja | Purge compartido entre ejecución y replay; dedupe por ID primario unificado | `tests/test_m1_replay_expiry.py` | Caso exacto del reviewer: 0 eventos en ambos modos |
| M2 consistencia falsa | Reconciliación externa por destino/origen/cuadro contra `results.json` | test_m2 | Destino alterado nunca reporta consistente |
| M3 cruce por número | Emparejamiento por identidad de entrada con el mapa de correspondencias | test_m3 | Autos 15/16 intercambiados se emparejan correctamente |
| M4 huecos sin comparar | Unión de claves de ambos archivos; cobertura temporal y numérica separadas | test_m4 | 54 pares con cobertura completa; ausencias informadas |
| M5 proyección fuera de escena | Dentro de escena no se marca; fuera de imagen/ROI/exclusión deriva a revisión | test_m5 | Proyección del reviewer en (−5,20) derivada a revisión |
| M6 decisiones huérfanas | Validación de existencia de recorrido y candidato; revisor al deshacer | test_m6 | Rechazos verificados en pruebas |
| M7 validez incompleta | Clasificación inferencia/tracker/conteo, manifiesto verificado, falsas salidas detectadas, Tk no bloqueado | `tests/test_m7_calibration_validity.py` | `tracker.match_thresh` a 0.01 invalida la comparación |
| M8 panel y errores | Panel en vivo rotulado provisional; errores de dibujo/escritura/lectura propagados al manifiesto y al reporte | `tests/test_m8_degraded_errors.py` | Suite falla ante excepciones de hilos (pytest.ini) |

## Regeneración completa sobre la misma caché

```bash
# recuperación con las tres variantes (observaciones del primer minuto)
env/bin/python -m scripts.recover_identities \
  --observations output/agent-check-final/observaciones.csv \
  --journey-package output/agent-check-final/recorridos.json \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --output-dir output/agent-identity-recovery-v3 \
  --mode recovery --video assets/glorieta_normal.mp4

# auditoría de la corrida original CON la recuperación en contexto (vista de cortes)
# sin --identity-report los casos quedan sin asociación y los focos caen en
# cualquier hueco; con él, los focos 1290/2814/2459/2981 de 14/17/30/36 se reproducen
env/bin/python -m scripts.review_access_journeys \
  --video assets/glorieta_normal.mp4 \
  --journey-package output/agent-check-final/recorridos.json \
  --observations output/agent-check-final/observaciones.csv \
  --identity-report output/agent-identity-recovery-v3/report.json \
  --candidate-package output/agent-identity-recovery-v3/recorridos-recuperados.json \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --output-dir output/agent-audit-v3 --export-clips

# auditoría del paquete derivado en sí (vista de la variante recuperada)
# las asociaciones incrustadas en el paquete se cargan solas; no hace falta
# repetir --identity-report para habilitar los candidatos del incidente
env/bin/python -m scripts.review_access_journeys \
  --video assets/glorieta_normal.mp4 \
  --journey-package output/agent-identity-recovery-v3/recorridos-recuperados.json \
  --observations output/agent-identity-recovery-v3/observaciones-recuperadas.csv \
  --config output/validacion-42-Ie8Sjs/perfil-ajustado.json \
  --output-dir output/agent-audit-derivado-v3 --export-clips
```

Resultados de la regeneración con las correcciones aplicadas:

- 38 eventos sin recuperación, 38 con solo sugerencias, 42 con recuperación; cero perdidos, cero empates.
- Los cuatro enlaces históricos (14→951, 17→1000, 30→1180 con aviso de flujo, 36→1155) se mantienen y no colisionan con el conteo global.
- 12 candidatos quedaron excluidos por entrada independiente o destino ya registrado en la corrida completa.
- La re-lectura de las observaciones derivadas reproduce los mismos 42 eventos.
- La auditoría reporta las observaciones canónicas correctas (1476/1496/843/1303) y el hueco de 40 cuadros del auto 30 como incidente en 2418→2459.

## Paquete de validación independiente

`output/validacion-independiente/` (local, no versionado): clip limpio del minuto reservado (cuadros fuente 10,800-15,299, sin solapamiento), plantillas de anotación en dos pasadas, criterios propuestos pendientes de acuerdo humano, caché de detecciones y corrida base completa. Protocolo y evaluación en [../GUIDES/INDEPENDENT_VALIDATION.md](../GUIDES/INDEPENDENT_VALIDATION.md).

Corrida base del minuto (2026-12-18, inferencia real, `run-44136300b4f1`):

- 33 recorridos, 32 con salida contada (Norte 6, Derecha superior 20, Derecha inferior 6), un incompleto.
- El incompleto es el recorrido 28: continuo sin huecos por 1,800 cuadros desde su admisión y perdido en el cuadro 2,359 sin salida; su único candidato de continuación quedó **rechazado** por velocidad incompatible, de modo que base y recuperación coinciden en 32 eventos y la duda queda para la revisión humana, como corresponde.
- 5 recorridos presentes al inicio (limítrofes de entrada); 963,145 filas de observaciones.
- 644 huecos del mismo ID analizados, 4 con aviso de posible cambio de vehículo.
- `excluded_after_admission: 56` no es una anomalía: son vehículos que cumplieron los criterios de acceso y grupo pero aparecieron después del cierre de admisión (cuadro 1,799), dentro de la ventana de seguimiento; correctamente no reciben recorrido porque ya no hay tiempo de observar su tránsito completo. La tasa es consistente con la de admisión (0.62/s contra 0.55/s).
- Verificación adicional del recorrido 28 (el incompleto): vehículo detenido 35 segundos en la fila dentro del anillo que arrancó y se perdió; el track 1048 es casi con certeza el mismo vehículo duplicado (posiciones a 2-3 px en diez cuadros simultáneos), pero el enlace quedó rechazado porque la razón de velocidades se calculó sobre el ruido de un ajuste casi estacionario. Registrado como TODO-050 con propuesta de corrección; el paquete del minuto queda congelado con la lógica vigente.

Reproducibilidad verificada el mismo día: el replay desde `detecciones.sqlite` (`--replay-detections`, mismo tramo y selección) terminó en 1m42s y produjo `recorridos.csv` byte por byte idéntico, los mismos 33 recorridos y 32 eventos con los mismos destinos y cuadros, y las 963,145 filas de `observaciones.csv` idénticas salvo la columna `run_id`. Esa columna difiere por diseño: la semilla incluye el origen de detecciones (inferencia real contra replay), de modo que una corrida de replay nunca se confunde con la de inferencia.

La evaluación no corre hasta tener la referencia humana reconciliada. La plomería del evaluador (`scripts/evaluate_independent_minute.py`) se verificó de punta a punta contra una referencia sintética derivada de la regresión del primer minuto: emparejamientos, aforo por ruta, desfase de admisión y veredicto de enlaces coherentes; los pelotones de entrada simultánea (admisiones 964/971/973 del primer minuto) quedan correctamente reportados como duplicados/uniones indesligables sin puntos de control.

## Límites que siguen abiertos

- Los cuatro enlaces recuperados no tienen validación humana; llegar a 42 no es criterio de éxito.
- La recuperación automática permanece apagada por defecto.
- Las pruebas Tk ocultas del wizard cuelgan en este entorno (limitación previa); el rediseño de la GUI sigue en TODO-037.
- No hay validación humana de exactitud todavía: es la validación independiente pendiente.
