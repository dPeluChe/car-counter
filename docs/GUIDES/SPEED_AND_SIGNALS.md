# Cómo se miden tiempos, velocidad y semáforos

Método de `carcounter/viewer_times.py`. Todo sale de las posiciones ya detectadas; no hay detección nueva ni cambia ningún conteo. Uso en el visor: [PROJECTS.md](PROJECTS.md#visor-de-estudios).

## De dónde salen los datos

La escena del visor (`runs/<corrida>/visor/escena.json`) guarda el centro de cada vehículo cada 3 cuadros, unas 10 veces por segundo. Esas posiciones ya están compensadas por el movimiento de la cámara y suavizadas con un promedio de 9 cuadros.

## Tiempo de traslado

Segundos entre el cruce de la línea de entrada (O) y el de la línea de salida (D), los mismos cruces que usa el conteo. No depende del mapa ni de la escala.

- Solo tienen tiempo los vehículos con entrada y salida registradas. Los que seguían dentro al terminar el video no aparecen: el peor caso real puede ser mayor.
- Mejor, promedio y peor se calculan por ruta, por origen o por destino.

## Velocidad

1. **Distancia en píxeles** que avanza el centro del vehículo en una ventana de un segundo. Con menos tiempo, el temblor de la caja se leería como movimiento.
2. **Escala.** Píxeles a metros con la escala del empate entre la foto y el mapa. Sin empate, se supone que el largo típico de los ligeros mide 4.6 m, y el visor avisa que es aproximada.
3. **km/h** = metros avanzados / segundos × 3.6.

Por vehículo, entre su entrada y su salida (o hasta que se dejó de ver):

| Dato | Definición |
|---|---|
| Mínima y máxima | Menor y mayor velocidad de un segundo |
| Promedio | Promedio en el tiempo, con las paradas incluidas |
| Parada | Al menos 3 s por debajo de 4 km/h; avanzar 2 s o menos dentro de la fila no la divide |
| Espera antes de entrar | Suma de sus paradas antes de la línea O, solo desde que aparece en la toma |

**Qué la afecta:** un empate impreciso cambia todas las velocidades en la misma proporción; una toma inclinada no tiene una sola escala; un cambio de identidad entre dos autos puede inventar un pico.

## Semáforos estimados

No se ve la luz: se deduce de lo que hacen los autos en cada **origen (O)**. No se estiman en las salidas (D).

1. **Cruces.** Momento en que cada vehículo pasa la línea O en su sentido.
2. **Fila.** Para cada segundo, si hay al menos un vehículo a menos de 25 m antes de la línea, en su ancho y por debajo de 4 km/h. Los estacionados no cuentan.
3. **Verde.** Tres cruces o más con 5 s o menos entre uno y otro. Va del primer cruce al último.
4. **Rojo.** El intervalo entre verdes, si hubo fila detenida al menos la mitad del tiempo. Uno o dos cruces sueltos no lo interrumpen: suelen ser vueltas permitidas.
5. **Sin datos.** El intervalo entre verdes sin fila suficiente. Se muestra en gris.

**Cuenta regresiva.** Son los segundos hasta el siguiente cambio que sí ocurrió en el video. Es una lectura de lo grabado, no un pronóstico. Si el cambio no se vio, no hay número.

**Duración.** Una fase es completa si se vieron su inicio y su final. Las cortadas por el principio o el final del video, o junto a un tramo sin datos, se muestran como "más de".

**Límites:**

- El verde empieza cuando cruza el primer auto y termina con el último: difiere unos segundos de la luz real.
- Un bloqueo por tráfico puede verse como rojo, y una calle sin semáforo con tráfico en grupos, como verde y rojo.
- Con pocos autos no se puede saber.
- Todavía no se compara contra los semáforos reales.

## En el reporte

La hoja "Tiempos y semáforos" usa estas mismas medidas. La velocidad promedio de una entrada es el promedio de las velocidades promedio de sus vehículos con salida. La duración de una luz es el promedio de sus fases completas; si no hubo ninguna, la más larga que se vio, con "más de".

## Parámetros

Están al inicio de `carcounter/viewer_times.py`. Se eligieron con un solo tramo de calibración de 2:30. En las entradas donde se vieron completos un verde y un rojo, la suma dio cerca de dos minutos en todas, lo que apoya el método pero no lo valida.

## Qué falta

- **Semáforos que pasó cada vehículo hasta su destino.** Hoy se cuentan paradas, que pueden ser semáforo o tráfico. Requiere marcar los semáforos interiores.
- **Espera completa antes de entrar.** Requiere una toma más amplia, que alcance a ver toda la fila de cada calle.

Ambos en TODO-072 de [TASK_TODO.md](../TASK_TODO.md).
