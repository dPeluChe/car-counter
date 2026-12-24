"""Tiempos de traslado, velocidades y semáforos estimados, a partir de la escena del visor.

El tiempo va de la línea de entrada a la de salida y no depende del mapa. La velocidad sí: usa
los metros por píxel del empate o, sin él, el largo típico de un auto. Uso en docs/GUIDES/PROJECTS.md.
"""
import math

import numpy as np

from carcounter.street_marks import mark_code, travel_direction

CAR_METERS = 4.6
STOPPED = 4.0
QUEUE_METERS, SIDE_PX = 25, 3
SHORTEST_STOP, SAME_STOP = 3, 2
JOIN, SHORTEST, MIN_CROSSINGS, QUEUED = 5, 5, 3, .5


def meters_per_pixel(scene, georef=None):
    """(metros por píxel, si salieron del mapa)."""
    if georef:
        return georef["meters_per_pixel"], True
    lengths = [v["length"] for v in scene["vehicles"] if v["group"] == "ligeros"]
    return CAR_METERS / (float(np.median(lengths)) if lengths else 18), False


def _positions(vehicle):
    return np.array(vehicle["path"], float).reshape(-1, 3)[:, :2] / 10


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


def _travel(vehicle, points, speeds, scene):
    trip, step = vehicle["trips"][0], scene["step"]
    if speeds is None:
        return None
    first = max(0, round((trip["in"] - vehicle["start"]) / step))
    final = max(first, round(((trip["out"] or trip["end"]) - vehicle["start"]) / step))
    pace = speeds[first:final + 1]
    if not len(pace):
        return None
    result = {"max": round(float(pace.max())), "min": round(float(pace.min())), "average": round(float(pace.mean())),
              "stopped": round(float((pace < STOPPED).sum()) * step / scene["fps"], 1),
              "stops": _stops(pace, step / scene["fps"]),
              "before": round(sum(_stops(speeds[:first], step / scene["fps"])), 1)}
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


def _light(mark, moving, scene, meters):
    (ax, ay), (bx, by) = mark["line"]
    long = math.dist((ax, ay), (bx, by))
    ahead, side = np.array(travel_direction(mark)), np.array([bx - ax, by - ay]) / long
    seconds, rate = scene["frames"] / scene["fps"], scene["step"] / scene["fps"]
    queue, crossings = np.zeros(math.ceil(seconds) + 1, bool), []
    for start, points, speeds in moving:
        offset = points - (ax, ay)
        along, across = offset @ ahead * meters, offset @ side
        inside = (across > -SIDE_PX) & (across < long + SIDE_PX)
        moment = start / scene["fps"] + np.arange(len(points)) * rate
        waiting = inside & (along < 0) & (along > -QUEUE_METERS) & (speeds < STOPPED)
        queue[np.minimum(moment[waiting].astype(int), len(queue) - 1)] = True
        passed = np.flatnonzero((along[:-1] < 0) & (along[1:] >= 0) & inside[1:])
        if len(passed):
            crossings.append(float(moment[passed[0] + 1]))
    return [[round(a * scene["fps"]) + 1, round(b * scene["fps"]) + 1, state]
            for a, b, state in _phases(crossings, queue, seconds)]


def measure(scene, georef=None):
    """{vehículo: tiempos y velocidades} y {entrada: fases del semáforo, en cuadros}."""
    meters, from_map = meters_per_pixel(scene, georef)
    window = max(1, round(scene["fps"] / scene["step"]))
    seconds = window * scene["step"] / scene["fps"]
    travels, moving = {}, []
    for vehicle in scene["vehicles"]:
        points = _positions(vehicle)
        speeds = _speeds(points, window, seconds, meters)
        if vehicle["trips"] and (found := _travel(vehicle, points, speeds, scene)):
            travels[vehicle["id"]] = found
        if speeds is not None and not vehicle.get("parked"):
            moving.append((vehicle["start"], points, speeds))
    lights = {mark_code(mark): _light(mark, moving, scene, meters) for mark in scene["marks"] if mark["kind"] == "O"}
    return {"vehicles": travels, "lights": lights, "from_map": from_map}
