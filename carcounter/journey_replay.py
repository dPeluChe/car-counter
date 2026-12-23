"""Reproducción del contador desde observaciones por cuadro.

Acepta el formato local del prototipo (columnas en español) y el CSV exportado
por ``AccessJourneyMonitor``. No infiere ni completa posiciones: solo repite las
filas grabadas contra la geometría de un perfil.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from carcounter.counting import PURGE_INTERVAL_FRAMES, VehicleCounter
from carcounter.track_lifetimes import purged_between

SPANISH_OBSERVATION_COLUMNS = {
    "cuadro_relativo", "cuadro_original", "auto", "tipo", "id_motor",
    "x", "y", "x1", "y1", "x2", "y2", "clase",
}
CORRESPONDENCE_REQUIRED = {"numero", "id_actual", "cuadro_acceso"}


def _int_value(row, key, path, line):
    try:
        return int(row[key])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path}:{line}: valor entero inválido en {key}") from error


def read_observation_rows(path):
    """Lee observaciones y las normaliza a frame/source_frame/track_id/x/y/bbox/class."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or [])
        rows = []
        seen_observations = set()
        for line, row in enumerate(reader, 2):
            if SPANISH_OBSERVATION_COLUMNS <= fields:
                number = _int_value(row, "auto", path, line)
                kind = row.get("tipo") or "original"
                track_id = _int_value(row, "id_motor", path, line)
                cls_name = row.get("clase", "")
            elif {"frame", "track_id", "x", "y", "x1", "y1", "x2", "y2", "class"} <= fields:
                number = int(row["journey_number"]) if row.get("journey_number") else None
                kind = row.get("kind") or "original"
                track_id = _int_value(row, "track_id", path, line)
                cls_name = row.get("class", "")
            else:
                missing = sorted({"frame", "track_id", "x", "y", "x1", "y1", "x2", "y2", "class"} - fields)
                raise ValueError(f"{path}: columnas de observaciones incompletas; faltan {missing}")
            frame = _int_value(row, "cuadro_relativo" if "cuadro_relativo" in row else "frame", path, line)
            if frame < 1:
                raise ValueError(f"{path}:{line}: frame debe ser positivo")
            source_key = "cuadro_original" if "cuadro_original" in row else "source_frame"
            source_frame = int(row[source_key]) if row.get(source_key) else None
            observation_key = (frame, kind, track_id)
            if observation_key in seen_observations:
                raise ValueError(f"{path}:{line}: observación duplicada para frame/tipo/ID")
            seen_observations.add(observation_key)
            rows.append({
                "frame": frame, "source_frame": source_frame,
                "track_id": track_id, "journey_number": number, "kind": kind,
                "x": _int_value(row, "x", path, line), "y": _int_value(row, "y", path, line),
                "bbox": tuple(_int_value(row, key, path, line) for key in ("x1", "y1", "x2", "y2")),
                "class": cls_name, "run_id": row.get("run_id") or None,
                "group": row.get("group") or "",
                "source_track_id": int(row["source_track_id"]) if row.get("source_track_id") else None,
                "base_track_id": int(row["base_track_id"]) if row.get("base_track_id") else None,
                "time_seconds": float(row["time_seconds"]) if row.get("time_seconds") else None,
                "source_time_seconds": float(row["source_time_seconds"]) if row.get("source_time_seconds") else None,
            })
    if not rows:
        raise ValueError(f"{path}: no contiene observaciones")
    _reject_reused_ids(path, rows)
    return rows


def _reject_reused_ids(path, rows):
    """Un CSV antiguo puede llevar dos vehículos bajo un ID: no hay cómo auditarlo así."""
    last_seen = {}
    for row in sorted(rows, key=lambda item: item["frame"]):
        key = (row["kind"], row["track_id"])
        previous = last_seen.get(key)
        if previous is not None and purged_between(previous, row["frame"]):
            raise ValueError(
                f"{path}: el ID {row['track_id']} reaparece en el cuadro {row['frame']} después "
                f"de liberarse (último en {previous}): es otro vehículo. Repite la corrida para "
                "exportarlo con un ID por periodo")
        last_seen[key] = row["frame"]


def read_correspondences(path):
    """Lee numero/id_actual/cuadro_acceso y valida números e IDs únicos."""
    path = Path(path)
    entries = []
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = CORRESPONDENCE_REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: faltan columnas {sorted(missing)}")
        for line, row in enumerate(reader, 2):
            entries.append({
                "number": _int_value(row, "numero", path, line),
                "reference_track_id": int(row["id_anterior"]) if row.get("id_anterior") else None,
                "track_id": _int_value(row, "id_actual", path, line),
                "access_frame": _int_value(row, "cuadro_acceso", path, line),
                "lane": row.get("carril", ""),
            })
    numbers = [entry["number"] for entry in entries]
    track_ids = [entry["track_id"] for entry in entries]
    if len(numbers) != len(set(numbers)) or len(track_ids) != len(set(track_ids)):
        raise ValueError(f"{path}: números o IDs repetidos")
    if not entries:
        raise ValueError(f"{path}: no contiene correspondencias")
    return entries


def sample_track_mapping(rows, correspondences=None):
    """track_id -> número de muestra; en regresión manda correspondencias.csv."""
    if correspondences is not None:
        observed = {row["track_id"] for row in rows if row.get("kind", "original") == "original"}
        missing = [entry["track_id"] for entry in correspondences if entry["track_id"] not in observed]
        if missing:
            raise ValueError(f"Las observaciones no contienen los IDs fijados por correspondencias: {missing}")
        return {entry["track_id"]: entry["number"] for entry in correspondences}
    mapping = {}
    for row in rows:
        number = row.get("journey_number")
        if number is None:
            continue
        previous = mapping.setdefault(row["track_id"], number)
        if previous != number:
            raise ValueError(f"El ID {row['track_id']} aparece con dos números de recorrido")
    if not mapping:
        raise ValueError("No hay números de muestra ni correspondencias para seleccionar recorridos")
    return mapping


def infer_frame_offset(rows, start_frame=None):
    if start_frame is not None:
        return start_frame - 1
    offsets = {row["source_frame"] - row["frame"] for row in rows if row.get("source_frame")}
    if len(offsets) > 1:
        raise ValueError("source_frame no es consistente con frame en las observaciones")
    return offsets.pop() if offsets else 0


def replay_counter(config, rows, *, frame_size, frame_offset=0, max_frame=None,
                   identity_map=None, kinds=("original",)):
    """Repite filas originales contra la geometría del perfil y devuelve el contador.

    ``identity_map`` unifica fragmentos aceptados bajo el ID que termina; una
    sola observación por ID y cuadro resuelve los solapes sin duplicar estado.
    El avance de cuadro replica la ejecución: purga con la misma cadencia y
    el mismo límite, de modo que un ID caducado se comporte igual en ambos.
    Al deduplicar solapes manda la observación del ID primario, como en
    ``identity_apply``.
    """
    counting_mode = config.get("counting_mode", "zones")
    if counting_mode != "zones":
        raise ValueError(
            f"El replay de observaciones solo reproduce el modo zones; el perfil usa {counting_mode!r}")
    zones = {name: np.array(points, dtype=np.int32) for name, points in config.get("zones", {}).items()}
    settings = config.get("settings", {})
    if settings.get("follow_camera"):
        raise ValueError("Esta corrida siguió la cámara; sus observaciones no se pueden repetir con líneas fijas")
    counter = VehicleCounter(
        zones, [], min_origin_frames=settings.get("min_origin_frames", 3),
        min_dest_frames=settings.get("min_dest_frames", 3), frame_size=frame_size,
        directions=config.get("directions"),
        zone_roles=config.get("zone_roles") if counting_mode == "zones" else None,
    )
    counter.frame_offset = frame_offset
    original = [row for row in rows if row.get("kind", "original") in kinds]
    by_frame = defaultdict(list)
    for row in original:
        track_id = row["track_id"]
        if identity_map:
            track_id = identity_map.get(track_id, track_id)
        by_frame[row["frame"]].append((track_id, row))
    last_frame = max_frame or max(row["frame"] for row in original)
    for frame in range(1, last_frame + 1):
        counter.set_frame(frame)
        ordered = sorted(
            by_frame.get(frame, []),
            key=lambda item: (0 if item[1]["track_id"] == item[0] else 1,
                              item[1]["y"], item[1]["x"], item[0]))
        seen = set()
        for track_id, row in ordered:
            if track_id in seen:
                continue
            seen.add(track_id)
            counter.update(track_id, row["x"], row["y"], row["class"], "zones", bbox=row["bbox"])
        if frame % PURGE_INTERVAL_FRAMES == 0:
            counter.purge_stale()
    return counter

def sample_events(counter, mapping):
    events = []
    for event in counter.counting_events:
        number = mapping.get(event.get("track_id"))
        if number is None:
            continue
        copied = dict(event)
        copied["journey_number"] = number
        copied["sample"] = True
        events.append(copied)
    return events


def _events_by_number(events, mapping=None):
    grouped = defaultdict(list)
    for event in events:
        number = event.get("journey_number")
        if number is None and mapping is not None:
            number = mapping.get(event.get("track_id"))
        if number is not None:
            grouped[int(number)].append(event)
    return grouped


def compare_sample_events(actual_events, expected_events, mapping, reference_numbers=None):
    """Compara por recorrido/destino/cuadro sin forzar el total de la referencia."""
    actual = _events_by_number(actual_events)
    expected = _events_by_number(expected_events, mapping)
    reference = set(reference_numbers or [])
    report = {
        "matches": [], "frame_mismatches": [], "destination_mismatches": [],
        "missing_actual": [], "unexpected_actual": [], "ties": [],
        "no_event_reference": sorted(reference - set(actual) - set(expected)),
    }
    for number in sorted(set(actual) | set(expected)):
        if len(actual[number]) > 1 or len(expected[number]) > 1:
            report["ties"].append({
                "journey_number": number,
                "actual_events": len(actual[number]), "expected_events": len(expected[number]),
            })
        if not expected[number]:
            if actual[number]:
                report["unexpected_actual"].append(number)
            continue
        if not actual[number]:
            report["missing_actual"].append(number)
            continue
        actual_event = actual[number][0]
        expected_event = expected[number][0]
        detail = {
            "journey_number": number,
            "track_id": actual_event.get("track_id"),
            "expected_track_id": expected_event.get("track_id"),
            "actual_frame": actual_event.get("frame"),
            "expected_frame": expected_event.get("frame"),
            "actual_destination": actual_event.get("destination"),
            "expected_destination": expected_event.get("destination"),
            "actual_position": actual_event.get("position"),
            "expected_position": expected_event.get("position"),
        }
        if detail["actual_destination"] != detail["expected_destination"]:
            report["destination_mismatches"].append(detail)
        elif detail["actual_frame"] != detail["expected_frame"]:
            report["frame_mismatches"].append(detail)
        else:
            report["matches"].append(detail)
    report["totals"] = {
        "reference_journeys": len(reference) if reference else len(set(actual) | set(expected)),
        "expected_events": len(expected_events), "actual_events": len(actual_events),
        "matches": len(report["matches"]),
        "frame_mismatches": len(report["frame_mismatches"]),
        "destination_mismatches": len(report["destination_mismatches"]),
        "missing_actual": len(report["missing_actual"]),
        "unexpected_actual": len(report["unexpected_actual"]),
        "ties": len(report["ties"]),
    }
    report["different"] = any((
        report["frame_mismatches"], report["destination_mismatches"],
        report["missing_actual"], report["unexpected_actual"], report["ties"],
    ))
    return report


def frame_size_from_video(config, width=None, height=None):
    if width and height:
        return int(width), int(height)
    video_path = config.get("video_path")
    if video_path and Path(video_path).exists():
        capture = cv2.VideoCapture(video_path)
        size = (int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        capture.release()
        if all(size):
            return size
    raise ValueError("Indica --frame-width y --frame-height o un video legible para crear las máscaras")


def load_json_events(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return data["events"]
    if isinstance(data, dict) and isinstance(data.get("counting_events"), list):
        return data["counting_events"]
    raise ValueError(f"{path}: no contiene una lista de eventos")
