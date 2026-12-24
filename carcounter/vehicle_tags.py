"""Etiquetas que pone una persona en el visor: ambulancia, vehículo oficial o taxi.

Viven en ``etiquetas.json`` de la corrida, aparte del conteo. Cada una guarda recortes del video
como ejemplos. Uso y límites en docs/GUIDES/PROJECTS.md.
"""
import csv
import json
import threading

import cv2
import numpy as np

TAGS = {"ambulancia": "Ambulancia", "oficial": "Vehículo oficial", "taxi": "Taxi"}
FILE, CROPS = "etiquetas.json", "etiquetas"
MOMENTS = (.2, .5, .8)
AROUND, SMALLEST, SHOWN = 2.2, 40, 220
_lock = threading.Lock()


def load(folder):
    """{rastro: etiqueta}"""
    try:
        return {int(track): tag for track, tag in json.loads((folder / FILE).read_text(encoding="utf-8"))["tags"].items()}
    except FileNotFoundError:
        return {}


def count(folder):
    """[(nombre, cuántos)] de las etiquetas usadas, en orden fijo."""
    used = list(load(folder).values())
    return [(name, used.count(tag)) for tag, name in TAGS.items() if tag in used]


def crops(folder, positions, video, track):
    """[(cuadro, imagen)] de tres momentos del vehículo, tal como se ve en el video."""
    key, rows = f",{track},", []
    with open(folder / positions, newline="", encoding="utf-8") as stream:
        head = next(csv.reader([next(stream)]))
        for row in csv.reader(line for line in stream if key in line):
            row = dict(zip(head, row))
            if row["track_id"] == str(track):
                rows.append((int(row["source_frame"]), *(float(row[name]) for name in ("x1", "y1", "x2", "y2"))))
    if not rows:
        raise ValueError("ese vehículo no está en el análisis")
    capture, found = cv2.VideoCapture(str(video)), []
    try:
        for part in MOMENTS:
            frame, x1, y1, x2, y2 = rows[int(part * (len(rows) - 1))]
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame - 1)
            ok, image = capture.read()
            if not ok:
                raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
            half = max(SMALLEST, AROUND * max(x2 - x1, y2 - y1)) / 2
            x, y = (x1 + x2) / 2, (y1 + y2) / 2
            found.append((frame, image[max(0, round(y - half)):round(y + half), max(0, round(x - half)):round(x + half)]))
        return found
    finally:
        capture.release()


def picture(views):
    """Los recortes ampliados, uno junto a otro."""
    large = [cv2.resize(view, (SHOWN, SHOWN), interpolation=cv2.INTER_CUBIC) for _, view in views]
    return cv2.imencode(".jpg", np.hstack(large), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


def save(folder, track, tag, views=()):
    """Guarda o quita (``tag`` vacío) la etiqueta y deja solo los recortes que le corresponden."""
    if tag and tag not in TAGS:
        raise ValueError("etiqueta desconocida")
    with _lock:
        tags = load(folder)
        tags.pop(track, None)
        if tag:
            tags[track] = tag
        partial = folder / f".{FILE}"
        partial.write_text(json.dumps({"version": 1, "tags": {str(key): tags[key] for key in sorted(tags)}}, indent=1), encoding="utf-8")
        partial.replace(folder / FILE)
        for old in (folder / CROPS).glob(f"*-{track}-*.png"):
            old.unlink()
        if tag and views:
            (folder / CROPS).mkdir(exist_ok=True)
            for frame, view in views:
                cv2.imwrite(str(folder / CROPS / f"{tag}-{track}-{frame}.png"), view)
    return tags
