# Instrucciones del anotador — minuto de validación

Material que recibe el anotador: el clip `minuto-reservado.mp4`, la plantilla
`referencia-pasada-N.csv`, el plano `plano-lineas.png` y este documento.
Nada más: el trabajo es ciego, sin resultados del sistema ni informes de
revisión. Cada pasada se hace sin ver la otra.

## Qué se anota

Cada vehículo que **entra a la glorieta por el acceso Oeste** durante el clip,
desde su entrada hasta su salida o hasta que deja de verse. Vehículos de
otros accesos no se anotan. Los destinos posibles son tres: **Norte**,
**Derecha superior** y **Derecha inferior** (ver el plano).

## Numeración de cuadros

El cuadro 1 es el primer cuadro del clip. La herramienta muestra el número de
cuadro actual en la esquina superior izquierda; ese número es el que se
registra en todas las marcas.

## Las líneas de cruce

El plano `plano-lineas.png` muestra las líneas que definen el conteo:

- **ENTRADA Oeste** (verde): la entrada cuenta cuando el vehículo cruza
  físicamente la bocacalle hacia el anillo, en la zona marcada.
- **SALIDA Norte / Derecha superior / Derecha inferior**: la salida cuenta
  cuando el vehículo cruza físicamente hacia esa bocacalle, en la zona
  marcada del color correspondiente.

Estudia el plano antes de empezar y tenlo a la mano. El criterio es el cruce
físico de la bocacalle que indica el plano, con independencia de cualquier
definición interna del sistema: lo que se mide es tu juicio sobre el video.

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
env/bin/python scripts/annotate_minute.py \
  --video output/validacion-independiente/minuto-reservado.mp4 \
  --output output/validacion-independiente/referencia-pasada-N.csv
```

1. Pulsa `n` cuando veas entrar un vehículo nuevo por el Oeste.
2. Retrocede con `a` hasta el cuadro exacto del cruce de entrada, haz clic
   sobre el centro del vehículo y pulsa `e`.
3. Avanza y registra **dos puntos de control** en cuadros separados dentro
   del anillo: clic sobre el centro del vehículo y `c` en cada uno. En
   pelotones conviene más separación entre los puntos.
4. Cuando cruce una salida: clic sobre el vehículo en el cuadro del cruce y
   `1` (Norte), `2` (Derecha superior) o `3` (Derecha inferior). Si se pierde
   sin salir, `0` y luego `b` en el último cuadro visible.
5. Cambia de vehículo con `[`/`]`. Las teclas `g` (grupo: ligero, pesado,
   dos ruedas) y `v` (clase visible) ajustan la clasificación del vehículo
   actual.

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
