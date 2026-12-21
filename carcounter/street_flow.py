"""Sentido real del tráfico desde una caché de detecciones, para revisar marcas O/D.

Une detecciones cercanas entre cuadros; no usa IDs ni produce conteos.
"""
from collections import defaultdict

import numpy as np

from carcounter import projects
from carcounter.detection_cache import iter_raw_detections
from carcounter.street_marks import mark_code, travel_direction

STEP, MIN_MOVE, MAX_MOVE = 2, 1.2, 9.0
CELL, MIN_CELL = 16, 25
MARGIN, MIN_SAMPLES = 30, 20
MIN_SAME_WAY, MAX_MISSED = 0.9, 0.05


def flow_cache(ref, root=None):
    """Primera caché del vuelo que no sea del tramo reservado: ajustar con él invalida la validación."""
    folder, flight = projects.load(ref, root)
    for name, path in flight["cache"].items():
        if not name.startswith("reservad") and (folder / path).is_file():
            return folder / path
    return None


def flow_samples(path):
    """Matriz N×4 (x, y, dx, dy) de desplazamientos emparejados en ambos sentidos."""
    frames = {number: np.array([[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]
                                for b in (item["bbox"] for item in found)])
              for number, found in iter_raw_detections(path)}
    found = [np.empty((0, 4))]
    for number, first in frames.items():
        second = frames.get(number + STEP)
        if second is None or not len(first) or not len(second):
            continue
        distance = np.linalg.norm(first[:, None] - second[None], axis=2)
        nearest = distance.argmin(1)
        index = np.arange(len(first))
        moved = distance[index, nearest]
        keep = (distance.argmin(0)[nearest] == index) & (moved > MIN_MOVE) & (moved < MAX_MOVE)
        found.append(np.hstack([first[keep], second[nearest[keep]] - first[keep]]))
    return np.vstack(found)


def flow_arrows(samples):
    """[x, y, ux, uy] por celda con un sentido dominante."""
    cells = defaultdict(list)
    for x, y, dx, dy in samples:
        cells[int(x // CELL), int(y // CELL)].append((dx, dy))
    arrows = []
    for (cx, cy), moves in sorted(cells.items()):
        if len(moves) < MIN_CELL:
            continue
        moves = np.array(moves)
        mean = (moves / np.linalg.norm(moves, axis=1)[:, None]).mean(0)
        strength = float(np.linalg.norm(mean))
        if strength >= 0.6:
            arrows.append([(cx + .5) * CELL, (cy + .5) * CELL,
                           round(float(mean[0]) / strength, 3), round(float(mean[1]) / strength, 3)])
    return arrows


def check_mark(mark, samples):
    """Sentido y amplitud: qué parte cruza como la flecha y cuánta pasa justo fuera de cada extremo."""
    a, b = (np.array(point, float) for point in mark["line"])
    along = b - a
    length = float(np.linalg.norm(along))
    along /= length
    direction = np.array(travel_direction(mark))
    start = samples[:, :2] - a
    before, step = start @ direction, samples[:, 2:] @ direction
    crosses = (before * (before + step) <= 0) & (step != 0)
    before, step, moved = before[crosses], step[crosses], samples[crosses]
    position = start[crosses] @ along + (moved[:, 2:] @ along) * (-before / step)
    inside = (position >= 0) & (position <= length)
    forward = step > 0
    good = int((inside & forward).sum())
    total = int(inside.sum())
    result = {"code": mark_code(mark), "enough": total >= MIN_SAMPLES,
              "same_way": round(good / total, 3) if total else None}
    for end, missed in (("a", (position < 0) & (position >= -MARGIN)),
                        ("b", (position > length) & (position <= length + MARGIN))):
        count = int((missed & forward).sum())
        result[f"missed_{end}"] = round(count / (good + count), 3) if good + count else 0.0
    return {**result, "verdict": _verdict(result)}


def _verdict(result):
    if not result["enough"]:
        return "few"
    if result["same_way"] < 0.5:
        return "reverse"
    if result["same_way"] < MIN_SAME_WAY:
        return "mixed"
    return "narrow" if max(result["missed_a"], result["missed_b"]) > MAX_MISSED else "ok"
