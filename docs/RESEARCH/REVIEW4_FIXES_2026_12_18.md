# Verificación de la séptima entrega — cuarto review del evaluador

Índice para el re-review del cuarto informe (`output/review-482543d/INFORME.md`,
local) sobre el commit `482543d`. Cada hallazgo con su corrección, su
reproducción exacta convertida en regresión versionada y el comando para
comprobarla. Suite completa: **850 pruebas** (833 sin wizard).

## Bloque de captura (P1, antes de las pasadas oficiales)

### 1. Indicador de seguimiento — el comando documentado omitía el corte

- Las dos guías ya no llevan `--admission-end` manual: la herramienta toma el
  corte del paquete de recorridos (`selection.admission_end_frame`), la misma
  fuente que la importación, y se niega a arrancar si difieren.
- La pantalla muestra `[admision]`/`[seguimiento]`; las teclas `T` (notas) y
  `K` (carril) quedaron documentadas en ambas guías.
- Regresiones en `tests/test_annotate_ui.py` y `tests/test_annotation_session.py`.

### 2. Entrada desconocida con motivo

- `indet.csv` exacto del ZIP importa como indeterminado con entrada `None`,
  fuera del denominador: `test_review4_indeterminate_without_entry_imports_with_motive`.
- Cerrar la sesión con pendientes exige confirmación y lista clave y motivo.

### 3. Criterio de cruce congelado

- Regla congelada en `INSTRUCCIONES_ANOTADOR.md`: el cuadro de entrada/salida
  es el primer cuadro en que **el centro del vehículo cruza el borde grueso
  en el sentido de la flecha**. Centro pisando la línea todavía no es cruce.
- El plano (`render_annotator_map.py`) ahora resalta el borde de la bocacalle
  de cada zona (el más cercano al centro de la glorieta) con flecha de marcha;
  los polígonos quedan tenues de referencia. Se regeneró
  `output/validacion-independiente/plano-lineas.png` con el formato nuevo.
- La distinción limítrofe (`M`, ya visible al inicio o entrada posterior al
  cierre) se conserva. Nada del plano ni de la herramienta muestra resultados.
- Regresiones en `tests/test_annotator_map.py` (6 pruebas de geometría).

## P0 del evaluador

### P0.4 · Recuperación falsamente acreditada por solape

- La continuidad posterior exige un control verificado **sobre filas aceptadas
  del candidato**; las posiciones del ID original en el solape no validan al
  candidato. La evidencia de control lleva el segmento por punto.
- Reproducción exacta (`before`/`after`/`enlace` del ZIP): el caso de solape
  queda `no_evaluable` — `test_review4_overlap_never_credits_link_with_original_id_positions_only`.
- Verificación real: los cuatro enlaces del primer tramo (664→951, 709→1000,
  799→1180, 875→1155) siguen `consistente` con destino correcto — en el
  tramo real no hay solape y los controles post-enlace caen sobre filas
  aceptadas, como debe ser.

### P0.5 · Empates globales

- Análisis de sensibilidad por nivel en `evaluation_matching.py`: una pareja
  solo es firme si no existe otra asignación óptima de igual cardinalidad y
  coste sin ella. Las que cambian se declaran ambiguas (`no_evaluable`).
- `tie1`/`tie2` exactos: renombrar claves o renumerar recorridos ya no cambia
  nada — ambos quedan no evaluables por empate. El inverso pedido también
  está versionado: un empate local con una sola solución global válida no es
  ambiguo (`test_review4_local_tie_with_single_global_solution_is_not_ambiguous`).

### P0.6 · Controles fuera del recorrido

- Los controles dentro del anillo se acotan a la entrada y la salida al
  importar (`late.csv` exacto rechazado: controles en 31/32 con salida en 30)
  y al marcar en la herramienta.
- Las filas sin número de recorrido solo cuentan en preadmisión o dentro de
  la vida activa del recorrido; después de terminado pertenecen a un ID
  reutilizado (`reuse` exacto: cobertura 0, nunca emparejado).
- El fixture S30 corregido según la nota del reviewer (punto 2460 en 1288,463):
  los cuatro casos conservan cobertura 2/2.

### P0.1 · Aceptación sin acuerdo válido

- El nivel `aceptacion` exige: estado exactamente `acordado`, revisor no
  vacío tras quitar espacios, fecha y alcance registrados, referencia
  reconciliada con huella verificada, documento completo (tolerancias,
  grupo, video, cuadro inicial, cuadros procesados, ventana de admisión,
  perfil y modelo verificables).
- Contradicciones duras (rechazo): cuadros procesados, cierre de admisión,
  cuadro inicial o video distintos de la corrida; perfil o modelo cuya
  huella no coincide con el archivo declarado. Archivo declarado ausente:
  incompleto, nunca verificado.
- Reproducciones exactas versionadas: `spaces` (tres espacios), `changed`
  (estado pendiente con revisor relleno), fecha/alcance vacíos y
  `review4_mismatch.json` (el documento fabricado con 99 cuadros, admisión
  10 y huellas falsas: rechazado nombrando cada contradicción).
- Los criterios reales contra el paquete del minuto pasan íntegros y quedan
  provisionales hasta la firma, con la lista exacta de lo que falta.

### P0.2 · Integridad contra manifiesto de origen

- Nuevo `--origin-manifest`: en modo estricto compara sha256 y conteos de
  observaciones y paquete **antes de calcular**. Sin manifiesto verificado el
  resultado nunca es aceptación.
- Reproducción exacta: las 963,145 observaciones recortadas a 33 filas se
  rechazan por huella antes de cualquier cálculo
  (`test_review4_manifest_mismatch_rejects_before_computing` y verificación
  manual sobre el paquete real del minuto).
- El paquete de validación amplía cobertura de 4 a 9 piezas con
  `manifiesto-complementario.json` (clip, criterios, CSV de recorridos, plano
  y zonas de anotación), conservando el original intacto;
  `verify_validation_package.py` verifica ambos.

### P0.3 · Procedencia de reportes de cero enlaces

- `recover_identities.py` registra ahora en `inputs`: run_id y sha256 de las
  observaciones y el paquete que consumió.
- El evaluador exige esa procedencia en ambos flujos (cero enlaces y variante
  derivada): sin run_id o sin huellas no hay evidencia; run_id o huellas
  distintos es reporte ajeno; los eventos originales deben cuadrar con el
  paquete base.
- Reproducción exacta versionada: `wrong.json` (run_id `otra-corrida`,
  conteos inventados) rechazado — `test_review4_foreign_zero_link_report_never_declared_identical`.
- El reporte real del primer tramo se regeneró con la herramienta corregida:
  decisiones idénticas bit a bit, mismos cuatro enlaces aceptados, y la
  evaluación de punta a punta pasa la procedencia con los cuatro enlaces
  `consistente` y destino correcto.

## P1 · Protección de archivos

- `--output-json`, `--output-csv`, `--output-tracks-csv`, `--output-od-csv` y
  `--output-od-group-csv` se suman a la protección que ya tenían las salidas
  de recorridos: si el archivo existe se rechaza antes de gastar cómputo,
  salvo `--overwrite-outputs` explícito.
- Reproducción exacta del centinela verificada manualmente: dos cuadros de
  replay ya no lo sustituyen. Los targets del Makefile para demos desechables
  declaran la bandera; las corridas de evidencia van a carpetas nuevas.

## Comandos de verificación

```bash
env/bin/python -m pytest -q tests/test_review4_regressions.py   # 17 regresiones del ZIP4
env/bin/python -m pytest -q                                     # 850 total
env/bin/python scripts/verify_validation_package.py \
  --package-dir output/validacion-independiente                 # 9 piezas verificadas
```

Fixtures versionados: `tests/fixtures/review4_casos.json`,
`review4_mismatch.json`, `review4_late.csv`, `review4_indet.csv`,
`review4_captura.csv` — convertidos del ZIP de evidencia, sin datos sensibles.
