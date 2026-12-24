"""Filas de las calles más allá del área de conteo: detección de dos cuadros por segundo y autos a la vista.

Cada calle se describe en ``semaforos.json``: eje desde la línea de alto hacia atrás, medio ancho y alcance.
Método y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import json
import math

import cv2
import numpy as np

from carcounter import projects
from carcounter.profile_reference import reference_frame
from carcounter.road_view import CameraSteady, sampled

VERSION, FOLDER = 2, "filas"
EVERY = .5
MARGIN, CONFIDENCE = 40, .25
WIDEN = 200


def _around(info, margin, size):
    """[x1, y1, x2, y2] de una calle con su ancho y un margen, dentro de la imagen."""
    points, margin = np.array(info["axis"], float), margin + max(info["half_width"])
    return [int(v) for v in (*np.maximum(points.min(axis=0) - margin, 0), *np.minimum(points.max(axis=0) + margin, size))]


def scan_boxes(site, size):
    """{calle: recorte}, para detectar a la misma escala que el conteo."""
    return {street: _around(site["approaches"][street], MARGIN, size) for street in site["order"]}


def scale_for(box, imgsz, roi, size):
    """Resolución de inferencia que conserva el tamaño aparente de los autos del barrido."""
    whole = roi or [0, 0, *size]
    ratio = imgsz / max(whole[2] - whole[0], whole[3] - whole[1])
    return math.ceil(ratio * max(box[2] - box[0], box[3] - box[1]) / 32) * 32


def scan(video, site, detect, first, count, report=lambda _done, _total: None):
    """[(segundo del video, [[x, y, confianza]])] con las posiciones en el cuadro de referencia del sitio."""
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
    try:
        fps, boxes = capture.get(cv2.CAP_PROP_FPS), scan_boxes(site, (int(capture.get(3)), int(capture.get(4)))).values()
        steady = CameraSteady(cv2.cvtColor(reference_frame(video, site["frame"]), cv2.COLOR_BGR2GRAY))
        capture.set(cv2.CAP_PROP_POS_FRAMES, first - 1)
        rows = []
        for offset, image in sampled(capture, count, max(1, round(fps * EVERY))):
            motion, found = steady.motion(image), []
            for box in boxes:
                for item in detect(image, box):
                    x1, y1, x2, y2 = item["bbox"]
                    x, y = motion @ ((x1 + x2) / 2, (y1 + y2) / 2, 1)
                    found.append([round(float(x), 1), round(float(y), 1), round(float(item["conf"]), 2)])
            rows.append([round((first + offset - 1) / fps, 3), found])
            report(offset + 1, count)
        return rows
    finally:
        capture.release()


def along(points, axis):
    """(distancia desde la línea de alto, distancia al eje) en píxeles."""
    axis = np.array(axis, float)
    legs = np.diff(axis, axis=0)
    lengths = np.hypot(*legs.T)
    before, nearest, distance = np.r_[0, np.cumsum(lengths)], np.full(len(points), np.inf), np.zeros(len(points))
    for index, leg in enumerate(legs):
        unit, offset = leg / lengths[index], points - axis[index]
        advance = np.clip(offset @ unit, 0, lengths[index])
        away = np.hypot(*(offset - np.outer(advance, unit)).T)
        closer = away < nearest
        nearest[closer], distance[closer] = away[closer], before[index] + advance[closer]
    return distance, nearest


def read(rows, site):
    """(segundos, {calle: autos a la vista antes de la línea en cada cuadro medido})."""
    counts = {street: np.zeros(len(rows)) for street in site["order"]}
    for index, (_, found) in enumerate(rows):
        points = np.array([item[:2] for item in found if item[2] >= CONFIDENCE], float).reshape(-1, 2)
        for street, info in site["approaches"].items():
            if len(points):
                (distance, away), (near, far) = along(points, info["axis"]), info["half_width"]
                wide = near + (far - near) * np.minimum(distance / WIDEN, 1)
                counts[street][index] = ((away < wide) & (distance > 0) & (distance < info["reach"])).sum()
    return np.array([row[0] for row in rows]), counts


def target(folder, first, count):
    return folder / FOLDER / f"{FOLDER}-{first}-{first + count - 1}.json"


def save(path, rows, first, count, video, site, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    projects.write_json(path.parent, path.name, {
        "version": VERSION, "video": video, "first_frame": first, "frames": count, "every": EVERY, "site_frame": site["frame"],
        "size": size, "boxes": scan_boxes(site, size), "rows": rows}, indent=None, separators=(",", ":"))


def _covers(data, site):
    """¿Se midió en el cuadro del sitio y los recortes incluyen las calles como están trazadas hoy?"""
    if data["version"] != VERSION or data["site_frame"] != site["frame"] or set(data["boxes"]) != set(site["order"]):
        return False
    today = {street: _around(info, 0, data["size"]) for street, info in site["approaches"].items()}
    return all(old[0] <= new[0] and old[1] <= new[1] and old[2] >= new[2] and old[3] >= new[3]
               for old, new in ((data["boxes"][street], box) for street, box in today.items()))


def load(folder, scene, site):
    """Filas que cubren el tramo de la escena, medidas sobre el trazo actual de las calles."""
    first, last, stale = scene["first_frame"], scene["first_frame"] + scene["frames"] - 1, []
    for path in sorted((folder / FOLDER).glob(f"{FOLDER}-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["first_frame"] <= first and data["first_frame"] + data["frames"] - 1 >= last - scene["fps"]:
            if _covers(data, site):
                return data["rows"]
            stale.append(path.name)
    if stale:
        raise ValueError(f"{', '.join(stale)}: se midió con otro trazo de las calles; bórralo y corre make queues")
    raise ValueError(f"no hay filas medidas de los cuadros {first} a {last}: corre make queues")
