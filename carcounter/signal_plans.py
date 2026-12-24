"""Qué pasa si cambian los verdes: plan actual, cambios de una entrada, mejor reparto y su incertidumbre.

Un plan es {"cycle": s, "entries": {calle: (inicio, verde)}, "edges": desfase medido del anillo}; el
anillo recibe lo que cada entrada no usa. Método y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import numpy as np

from carcounter import signal_measure as measure
from carcounter.signal_model import Ring, cyclic
from carcounter.signal_study import _draw, exam, seen_arrivals

WARM_UP, HORIZON = 360, 2160
SHORTEST, RING_SHORTEST = 12, 25
JITTER = 3.0
TRIES = 8


def current_plan(parts, order, edges=None):
    """Ciclo y verde típico de cada entrada en los tramos medidos."""
    moments = [[moment for moment, _ in part["found"][f"O{street}"]] for part in parts for street in order]
    cycle, quality = measure.cycle_length(moments)
    entries = {}
    for street in order:
        windows = [window for part in parts for window in part["greens"][f"O{street}"]]
        entries[street] = measure.typical_green(windows, cycle)
        if entries[street] is None:
            raise ValueError(f"no se vio ningún verde en la entrada {street}")
    return {"cycle": cycle, "entries": entries, "edges": edges}, quality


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


def demand(parts, site, cycle):
    """{calle: (vehículos por segundo, momentos del ciclo en que llegan)}."""
    seconds, result = sum(part["seconds"] for part in parts), {}
    for street in site["order"]:
        moments = [moment for part in parts for moment in seen_arrivals(part, site)[street] if moment > 0]
        result[street] = (len(moments) / seconds, np.array(moments) % cycle)
    return result


def arrivals(needs, routes, order, cycle, seconds, seed):
    """Llegadas al azar que conservan el flujo y el ritmo de pelotones de cada calle."""
    rng, result = np.random.default_rng(seed), {}
    for street, (rate, phases) in needs.items():
        amount = rng.poisson(rate * seconds)
        moments = rng.integers(0, int(np.ceil(seconds / cycle)), amount) * cycle + rng.choice(phases, amount) + rng.normal(0, JITTER, amount)
        moments = np.sort(np.clip(moments, 0, seconds))
        result[street] = list(zip(moments.tolist(), _draw(rng, routes[street], order, amount)))
    return result


def evaluate(plan, model, needs, seeds, base_cycle=None):
    """Promedios por vehículo después del arranque; el tiempo incluye la fila y el recorrido hasta la salida."""
    order, windows, rows = model["order"], cyclic(lines(plan), HORIZON), []
    for seed in seeds:
        coming = arrivals(needs, model["routes"], order, base_cycle or plan["cycle"], HORIZON, seed)
        run = Ring(model).run(windows, coming, HORIZON, seed)
        served = sum(moment >= WARM_UP for street in order for moment in run["crossings"][f"D{street}"])
        waiting = {line: queue[WARM_UP:] for line, queue in run["queues"].items()}
        entries = sum(waiting[f"O{street}"] for street in order)
        hours = served / (HORIZON - WARM_UP) * 3600
        rows.append({"seconds": float((entries + run["inside"][WARM_UP:]).sum() / max(served, 1)), "per_hour": hours,
                     "entry_queue": float(entries.mean()), "ring": float(run["inside"][WARM_UP:].mean()),
                     "left": sum(run["unserved"].values()),
                     **{f"wait_{s}": float(waiting[f"O{s}"].sum() / max(1, sum(m >= WARM_UP for m in run["crossings"][f"O{s}"])))
                        for s in order},
                     **{f"longest_{s}": float(np.percentile(waiting[f"O{s}"], 95)) for s in order}})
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


def effect(plan, base, cases, seed=1000):
    """Cambio contra el plan actual en cada caso posible, con llegadas que la búsqueda no usó."""
    rows = []
    for index, (model, needs) in enumerate(cases):
        before, after = (evaluate(item, model, needs, [seed + index], base["cycle"]) for item in (base, plan))
        rows.append({key: (before[key], after[key]) for key in before})
    seconds = np.array([row["seconds"] for row in rows])
    percent = 100 * (seconds[:, 1] / seconds[:, 0] - 1)
    return {"percent": [float(value) for value in np.percentile(percent, (10, 50, 90))], "better": float(np.mean(percent < 0)),
            "before": {key: float(np.mean([row[key][0] for row in rows])) for key in rows[0]},
            "after": {key: float(np.mean([row[key][1] for row in rows])) for key in rows[0]}}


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
