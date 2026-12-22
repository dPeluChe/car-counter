"""Relación entre los recorridos del video y las calles de OpenStreetMap: empate automático y nombres."""
import math

import numpy as np

from carcounter.viewer_data import _project, to_meters

SAMPLES, EVERY, CHORD, FAR = 500, 10, 25, 8
LANE, SAME_WAY, REACH = 3.2, .8, 30
AWAY = 99


def _roads(ways, origin, named=False):
    """Tramos de calle a nivel del suelo; sin túneles, andadores ni, para nombres, la propia glorieta."""
    parts, half, oneway, names = [], [], [], []
    for way in ways:
        tags, line = way["tags"], [to_meters(*point, origin) for point in way["line"]]
        if tags.get("highway") in (None, "footway", "cycleway", "path", "steps", "pedestrian", "service") or \
                tags.get("tunnel", "no") != "no" or (named and (not tags.get("name") or line[0] == line[-1])):
            continue
        lanes = tags.get("lanes", "")
        for a, b in zip(line, line[1:]):
            if a != b:
                parts.append((*a, *b))
                half.append((int(lanes) if lanes.isdigit() else 2) * LANE / 2)
                oneway.append(tags.get("oneway") == "yes")
                names.append(tags.get("name"))
    return np.array(parts, float).reshape(-1, 4), np.array(half), np.array(oneway, bool), names


def _distances(points, ways_of, roads):
    """Metros de cada punto a cada tramo que se circula en ese mismo sentido."""
    parts, _, oneway, _ = roads
    along = parts[:, 2:] - parts[:, :2]
    long = np.hypot(*along.T)
    offset = points[:, None] - parts[None, :, :2]
    t = np.clip((offset * along).sum(2) / long ** 2, 0, 1)
    gap = np.linalg.norm(offset - t[..., None] * along, axis=2)
    agree = ways_of @ (along / long[:, None]).T
    return np.where(np.where(oneway, agree, np.abs(agree)) > SAME_WAY, gap, AWAY)


def _place(align, points, ways_of):
    x, y, turn, scale = align
    cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    spin = np.array([[cos, sin], [sin, -cos]])
    return scale * (points - [x, y]) @ spin.T, ways_of @ spin.T


def _moving(vehicles):
    points, ways_of = [], []
    for vehicle in vehicles:
        path = np.array(vehicle["path"], float).reshape(-1, 3)[:, :2] / 10
        for index in range(5, len(path) - 5, EVERY):
            step = path[index + 5] - path[index - 5]
            if (long := math.hypot(*step)) > CHORD:
                points.append(path[index])
                ways_of.append(step / long)
    if len(points) < 50:
        raise ValueError("hay muy pocos recorridos en movimiento para empatar solo")
    chosen = np.random.default_rng(0).permutation(len(points))[:2 * SAMPLES]
    return np.array(points)[chosen], np.array(ways_of)[chosen]


def auto_align(vehicles, ways, origin, align):
    """(empate, parte de los recorridos dentro de una calle), afinado desde la posición actual."""
    roads = _roads(ways, origin)
    if not len(roads[0]):
        raise ValueError("el mapa no tiene calles para empatar")
    points, ways_of = _moving(vehicles)
    middle = len(points) // 2

    def outside(guess, part):
        return np.maximum(0, _distances(*_place(guess, points[part], ways_of[part]), roads) - roads[1]).min(1)

    def cost(guess):
        return np.minimum(outside(guess, slice(middle)), FAR).mean()

    best = np.array([align[key] for key in ("x", "y", "turn", "scale")], float)
    lowest, steps = cost(best), np.array([20, 20, 3, .04 * best[3]])
    while steps[0] > .4:
        improved = False
        for axis in range(4):
            for sign in (1, -1):
                guess = best.copy()
                guess[axis] += sign * steps[axis]
                if (value := cost(guess)) < lowest - 1e-6:
                    best, lowest, improved = guess, value, True
        if not improved:
            steps = steps / 2
    found = {"x": round(float(best[0]), 1), "y": round(float(best[1]), 1),
             "turn": round(float(best[2]), 1), "scale": round(float(best[3]), 5)}
    return found, round(float((outside(best, slice(middle, None)) < 1).mean()), 2)


def streets_on_map(marks, georef, ways, origin):
    """{"O1": nombre OSM} de la vía con nombre más cercana que se circula en el sentido de cada línea."""
    roads, matrix, found = _roads(ways, origin, named=True), np.array(georef["matrix"]), {}
    for mark in marks:
        a, b = np.array(mark["line"], float)
        ahead = np.array([a[1] - b[1], b[0] - a[0]]) * mark["side"]
        middle = (a + b) / 2
        here, there = _project(matrix, np.array([middle, middle + ahead / np.linalg.norm(ahead) * 10]))
        if not len(roads[0]):
            break
        gaps = _distances(here[None], ((there - here) / np.linalg.norm(there - here))[None], roads)[0]
        if gaps.min() <= REACH:
            found[mark["kind"] + str(mark["street"])] = roads[3][int(gaps.argmin())]
    return found
