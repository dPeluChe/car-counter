# Instrucciones del anotador — minuto de validación

Material que recibe el anotador: el clip `minuto-reservado.mp4`, la plantilla
`referencia-pasada-N.csv`, el plano `plano-lineas.png` y este documento.
Nada más: el trabajo es ciego, sin resultados del sistema ni informes de
revisión. Cada pasada se hace sin ver la otra.

## Qué se anota

Cada vehículo que **entra a la glorieta por el acceso Oeste** durante el clip,
desde su entrada hasta su salida o hasta que deja de verse. Vehículos de
otros accesos no se anotan. Los destinos son las **siete salidas** del perfil:

| Tecla | Salida |
|---|---|
| `1` | Norte |
| `2` | Derecha superior |
| `3` | Derecha inferior |
| `4` | Norte lateral |
| `5` | Diagonal izquierda |
| `6` | Sur |
| `7` | Retorno oeste |

El plano lleva el mismo número en cada salida. Si un vehículo sale por otra
calle, márcalo indeterminado (`i`) y escribe por dónde salió en las notas (`t`).

Los planos y paquetes anteriores solo mostraban tres salidas: no los uses.

## Numeración de cuadros

El cuadro 1 es el primer cuadro del clip. La herramienta muestra el número de
cuadro actual en la esquina superior izquierda; ese número es el que se
registra en todas las marcas.

## Las líneas de cruce

El plano `plano-lineas.png` muestra las líneas que definen el conteo. Cada
zona se dibuja con línea fina y **el borde grueso es la línea de cruce**:
el borde de la bocacalle, con una flecha que indica el sentido de marcha.

**Regla de cruce congelada** — la misma para todos los anotadores:

- El cuadro de entrada o de salida es **el primer cuadro en que el centro
  del vehículo cruza el borde grueso en el sentido de la flecha**.
- El centro es el centro visual de la masa del vehículo (no el parachoques
  ni la carga). Si el centro pisa exactamente la línea, el cruce todavía no
  ocurre: cuenta el primer cuadro en que ya pasó.
- Un vehículo que retrocede o se detiene sobre la línea no produce cruce
  hasta que su centro la pasa en el sentido de la flecha.

- **ENTRADA Oeste** (verde): la entrada cuenta cuando el centro cruza el
  borde grueso hacia el anillo.
- **SALIDA** (números 1 a 7): la salida cuenta cuando el centro cruza el
  borde grueso del color correspondiente hacia esa bocacalle.
- Si el vehículo sale por un carril que el borde no alcanza a cubrir, usa la
  prolongación de esa misma línea.

Estudia el plano antes de empezar y tenlo a la mano: es la imagen de
práctica con los bordes exactos. El criterio es tu juicio sobre el video,
con independencia de cualquier definición interna del sistema: lo que se
mide es la coincidencia entre anotadores y luego contra el sistema.

## Reglas de borde

- **Ya visible en el cuadro 1**: el vehículo está dentro del encuadre cuando
  empieza el clip. Anótalo completo (controles, salida) y márcalo
  **limítrofe** con la tecla `m`.
- **Entra después del cuadro 1799**: la ventana de conteo es el primer minuto
  (cuadros 1 a 1799); el resto del clip existe para ver las salidas. Un
  vehículo que entra del cuadro 1800 en adelante se anota igualmente y se
  marca **limítrofe** con `m`.
- **Indeterminado** (tecla `i`): no alcanzas a decidir la entrada, la salida
  o la identidad del vehículo con certeza (por ejemplo, quedó oculto en un
  grupo compacto). Anota lo que tengas y márcalo indeterminado con una nota.

Estos casos se analizan aparte; no se borran ni se fuerzan.

## Flujo con la herramienta

```
env/bin/python scripts/annotate_minute.py --project <cliente>/<proyecto>/<vuelo> \
  --review validacion-independiente --pass N
```

`N` es 1 o 2. El archivo de la pasada y el plano quedan en
`reviews/pasadas-validacion-independiente/` del vuelo ([guía](PROJECTS.md)). El
plano se regenera con `scripts/render_annotator_map.py` y las mismas opciones
`--project` y `--review`.

El paquete fija el corte de admisión (cuadro 1799): la pantalla muestra
`[admision]` hasta ese cuadro y `[seguimiento]` después, con exactamente la
misma frontera que la evaluación usa al importar. No uses `--admission-end`
a mano; si alguna vez difiere del paquete la herramienta se niega a arrancar.

1. Pulsa `n` cuando veas entrar un vehículo nuevo por el Oeste.
2. Retrocede con `a` hasta el cuadro exacto del cruce de entrada, haz clic
   sobre el centro del vehículo y pulsa `e`.
3. Avanza y registra **dos puntos de control** en cuadros separados dentro
   del anillo: clic sobre el centro del vehículo y `c` en cada uno. En
   pelotones conviene más separación entre los puntos.
4. Cuando cruce una salida: clic sobre el vehículo en el cuadro del cruce y
   el número de esa salida en el plano (`1` a `7`). Si se pierde sin salir, `0` y luego `b` en el último cuadro visible.
5. Cambia de vehículo con `[`/`]`. Las teclas `g` (grupo: ligero, pesado,
   dos ruedas) y `v` (clase visible) ajustan la clasificación del vehículo
   actual. `k` cicla el carril (A, B, C) y `t` abre el texto de notas para
   registrar motivos de incertidumbre u observaciones (Enter guarda, Escape
   cancela).

Cada marca guarda el CSV al instante; reabrir el mismo archivo continúa
donde quedó. `u` retira el último control y `x` dos veces borra el vehículo
actual si te equivocaste de objeto.

## Las dos pasadas

- La pasada 1 y la pasada 2 son independientes: archivos distintos, sin
  consultar una la otra, idealmente en sesiones o personas distintas.
- Nadie que conozca los resultados del sistema debe ser el único anotador.
- Al terminar ambas, la reconciliación la hace el revisor comparando las dos
  pasadas y resolviendo diferencias sobre el video; no es trabajo del
  anotador.

Si el clip se ve borroso en la ventana, recuerda que las coordenadas se
guardan a resolución completa aunque la ventana esté escalada; amplía la
ventana si necesitas más detalle.
