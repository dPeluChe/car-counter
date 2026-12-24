"""Etiquetas que pone una persona en el visor: ambulancia, vehículo oficial o taxi.

Viven en ``etiquetas.json`` de la corrida, aparte del conteo. Cada una guarda recortes del video
como ejemplos. Uso y límites en docs/GUIDES/PROJECTS.md.
"""
import csv
import json
import threading
from functools import lru_cache

import cv2
import numpy as np

from carcounter import projects
from carcounter.frame_source import FrameSource
from carcounter.viewer_data import POSITIONS

# Nombre, letra y color en la página
TAGS = {"ambulancia": ("Ambulancia", "A", "#ff5d5d"), "oficial": ("Vehículo oficial", "P", "#6aa8ff"),
        "taxi": ("Taxi", "T", "#ffd75e")}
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
    return [(name, used.count(tag)) for tag, (name, *_) in TAGS.items() if tag in used]


@lru_cache(maxsize=8)
def crops(folder, track):
    """[(cuadro, imagen)] de tres momentos del vehículo, tal como se ve en el video."""
    key, rows, found = f",{track},", [], []
    with open(folder / POSITIONS, newline="", encoding="utf-8") as stream:
        for row in csv.DictReader((line for line in stream if key in line), next(csv.reader(stream))):
            if row["track_id"] == str(track):
                rows.append((int(row["source_frame"]), *(float(row[name]) for name in ("x1", "y1", "x2", "y2"))))
    if not rows:
        raise ValueError("ese vehículo no está en el análisis")
    with FrameSource(json.loads((folder / projects.RUN_FILE).read_text(encoding="utf-8"))["video"]) as source:
        for part in MOMENTS:
            frame, x1, y1, x2, y2 = rows[int(part * (len(rows) - 1))]
            half = max(SMALLEST, AROUND * max(x2 - x1, y2 - y1)) / 2
            x, y = (x1 + x2) / 2, (y1 + y2) / 2
            rect = slice(max(0, round(y - half)), round(y + half)), slice(max(0, round(x - half)), round(x + half))
            found.append((frame, source.frame(frame)[rect].copy()))
    return found


def picture(folder, track):
    """Los recortes ampliados, uno junto a otro."""
    large = [cv2.resize(view, (SHOWN, SHOWN), interpolation=cv2.INTER_CUBIC) for _, view in crops(folder, track)]
    return cv2.imencode(".jpg", np.hstack(large), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


def save(folder, track, tag):
    """Guarda o quita (``tag`` vacío) la etiqueta y sus recortes; sin el video a la mano queda sin recortes."""
    if tag and tag not in TAGS:
        raise ValueError("etiqueta desconocida")
    views, note = (), ""
    if tag:
        try:
            views = crops(folder, track)
        except ValueError:
            note = "Etiqueta guardada sin recortes: revisa que el disco del video esté conectado."
    with _lock:
        tags = {key: kept for key, kept in sorted({**load(folder), track: tag}.items()) if kept}
        projects.write_json(folder, FILE, {"version": 1, "tags": tags})
        for old in (folder / CROPS).glob(f"*-{track}-*.png"):
            old.unlink()
        if views:
            (folder / CROPS).mkdir(exist_ok=True)
        for frame, view in views:
            cv2.imwrite(str(folder / CROPS / f"{tag}-{track}-{frame}.png"), view)
    return {"tags": tags, "note": note}
