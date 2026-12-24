"""Qué pasa si cambian los verdes: plan actual, cambios de una entrada, mejor reparto y su incertidumbre.

Un plan es {"cycle": s, "entries": {calle: (inicio, verde)}, "edges": desfase medido del anillo}; el
anillo recibe lo que cada entrada no usa. Método y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import numpy as np

from carcounter import signal_measure as measure
from carcounter.signal_model import Ring, cyclic, draw
from carcounter.signal_study import cycle, exam

WARM_UP, HORIZON = 360, 2160
SHORTEST, RING_SHORTEST = 12, 25
JITTER = 3.0
TRIES = 8


def current_plan(part, order, edges):
    """Ciclo y verde típico de cada entrada en el tramo medido."""
    length = cycle(part, order)
    entries = {street: measure.typical_green(part["greens"][f"O{street}"], length) for street in order}
    if dark := [street for street, green in entries.items() if green is None]:
        raise ValueError(f"no se vio ningún verde en la entrada {', '.join(dark)}")
    return {"cycle": length, "entries": entries, "edges": edges}


def lines(plan):
    """El anillo se detiene y arranca con el mismo desfase medido respecto a su entrada."""
    result = {}
    for street, (start, green) in plan["entries"].items():
        opens, closes = plan["edges"][street]
        result[f"O{street}"] = (start, green)
        result[f"R{street}"] = ((start + green + opens) % plan["cycle"], plan["cycle"] - green - opens + closes)
    return {"cycle": plan["cycle"], "lines": result}


def valid(plan):
    return all(green >= (SHORTEST if line[0] == "O" else RING_SHORTEST) for line, (_, green) in lines(plan)["lines"].items())


def demand(part, length):
    """{calle: (vehículos por segundo, momentos del ciclo en que llegan)}."""
    result = {}
    for street, moments in part["arrivals"].items():
        moments = np.array([moment for moment in moments if moment > 0])
        result[street] = (len(moments) / part["seconds"], moments % length)
    return result


def arrivals(needs, routes, order, cycle, seconds, seed):
    """Llegadas al azar que conservan el flujo y el ritmo de pelotones de cada calle."""
    rng, result = np.random.default_rng(seed), {}
    for street, (rate, phases) in needs.items():
        amount = rng.poisson(rate * seconds)
        moments = rng.integers(0, int(np.ceil(seconds / cycle)), amount) * cycle + rng.choice(phases, amount) + rng.normal(0, JITTER, amount)
        moments = np.sort(np.clip(moments, 0, seconds))
        result[street] = list(zip(moments.tolist(), draw(rng, routes[street], order, amount)))
    return result


def evaluate(plan, model, needs, seeds):
    """Promedios después del arranque: segundos por vehículo, con fila y recorrido hasta la salida, y espera en cada entrada."""
    order, windows, rows = model["order"], cyclic(lines(plan), HORIZON), []
    for seed in seeds:
        run = Ring(model).run(windows, arrivals(needs, model["routes"], order, plan["cycle"], HORIZON, seed), HORIZON, seed)
        served = {line: sum(moment >= WARM_UP for moment in moments) for line, moments in run["crossings"].items()}
        waiting = {street: queue[WARM_UP:] for street, queue in run["queues"].items()}
        total = sum(waiting.values()) + run["inside"][WARM_UP:]
        rows.append({"seconds": float(total.sum() / max(sum(served[f"D{s}"] for s in order), 1)), "left": sum(run["unserved"].values()),
                     **{f"wait_{s}": float(waiting[s].sum() / max(1, served[f"O{s}"])) for s in order}})
    return {key: float(np.mean([row[key] for row in rows])) for key in rows[0]}


def changed(plan, street, extra):
    """El verde de una entrada crece o se acorta; su inicio no se mueve."""
    start, green = plan["entries"][street]
    return {**plan, "entries": {**plan["entries"], street: (start, green + extra)}}


def improve(plan, cases, seeds, rounds=150, seed=0, moves=(8, 12)):
    """Búsqueda al azar desde el plan actual; cada propuesta se mide en todos los casos con las mismas llegadas."""
    def cost(trial):
        return float(np.mean([evaluate(trial, model, needs, seeds)["seconds"] for model, needs in cases]))
    rng, order = np.random.default_rng(seed), cases[0][0]["order"]
    best, score = plan, cost(plan)
    for turn in range(rounds):
        reach = 1 - .8 * turn / rounds
        trial = {**best, "entries": dict(best["entries"])}
        for street in rng.choice(order, rng.integers(1, 3), replace=False):
            start, green = trial["entries"][street]
            trial["entries"][street] = ((start + rng.normal(0, moves[1] * reach)) % plan["cycle"], green + rng.normal(0, moves[0] * reach))
        if valid(trial) and (found := cost(trial)) < score:
            best, score = trial, found
    return best, score


def on_each(plan, cases, seed=1000):
    """El plan en cada versión de la calle, con llegadas que la búsqueda no usó."""
    return [evaluate(plan, model, needs, [seed + index]) for index, (model, needs) in enumerate(cases)]


def effect(before, after):
    """Cambio entre dos planes medidos en las mismas versiones de la calle."""
    first, second = (np.array([row["seconds"] for row in rows]) for rows in (before, after))
    percent = 100 * (second / first - 1)
    return {"percent": [float(value) for value in np.percentile(percent, (10, 50, 90))], "better": float(np.mean(percent < 0)),
            **{name: {key: float(np.mean([row[key] for row in rows])) for key in rows[0]} for name, rows in (("before", before), ("after", after))}}


def plausible(part, site, model, needs, amount):
    """Versiones alteradas de la calle que, con los verdes de hoy, también reproducen el video."""
    found = []
    for seed in range(TRIES * amount):
        version = disturbed(model, needs, seed)
        if exam(part, version[0], site, range(4))["accepted"]:
            found.append(version)
            if len(found) == amount:
                return found
    raise ValueError(f"solo {len(found)} de {TRIES * amount} versiones de la calle reproducen el video: "
                     "un error normal de medición ya cambia el resultado; hace falta un video más largo")


def disturbed(model, needs, seed):
    """Otra versión posible de la calle: ritmo, cupo, tiempos, destinos y demanda dentro de lo que puede fallar la medición."""
    rng = np.random.default_rng(seed)
    pace, room, travel = rng.normal(1, .07), rng.normal(1, .1), rng.normal(1, .1)
    routes = {o: {d: value * rng.lognormal(0, .25) for d, value in row.items()} for o, row in model["routes"].items()}
    return ({**model, "routes": routes, "flow": {line: rate * pace for line, rate in model["flow"].items()},
             "room": {s: value * room for s, value in model["room"].items()}, "store": {s: value * room for s, value in model["store"].items()},
             "join": {s: value * travel for s, value in model["join"].items()}, "leave": {s: value * travel for s, value in model["leave"].items()}},
            {s: (rate * rng.normal(1, .1), phases) for s, (rate, phases) in needs.items()})
