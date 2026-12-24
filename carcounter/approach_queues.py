"""Filas de las calles más allá del área de conteo: detección de dos cuadros por segundo y vehículos detenidos.

Cada calle se describe en ``semaforos.json``: eje desde la línea de alto hacia atrás, medio ancho y alcance.
Método y límites en docs/GUIDES/SIGNAL_SIMULATION.md.
"""
import json
import math

import cv2
import numpy as np

from carcounter.road_view import CameraSteady
from carcounter.viewer_times import STOPPED

EVERY = .5
MARGIN, CONFIDENCE = 40, .25
WIDEN = 200


def scan_boxes(site, size):
    """Recorte de cada calle, para detectar a la misma escala que el conteo."""
    boxes = []
    for street in site["order"]:
        points = np.array(site["approaches"][street]["axis"], float)
        margin = MARGIN + max(site["approaches"][street]["half_width"])
        low, high = np.maximum(points.min(axis=0) - margin, 0), np.minimum(points.max(axis=0) + margin, size)
        boxes.append([int(v) for v in (*low, *high)])
    return boxes


def scale_for(box, imgsz, roi, size):
    """Resolución de inferencia que conserva el tamaño aparente de los autos del barrido."""
    whole = roi or [0, 0, *size]
    ratio = imgsz / max(whole[2] - whole[0], whole[3] - whole[1])
    return math.ceil(ratio * max(box[2] - box[0], box[3] - box[1]) / 32) * 32


def _steady(capture, frame):
    """Compensador de cámara respecto al cuadro donde se trazó el sitio."""
    capture.set(cv2.CAP_PROP_POS_FRAMES, frame - 1)
    ok, reference = capture.read()
    if not ok:
        raise ValueError("no se pudo leer el video: revisa que el disco esté conectado")
    return CameraSteady(cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY))


def scan(video, site, detect, first, count, report=lambda _done, _total: None):
    """[(segundo del video, [[x, y, confianza]])] con las posiciones en el cuadro de referencia del sitio."""
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
    try:
        fps, size = capture.get(cv2.CAP_PROP_FPS), (int(capture.get(3)), int(capture.get(4)))
        steady, boxes = _steady(capture, site["frame"]), scan_boxes(site, size)
        capture.set(cv2.CAP_PROP_POS_FRAMES, first - 1)
        step, rows = max(1, round(fps * EVERY)), []
        for offset in range(count):
            if offset % step:
                if not capture.grab():
                    break
                continue
            ok, image = capture.read()
            if not ok:
                break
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
    """(segundos, {calle: [[vehículos, detenidos, metros de fila]]}); detenido = casi en el mismo lugar que medio segundo antes."""
    seconds = np.array([row[0] for row in rows])
    still_px = STOPPED / 3.6 * EVERY / site["meters_per_pixel"]
    result = {}
    for street in site["order"]:
        info, before, table = site["approaches"][street], None, []
        near, far = info["half_width"]
        for _, found in rows:
            points = np.array([item[:2] for item in found if item[2] >= CONFIDENCE], float).reshape(-1, 2)
            distance, away = along(points, info["axis"]) if len(points) else (np.zeros(0), np.zeros(0))
            inside = (away < near + (far - near) * np.minimum(distance / WIDEN, 1)) & (distance > 0) & (distance < info["reach"])
            points, distance = points[inside], distance[inside]
            still = np.zeros(len(points), bool)
            if before is not None and len(points) and len(before):
                still = np.hypot(*(points[:, None] - before[None]).transpose(2, 0, 1)).min(axis=1) < still_px
            tail = np.percentile(distance[still], 95) * site["meters_per_pixel"] if still.sum() > 1 else 0
            table.append((len(points), int(still.sum()), float(tail)))
            before = points
        result[street] = np.array(table, float)
    return seconds, result


def save(path, rows, first, count, video):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "video": video, "first_frame": first, "frames": count, "rows": rows},
                               separators=(",", ":")), encoding="utf-8")
