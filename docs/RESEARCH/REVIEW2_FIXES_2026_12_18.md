# Correcciones del segundo review (`d6e8671`): evidencia y reproducción

2026-12-18. Índice de verificación de la quinta entrega (TODO-051), sobre los hallazgos R1-R6 del segundo informe (`output/review-d6e8671/INFORME.md`, local no versionado). Cada reproducción del reviewer tiene aquí su corrección y su regresión versionada. Suite: 752 pruebas sin wizard, 769 con las 17 de wizard, en `fix/review-evaluator-hardening`.

## Estado por hallazgo

| Hallazgo | Corrección | Regresión versionada |
|---|---|---|
| R1 duplicados y uniones inventados | Asignación global uno a uno (húngaro) por entrada y controles, sin usar destino para elegir; duplicado/unión solo con evidencia de control verificada; coincidencias de ventana reportadas como potenciales | `tests/test_evaluator_review_regressions.py` (5 casos test_r1) |
| R2 aforo del sistema incorrecto | Matrices humano/sistema independientes del emparejamiento; `present_at_start` limítrofe siempre; discrepancias de grupo/acceso reportadas sin convertir la clase | 4 casos test_r2 |
| R3 acreditación sin evidencia | Controles verificados obligatorios para acreditar identidad; cobertura insuficiente es `no_evaluable`; enlaces exigen misma clave humana estable entre variantes | 5 casos test_r3 |
| R4 mezcla de corridas | Recuperación y evaluación comparten la procedencia del auditor; derivación contra la corrida base; perfil efectivo contra config_snapshot; derivado con CSV base detectado; truncados con error limpio; tolerancias y tramo contra criterios congelados | 11 casos test_r4 |
| R5 candidatos por existencia | Candidato restringido a los del incidente (elegido o alternativas); propuesta humana nueva exige `--propose-new-candidate` y evidencia en el motivo | `tests/test_audit_review_regressions.py` (4 casos test_r5) |
| R6 comandos y congelados | Salidas de evidencia no se pisan sin `--overwrite-outputs`; verificador de hashes; evaluación admite reporte de cero enlaces como variante idéntica explícita; auditoría documentada en dos vistas | `tests/test_validation_package_protection.py` (6 casos) |

## Verificaciones clave

**R1 con los casos exactos del informe.** Dos humanos separados por controles (H1 y recorrido 1 en (30,10), H2 y el 2 en (80,10), ambos al norte en 180) producen dos emparejados y cero duplicados/uniones. Dos humanos a un píxel con un solo recorrido nunca producen dos acreditados: el perdedor queda omitido o no evaluable. La asignación es global: un recorrido se usa una sola vez en toda la evaluación, no solo por entrada.

**R2 con los casos exactos.** Una persona y dos salidas reales del sistema (la segunda fuera de la ventana de emparejamiento) producen matriz del sistema con las dos salidas: `routes.system` cuenta todas las salidas propias. El recorrido pesado del sur coincidente con una persona ligera del oeste reporta discrepancias `acceso` y `grupo` y nunca entra a la matriz como ligero del oeste.

**R3.** Referencia con solo clave, entrada y destino se lee pero nada se acredita (`no_evaluable`); dos controles con cero o una observación cubierta tampoco acreditan; enlace con clave humana distinta entre variantes es `no_evaluable`, nunca `consistente`.

**R4 end-to-end.** Verificado con los datos reales del minuto: la recuperación corre en modo estricto y el cruce exacto del review (observaciones del primer minuto contra el paquete del segundo) se rechaza nombrando ambos run_ids y el desplazamiento inconsistente. `--frozen-criteria output/validacion-independiente/criterios-congelados.json` valida tolerancias, grupo, video y cuadro inicial contra la corrida base antes de calcular; el resultado queda registrado en `evaluacion.json` (`frozen_criteria.verificado`, incluido si el acuerdo humano está firmado). Los cuatro cruces de la aceptación tienen regresión: corridas cruzadas, archivo truncado, derivado con CSV base y perfil distinto.

**R5 end-to-end.** Verificado con datos reales del primer minuto: al auditar el paquete derivado sin `--identity-report`, las asociaciones incrustadas se cargan solas y los cuatro casos (14/17/30/36) muestran `accepted` con sus candidatos correctos en ambas vistas documentadas.

**R6.** `env/bin/python -m scripts.verify_validation_package --package-dir output/validacion-independiente` reporta las 4 piezas firmadas verificadas. El pipeline rechaza apuntar salidas de evidencia a archivos existentes antes de gastar cómputo.

## Herramienta de anotación en dos pasadas

`env/bin/python -m scripts.annotate_minute --video output/validacion-independiente/minuto-reservado.mp4 --output output/validacion-independiente/referencia-pasada-1.csv`

- Navegación cuadro a cuadro (12 ms/cuadro secuencial medido en el clip real, retroceso por caché instantáneo, saltos largos ~260 ms), clic para posición, marcas de entrada/control/salida/fin con autoguardado atómico.
- Ciega por invariante: `draw_overlay` solo recibe imagen, sesión y escala (prueba versionada de la firma); ninguna pasada ve predicciones ni la otra pasada.
- El CSV producido lo lee `read_reference` sin cambios (plomería verificada); coordenadas a resolución completa.
- Pruebas: `tests/test_annotation_session.py` (18), `tests/test_frame_source.py` (3), `tests/test_annotate_ui.py` (10). Verificación visual del overlay sobre cuadros reales realizada.

## Decisiones de diseño frente al informe

- **La ventana de entrada no es evidencia.** Las coincidencias temporales sin controles verificados se reportan como `potential_coincidences` para inspección, nunca como duplicados o uniones. Los pelotones (admisiones 964/971/973 del primer minuto) son el caso motivador.
- **`no_evaluable` no es fracaso del sistema ni del anotador**: es la categoría honesta cuando falta evidencia. Los denominadores de aceptación solo cuentan lo verificado.
- **Las pruebas sintéticas quedan rotuladas**: los fixtures de CLI firman sus corridas como `run-fixture`/`run-audit` o usan `--allow-unprovenanced` explícito.
- Nada en la evaluación marca `reviewed=true`: el campo sigue reservado al revisor humano.

## Límites que siguen abiertos

- La anotación humana del minuto es el paso que habilita todo lo demás; la herramienta está lista y la evaluación verificada en plomería, pero ningún número de precisión existe todavía.
- La reconciliación de las dos pasadas es trabajo humano mirando el video; no hay herramienta de cruce automático todavía.
- Persiste la advertencia de Starlette en la suite (interna de la dependencia).
- TODO-050 (velocidad en tráfico detenido) implementable una vez cerrada la validación base, como acordó el reviewer.
