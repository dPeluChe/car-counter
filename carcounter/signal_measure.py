"""Lo que el modelo de semáforos necesita, medido en la escena del visor: cruces, verdes, ciclo, ritmo y destinos.

El sitio (líneas de alto dentro del anillo y sentido) está en ``semaforos.json`` del vuelo.
Método y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import math

import numpy as np

from carcounter import viewer_times
from carcounter.signal_model import following
from carcounter.street_marks import mark_code, travel_direction
from carcounter.viewer_scene import positions

CYCLES = np.arange(60, 181, .5)
SUSTAINED = 10
EDGE, EDGE_SPAN = 8, 8
MIN_CROSSINGS, MIN_TRIPS = 6, 5
FREE_SHARE = 30


def ring_mark(street, line, center):
    """Marca de la línea interior: del lado hacia el que se circula, contra las manecillas del reloj en la imagen."""
    (ax, ay), (bx, by) = line
    x, y = (ax + bx) / 2 - center[0], (ay + by) / 2 - center[1]
    ahead = travel_direction({"line": line, "side": 1})
    return {"kind": "R", "street": street, "line": line, "side": 1 if ahead[0] * y - ahead[1] * x > 0 else -1}


def all_marks(scene, site):
    return {**{mark_code(mark): mark for mark in scene["marks"]},
            **{f"R{street}": ring_mark(street, line, site["center"]) for street, line in site["ring"].items()}}


def crossings(scene, marks):
    """{línea: [(segundo, vehículo)]} del primer paso de cada uno por cada línea, en su sentido."""
    found = {code: [] for code in marks}
    for vehicle in scene["vehicles"]:
        if vehicle.get("parked"):
            continue
        points = positions(vehicle)
        for code, mark in marks.items():
            if (passed := viewer_times.first_crossing(*viewer_times.beside(mark, points))) is not None:
                found[code].append(((vehicle["start"] + passed * scene["step"]) / scene["fps"], vehicle["id"]))
    return {code: sorted(items) for code, items in found.items()}


def greens(scene, meters):
    """{entrada: [(desde, hasta, completo)]} en segundos, los mismos que muestra el visor."""
    fps, lights = scene["fps"], viewer_times.measure(scene, {"meters_per_pixel": meters})["lights"]
    return {code: [(a / fps, b / fps, began and ended) for a, b, state, began, ended in phases if state == "green"]
            for code, phases in lights.items()}


def useful(windows, moments, seconds):
    """Verdes hasta un intervalo después del último cruce: medidos de cruce a cruce pierden un auto cada uno."""
    moments, result = np.array([moment for moment, _ in moments]), []
    for start, end, complete in windows:
        count = ((moments >= start) & (moments <= end)).sum()
        result.append((start, min(seconds, end + (end - start) / (count - 1)) if count > 1 else end, complete))
    return result


def cycle_length(times):
    """Ciclo que mejor junta los cruces de todas las entradas al doblar el tiempo sobre sí mismo."""
    best = []
    for cycle in CYCLES:
        angles = [np.exp(2j * np.pi * np.array(moments) / cycle) for moments in times if len(moments) >= MIN_CROSSINGS]
        best.append(sum(abs(turn.sum()) for turn in angles) / max(1, sum(map(len, angles))))
    return float(CYCLES[int(np.argmax(best))]), float(max(best))


def typical_green(windows, cycle):
    """(inicio dentro del ciclo, duración) medianos de los verdes; los cortados por el video no cuentan."""
    whole = [(a, b) for a, b, complete in windows if complete] or [(a, b) for a, b, _ in windows]
    if not whole:
        return None
    turns = np.exp(2j * np.pi * np.array([a for a, _ in whole]) / cycle)
    middle = np.angle(turns.mean()) / (2 * np.pi) * cycle
    shift = [((a - middle + cycle / 2) % cycle) - cycle / 2 for a, _ in whole]
    return (middle + float(np.median(shift))) % cycle, float(np.median([b - a for a, b in whole]))


def discharge(moments, windows, seen, visible, lanes):
    """[vehículos por segundo de cada verde] mientras quedaba al menos un auto por carril esperando, de cruce a cruce."""
    moments, rates = np.array([moment for moment, _ in moments]), []
    for start, end, _ in windows:
        empty = seen[(seen >= start) & (seen < end) & (visible < lanes)]
        end = empty[0] if len(empty) else end
        inside = moments[(moments >= start) & (moments < end)]
        if len(inside) and inside[-1] - inside[0] >= SUSTAINED:
            rates.append(float((len(inside) - 1) / (inside[-1] - inside[0])))
    return rates


def ring_discharge(moments, opened, stock, enough):
    """[vehículos por segundo] en los primeros segundos de cada arranque del anillo con autos de sobra detrás de la línea."""
    moments, rates = np.array([moment for moment, _ in moments]), []
    for start in opened:
        after = moments[moments >= start]
        if len(after) and 0 <= start < len(stock) and stock[int(start)] >= enough:
            burst = after[after <= after[0] + SUSTAINED]
            if burst[-1] - burst[0] >= SUSTAINED / 2:
                rates.append(float((len(burst) - 1) / (burst[-1] - burst[0])))
    return rates


def ring_edges(ring, windows):
    """(abre, cierra): segundos entre el fin del verde de la entrada y el arranque del anillo, y entre el inicio y su paro.

    Es el corte que mejor separa los cruces del anillo de los segundos sin cruces, juntando todos los verdes.
    """
    ring, shifts = np.array([moment for moment, _ in ring]), np.arange(-EDGE, EDGE + .5, .5)

    def best(edges, forward):
        def score(shift):
            return sum(((ring >= edge + shift) & (ring < edge + shift + EDGE_SPAN)).sum()
                       - ((ring >= edge + shift - EDGE_SPAN) & (ring < edge + shift)).sum() for edge in edges)
        scores = np.array([score(shift) for shift in shifts]) * (1 if forward else -1)
        return float(np.median(shifts[scores == scores.max()])) if len(edges) else 0.0
    return best([end for _, end, complete in windows if complete], True), best([start for start, _, complete in windows if complete], False)


def travel(first, second, passing=None):
    """Segundos entre dos líneas. Hacia una luz, percentil bajo para no contar la fila; hacia una salida, la media de quienes salieron directo.

    passing: cruces de la línea del anillo que sigue a esa salida; quien la cruzó antes de salir dio otra vuelta.
    """
    arrival, onward = {vehicle: moment for moment, vehicle in second}, {vehicle: moment for moment, vehicle in passing or ()}
    taken = [arrival[vehicle] - moment for moment, vehicle in first
             if arrival.get(vehicle, -1) > moment and not moment < onward.get(vehicle, -1) < arrival[vehicle]]
    if len(taken) < MIN_TRIPS:
        return None
    return float(np.percentile(taken, FREE_SHARE) if passing is None else np.mean(taken))


def tracked_routes(found, order):
    """{entrada: {salida: vehículos}} de los rastros que cruzaron ambas líneas."""
    routes = {street: dict.fromkeys(order, 0) for street in order}
    exits = {street: {vehicle: moment for moment, vehicle in found[f"D{street}"]} for street in order}
    for street in order:
        for moment, vehicle in found[f"O{street}"]:
            later = [(exits[out][vehicle], out) for out in order if exits[out].get(vehicle, -1) > moment]
            if later:
                routes[street][min(later)[1]] += 1
    return routes


def hops(order, origin, destination):
    """Tramos del anillo que recorre; salir por la propia calle es una vuelta completa."""
    return (order.index(destination) - order.index(origin) - 1) % len(order) + 1


def passes(order, line, origin, destination):
    """¿Quien entra por origin y sale por destination cruza la línea interior de esa calle?"""
    return 0 < (order.index(line) - order.index(origin)) % len(order) < hops(order, origin, destination)


def balanced_routes(tracked, entries, exits, ring, order, prior=.3, rounds=300):
    """Destinos que suman lo contado en entradas, salidas y líneas interiores, lo más parecidos a los rastros completos.

    Los rastros perdidos sesgan hacia rutas cortas; lo contado dentro del anillo es lo que corrige su largo.
    """
    index = range(len(order))
    table = np.array([[tracked[o][d] + prior * (o != d) for d in order] for o in order], float)
    crossed = np.array([[[passes(order, line, o, d) for d in order] for o in order] for line in order])
    rows, columns, inner = (np.array([counts[s] for s in order], float) for counts in (entries, exits, ring))
    columns *= rows.sum() / columns.sum()
    for _ in range(rounds):
        for line in index:
            table[crossed[line]] *= math.sqrt(inner[line] / max(table[crossed[line]].sum(), 1e-9))
        table *= columns / np.maximum(table.sum(axis=0), 1e-9)
        table *= (rows / np.maximum(table.sum(axis=1), 1e-9))[:, None]
    return {o: {d: float(table[i, j]) for j, d in enumerate(order)} for i, o in enumerate(order)}
