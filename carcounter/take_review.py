"""Revisión de una toma antes del barrido: archivo, movimiento de la cámara, inclinación y tamaño de los vehículos.

Criterios y su origen en docs/GUIDES/PROJECTS.md, sección Revisar una toma.
"""
import json
import math
import shutil
import statistics
import subprocess

import cv2
import numpy as np

from carcounter.camera_motion import CameraMotionMonitor
from carcounter.drawing import format_time

AERIAL_MODEL = "models/yolo/yolov8l-visdrone.pt"
IMGSZ, CONFIDENCE = 1920, 0.25
WINDOW_SECONDS, WINDOWS, LOOKS, PHOTOS = 30, 8, 12, 6
STEADY_PX = 5
SMALL_PX, TINY_PX = 14, 9
TILTED, STEEP, EXTREME = 1.4, 2.2, 4.4
GOOD, CAREFUL, BAD = "bien", "con reservas", "no alcanza"


def file_facts(path):
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
    fps = capture.get(cv2.CAP_PROP_FPS)
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    facts = {"width": int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), "height": int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
             "fps": round(fps, 3), "frames": frames, "seconds": round(frames / fps, 1) if fps else 0}
    capture.release()
    if frames < 2 or fps <= 0:
        raise ValueError("el video no declara cuadros o velocidad")
    tags = _tags(path)
    return {**facts, "recorded": tags.get("creation_time"),
            "location": tags.get("location") or tags.get("com.apple.quicktime.location.ISO6709")}


def _tags(path):
    if not shutil.which("ffprobe"):
        return {}
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
                           capture_output=True, text=True)
    return json.loads(probe.stdout or "{}").get("format", {}).get("tags", {})


def frame_at(capture, second):
    capture.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
    ok, image = capture.read()
    return image if ok else None


def _drift(reference, image):
    height, width = reference.shape[:2]
    grid = [[width * x, height * y] for x in (.2, .5, .8) for y in (.2, .5, .8)]
    return CameraMotionMonitor(reference, anchors=grid).check(image)["max_drift_px"]


def camera_facts(read, seconds):
    """Deriva dentro de ventanas cortas y contra el inicio; None es un encuadre que ya no corresponde."""
    span = min(WINDOW_SECONDS, seconds / 2)
    short = []
    for start in np.linspace(0, max(0, seconds - span - 1), WINDOWS):
        a, b = read(start), read(start + span)
        if a is not None and b is not None:
            short.append(_drift(a, b))
    first, long = read(0), []

    def same(second):
        image = read(second)
        return image is not None and _drift(first, image) is not None
    for second in np.linspace(0, max(0, seconds - 1), LOOKS + 1)[1:]:
        image = read(second)
        if image is not None:
            long.append({"second": round(float(second)), "px": _drift(first, image)})
    if not short or not long:
        raise ValueError("no se pudieron leer cuadros suficientes para medir la cámara")
    lost = next((i for i, look in enumerate(long) if look["px"] is None), None)
    until = None
    if lost is not None:
        until, change = long[lost - 1]["second"] if lost else 0, long[lost]["second"]
        while change - until > 2:
            middle = (until + change) // 2
            until, change = (middle, change) if same(middle) else (until, middle)
    seen = [px for px in short if px is not None]
    kept = [look["px"] for look in long if look["px"] is not None]
    return {"window_seconds": round(span), "window_px": round(statistics.median(seen), 1) if seen else None,
            "window_max_px": round(max(seen), 1) if seen else None, "max_px": round(max(kept), 1) if kept else None,
            "same_until": until, "looks": long}


def vehicle_facts(found):
    """Tamaño (raíz del área) y su cambio entre el fondo y el frente del cuadro."""
    boxes = [d["bbox"] for shot in found for d in shot]
    sizes = [(y2, math.sqrt((x2 - x1) * (y2 - y1))) for x1, y1, x2, y2 in boxes]
    if len(sizes) < 20:
        return {"per_frame": round(len(sizes) / len(found), 1), "size_px": None, "small_px": None, "near_far": None}
    sizes.sort()
    quarter, only = len(sizes) // 4, [size for _, size in sizes]
    return {"per_frame": round(len(sizes) / len(found), 1), "size_px": round(statistics.median(only), 1),
            "small_px": round(float(np.percentile(only, 10)), 1),
            "near_far": round(statistics.median(only[-quarter:]) / statistics.median(only[:quarter]), 2)}


def verdict(facts, camera, vehicles):
    """[(tema, nivel, explicación)]; los límites son provisionales."""
    notes = []
    low = min(facts["width"], facts["height"])
    notes.append(("Resolución", GOOD if low >= 1080 else CAREFUL, f"{facts['width']}x{facts['height']}"
                  + ("" if low >= 1080 else ": pide el original del dron")))
    if camera["window_px"] is None:
        notes.append(("Cámara", BAD, "el encuadre cambia por completo en pocos segundos"))
    else:
        still = camera["same_until"] is None and camera["max_px"] <= STEADY_PX
        text = f"se mueve {camera['window_px']} px en {camera['window_seconds']} s"
        if camera["max_px"] is not None:
            text += f" y hasta {camera['max_px']} px con el encuadre inicial"
        if camera["same_until"] is not None:
            text += f"; el encuadre inicial dura hasta {format_time(camera['same_until'])}"
            text += ": usa hasta ahí" if camera["same_until"] > .8 * facts["seconds"] else ": hay que dividirlo en tramos"
        notes.append(("Cámara", GOOD if still else CAREFUL, text + ("" if still else "; las líneas deben seguir a la cámara")))
    if vehicles["size_px"] is None:
        return notes + [("Vehículos", BAD, "se detectan muy pocos para evaluar la toma")]
    small = vehicles["small_px"]
    notes.append(("Tamaño de los vehículos", BAD if vehicles["size_px"] < TINY_PX else CAREFUL if small < SMALL_PX else GOOD,
                  f"{vehicles['size_px']} px de lado típico; los más chicos, {small} px"))
    ratio = max(vehicles["near_far"], 1 / vehicles["near_far"])
    notes.append(("Inclinación", BAD if ratio > EXTREME else CAREFUL if ratio > TILTED else GOOD,
                  f"los de adelante se ven {ratio:.1f} veces más grandes que los del fondo"
                  + (": marca solo la zona cercana" if ratio > STEEP else "")))
    return notes


def overall(notes):
    return max((level for _, level, _ in notes), key=(GOOD, CAREFUL, BAD).index)


def contact_sheet(shots, found, path):
    tiles = []
    for image, boxes in list(zip(shots, found))[:4]:
        image = image.copy()
        for d in boxes:
            x1, y1, x2, y2 = d["bbox"]
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 230, 255), max(1, image.shape[1] // 960))
        tiles.append(image)
    while len(tiles) < 4:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(path), np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]), [cv2.IMWRITE_JPEG_QUALITY, 88])
