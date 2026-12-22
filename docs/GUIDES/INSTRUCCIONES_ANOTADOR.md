# Instrucciones del anotador — minuto de validación

Material que recibe el anotador: el clip del tramo, el plano `plano-lineas.png`
y este documento. Nada más: el trabajo es ciego, sin resultados del sistema ni
informes de revisión. Cada pasada se hace sin ver la otra.

## Qué se anota

Cada vehículo que **entra a la glorieta por el acceso Oeste** durante el clip,
desde su entrada hasta su salida o hasta que deja de verse. Vehículos de
otros accesos no se anotan. En el plano, `O` es una entrada y `D` una salida;
el mismo número es la misma calle. **La tecla de cada salida es su número:**

| Tecla | Línea | Salida |
|---|---|---|
| `1` | D1 | Oeste (el vehículo regresa por donde entró) |
| `2` | D2 | Diagonal izquierda |
| `3` | D3 | Norte |
| `4` | D4 | Derecha superior |
| `5` | D5 | Derecha inferior |
| `6` | D6 | Sur |

Si un vehículo sale por otra calle, márcalo indeterminado (`i`) y escribe por
dónde salió en las notas (`t`).

Los números cambiaron el 2026-12-21: no uses planos, ZIP ni paquetes anteriores.

## Numeración de cuadros

El cuadro 1 es el primer cuadro del clip. La herramienta muestra el número de
cuadro actual en la esquina superior izquierda; ese número es el que se
registra en todas las marcas.

## Las líneas de cruce

El plano `plano-lineas.png` muestra las líneas que definen el conteo, trazadas
por el responsable del estudio. Cada una cubre los carriles de su sentido y
lleva una flecha con la dirección de marcha.

**Regla de cruce congelada** — la misma para todos los anotadores:

- El cuadro de entrada o de salida es **el primer cuadro en que el centro
  del vehículo cruza la línea en el sentido de la flecha**.
- El centro es el centro visual de la masa del vehículo (no el parachoques
  ni la carga). Si el centro pisa exactamente la línea, el cruce todavía no
  ocurre: cuenta el primer cuadro en que ya pasó.
- Un vehículo que retrocede o se detiene sobre la línea no produce cruce
  hasta que su centro la pasa en el sentido de la flecha.

- **ENTRADA Oeste** (O1, verde): cuenta cuando el centro cruza la línea hacia
  el anillo.
- **SALIDA** (D1 a D6): cuenta cuando el centro cruza esa línea hacia afuera.
- Si el vehículo sale por un carril que la línea no alcanza a cubrir, usa la
  prolongación de esa misma línea.

Estudia el plano antes de empezar y tenlo a la mano: es la imagen de
práctica con las líneas exactas. El criterio es tu juicio sobre el video,
con independencia de cualquier definición interna del sistema: lo que se
mide es la coincidencia entre anotadores y luego contra el sistema.

## Reglas de borde

- **Ya visible en el cuadro 1**: el vehículo está dentro del encuadre cuando
  empieza el clip. Anótalo completo (controles, salida) y márcalo
  **limítrofe** con la tecla `m`.
- **Entra después de la ventana de conteo**: la ventana es el primer minuto
  (cuadros 1 a 1799) o la que declare el paquete en `admision_relativa` de
  `criterios-congelados.json`; el resto del clip existe para ver las salidas.
  Un vehículo que entra después se anota igualmente y se marca **limítrofe**
  con `m`.
- **Indeterminado** (tecla `i`): no alcanzas a decidir la entrada, la salida
  o la identidad del vehículo con certeza (por ejemplo, quedó oculto en un
  grupo compacto). Anota lo que tengas y márcalo indeterminado con una nota.

Estos casos se analizan aparte; no se borran ni se fuerzan.

## Contar en el navegador (recomendado)

```
env/bin/python scripts/count_cars.py --project <cliente>/<proyecto>/<vuelo> \
  --review <paquete> --pass N
```

Se abre una página con el video. Todo se guarda solo y al reabrir continúa.
Solo muestra tus propias marcas, nunca resultados del sistema.

1. **Contar.** Corre el video y haz clic en cada auto cuando cruza la línea
   verde. Se detiene al terminar la ventana de conteo. Barra espaciadora: correr o pausar;
   flechas: un cuadro; con Mayúsculas, diez.
2. **Salidas.** La página encierra cada auto en un círculo. Presiona Correr y un
   marcador lo sigue; si el círculo está en otro, haz clic en el correcto. Al cruzar una salida, el video se detiene: confirma con el botón,
   con Enter o con un clic en el auto. Si el marcador lo pierde o se pasa a otro, pausa, regresa y haz clic
   en el correcto. También puedes elegir la salida por su número, «No se ve salir»
   o «No estoy seguro».
   Si el marcador no puede con un vehículo (motos oscuras o pegadas a un auto),
   presiona «Marcar a mano» o `M`: haz clic en él, el video avanza medio segundo y
   repites. Tus clics se unen en línea recta y, al cruzar una salida, la página
   pregunta igual. Con clics previos continúa desde el último.
   No hay límite de tiempo: si hay tráfico, espera a que salga. Usa «No se ve
   salir» solo cuando el video termine con el auto todavía dentro.
3. **Terminar y revisar** cierra la pasada y dice qué autos faltan.

El marcador resta la calle vacía (`carcounter/road_view.py`) y compara la imagen
del vehículo cuadro a cuadro; no usa detecciones ni recorridos del sistema. Es una ayuda: lo que se guarda son tus
clics y tu confirmación. En calibración, con un solo clic llegó a la misma salida
que el sistema en 79 de 80 autos de tres entradas; el otro empezó en el auto de al
lado. Revisa el círculo antes de correr y no lo pierdas de vista
(`make benchmark-follower`).

La página marca sola como limítrofe a quien entra después del corte. No pregunta
por los que ya se veían en el cuadro 1: se separan al reconciliar.

La ventana anterior, descrita abajo, sigue disponible para carril, clase visible
y paquetes sin calles marcadas. Ambas guardan el mismo archivo: no las abras a la
vez.

## Ventana cuadro a cuadro

```
env/bin/python scripts/annotate_minute.py --project <cliente>/<proyecto>/<vuelo> \
  --review <paquete> --pass N
```

`N` es 1 o 2. El plano está dentro del paquete y el archivo de la pasada queda en
`reviews/pasadas-<paquete>/` del vuelo ([guía](PROJECTS.md)).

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
   el número de esa salida en el plano (`1` a `6`). Si se pierde sin salir, `0` y luego `b` en el último
   cuadro visible.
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

## Comparar con el sistema

Con la pasada cerrada:

```
env/bin/python scripts/compare_counts.py --project <cliente>/<proyecto>/<vuelo> \
  --review <paquete> --pass 1
```

Amarillo es tu conteo y azul el recorrido del sistema. Primero aparecen las
diferencias. Puedes corregir el tipo de un vehículo o decir quién tiene razón; se
guarda en `referencia-pasada-1.comparacion.json` y tu pasada no cambia. Quien
vaya a hacer otra pasada del mismo tramo no debe abrir esta página antes.
