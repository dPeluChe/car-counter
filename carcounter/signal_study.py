"""Del video al modelo de semáforos: calibra con un tramo y comprueba si reproduce otro.

Método, validación y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import json
import math

import numpy as np

from carcounter import approach_queues, projects, viewer_scene
from carcounter import signal_measure as measure
from carcounter.flight_workspace import require_flight
from carcounter.signal_model import Ring, draw, following
from carcounter.viewer_scene import positions

SITE_FILE = "semaforos.json"
FREE_SPEED = 9.0
SPACING_FLOOR = 5.5
SMOOTH = 9
SKIP = 15
GEH_LIMIT, FLOWS_OK = 5, .85
QUEUE_CARS, QUEUE_SHARE, QUEUES_OK = 3, .25, .8
RING_OK = .15
CYCLES = 3
NEEDED = ("frame", "meters_per_pixel", "center", "order", "ring_lanes", "ring", "lanes", "tail", "approaches")


def checked_site(site):
    missing = [key for key in NEEDED if key not in site]
    if missing:
        raise ValueError(f"{SITE_FILE}: falta {', '.join(missing)}")
    streets = set(site["order"])
    if len(streets) < 2 or len(streets) != len(site["order"]):
        raise ValueError(f"{SITE_FILE}: el orden debe tener cada calle una vez")
    for key in ("ring", "lanes", "tail", "approaches"):
        if set(site[key]) != streets:
            raise ValueError(f"{SITE_FILE}: {key} debe describir las calles {', '.join(site['order'])}")
    return site


def load_site(ref):
    folder, _ = projects.load(require_flight(ref))
    try:
        return checked_site(json.loads((folder / SITE_FILE).read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise ValueError(f"el vuelo no tiene {SITE_FILE}: descríbelo como dice docs/GUIDES/SIGNAL_SIMULATION.md") from None


def occupancy(scene, site):
    """{tramo: vehículos en cada segundo} entre una línea interior y la siguiente."""
    center, ends = np.array(site["center"], float), {}
    radii = [math.dist(point, center) for line in site["ring"].values() for point in line]
    for street, line in site["ring"].items():
        x, y = np.mean(line, axis=0) - center
        ends[street] = math.degrees(math.atan2(-y, x)) % 360
    seconds, after = int(scene["frames"] / scene["fps"]), following(site["order"])
    inside = {street: np.zeros(seconds) for street in site["order"]}
    for vehicle in scene["vehicles"]:
        if vehicle.get("parked"):
            continue
        points = positions(vehicle)
        moments = (vehicle["start"] + np.arange(len(points)) * scene["step"]) / scene["fps"]
        whole = np.arange(int(moments[0]), min(seconds, int(moments[-1]) + 1))
        x, y = (np.interp(whole, moments, points[:, axis]) - center[axis] for axis in (0, 1))
        away, angle = np.hypot(x, y), np.degrees(np.arctan2(-y, x)) % 360
        on_ring = (away > min(radii) - 8) & (away < max(radii))
        for street in site["order"]:
            span = (ends[after[street]] - ends[street]) % 360
            inside[street][whole[on_ring & ((angle - ends[street]) % 360 < span)]] += 1
    return inside


def measured(scene, site, rows):
    """Todo lo que se compara con el modelo en un tramo del video."""
    if scene["reference_frame"] != site["frame"]:
        raise ValueError(f"{SITE_FILE} se trazó en el cuadro {site['frame']} y la escena usa otro: deben ser el mismo")
    found = measure.crossings(scene, measure.all_marks(scene, site))
    seconds, first = scene["frames"] / scene["fps"], (scene["first_frame"] - 1) / scene["fps"]
    moments, queues = approach_queues.read([row for row in rows if first <= row[0] < first + seconds], site)
    if len(moments) < seconds:
        raise ValueError("las filas medidas no cubren el tramo: corre make queues con el mismo tramo")
    greens = {code: measure.useful(windows, found[code], seconds)
              for code, windows in measure.greens(scene, site["meters_per_pixel"]).items()}
    part = {"found": found, "greens": greens, "seconds": seconds, "inside": occupancy(scene, site), "moments": moments - first,
            "queues": queues, "paths": sector_paths(scene, found, site["order"], site["meters_per_pixel"])}
    return {**part, "arrivals": seen_arrivals(part, site), "seen": seen_queues(part)}


def load_part(ref, run):
    """(tramo medido, sitio, carpeta de la corrida)."""
    site, folder = load_site(ref), viewer_scene.run_folder(ref, run)
    scene = json.loads((viewer_scene.prepare(ref, run) / viewer_scene.SCENE).read_text(encoding="utf-8"))
    return measured(scene, site, approach_queues.load(projects.load(ref)[0], scene, site)), site, folder


def sector_paths(scene, found, order, meters):
    """{tramo: [(segundo, metros recorridos)]} de los autos que cruzaron las dos líneas que lo limitan."""
    vehicles, after = {v["id"]: v for v in scene["vehicles"]}, following(order)
    lengths = {}
    for street in order:
        arrival, taken = {vehicle: moment for moment, vehicle in found[f"R{after[street]}"]}, []
        for moment, name in found[f"R{street}"]:
            if arrival.get(name, -1) > moment:
                vehicle = vehicles[name]
                low, high = (int((when * scene["fps"] - vehicle["start"]) / scene["step"]) for when in (moment, arrival[name]))
                taken.append((moment, float(np.hypot(*np.diff(positions(vehicle)[low:high + 1:5], axis=0).T).sum() * meters)))
        lengths[street] = taken
    return lengths


def cut(part, start, end):
    """El mismo tramo entre dos segundos, con el reloj en cero."""
    def moved(items):
        return [(item[0] - start, *item[1:]) for item in items if start <= item[0] < end]
    within = (part["moments"] >= start) & (part["moments"] < end)
    found = {code: moved(items) for code, items in part["found"].items()}
    lights = {code: [(max(a, start) - start, min(b, end) - start, complete and a >= start and b <= end)
                     for a, b, complete in windows if b > start and a < end] for code, windows in part["greens"].items()}
    return {"found": found, "greens": lights, "seconds": end - start, "moments": part["moments"][within] - start,
            "inside": {s: values[int(start):int(end)] for s, values in part["inside"].items()},
            "queues": {s: values[within] for s, values in part["queues"].items()},
            "paths": {s: moved(items) for s, items in part["paths"].items()}}


def calibrate(parts, site):
    """Modelo con lo medido en uno o varios tramos; nada se ajusta para que el resultado se parezca."""
    order, after = site["order"], following(site["order"])
    counts = {code: sum(len(part["found"][code]) for part in parts) for code in parts[0]["found"]}
    tracked = {o: {d: 0 for d in order} for o in order}
    for part in parts:
        for origin, row in measure.tracked_routes(part["found"], order).items():
            for destination, amount in row.items():
                tracked[origin][destination] += amount
    routes = measure.balanced_routes(tracked, *({s: counts[kind + s] for s in order} for kind in "ODR"), order)
    rates = {s: [rate / site["lanes"][s] for part in parts for rate in measure.discharge(
        part["found"][f"O{s}"], part["greens"][f"O{s}"], part["moments"], part["queues"][s], site["lanes"][s])] for s in order}
    if not any(rates.values()):
        raise ValueError("no hay ningún verde con fila durante 10 s: usa un tramo más largo")
    lane = float(np.median(sum(rates.values(), [])))
    edges, before = {s: _ring_edges(parts, s) for s in order}, {after[s]: s for s in order}
    # El anillo no descarga como una calle: se mide cuando hay tantos autos que la fila dura toda la medición
    enough = lane * site["ring_lanes"] * measure.SUSTAINED
    ring = {s: [rate for part in parts for rate in measure.ring_discharge(
        part["found"][f"R{s}"], [end + edges[s][0] for _, end, whole in part["greens"][f"O{s}"] if whole],
        part["inside"][before[s]], enough)] for s in order}
    if not any(ring.values()):
        raise ValueError("no hay ningún arranque del anillo con fila: usa un tramo más largo")
    common = float(np.median(sum(ring.values(), [])))
    model = {"order": order, "spread": .15, "lane_flow": lane, "routes": routes, "join": {}, "leave": {}, "room": {}, "store": {},
             "edges": edges,
             # Con pocos verdes por línea, el ritmo común cuenta como uno más
             "flow": {**{f"O{s}": float(np.mean([lane, *rates[s]])) * site["lanes"][s] for s in order},
                      **{f"R{s}": float(np.mean([common, *ring[s]])) for s in order}}}
    paths = {s: float(np.median([meters for part in parts for _, meters in part["paths"][s]])) for s in order}
    fullest = {s: max(part["inside"][s].max() for part in parts) for s in order}
    spacing = max(SPACING_FLOOR, min(paths[s] * site["ring_lanes"] / fullest[s] for s in order))
    for street in order:
        here = _joined(parts, f"R{street}", f"O{street}")
        for key, line in (("join", f"R{after[street]}"), ("leave", f"D{after[street]}")):
            onward = _joined(parts, f"R{after[street]}") if key == "leave" else None
            model[key][street] = measure.travel(here, _joined(parts, line), onward)
            if model[key][street] is None:
                raise ValueError(f"muy pocos autos con rastro completo hasta {line}: usa un tramo más largo")
        model["room"][street] = paths[street] * site["ring_lanes"] / spacing
        model["store"][street] = site["tail"][street] * site["ring_lanes"] / spacing
    return {**model, "spacing": spacing}


def _ring_edges(parts, street):
    """Los tramos se ponen uno tras otro para juntar todos sus verdes."""
    ring, windows, clock = [], [], 0.0
    for part in parts:
        ring += [(moment + clock, vehicle) for moment, vehicle in part["found"][f"R{street}"]]
        windows += [(start + clock, end + clock, complete) for start, end, complete in part["greens"][f"O{street}"]]
        clock += part["seconds"] + 60
    return measure.ring_edges(ring, windows)


def _joined(parts, *lines):
    """Cruces de todas las partes; cada vehículo lleva el número de la suya porque su reloj empieza de nuevo."""
    return [(moment, (at, vehicle)) for at, part in enumerate(parts) for line in lines for moment, vehicle in part["found"][line]]


def seen_windows(part, order, edges):
    """Verdes que ocurrieron: el de cada entrada y, para el anillo, lo que queda entre uno y otro."""
    windows = {}
    for street in order:
        opens, closes = edges[street]
        windows[f"O{street}"], ring, last = [], [], -math.inf
        for start, end, _ in part["greens"][f"O{street}"]:
            windows[f"O{street}"].append((start, end))
            ring.append((last + opens, start + closes))
            last = end
        windows[f"R{street}"] = [*ring, (last + opens, math.inf)]
    return windows


def seen_arrivals(part, site):
    """{calle: [segundo en que cada auto llegaría a la línea]}: los que están a la vista más los que ya cruzaron."""
    result = {}
    for street in site["order"]:
        visible = part["queues"][street]
        smooth = np.convolve(np.pad(visible, SMOOTH // 2, mode="edge"), np.full(SMOOTH, 1 / SMOOTH), "valid")
        crossed = np.searchsorted([moment for moment, _ in part["found"][f"O{street}"]], part["moments"])
        total = smooth + crossed
        rising = (np.maximum.accumulate(total) + np.minimum.accumulate(total[::-1])[::-1]) / 2
        lead = _lead(site, street)
        numbers = np.arange(int(round(rising[-1]))) + .5
        result[street] = [float(np.interp(n, rising, part["moments"])) + lead if n > rising[0] else 0.0 for n in numbers]
    return result


def _lead(site, street):
    return site["approaches"][street]["reach"] * site["meters_per_pixel"] / FREE_SPEED


def seen_queues(part):
    """{calle: autos a la vista antes de la línea en cada segundo}; NaN donde no se midió."""
    whole, second = int(part["seconds"]), part["moments"].astype(int)
    second, inside = second[second < whole], second < whole
    counted = np.bincount(second, minlength=whole)
    return {street: np.where(counted, np.bincount(second, visible[inside], whole) / np.maximum(counted, 1), np.nan)
            for street, visible in part["queues"].items()}


def replay(part, model, site, seed=0, end=math.inf):
    """El tramo en el modelo hasta el segundo end, con las luces y llegadas que se vieron; los destinos se sortean."""
    rng, order = np.random.default_rng(seed), site["order"]
    arrivals = {s: list(zip(moments, draw(rng, model["routes"][s], order, len(moments)))) for s, moments in part["arrivals"].items()}
    inside = {}
    for street in order:
        passing = {d: sum(row[d] for origin, row in model["routes"].items()
                          if street == origin or measure.passes(order, street, origin, d)) for d in order}
        inside[street] = draw(rng, passing, order, int(round(part["inside"][street][:3].mean())))
    clock = np.arange(min(int(part["seconds"]), math.ceil(min(end, part["seconds"]))))
    run = Ring(model).run(seen_windows(part, order, model["edges"]), arrivals, len(clock), seed, inside)
    # A la vista está la fila más quienes vienen hacia ella: lo mismo que cuenta el video
    for street, moments in part["arrivals"].items():
        moments = np.sort(moments)
        run["queues"][street] += np.searchsorted(moments, clock + _lead(site, street), "right") - np.searchsorted(moments, clock, "right")
    return run


def comparison(part, runs, order, start=SKIP, end=math.inf):
    """{lines: {línea: (contado, modelo)}, queues: {calle: autos a la vista (video, modelo)}, ring: igual, seconds}."""
    end = min(end, part["seconds"])
    span = slice(int(start), int(end))

    def between(moments):
        return sum(start <= moment < end for moment in moments)

    def average(real, modelled):
        real, modelled = real[span], np.mean([values[span] for values in modelled], axis=0)
        known = ~np.isnan(real)
        return float(real[known].mean()), float(modelled[known].mean())
    lines = {code: (between(moment for moment, _ in items), float(np.mean([between(run["crossings"][code]) for run in runs])))
             for code, items in part["found"].items()}
    return {"lines": lines, "queues": {s: average(part["seen"][s], [run["queues"][s] for run in runs]) for s in order},
            "ring": average(sum(part["inside"].values()), [run["inside"] for run in runs]), "seconds": end - start}


def geh(counted, modelled, seconds):
    """Diferencia usual entre aforo y modelo, con flujos por hora; menos de 5 es aceptable."""
    first, second = counted * 3600 / seconds, modelled * 3600 / seconds
    return math.sqrt(2 * (first - second) ** 2 / (first + second)) if first + second else 0.0


def held_out(part, site, folds, seeds=range(24)):
    """Predice cada parte con un modelo calibrado solo con las demás.

    Se simula el video de corrido: empezar en cada parte obligaría a inventar el destino de los que ya circulan.
    """
    edges = np.linspace(0, part["seconds"], folds + 1)
    pieces = [cut(part, start, end) for start, end in zip(edges, edges[1:])]
    results = []
    for index, (start, end) in enumerate(zip(edges, edges[1:])):
        model = calibrate([other for at, other in enumerate(pieces) if at != index], site)
        results.append(comparison(part, [replay(part, model, site, seed, end) for seed in seeds], site["order"], max(start, SKIP), end))
    return results


def exam(part, model, site, seeds):
    """El modelo contra un tramo completo, de corrido."""
    return verdict([comparison(part, [replay(part, model, site, seed) for seed in seeds], site["order"])], site["order"])


def cycle(part, order):
    return measure.cycle_length([[moment for moment, _ in part["found"][f"O{street}"]] for street in order])[0]


def check(part, site):
    """El peor veredicto de dos particiones: con una sola el modelo puede cumplir por suerte."""
    folds = int(part["seconds"] / cycle(part, site["order"]) + .1)
    if folds < CYCLES:
        raise ValueError(f"hacen falta {CYCLES} ciclos completos: dos para medir y uno para comprobar")
    verdicts = [verdict(held_out(part, site, parts), site["order"]) for parts in (folds, folds + 1)]
    worst = min(verdicts, key=lambda found: (found["accepted"], found["checks"]["flows"]))
    return {**worst, "splits": [found["checks"] for found in verdicts]}


def verdict(results, order):
    """¿Reproduce la calle? Los límites se fijaron antes de ver los ciclos de comprobación."""
    seconds = sum(result["seconds"] for result in results)
    totals = {line: tuple(sum(result["lines"][line][side] for result in results) for side in (0, 1)) for line in results[0]["lines"]}
    flows = {line: geh(*pair, seconds) for line, pair in totals.items()}
    queues = {s: tuple(float(np.mean([result["queues"][s][side] for result in results])) for side in (0, 1)) for s in order}
    near = {s: abs(model - real) <= max(QUEUE_CARS, QUEUE_SHARE * real) for s, (real, model) in queues.items()}
    ring = tuple(float(np.mean([result["ring"][side] for result in results])) for side in (0, 1))
    checks = {"flows": float(np.mean([value < GEH_LIMIT for value in flows.values()])), "queues": float(np.mean(list(near.values()))),
              # Parte por parte: vaciarse en un ciclo y atascarse en otro no se compensa
              "ring": float(np.mean([abs(result["ring"][1] / result["ring"][0] - 1) for result in results]))}
    return {"accepted": checks["flows"] >= FLOWS_OK and checks["queues"] >= QUEUES_OK and checks["ring"] <= RING_OK,
            "checks": checks, "lines": totals, "geh": flows, "queues": queues, "ring": ring}
