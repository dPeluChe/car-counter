"""Modelo de filas de una glorieta con semáforos: qué pasa si cambian los tiempos de verde.

Cada línea de alto descarga al ritmo medido, los autos tardan lo medido entre una línea y otra y
cada tramo del anillo tiene cupo. Pasos de un segundo. Método, validación y límites en
docs/GUIDES/SIGNAL_SIMULATION.md.
"""
from bisect import insort
from collections import deque

import numpy as np


def following(order):
    """{calle: la siguiente en el sentido de circulación}."""
    return dict(zip(order, order[1:] + order[:1]))


def draw(rng, row, order, amount):
    """Destinos al azar con el reparto de una entrada."""
    share = np.array([row[street] for street in order])
    return [str(name) for name in rng.choice(order, amount, p=share / share.sum())]


def lit(windows, steps):
    """Verde o no en cada segundo."""
    moments, green = np.arange(steps), np.zeros(steps, bool)
    for start, end in windows:
        green |= (moments >= start) & (moments < end)
    return green.tolist()


def cyclic(plan, seconds):
    """{línea: [(desde, hasta)]} repetido hasta cubrir la corrida. plan["lines"][línea] = (inicio, duración)."""
    cycle, windows = plan["cycle"], {}
    for line, (start, green) in plan["lines"].items():
        first = start % cycle - cycle
        windows[line] = [(first + k * cycle, first + k * cycle + green) for k in range(int(seconds // cycle) + 3)]
    return windows


class Ring:
    """site: order (sentido de circulación), flow (veh/s por línea), join y leave (segundos), spread (variación), room y store (vehículos)."""

    def __init__(self, site):
        self.site, self.order, self.after = site, site["order"], following(site["order"])

    def run(self, windows, arrivals, seconds, seed=0, inside=None):
        """arrivals: {calle: [(segundo en que llega a la fila, destino)]}; inside: {tramo: [destino]} de quienes ya circulan."""
        site, rng, steps, number = self.site, np.random.default_rng(seed), int(seconds), 0
        waiting = {f"{kind}{street}": deque() for kind in "OR" for street in self.order}
        coming = {street: deque(sorted(arrivals.get(street, ()))) for street in self.order}
        moving, leaving = {street: [] for street in self.order}, {street: deque() for street in self.order}
        green, credit = {line: lit(windows[line], steps) for line in waiting}, dict.fromkeys(waiting, .5)
        crossings = {f"{kind}{street}": [] for kind in "ORD" for street in self.order}
        queues, present = {street: [] for street in self.order}, []
        # El anillo entra primero: ya está circulando cuando su luz sigue en verde
        lines = {street: [(line, waiting[line], green[line], site["flow"][line]) for line in (f"R{street}", f"O{street}")]
                 for street in self.order}
        for street, destinations in (inside or {}).items():
            for destination in destinations:
                number += 1
                insort(moving[street], (rng.uniform(0, self._trip(street, destination)), number, destination))
        for now in range(steps):
            for street, queue in coming.items():
                while queue and queue[0][0] <= now:
                    waiting[f"O{street}"].append(queue.popleft()[1])
            for street in self.order:
                self._advance(street, now, moving[street], waiting, leaving, crossings)
            for street in self.order:
                after = self.after[street]
                held = len(moving[street]) + len(waiting[f"R{after}"]) + len(leaving[after])
                for line, queue, light, rate in lines[street]:
                    if not light[now]:
                        # La fracción pendiente pasa al verde siguiente; borrarla quita medio auto por verde
                        credit[line] %= 1
                        continue
                    credit[line] = min(credit[line] + rate, max(rate, 1.0) + rate)
                    while queue and credit[line] >= 1 and held < site["room"][street]:
                        destination = queue.popleft()
                        credit[line] -= 1
                        held, number = held + 1, number + 1
                        crossings[line].append(now)
                        arrival = now + self._trip(street, destination) * max(.6, rng.normal(1, site["spread"]))
                        insort(moving[street], (arrival, number, destination))
                queues[street].append(len(waiting[f"O{street}"]))
            present.append(sum(len(moving[s]) + len(waiting[f"R{s}"]) + len(leaving[s]) for s in self.order))
        return {"crossings": crossings, "queues": {street: np.array(count, float) for street, count in queues.items()},
                "inside": np.array(present, float), "unserved": {s: len(waiting[f"O{s}"]) + len(coming[s]) for s in self.order}}

    def _trip(self, street, destination):
        return self.site["leave" if destination == self.after[street] else "join"][street]

    def _advance(self, street, now, moving, waiting, leaving, crossings):
        """Del tramo a la fila siguiente o a la salida; una fila que rebasa la salida también la tapa."""
        after = self.after[street]
        while moving and moving[0][0] <= now:
            _, _, destination = moving.pop(0)
            (leaving[after] if destination == after else waiting[f"R{after}"]).append(destination)
        while leaving[after] and len(waiting[f"R{after}"]) <= self.site["store"][street]:
            leaving[after].popleft()
            crossings[f"D{after}"].append(now)
