# Simular cambios de semáforos con lo medido en el video

Responde "¿qué pasa si este verde dura 8 segundos más?" para una glorieta con semáforos en las entradas y dentro del anillo. Primero comprueba que el modelo reproduce el video; si no lo logra, no propone nada. Todo resultado es **simulado**: sirve para decidir qué probar en la calle, no para cambiar un semáforo.

## Uso

1. Barrer y analizar un tramo de al menos dos ciclos completos de semáforo (`make sweep`, `make analyze`).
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
| Verdes de entrada | Igual que en el visor: [SPEED_AND_SIGNALS.md](SPEED_AND_SIGNALS.md#semáforos-estimados) |
| Verdes del anillo | Lo que queda entre dos verdes de su entrada, con el desfase medido en cada calle: el corte que mejor separa los cruces del anillo de los segundos sin cruces |
| Ciclo | El que mejor junta los cruces de todas las entradas al doblar el tiempo sobre sí mismo |
| Ritmo por carril | Cruces por segundo de cada verde de entrada, mientras quede al menos un auto por carril esperando; cada entrada promedia los suyos con la mediana de todas, y el anillo usa esa mediana |
| Tiempos entre líneas | Percentil 30 de quienes cruzaron ambas, para no incluir la fila |
| Destinos | Rutas vistas, compensadas por los rastros perdidos y ajustadas para sumar lo que entró y salió por cada calle |
| Cupo de cada tramo | Metros recorridos × carriles ÷ espacio por auto en el tramo más lleno que se vio |
| Llegadas | Vehículos a la vista en la calle más los que ya cruzaron |

Ningún valor se mueve para que el resultado se parezca al video.

## El modelo

Pasos de un segundo (`carcounter/signal_model.py`). Cada línea descarga su fila en verde al ritmo medido, los autos tardan lo medido en llegar a la siguiente y cada tramo tiene cupo: si está lleno, nadie entra aunque tenga verde. Una fila larga dentro del anillo también tapa la salida anterior.

No representa carriles por separado, cambios de carril, choques, peatones, motos entre carriles ni conductores que cambian de ruta.

## Cuándo se acepta

El tramo se divide en ciclos. Cada uno se predice con un modelo medido **solo en los demás**, con las luces y llegadas reales de ese ciclo. Se acepta si se cumplen las tres:

- GEH menor de 5 en al menos 85 % de las líneas (entradas, anillo y salidas).
- Fila media de cada entrada a no más de 3 vehículos, o 25 %, en al menos 80 % de ellas.
- Vehículos dentro de la glorieta a no más de 15 %.

GEH es la diferencia que se usa para comparar aforos con modelos de tránsito; pesa más los errores en flujos grandes. Los límites se fijaron antes de ver los ciclos de comprobación.

## Los cambios que prueba

Con el mismo ciclo y los mismos despejes: 4 y 8 s más o menos en cada entrada, y una búsqueda del mejor reparto completo. El verde que gana una entrada lo pierde el anillo frente a ella.

Cada cambio se mide en 24 versiones de la calle con ritmo (±7 %), cupo, tiempos, demanda (±10 %) y destinos (±25 %) alterados al azar, y llegadas que la búsqueda no usó. Se informa la mediana, el rango de 8 de cada 10 casos y en cuántos mejora. Un cambio cuyo rango cruza el cero no es una mejora demostrada.

## Límites

- Vale para la hora y el día del video.
- Los autos que esperan más allá de lo que alcanza la toma no se cuentan.
- Los verdes se deducen de los autos: difieren unos segundos de la luz real. Antes de probar algo en la calle hace falta el programa real del controlador y los tiempos de peatones.
- No se conserva ninguna restricción de peatones, solo un verde mínimo de 12 s en las entradas y 25 s en el anillo.

## Por qué no SUMO

Se probó SUMO 1.29 con la misma glorieta y ocho configuraciones (carriles, cambios de carril, subcarriles y modo mesoscópico). La mejor dejó pasar 172 vehículos donde el video tuvo 270: en la calle los autos salen del anillo desde cualquier carril y sus reglas no lo permiten. Este modelo parte de los flujos medidos y no necesita imponer esas reglas.
