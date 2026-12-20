# Correcciones del quinto review del evaluador (commit 172c6d8)

Índice de verificación para el re-review. Cada hallazgo del informe con su
corrección, la reproducción exacta convertida en regresión versionada y la
verificación de punta a punta con los datos reales del primer minuto.

## Bloqueo 1 — alteración del destino de una variante

El reviewer cambió el recorrido 13 de Norte a Derecha inferior en una copia y
la evaluación la aceptó con ambas conciliaciones correctas. La cadena de
derivación ahora es completa (`carcounter/evaluation_derivation.py`):

1. **Derivación explícita obligatoria**: una copia del paquete base sin
   `derivation.parent_run_id` se rechaza — una copia no es una variante.
2. **Reporte obligatorio**: la derivación declarada en el paquete es
   autoafirmada; `--recovery-package` sin `--recovery-report` se rechaza.
3. **Huellas de salidas**: `recover_identities.py` escribe el reporte después
   de los derivados y registra `outputs.observations_sha256` y
   `outputs.journey_package_sha256`; el evaluador las contrasta — una variante
   alterada tras la derivación no es lo que la herramienta escribió.
4. **Conciliación por evento**: cada recorrido `exit_counted` concilia con su
   evento individual en destino y cuadro (`reconcile_package_events`), en base
   y en variante — nunca solo totales por destino.
5. **Diff explicado**: `verify_variant_diff` compara base y variante recorrido
   a recorrido; todo cambio de destino, cuadro de salida o estado lo explica
   una asociación aceptada del reporte, igual que el delta de eventos.

Regresiones versionadas:

- `test_review5_variant_copy_without_derivation_is_rejected` — copia sin derivación.
- `test_review5_altered_destination_with_fabricated_report_is_rejected` — ataque
  fuerte: derivación fabricada, reporte con huellas correctas de los insumos y
  de las salidas alteradas, cero asociaciones. El diff del recorrido 1 no lo
  explica ningún enlace y se rechaza.
- `test_review5_legitimate_explained_diff_is_accepted` — control positivo.
- `test_r4_evaluation_accepts_consistent_recovery_derivation` — reconvertido:
  la derivación sola ya no basta.

Verificación real: la regeneración del primer minuto con el código nuevo
(`/tmp/recovery-v5`, copiada a `output/agent-identity-recovery-v5/`) produce
decisiones bit-idénticas a la anterior (los cuatro enlaces) y la evaluación
estricta completa termina con exit 0.

## Bloqueo 2 — modelo y perfil sustitutos

El reviewer declaró un modelo de texto y un perfil con otro modo de conteo,
con las huellas correctas de los sustitutos, y obtuvo aceptación. Ahora
(`_verify_frozen_criteria` en `carcounter/evaluation_provenance.py`):

- `modelo.sha256` se contrasta contra `run.cache_signature.model_sha256` — la
  huella del archivo declarado solo prueba que ese archivo existe.
- El perfil declarado se carga y se compara llave por llave contra
  `run.config_snapshot` (modo de conteo, modelo, tracker, ajustes, sahi,
  zonas y exclusiones); un perfil que no es configuración legible se rechaza.
- Ambos extremos de ambas ventanas: la admisión empieza en el cuadro 1 del
  clip y cierra exactamente en `admission_end_frame`; el seguimiento es
  contiguo (`admision + 1`) y cierra exactamente en el último cuadro extraído
  (`admision_end + followup_frames`); todo dentro del clip procesado.
- Los metadatos de corrida ausentes degradan la verificación a incompleta y
  el resultado nunca es aceptación.
- El `--origin-manifest` acepta repetición y suma el manifiesto complementario
  cuando existe junto al principal: la evaluación del minuto real verifica
  las nueve piezas en una sola pasada.

Regresiones versionadas:

- `test_review5_substitute_model_and_profile_with_own_hashes_are_rejected` —
  la reproducción exacta: ambos sustitutos con huellas propias correctas.
- `test_review5_shifted_windows_with_matching_end_are_rejected` — el truco de
  admisión `[900,1799]` y seguimiento `[2000,2300]`.
- `test_review5_legitimate_complete_criteria_still_verify` — el documento
  auténtico sigue verificando (también contra el paquete real del minuto
  reservado, comprobado manualmente: `verificado=True` sin incompletos).

El ciclo de vida propuesta→acuerdo→referencia reconciliada quedó documentado
en la guía de validación independiente.

## Bloqueo 3 — controles antes de la entrada

`tempranos.csv` (entrada 100, controles en 90 y 95) acreditaba identidad y
destino sin evidencia dentro del anillo. La ventana de búsqueda de candidatos
(90 cuadros antes) ya no es la ventana de acreditación:

- Importación: controles antes de la entrada o después de la salida son error
  (`read_reference`); `ring_control_points` filtra el intervalo en el cálculo
  como segunda línea de defensa.
- Captura: la sesión marca los mismos pendientes al cerrar y avisa en vivo.
- El vértice de la entrada pertenece al intervalo (el centro está cruzando la
  bocacalle); el orden temporal se verifica en captura e importación igual.

Regresiones versionadas:

- `test_review5_tempranos_csv_rejected_at_import` — el CSV exacto del ZIP.
- `test_review5_pre_entry_positions_never_credit_identity` — el cálculo filtra
  aunque la referencia se construya a mano.
- `test_review3_pre_admission_positions_of_the_initial_track_survive` —
  reconvertido: las posiciones de preadmisión sobreviven en la trayectoria
  para la búsqueda, pero no acreditan.

Los fixtures antiguos que codificaban la semántica incorrecta (controles antes
de la entrada) se corrigieron al intervalo del anillo en las tres suites.

## Ajuste P1 — cierre e importación consistentes

- `closure_issues` en la sesión comparte las mismas reglas que la importación:
  fin anterior a la entrada, controles después del fin de visibilidad, después
  de la salida o antes de la entrada. `cerrar.csv` y `fin.csv` exactos quedan
  bloqueados al cerrar con sus motivos por clave.
- El indeterminado válido sin cuadro de entrada ya no muestra el aviso de
  entrada faltante (era un estado legítimo con motivo).

Regresiones: `test_review5_end_before_entry_is_pending_at_closure`,
`test_review5_control_beyond_last_visible_is_pending_at_closure`,
`test_review5_valid_indeterminate_shows_no_missing_entry_warning`.

## Ajuste P1 — empate rectangular

Caso `empate-parcial.json`: dos humanos indistinguibles, un recorrido. Antes el
ganador quedaba `no_evaluable` pero el perdedor `omitido` según el orden de las
claves. Ahora (`assign_one_to_one` devuelve los participantes no asignados del
empate): ambos quedan sin asignación firme y el déficit agregado se informa en
`counts.deficit_empates` como una unidad, invariante a los nombres.

Regresiones: `test_review5_rectangular_tie_leaves_both_without_firm_assignment`,
`test_review5_rectangular_tie_is_key_order_invariant`,
`test_review5_one_human_against_two_journeys_is_also_declared` (un humano frente
a dos recorridos: pareja no firme sin déficit).

## Ajuste P1 — reportes regenerados

- Primer minuto: regenerado con el código actual en
  `output/agent-identity-recovery-v5/` con procedencia completa (insumos y
  salidas firmadas), decisiones bit-idénticas — los históricos v3 intactos.
- Minuto reservado: regenerado en `output/validacion-independiente/recuperacion-v2/`.
- La guía apunta a las rutas versionadas y documenta la cadena estricta.

## Verificación de punta a punta (datos reales)

Evaluación estricta completa contra los paquetes del primer minuto con la
referencia sintética exacta del reviewer (`sintetico-cerrado.csv`, copiada a
`tests/fixtures/review5_sintetico-cerrado.csv`):

- exit 0 con la cadena completa: derivación, reporte con huellas de insumos y
  salidas, conciliación por evento y diff explicado.
- Los cuatro enlaces 664→951, 709→1000, 799→1180 y 875→1155 quedan
  `consistente` con destino correcto (4 emparejados, 4 destinos correctos en
  la variante recuperada; la base sigue sin poder evaluarlos).

## Validación cruzada sobre `5f565c4` (TODO-055)

Se repitieron los hallazgos contra el código entregado. B3 quedó confirmado. Lo demás necesitó ajustes:

| Punto | Qué seguía pasando | Corrección |
|---|---|---|
| B1 | El diff miraba tres campos y eximía a todo recorrido con enlace. Sobre la variante real, con huellas recalculadas, cinco alteraciones daban exit 0: grupo y acceso del recorrido 13, sus posiciones, el destino del 14 y un evento duplicado | `carcounter/evaluation_rederivation.py` aplica los enlaces del reporte a las observaciones base, repite el conteo y exige las mismas observaciones, eventos y recorridos |
| B2 | Las llaves del perfil fuera de una lista fija (por ejemplo `directions`) no se comparaban; si faltaban video, cuadro inicial o ventanas en la corrida, el documento quedaba `verificado` | Se comparan todas las llaves salvo `video_path`, que se contrasta por huella; lo ausente queda en `incompleto` |
| Empates | 162 de 4,000 escenarios aleatorios cambiaban de veredicto al renombrar claves | `_contested` evalúa todos los óptimos de igual coste; 0 de 4,000 |
| Cierre | La sesión no avisaba de acceso vacío ni de cuadros fuera del clip | Usa `parse_reference_row`, el lector de la importación |
| Suite | 8 pruebas fallaban en un clon limpio | Perfil y modelo de prueba en `tests/fixtures/` |

Regresiones en `tests/test_review6_regressions.py`; 19 de sus 22 casos fallan con el código de `5f565c4`.

**Límites.** El recálculo demuestra que la variante es la consecuencia de los enlaces del reporte, no que esos enlaces sean correctos: eso lo decide la referencia humana en `recovery_links`. Sin `config_snapshot` de zonas no se puede recalcular y el resultado queda provisional. `exit_time_seconds` no se compara porque depende de `--fps`.
