"""Escena del visor: vehículos con posición estable, orientación y tamaño, sobre la foto de la calle vacía.

Se prepara una vez por análisis en ``runs/<corrida>/visor/``; después ya no hace falta el video.
Ningún conteo se recalcula: origen, destino y cierre salen de ``recorridos.json``.
"""
import csv
import json
import math
from pathlib import Path

import cv2
import numpy as np

from carcounter import projects
from carcounter.flight_workspace import require_flight
from carcounter.road_view import CameraSteady, empty_road
from carcounter.viewer_data import JOURNEYS, POSITIONS

VERSION = 2
SCENE, PHOTO = "escena.json", "calle.jpg"
STEP = 3
MOTION_EVERY, PHOTO_VIEWS = 10, 90
SMOOTH, TURN_PX = 9, 4
MIN_SEEN = 30
CELL = 4
# Largo y ancho en píxeles si las cajas no alcanzan para medirlos
SIZES = {"ligeros": (15, 7), "pesados": (30, 9), "dos_ruedas": (7, 3)}


def _mean(values, window):
    half = window // 2
    padded = np.pad(values, (half, half), mode="edge")
    return np.convolve(padded, np.full(window, 1 / window), mode="valid")


def headings(points):
    """Dirección de marcha en grados; detenido conserva la última y al inicio usa la primera conocida."""
    angles, anchor, last = np.full(len(points), np.nan), points[0], np.nan
    for index, point in enumerate(points):
        dx, dy = point - anchor
        if dx * dx + dy * dy >= TURN_PX ** 2:
            last, anchor = math.atan2(dy, dx), point
        angles[index] = last
    known = angles[~np.isnan(angles)]
    if not len(known):
        return None
    angles[np.isnan(angles)] = known[0]
    smooth = np.arctan2(_mean(np.sin(angles), 5), _mean(np.cos(angles), 5))
    return np.degrees(smooth).round().astype(int)


def _size(widths, heights, frames, start, degrees, group):
    """Largo y ancho medidos solo donde el vehículo va casi alineado con la imagen."""
    default = SIZES.get(group, SIZES["ligeros"])
    if degrees is None:
        return default
    angle = np.abs(degrees[np.clip((frames - start) // STEP, 0, len(degrees) - 1)]) % 180
    flat, tall = (angle < 15) | (angle > 165), (angle > 75) & (angle < 105)
    if flat.sum() + tall.sum() < 10:
        return default
    length = np.median(np.r_[widths[flat], heights[tall]])
    width = np.median(np.r_[heights[flat], widths[tall]])
    return (int(np.clip(length, 5, 60)), int(np.clip(min(width, length), 3, 18)))


def vehicle(track, rows, motion, group):
    """Trayectoria cada STEP cuadros: compensada por cámara, con huecos cortos unidos y sin temblor."""
    frames = rows[:, 0].astype(int)
    fixed = motion(frames, rows[:, 1:3])
    every = np.arange(frames[0], frames[-1] + 1)
    path = np.c_[[_mean(np.interp(every, frames, fixed[:, axis]), SMOOTH) for axis in (0, 1)]].T[::STEP]
    degrees = headings(path)
    length, width = _size(rows[:, 3], rows[:, 4], frames, frames[0], degrees, group)
    flat = np.c_[np.round(path * 10), degrees if degrees is not None else np.zeros(len(path))].astype(int)
    return {"id": track, "group": group, "start": int(frames[0]), "length": length, "width": width,
            "path": flat.ravel().tolist(), "trips": []}


def positions(vehicle):
    """Centros guardados en la escena, en píxeles."""
    return np.array(vehicle["path"], float).reshape(-1, 3)[:, :2] / 10


def sampled_boxes(observations):
    """{cuadro: [(rastro, caja)]} solo de los cuadros que se decodifican."""
    boxes = {}
    for row in observations:
        if (int(row["frame"]) - 1) % MOTION_EVERY == 0:
            boxes.setdefault(int(row["frame"]), []).append(
                (int(row["track_id"]), [float(row[key]) for key in ("x1", "y1", "x2", "y2")]))
    return boxes


def mark_parked(found):
    """Marca los que nunca avanzaron y están donde casi nadie circula; una fila en semáforo sí tiene tránsito."""
    paths = [positions(item) for item in found]
    moving = []
    for item, path in zip(found, paths):
        low, high = np.percentile(path, (5, 95), axis=0)
        moving.append(bool(item["trips"]) or math.dist(low, high) > 2 * item["length"])
    traffic = {}
    for path, moves in zip(paths, moving):
        for cell in {tuple(cell) for cell in (path // CELL).astype(int).tolist()} if moves else ():
            traffic[cell] = traffic.get(cell, 0) + 1
    for item, path, moves in zip(found, paths, moving):
        x, y = (np.median(path, axis=0) // CELL).astype(int).tolist()
        busy = max(traffic.get((x + dx, y + dy), 0) for dx in range(-2, 3) for dy in range(-2, 3))
        item["parked"] = not moves and busy < 2


def vehicles(observations, journeys, motion, colors):
    tracks, groups = {}, {}
    for row in observations:
        track = int(row["track_id"])
        x1, y1, x2, y2 = (float(row[key]) for key in ("x1", "y1", "x2", "y2"))
        tracks.setdefault(track, []).append((int(row["frame"]), (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1))
        votes = groups.setdefault(track, {})
        votes[row["group"]] = votes.get(row["group"], 0) + 1
    trips = {}
    for journey in journeys:
        trips.setdefault(int(journey["track_id"]), []).append(journey)
    found = []
    for track, rows in tracks.items():
        if track not in trips and len(rows) < MIN_SEEN:
            continue
        own = trips.get(track, [])
        group = own[0]["group"] if own else max(groups[track], key=groups[track].get)
        item = vehicle(track, np.array(sorted(rows), float), motion, group)
        item["color"] = colors.get(track, "#c8ced4")
        item["trips"] = [{"number": trip["journey_number"], "origin": trip["access"],
                          "destination": trip["exit_destination"] or None, "in": trip["admission_frame"],
                          "out": trip["exit_frame"] or None, "end": trip["analysis_end_frame"],
                          "reason": trip["end_reason"]} for trip in own]
        found.append(item)
    if missing := set(trips) - set(tracks):
        raise ValueError(f"faltan posiciones de {len(missing)} recorridos: repite make analyze")
    mark_parked(found)
    return found


def paint(image, box):
    """Color del techo: la mediana del centro de la caja."""
    x1, y1, x2, y2 = box
    dx, dy = (x2 - x1) / 4, (y2 - y1) / 4
    patch = image[max(0, round(y1 + dy)):round(y2 - dy) + 1, max(0, round(x1 + dx)):round(x2 - dx) + 1]
    return np.median(patch.reshape(-1, 3), axis=0) if patch.size else None


def _read_video(path, first, count, boxes, report, reference=None):
    """({cuadro: matriz}, foto de la calle vacía, {rastro: color}) leyendo el tramo una sola vez, en orden.

    Todo queda en las coordenadas de ``reference``, el cuadro donde se trazaron las líneas.
    """
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError("no se puede abrir el video para preparar la escena: revisa que el disco esté conectado")
    capture.set(cv2.CAP_PROP_POS_FRAMES, (reference or first) - 1)
    ok, image = capture.read()
    if not ok:
        capture.release()
        raise ValueError("no se pudo leer el video del análisis")
    steady = CameraSteady(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    capture.set(cv2.CAP_PROP_POS_FRAMES, first - 1)
    keep = set(np.linspace(0, (count - 1) // MOTION_EVERY, PHOTO_VIEWS).astype(int) * MOTION_EVERY)
    motions, views, colors = {}, [], {}
    try:
        for offset in range(count):
            if offset % MOTION_EVERY:
                if not capture.grab():
                    break
                continue
            ok, image = capture.read()
            if not ok:
                break
            motions[offset + 1] = steady.motion(image)
            for track, box in boxes.get(offset + 1, ()):
                if (tone := paint(image, box)) is not None:
                    colors.setdefault(track, []).append(tone)
            if offset in keep:
                views.append(cv2.warpAffine(image, motions[offset + 1], image.shape[1::-1],
                                            borderMode=cv2.BORDER_REPLICATE))
            if offset % 150 == 0:
                report("video", 100 * offset // count)
    finally:
        capture.release()
    if not views:
        raise ValueError("no se pudo leer el video del análisis")
    report("foto")
    # Por franjas: el cuadro completo multiplicaría la memoria por ocho
    strips = np.array_split(np.arange(views[0].shape[0]), 8)
    photo = np.vstack([empty_road([view[rows[0]:rows[-1] + 1] for view in views]) for rows in strips])
    return motions, photo, {track: "#%02x%02x%02x" % tuple(int(v) for v in np.median(tones, axis=0)[::-1])
                            for track, tones in colors.items()}


def interpolated(motions):
    """Función (cuadros, puntos) → puntos en el cuadro de referencia."""
    known = np.array(sorted(motions))
    values = np.array([motions[frame] for frame in known]).reshape(len(known), 6)

    def move(frames, points):
        a, b, c, d, e, f = (np.interp(frames, known, values[:, column]) for column in range(6))
        return np.c_[a * points[:, 0] + b * points[:, 1] + c, d * points[:, 0] + e * points[:, 1] + f]
    return move


def run_folder(ref, run, root=None):
    folder, _ = projects.load(require_flight(ref), root)
    target = folder / "runs" / run
    if not projects.valid_name(run) or not (target / POSITIONS).is_file():
        raise ValueError("ese análisis no tiene posiciones guardadas: repite make analyze")
    return target


def ready(folder):
    try:
        with open(folder / "visor" / SCENE, encoding="utf-8") as stream:
            return json.loads(stream.read(40).split(",")[0] + "}").get("version") == VERSION
    except (OSError, ValueError):
        return False


def prepare(ref, run, root=None, report=lambda _step, _percent=None: None):
    """Carpeta con la escena lista; la crea si falta o es de otra versión."""
    folder = run_folder(ref, run, root)
    target = folder / "visor"
    if ready(folder) and (target / PHOTO).is_file():
        return target
    package = json.loads((folder / JOURNEYS).read_text(encoding="utf-8"))
    record = json.loads((folder / projects.RUN_FILE).read_text(encoding="utf-8"))
    info = package["run"]
    with open(folder / POSITIONS, newline="", encoding="utf-8") as stream:
        boxes = sampled_boxes(csv.DictReader(stream))
    marks = (info.get("config_snapshot") or {}).get("street_marks") or {"streets": {}, "marks": []}
    reference = marks.get("frame") or info["start_frame"]
    motions, photo, colors = _read_video(Path(record["video"]), info["start_frame"], info["processed_frames"],
                                         boxes, report, reference)
    report("recorridos")
    with open(folder / POSITIONS, newline="", encoding="utf-8") as stream:
        found = vehicles(csv.DictReader(stream), package["journeys"], interpolated(motions), colors)
    scene = {"version": VERSION, "fps": info["source_fps"], "frames": info["processed_frames"], "step": STEP,
             "size": [photo.shape[1], photo.shape[0]], "first_frame": info["start_frame"], "reference_frame": reference,
             "streets": marks["streets"], "marks": marks["marks"], "vehicles": found}
    target.mkdir(exist_ok=True)
    cv2.imwrite(str(target / PHOTO), photo, [cv2.IMWRITE_JPEG_QUALITY, 90])
    partial = target / f".{SCENE}"
    partial.write_text(json.dumps(scene, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    partial.replace(target / SCENE)
    return target
