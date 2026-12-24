# Simulación de semáforos: qué reproduce el modelo y qué no

Fecha: 2026-12-24. Método y criterios de aceptación en [SIGNAL_SIMULATION.md](../GUIDES/SIGNAL_SIMULATION.md). Una glorieta de seis calles con toma alta: cuadros 1 a 10799 para medir (tres ciclos, 6 minutos) y 3.5 ciclos reservados que el modelo no usó.

**Conclusión: sirve para flujos, todavía no para recomendar cambios de verde.** La herramienta no propone ninguno.

## Resultados

| Prueba | Versión | Líneas con GEH < 5 | Calles con autos a la vista parecidos | Error dentro de la glorieta |
|---|---|---|---|---|
| Límite | | ≥ 85 % | ≥ 80 % | ≤ 15 % |
| Tramo reservado, primer intento | `46a30b2` | 89 % | 100 % | **19 %** |
| Tramo reservado, segundo intento | `7394b04` | 100 % (mediana 1.3) | **67 %** | **23 %** |
| Ciclos no usados para medir, la peor de dos particiones | `742aca7` | 89 % | **67 %** | **23 %** |

En la otra partición la versión actual sí cumple (89 %, 100 % y 12 %): está cerca del límite, no lejos. La última fila se repite con `make simulate FLIGHT=<vuelo> RUN=<corrida> ARGS=--check-only`.

- **Flujos:** cuántos autos pasan por cada línea sale bien incluso en video que nunca vio.
- **Acumulación:** en una parte el modelo se vacía de más y en otra se atasca. Los cambios de verde se juzgan justo por eso.
- **Causa probable: poco video.** Con ciclo y medio para medir los destinos el modelo se atasca, y con 20 % menos de ritmo en el anillo también. La glorieta trabaja cerca de su límite y ahí los errores chicos crecen.
- **La comprobación distingue.** Contra su propio tramo el modelo pasa; no pasan cinco versiones estropeadas a propósito: entradas a 80 %, anillo a 80 %, destinos parejos, tres verdes corridos 20 s y autos 40 % más rápidos. Se probaron con un guion temporal.

El tramo reservado se miró dos veces y el modelo cambió después: ya no sirve como prueba independiente. Esos dos intentos usaron filas medidas con una versión anterior de `make queues`; en una muestra del tramo de medición la diferencia fue de 0.7 autos por calle o menos. La última fila usa la medición repetida.

## Errores encontrados al medir

| Error | Efecto |
|---|---|
| Verde medido del primer al último cruce | El modelo perdía de 1 a 1.8 autos por verde |
| Ritmo del anillo supuesto (ritmo por carril × carriles) | 1.8 autos/s contra 1.0 a 1.4 medidos |
| Destinos ajustados solo a entradas y salidas | Faltaban viajes largos: hasta 20 % menos autos en algunas líneas interiores |
| Percentil 30 también hacia las salidas | Unos 12 autos menos dentro de la glorieta |
| Promediar el error del anillo entre ciclos | Un faltante y un exceso se compensaban: 3 % aparente |

## Qué falta

1. Medir con más ciclos: el vuelo completo tiene cerca de seis.
2. Otro vuelo del mismo lugar como prueba independiente.
3. El programa real de los semáforos y los tiempos de peatones.
4. Revisión humana de las líneas interiores, los carriles y los ejes de calle.

## Por qué no SUMO

Se probó SUMO 1.29 con la misma glorieta y ocho configuraciones (carriles, cambios de carril, subcarriles y modo mesoscópico). La mejor dejó pasar 172 vehículos donde el video tuvo 270: en la calle los autos salen del anillo desde cualquier carril y sus reglas no lo permiten. Este modelo parte de los flujos medidos y no necesita imponer esas reglas.
