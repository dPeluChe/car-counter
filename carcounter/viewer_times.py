"""Tiempos de traslado, velocidades y semáforos estimados, a partir de la escena del visor.

El tiempo va de la línea de entrada a la de salida y no depende del mapa. La velocidad sí: usa
los metros por píxel del empate o, sin él, el largo típico de un auto. Uso en docs/GUIDES/PROJECTS.md.
"""
import math

import numpy as np

from carcounter.street_marks import mark_code, travel_direction
from carcounter.viewer_scene import positions

CAR_METERS = 4.6
STOPPED = 4.0
QUEUE_METERS, SIDE_PX = 25, 3
SHORTEST_STOP, SAME_STOP = 3, 2
JOIN, SHORTEST, MIN_CROSSINGS, QUEUED = 5, 5, 3, .5


def meters_per_pixel(scene, georef=None):
    if georef:
        return georef["meters_per_pixel"]
    lengths = [v["length"] for v in scene["vehicles"] if v["group"] == "ligeros"]
    return CAR_METERS / (float(np.median(lengths)) if lengths else 18)


def _speeds(points, window, seconds, meters):
    """km/h por muestra, medidos en un segundo centrado; más corto amplificaría el temblor de la caja."""
    if len(points) <= window:
        return None
    raw = np.linalg.norm(points[window:] - points[:-window], axis=1) * meters / seconds * 3.6
    return np.pad(raw, (window // 2, len(points) - len(raw) - window // 2), mode="edge")


def _stops(pace, rate):
    """Segundos de cada parada; avanzar un poco en la fila no la divide."""
    runs = []
    for index in np.flatnonzero(pace < STOPPED):
        if runs and (index - runs[-1][1]) * rate <= SAME_STOP:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    lengths = [float(end - start + 1) * rate for start, end in runs]
    return [round(length, 1) for length in lengths if length >= SHORTEST_STOP]


def _travel(vehicle, speeds, scene):
    trip, step, rate = vehicle["trips"][0], scene["step"], scene["step"] / scene["fps"]
    first = max(0, round((trip["in"] - vehicle["start"]) / step))
    final = max(first, round(((trip["out"] or trip["end"]) - vehicle["start"]) / step))
    pace = speeds[first:final + 1]
    if not len(pace):
        return None
    result = {"max": round(float(pace.max())), "min": round(float(pace.min())), "average": round(float(pace.mean())),
              "stops": _stops(pace, rate), "before": round(sum(_stops(speeds[:first], rate)), 1)}
    if trip["out"]:
        result["seconds"] = round((trip["out"] - trip["in"]) / scene["fps"], 1)
    return result


def _phases(crossings, queue, seconds):
    """[inicio, fin, estado] en segundos: cruces seguidos son verde; fila detenida sin cruces, rojo."""
    groups = []
    for moment in sorted(crossings):
        if groups and moment - groups[-1][-1] <= JOIN:
            groups[-1].append(moment)
        else:
            groups.append([moment])
    phases, last = [], 0.0
    for start, end in [(g[0], g[-1]) for g in groups if len(g) >= MIN_CROSSINGS] + [(seconds, None)]:
        if start - last >= SHORTEST:
            waiting = queue[int(last):max(int(last) + 1, math.ceil(start))].mean() >= QUEUED
            phases.append([last, start, "red" if waiting else "unknown"])
        elif phases:
            phases[-1][1] = start
        else:
            start = last
        if end is not None:
            phases.append([start, end, "green"])
            last = end
    return phases


def beside(mark, points):
    """(píxeles pasados de la línea en su sentido, si está entre sus extremos) de cada punto."""
    (ax, ay), (bx, by) = mark["line"]
    long = math.dist((ax, ay), (bx, by))
    offset = points - (ax, ay)
    across = offset @ (np.array([bx - ax, by - ay]) / long)
    return offset @ np.array(travel_direction(mark)), (across > -SIDE_PX) & (across < long + SIDE_PX)


def first_crossing(along, inside):
    """Índice de la primera muestra después de cruzar la línea, o None."""
    passed = np.flatnonzero((along[:-1] < 0) & (along[1:] >= 0) & inside[1:])
    return int(passed[0]) + 1 if len(passed) else None


def _light(mark, moving, scene, meters):
    seconds, rate = scene["frames"] / scene["fps"], scene["step"] / scene["fps"]
    queue, crossings = np.zeros(math.ceil(seconds) + 1, bool), []
    for start, points, speeds in moving:
        along, inside = beside(mark, points)
        moment = start / scene["fps"] + np.arange(len(points)) * rate
        waiting = inside & (along < 0) & (along * meters > -QUEUE_METERS) & (speeds < STOPPED)
        queue[np.minimum(moment[waiting].astype(int), len(queue) - 1)] = True
        if (passed := first_crossing(along, inside)) is not None:
            crossings.append(float(moment[passed]))
    phases = _phases(crossings, queue, seconds)
    seen = [False, *(state != "unknown" for *_, state in phases), False]
    return [[round(a * scene["fps"]) + 1, round(b * scene["fps"]) + 1, state, now and before, now and after]
            for (a, b, state), before, now, after in zip(phases, seen, seen[1:], seen[2:])]


def measure(scene, georef=None):
    """{vehículo: tiempos y velocidades} y {entrada: [desde, hasta, estado, se vio empezar, se vio terminar]}, en cuadros."""
    meters = meters_per_pixel(scene, georef)
    window = max(1, round(scene["fps"] / scene["step"]))
    seconds = window * scene["step"] / scene["fps"]
    travels, moving = {}, []
    for vehicle in scene["vehicles"]:
        points = positions(vehicle)
        speeds = _speeds(points, window, seconds, meters)
        if speeds is None:
            continue
        if vehicle["trips"] and (found := _travel(vehicle, speeds, scene)):
            travels[vehicle["id"]] = found
        if not vehicle.get("parked"):
            moving.append((vehicle["start"], points, speeds))
    lights = {mark_code(mark): _light(mark, moving, scene, meters) for mark in scene["marks"] if mark["kind"] == "O"}
    return {"vehicles": travels, "lights": lights, "meters_per_pixel": meters}


def light_lengths(phases, fps):
    """{estado: (segundos, si es exacto)}: promedio de las fases completas o, si no hubo, la más larga vista."""
    found = {}
    for state in ("green", "red"):
        seen = [((end - start) / fps, began and ended) for start, end, kind, began, ended in phases if kind == state]
        whole = [seconds for seconds, complete in seen if complete]
        if seen:
            found[state] = (sum(whole) / len(whole), True) if whole else (max(seconds for seconds, _ in seen), False)
    return found
