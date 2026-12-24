"""Modelo de filas de una glorieta con semáforos: qué pasa si cambian los tiempos de verde.

Cada línea de alto descarga al ritmo medido, los autos tardan lo medido entre una línea y otra y
cada tramo del anillo tiene cupo. Método, validación y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
from bisect import insort
from collections import deque

import numpy as np

STEP = 1.0


def lit(windows, steps):
    """Verde o no en cada paso."""
    moments, green = np.arange(steps) * STEP, np.zeros(steps, bool)
    for start, end in windows:
        green |= (moments >= start) & (moments < end)
    return green.tolist()


def cyclic(plan, seconds, shift=0.0):
    """{línea: [(desde, hasta)]} repetido hasta cubrir la corrida. plan["lines"][línea] = (inicio, duración)."""
    cycle, windows = plan["cycle"], {}
    for line, (start, green) in plan["lines"].items():
        first = (start - shift) % cycle - cycle
        windows[line] = [(first + k * cycle, first + k * cycle + green) for k in range(int(seconds // cycle) + 3)]
    return windows


class Ring:
    """site: order (sentido de circulación), flow (veh/s por línea), join y leave (segundos), room y store (vehículos)."""

    def __init__(self, site):
        self.site, self.order = site, site["order"]
        self.after = dict(zip(self.order, self.order[1:] + self.order[:1]))

    def run(self, windows, arrivals, seconds, seed=0, inside=None):
        """arrivals: {calle: [(segundo en que llega a la fila, destino)]}; inside: {tramo: [destino]} de quienes ya circulan."""
        site, rng = self.site, np.random.default_rng(seed)
        steps = int(seconds / STEP)
        waiting = {f"{kind}{street}": deque() for kind in "OR" for street in self.order}
        coming = {street: deque(sorted(arrivals.get(street, ()))) for street in self.order}
        moving, credit = {street: [] for street in self.order}, dict.fromkeys(waiting, 0.5)
        leaving = {street: deque() for street in self.order}
        green = {line: lit(windows[line], steps) for line in waiting}
        crossings = {f"{kind}{street}": [] for kind in "ORD" for street in self.order}
        queues = {line: np.zeros(steps) for line in waiting}
        present, trips, delay = np.zeros(steps), [], dict.fromkeys(waiting, 0.0)
        noise, number = site.get("spread", 0.15), 0
        for street, destinations in (inside or {}).items():
            for destination in destinations:
                exits, number = destination == self.after[street], number + 1
                base = site["leave" if exits else "join"][street]
                insort(moving[street], (rng.uniform(0, base), number, destination, None, exits))
        for step in range(steps):
            now = step * STEP
            for street in self.order:
                line, queue = f"O{street}", coming[street]
                while queue and queue[0][0] <= now:
                    waiting[line].append((queue.popleft()[1], None))
            for street in self.order:
                self._advance(street, now, moving[street], waiting, leaving, crossings, trips)
            for street in self.order:
                held = len(moving[street]) + len(waiting[f"R{self.after[street]}"]) + len(leaving[self.after[street]])
                # El anillo entra primero: ya está circulando cuando su luz sigue en verde
                for line in (f"R{street}", f"O{street}"):
                    queue, rate = waiting[line], site["flow"][line] * STEP
                    if not green[line][step]:
                        # La fracción pendiente pasa al verde siguiente; borrarla quita medio auto por verde
                        credit[line] %= 1
                    else:
                        credit[line] = min(credit[line] + rate, max(rate, 1.0) + rate)
                        while queue and credit[line] >= 1 and held < site["room"][street]:
                            destination, entered = queue.popleft()
                            credit[line] -= 1
                            held += 1
                            crossings[line].append(now)
                            entered = now if line[0] == "O" else entered
                            exits = destination == self.after[street]
                            base = site["leave" if exits else "join"][street]
                            number += 1
                            insort(moving[street], (now + base * max(.6, rng.normal(1, noise)), number, destination, entered, exits))
                    queues[line][step] = len(queue)
                    delay[line] += len(queue) * STEP
            present[step] = sum(map(len, moving.values())) + sum(len(waiting[f"R{s}"]) + len(leaving[s]) for s in self.order)
        return {"crossings": crossings, "queues": queues, "inside": present, "trips": trips, "delay": delay,
                "unserved": {s: len(waiting[f"O{s}"]) + len(coming[s]) for s in self.order}}

    def _advance(self, street, now, moving, waiting, leaving, crossings, trips):
        """Del tramo a la fila siguiente o a la salida; una fila que rebasa la salida también la tapa."""
        after = self.after[street]
        while moving and moving[0][0] <= now:
            _, _, destination, entered, exits = moving.pop(0)
            (leaving[after] if exits else waiting[f"R{after}"]).append((destination, entered))
        while leaving[after] and len(waiting[f"R{after}"]) <= self.site["store"][street]:
            _, entered = leaving[after].popleft()
            crossings[f"D{after}"].append(now)
            if entered is not None:
                trips.append((entered, now, after))


def poisson_arrivals(demand, routes, seconds, seed):
    """Llegadas al azar con el flujo y los destinos medidos; demand en vehículos por segundo."""
    rng, arrivals = np.random.default_rng(seed), {}
    for street, rate in demand.items():
        names, share = zip(*routes[street].items())
        times = np.sort(rng.uniform(0, seconds, rng.poisson(rate * seconds)))
        arrivals[street] = list(zip(times.tolist(), rng.choice(names, len(times), p=np.array(share) / sum(share)).tolist()))
    return arrivals
