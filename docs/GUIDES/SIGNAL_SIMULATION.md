# Simular cambios de semáforos con lo medido en el video

Responde "¿qué pasa si este verde dura 8 segundos más?" para una glorieta con semáforos en las entradas y dentro del anillo. Primero comprueba que el modelo reproduce el video; si no lo logra, no propone nada. Todo resultado es **simulado**: sirve para decidir qué probar en la calle, no para cambiar un semáforo.

**Estado (2026-12-24): todavía no se acepta en ningún vuelo.** Los resultados y lo que falta están en [Validación](#validación).

## Uso

1. Barrer y analizar un tramo de al menos tres ciclos completos de semáforo; con seis o más el resultado es mucho más firme (`make sweep`, `make analyze`).
2. Describir el sitio en `clients/<cliente>/projects/<proyecto>/flights/<vuelo>/semaforos.json` (abajo).
3. `make queues FLIGHT=<vuelo> ARGS="--max-frames N"`: mide las filas de cada calle con dos cuadros por segundo.
4. `make simulate FLIGHT=<vuelo> RUN=<corrida>`: comprueba el modelo y, si lo reproduce, prueba cambios. Guarda `runs/<corrida>/simulacion/resultado.json`.

## El sitio: `semaforos.json`

Coordenadas en píxeles del cuadro donde se marcaron las calles. Las claves de calle son las de `make mark`.

| Clave | Contenido |
|---|---|
| `frame` | Cuadro de referencia, el mismo de las marcas |
| `meters_per_pixel`, `center` | Escala y centro de la glorieta |
| `order` | Calles en el sentido en que se circula |
| `ring` | `{calle: [[x, y], [x, y]]}`: línea de alto **dentro** del anillo, junto a cada entrada |
| `ring_lanes`, `lanes` | Carriles del anillo y de cada entrada |
| `tail` | Metros de la salida a la siguiente línea del anillo: la fila que rebasa eso tapa la salida |
| `approaches` | Por calle: `axis` (puntos desde la línea hacia atrás), `half_width` (cerca y lejos) y `reach` (hasta dónde se ve), en píxeles |

## Qué se mide

| Dato | Cómo |
|---|---|
| Cruces | Primer paso de cada vehículo por las líneas O, D y R (interior), en su sentido |
| Verdes de entrada | Igual que en el visor ([SPEED_AND_SIGNALS.md](SPEED_AND_SIGNALS.md#semáforos-estimados)), más un intervalo entre autos: medidos del primer al último cruce pierden un auto cada uno |
| Verdes del anillo | Lo que queda entre dos verdes de su entrada, con el desfase medido en cada calle: el corte que mejor separa los cruces del anillo de los segundos sin cruces |
| Ciclo | El que mejor junta los cruces de todas las entradas al doblar el tiempo sobre sí mismo |
| Ritmo de cada entrada | Cruces por segundo de cada verde, mientras quede al menos un auto por carril esperando; cada entrada promedia los suyos con la mediana de todas |
| Ritmo del anillo | Cruces por segundo al arrancar cada línea interior, solo cuando hay autos suficientes detrás. No sirve multiplicar el ritmo por carril: en la práctica pasan menos |
| Tiempos entre líneas | Hacia una luz, percentil 30 de quienes cruzaron ambas, para no incluir la fila; hacia una salida, la media de quienes salieron directo |
| Destinos | Rutas vistas, compensadas por los rastros perdidos y ajustadas para sumar lo que entró, lo que salió y lo que pasó por cada línea interior |
| Cupo de cada tramo | Metros recorridos × carriles ÷ espacio por auto en el tramo más lleno que se vio |
| Llegadas | Vehículos a la vista en la calle más los que ya cruzaron |

Ningún valor se mueve para que el resultado se parezca al video.

## El modelo

Pasos de un segundo (`carcounter/signal_model.py`). Cada línea descarga su fila en verde al ritmo medido, los autos tardan lo medido en llegar a la siguiente y cada tramo tiene cupo: si está lleno, nadie entra aunque tenga verde. Una fila larga dentro del anillo también tapa la salida anterior.

No representa carriles por separado, cambios de carril, choques, peatones, motos entre carriles ni conductores que cambian de ruta.

## Cuándo se acepta

El tramo se divide en tantas partes como ciclos. Cada una se predice con un modelo medido **solo en las demás**, con las luces y llegadas reales. Se repite con una parte más y manda el peor resultado, porque con una sola partición el modelo puede cumplir por suerte. Se acepta si se cumplen las tres:

- GEH menor de 5 en al menos 85 % de las líneas (entradas, anillo y salidas).
- Vehículos a la vista antes de cada entrada a no más de 3, o 25 %, en al menos 80 % de ellas.
- Vehículos dentro de la glorieta a no más de 15 %, medido parte por parte para que un exceso no tape un faltante.

GEH es la diferencia que se usa para comparar aforos con modelos de tránsito; pesa más los errores en flujos grandes. Los límites se fijaron antes de ver los ciclos de comprobación y no se han movido.

## Los cambios que prueba

Con el mismo ciclo y los mismos despejes: 4 y 8 s más o menos en cada entrada, y una búsqueda del mejor reparto completo. El verde que gana una entrada lo pierde el anillo frente a ella.

Cada cambio se mide en 24 versiones de la calle con ritmo (±7 %), cupo, tiempos, demanda (±10 %) y destinos (±25 %) alterados al azar, y llegadas que la búsqueda no usó. Solo cuentan las versiones que, con los verdes de hoy, también reproducen el video; si son muy pocas, no se informa nada. Se informa la mediana, el rango de 8 de cada 10 casos y en cuántos mejora. Un cambio cuyo rango cruza el cero no es una mejora demostrada.

## Validación

Una glorieta de seis calles, tres ciclos para medir (6 minutos) y 3.5 ciclos reservados que el modelo no usó.

| Prueba | Líneas con GEH < 5 | Calles con autos a la vista parecidos | Error dentro de la glorieta |
|---|---|---|---|
| Límite | ≥ 85 % | ≥ 80 % | ≤ 15 % |
| Tramo reservado, primer intento | 89 % | 100 % | **19 %** |
| Tramo reservado, segundo intento | 100 % (mediana 1.3) | **67 %** | **23 %** |
| Versión actual, ciclos no usados (la peor de dos particiones) | 89 % | **67 %** | **24 %** |

- **Sirve para flujos**: cuántos autos pasan por cada línea sale bien incluso en video que nunca vio.
- **No sirve todavía para acumulación**: en una parte se vacía de más y en otra se atasca. Los cambios de verde se juzgan justo por eso, así que no se propone ninguno.
- **La causa probable es el poco video.** Con ciclo y medio para medir los destinos el modelo se atasca, y con 20 % menos de ritmo también: la glorieta trabaja cerca de su límite y ahí los errores chicos crecen.
- La comprobación distingue: contra su propio tramo el modelo pasa, y no pasan cuatro versiones estropeadas a propósito (entradas a 80 %, destinos parejos, tres verdes corridos 20 s y autos 40 % más rápidos).
- El tramo reservado ya se miró dos veces, y la versión actual cambió después. No vuelve a servir como prueba independiente: hace falta otro vuelo del mismo lugar.

## Límites

- Vale para la hora y el día del video.
- Los autos que esperan más allá de lo que alcanza la toma no se cuentan.
- Los verdes se deducen de los autos: difieren unos segundos de la luz real. Antes de probar algo en la calle hace falta el programa real del controlador y los tiempos de peatones.
- No se conserva ninguna restricción de peatones, solo un verde mínimo de 12 s en las entradas y 25 s en el anillo.

## Por qué no SUMO

Se probó SUMO 1.29 con la misma glorieta y ocho configuraciones (carriles, cambios de carril, subcarriles y modo mesoscópico). La mejor dejó pasar 172 vehículos donde el video tuvo 270: en la calle los autos salen del anillo desde cualquier carril y sus reglas no lo permiten. Este modelo parte de los flujos medidos y no necesita imponer esas reglas.
