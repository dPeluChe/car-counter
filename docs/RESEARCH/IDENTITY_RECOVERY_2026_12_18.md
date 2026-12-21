# Recuperación de identidad sobre la caché del acceso oeste — 2026-12-18

> **Nota 2026-12-21.** Las salidas en `output/` que cita este documento se borraron en la limpieza de esa fecha; el texto queda como registro histórico y sus cifras no se pueden reabrir.

## Alcance

Evaluación en modo diagnóstico y recuperación de los cuatro recorridos sin salida de la regresión del acceso oeste. Se usó la misma caché `output/agent-check-final/observaciones.csv` y el paquete `output/agent-check-final/recorridos.json`, sin inferencia nueva y sin revisión humana. La recuperación automática permanece apagada por defecto.

## Insumos

- Observaciones: 933,000 filas de la corrida integrada de 4,500 cuadros.
- Perfil: `output/validacion-42-Ie8Sjs/perfil-ajustado.json`.
- Video para flujo y apariencia: `assets/glorieta_normal.mp4`.
- Configuración de ventanas: 15 cuadros antes del fin, 50 después, mínimo 20 observaciones del candidato, proyección con los últimos 20 cuadros, error máximo de proyección 15 px, aviso de flujo a partir de 12 px y margen de fin de tramo 30 cuadros. Todos son parámetros configurables en `scripts/recover_identities.py`; `--fps` y `--scale` ajustan los valores por defecto.

## Variantes sobre la misma caché

| Variante | Eventos de muestra | Recorridos con salida |
|---|---:|---:|
| Sin recuperación | 38 | 38 |
| Solo sugerencias | 38 | 38 |
| Recuperación habilitada | 42 | 42 |

La recuperación agregó los recorridos 14, 17, 30 y 36; no perdió eventos, no cambió destinos de los 38 existentes y no produjo empates. Las sugerencias solas conservaron exactamente el aforo original.

## Asociaciones encontradas

| Recorrido | ID que termina | ID candidato | Inicio del candidato | Causa | Error de proyección | Error de flujo | Apariencia | Decisión |
|---:|---:|---:|---|---|---:|---:|---:|---|
| 14 | 664 | 951 | 1 cuadro antes del corte | `simultaneous_ids` | 3.03 px | 4.39 px | 0.987 | aceptada |
| 17 | 709 | 1000 | 8 cuadros antes del corte | `simultaneous_ids` | 1.86 px | 1.91 px | 0.992 | aceptada |
| 30 | 799 | 1180 | 41 cuadros después del corte | `later_fragment` | 7.00 px | 27.50 px | 0.914 | aceptada con aviso de flujo |
| 36 | 875 | 1155 | 1 cuadro antes del corte | `simultaneous_ids` | 1.75 px | 3.30 px | 0.938 | aceptada |

Los solapes entre IDs simultáneos tuvieron distancia mediana de 3 a 4 px y cajas compatibles. El recorrido 30 es un fragmento posterior de 41 cuadros de hueco; su flujo local difiere porque la ventana es más larga, pero la proyección, dirección y tamaño siguen siendo compatibles. El aviso queda registrado y no se usa como única prueba.

## Sensibilidad de la ventana

| Variación | Enlaces aceptados | Recorridos |
|---|---:|---|
| Búsqueda anterior: 0 antes, 10 después | 0 | ninguno |
| Solo después: 0 antes, 50 después | 1 | 30 |
| Valores por defecto: 15 antes, 50 después | 4 | 14, 17, 30, 36 |
| Antes reducido a 8 cuadros | 4 | 14, 17, 30, 36 |
| Mínimo de 100 observaciones | 3 | 14, 17, 36 |
| Error máximo de 10 px | 4 | 14, 17, 30, 36 |
| Error máximo de 5 px | 3 | 14, 17, 36 |

La búsqueda anterior no recupera ninguno de los cuatro casos. El valor por defecto de 15 cuadros antes del corte cubre el candidato que inicia 8 cuadros antes y deja margen; 50 después cubre el fragmento de 41 cuadros. El mínimo de 20 observaciones conserva al candidato de 86 observaciones del recorrido 30, que se perdería con un mínimo de 100. El umbral de 15 px cubre el error de 7 px del recorrido 30; con 5 px se perdería.

## Huecos del mismo ID

El recorrido 20, ID 737, tiene un hueco de 18 cuadros entre los cuadros 2364 y 2383. La proyección geométrica queda a 2.74 px del punto observado, pero el flujo óptico local predice 1251.6, 455.9 y el punto observado es 1268, 447, con error de 18.65 px y 10 puntos de textura. Se emite aviso `desacuerdo_flujo` sin modificar la identidad.

Se analizaron 644 huecos de al menos 5 cuadros en toda la caché; 9 generaron aviso. Solo los recorridos de la muestra recibieron lectura de video para flujo y apariencia en esta corrida.

## Resultado derivado

En `--mode recovery` se escribieron:

- `observaciones-recuperadas.csv`: 932,990 filas, con los fragmentos aceptados bajo su número de recorrido y los solapes resueltos una sola vez.
- `recorridos-recuperados.json`: 42 recorridos, 42 eventos y 0 incompletos. Los recorridos recuperados salieron por Norte (14, 17 y 36) y Derecha superior (30), en los cuadros 2733, 2814, 2461 y 2981.
- Releer `observaciones-recuperadas.csv` y repetirlo con el mapa de asociaciones devolvió 42 eventos que coinciden en recorrido, cuadro y destino con el paquete derivado.
- `asociaciones.csv`, `huecos.csv`, `report.json` y `report.md`.

Los archivos originales de la corrida no se modificaron. El paquete derivado conserva los totales originales dentro de `recovery`.

## Pruebas agregadas

`tests/test_identity_recovery.py` cubre:

- fragmento simultáneo y fragmento posterior;
- modo diagnóstico, sugerencias y recuperación;
- fila detenida, cambio de carril, dos candidatos plausibles y competencia uno a uno;
- candidato ya contado y fin de tramo;
- salida fuera del polígono;
- hueco del mismo ID contra cambio de vehículo bajo el mismo ID;
- desacuerdo de flujo y falta de textura con video sintético;
- búsqueda de `find_id_switch_candidates` con inicio anterior al último cuadro;
- ejecución del comando sobre archivos temporales.

## Límites

- Los enlaces no cuentan con verificación humana; los cuatro candidatos son evidencia de regresión, no cuatro recuperaciones acreditadas.
- El flujo local se probó con OpenCV sobre el video real solo en los recorridos de la muestra y en los cuatro candidatos; no se evaluó en el minuto reservado de TODO-028.
- La recuperación automática sigue desactivada por defecto. Se recomienda revisar los avisos de flujo y los huecos antes de habilitarla en otros tramos.
- Una sugerencia o enlace aceptado no debe interpretarse como identidad física confirmada.
