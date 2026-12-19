"""Señales geométricas, de flujo y apariencia para evaluar continuidad de IDs."""

from __future__ import annotations

import math
from statistics import median

import cv2
import numpy as np
from shapely.geometry import Point, Polygon

from carcounter.constants import class_group
from carcounter.geometry import bbox_iou
from carcounter.identity_flow import appearance_signal, optical_flow_signal

DEFAULT_SETTINGS = {
    "before_end_frames": 15,
    "after_end_frames": 50,
    "min_candidate_observations": 20,
    "projection_frames": 20,
    "max_projection_error_px": 15.0,
    "max_direction_degrees": 60.0,
    "max_speed_ratio": 2.5,
    "max_size_ratio": 1.8,
    "max_overlap_error_px": 15.0,
    "min_overlap_iou": 0.05,
    "min_speed_px_per_frame": 0.05,
    "flow_warning_px": 12.0,
    "min_texture_points": 5,
    "max_flow_frames": 60,
    "min_gap_frames": 5,
    "end_margin_frames": 30,
    "lane_margin_px": 30.0,
}


def recovery_settings(fps=30.0, scale=1.0, overrides=None):
    """Valores por defecto ajustados por FPS y escala, con sobrescritura explícita."""
    if fps <= 0 or scale <= 0:
        raise ValueError("fps y scale deben ser positivos")
    settings = dict(DEFAULT_SETTINGS)
    time_factor = float(fps) / 30.0
    for key in ("before_end_frames", "after_end_frames", "end_margin_frames", "min_gap_frames"):
        settings[key] = max(1, int(round(settings[key] * time_factor)))
    for key in ("max_projection_error_px", "max_overlap_error_px", "flow_warning_px",
                "lane_margin_px"):
        settings[key] = settings[key] * float(scale)
    for key, value in (overrides or {}).items():
        if key not in settings:
            raise ValueError(f"Parámetro de recuperación desconocido: {key}")
        if value is not None:
            settings[key] = value
    for key, value in settings.items():
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Parámetro inválido {key}={value}")
    if settings["min_candidate_observations"] < 1 or settings["projection_frames"] < 2:
        raise ValueError("min_candidate_observations y projection_frames deben ser positivos")
    return settings


def _row_box(row):
    box = row.get("bbox")
    if box is not None:
        return tuple(float(value) for value in box)
    return tuple(float(row[key]) for key in ("x1", "y1", "x2", "y2"))


def _fit(rows):
    count = len(rows)
    if count == 0:
        return (0.0, 0.0, 0.0, 0.0, 0.0)
    mean_t = sum(row["frame"] for row in rows) / count
    mean_x = sum(row["x"] for row in rows) / count
    mean_y = sum(row["y"] for row in rows) / count
    denominator = sum((row["frame"] - mean_t) ** 2 for row in rows)
    if denominator == 0:
        return (mean_t, mean_x, mean_y, 0.0, 0.0)
    vx = sum((row["frame"] - mean_t) * (row["x"] - mean_x) for row in rows) / denominator
    vy = sum((row["frame"] - mean_t) * (row["y"] - mean_y) for row in rows) / denominator
    return (mean_t, mean_x, mean_y, vx, vy)


def project(fit, frame):
    mean_t, mean_x, mean_y, vx, vy = fit
    return mean_x + vx * (frame - mean_t), mean_y + vy * (frame - mean_t)


def _mean_size(rows):
    if not rows:
        return (0.0, 0.0)
    widths, heights = [], []
    for row in rows:
        x1, y1, x2, y2 = _row_box(row)
        widths.append(max(0.0, x2 - x1))
        heights.append(max(0.0, y2 - y1))
    return (sum(widths) / len(widths), sum(heights) / len(heights))


def track_profiles(rows, *, projection_frames=20, kinds=("original",)):
    """Resume cada ID y conserva las filas para comparar sin volver a recorrer el CSV."""
    grouped = {}
    for row in rows:
        if row.get("kind", "original") not in kinds:
            continue
        grouped.setdefault(int(row["track_id"]), []).append(row)
    profiles = {}
    for track_id, track_rows in grouped.items():
        track_rows.sort(key=lambda row: row["frame"])
        gaps = []
        for index in range(1, len(track_rows)):
            difference = track_rows[index]["frame"] - track_rows[index - 1]["frame"]
            if difference > 1:
                gaps.append({
                    "index": index, "from_frame": track_rows[index - 1]["frame"],
                    "to_frame": track_rows[index]["frame"], "frames": difference - 1,
                    "before": track_rows[index - 1], "after": track_rows[index],
                })
        last = track_rows[-1]
        first = track_rows[0]
        cls_name = last.get("class") or first.get("class") or ""
        profiles[track_id] = {
            "track_id": track_id, "rows": track_rows, "observations": len(track_rows),
            "first_frame": first["frame"], "last_frame": last["frame"],
            "first_row": first, "last_row": last,
            "class": cls_name, "group": class_group(cls_name) or "",
            "gaps": gaps,
            "start_fit": _fit(track_rows[:projection_frames]),
            "end_fit": _fit(track_rows[-projection_frames:]),
            "size_start": _mean_size(track_rows[:projection_frames]),
            "size_end": _mean_size(track_rows[-projection_frames:]),
        }
    return profiles


def _overlap_metrics(ended_rows, candidate_rows):
    i = j = 0
    distances, ious = [], []
    while i < len(ended_rows) and j < len(candidate_rows):
        a, b = ended_rows[i], candidate_rows[j]
        if a["frame"] < b["frame"]:
            i += 1
        elif b["frame"] < a["frame"]:
            j += 1
        else:
            distances.append(math.hypot(a["x"] - b["x"], a["y"] - b["y"]))
            ious.append(bbox_iou(_row_box(a), _row_box(b)))
            i += 1
            j += 1
    if not distances:
        return {"frames": 0, "position_error_px": None, "iou": None}
    return {
        "frames": len(distances), "position_error_px": round(median(distances), 2),
        "iou": round(sum(ious) / len(ious), 3),
    }


def lane_for_point(config, x, y):
    """Carril de la zona que contiene el punto, si el perfil lo declara."""
    roles = (config or {}).get("zone_roles") or {}
    zones = (config or {}).get("zones") or {}
    point = (float(x), float(y))
    for name, spec in roles.items():
        points = zones.get(name)
        lane = (spec or {}).get("lane") or ""
        if not lane or not points or len(points) < 3:
            continue
        polygon = np.array(points, dtype=np.float32)
        if cv2.pointPolygonTest(polygon, point, False) >= 0:
            return lane
    return None


def exit_zone_distance(config, x, y):
    """Distancia al polígono de salida más cercano y su nombre."""
    roles = (config or {}).get("zone_roles") or {}
    zones = (config or {}).get("zones") or {}
    exits = [name for name, spec in roles.items()
             if (spec or {}).get("role") == "exit" and name in zones and len(zones[name]) >= 3]
    if not exits:
        exits = [name for name, points in zones.items() if len(points) >= 3]
    if not exits:
        return None, None
    point = Point(float(x), float(y))
    distances = {}
    for name in exits:
        polygon = Polygon(zones[name])
        if not polygon.is_valid:
            polygon = polygon.buffer(0)
        distances[name] = polygon.distance(point)
    nearest = min(distances, key=distances.get)
    return nearest, float(distances[nearest])


def _projection_scene_warnings(predicted, config, frame_size):
    """Avisa cuando la proyección cae fuera de la imagen, la ROI o en una exclusión.

    Una proyección fuera de escena no invalida al candidato por sí misma, pero
    vuelve la extrapolación indigna de confianza: la distancia proyectada ya no
    acredita continuidad y el caso debe derivarse a revisión.
    """
    px, py = predicted
    if frame_size:
        width, height = frame_size
        if not (0 <= px < width and 0 <= py < height):
            return ["proyeccion_fuera_de_escena"]
    roi = ((config or {}).get("settings") or {}).get("inference_roi")
    if roi and len(roi) == 4:
        x1, y1, x2, y2 = (float(value) for value in roi)
        if not (x1 <= px <= x2 and y1 <= py <= y2):
            return ["proyeccion_fuera_de_escena"]
    for points in ((config or {}).get("exclusion_zones") or {}).values():
        if not points or len(points) < 3:
            continue
        polygon = np.array(points, dtype=np.float32)
        if cv2.pointPolygonTest(polygon, (float(px), float(py)), False) >= 0:
            return ["proyeccion_fuera_de_escena"]
    return []


def evaluate_candidate(ended, candidate, settings, config=None, frame_provider=None,
                       counted_tracks=None, global_exits=None, global_entries=None,
                       frame_size=None):
    """Compara un fragmento que termina con un candidato que empieza cerca."""
    reasons, warnings = [], []
    counted_tracks = counted_tracks or set()
    global_exits = global_exits or set()
    global_entries = global_entries or set()
    if candidate["track_id"] == ended["track_id"]:
        reasons.append("mismo_id")
    if ended["group"] != candidate["group"]:
        reasons.append("grupo_incompatible")
    if candidate["observations"] < settings["min_candidate_observations"]:
        reasons.append("pocas_observaciones")
    if candidate["track_id"] in counted_tracks or candidate["track_id"] in global_exits:
        reasons.append("destino_ya_contado")
    if candidate["track_id"] in global_entries and candidate["track_id"] not in counted_tracks:
        reasons.append("entrada_independiente")
    target_frame = candidate["first_frame"]
    predicted = project(ended["end_fit"], target_frame)
    first = candidate["first_row"]
    distance = math.hypot(predicted[0] - first["x"], predicted[1] - first["y"])
    if distance > settings["max_projection_error_px"]:
        reasons.append("distancia_proyectada")
    warnings.extend(_projection_scene_warnings(predicted, config, frame_size))
    va, vb = ended["end_fit"][3:5], candidate["start_fit"][3:5]
    speed_a, speed_b = math.hypot(*va), math.hypot(*vb)
    min_speed = settings["min_speed_px_per_frame"]
    angle = None
    speed_ratio = None
    if speed_a >= min_speed and speed_b >= min_speed:
        cosine = max(-1.0, min(1.0, (va[0] * vb[0] + va[1] * vb[1]) / (speed_a * speed_b)))
        angle = math.degrees(math.acos(cosine))
        speed_ratio = max(speed_a, speed_b) / min(speed_a, speed_b)
        if angle > settings["max_direction_degrees"]:
            reasons.append("direccion_incompatible")
        if speed_ratio > settings["max_speed_ratio"]:
            reasons.append("velocidad_incompatible")
    stationary = speed_a < min_speed and speed_b < min_speed
    if stationary:
        warnings.append("sin_movimiento")
    size_a, size_b = ended["size_end"], candidate["size_start"]
    ratios = [max(size_a[i], size_b[i]) / max(1.0, min(size_a[i], size_b[i])) for i in (0, 1)]
    size_ratio = max(ratios)
    if size_ratio > settings["max_size_ratio"]:
        reasons.append("tamano_incompatible")
    overlap = _overlap_metrics(ended["rows"], candidate["rows"])
    if overlap["frames"]:
        if (overlap["iou"] < settings["min_overlap_iou"]
                or overlap["position_error_px"] > settings["max_overlap_error_px"]):
            reasons.append("trayectorias_simultaneas_incompatibles")
    lane_end = lane_for_point(config, ended["last_row"]["x"], ended["last_row"]["y"])
    lane_start = lane_for_point(config, first["x"], first["y"])
    lane_change = bool(lane_end and lane_start and lane_end != lane_start)
    if lane_change:
        warnings.append("cambio_de_carril")
    evidence = {
        "projected_x": round(predicted[0], 2), "projected_y": round(predicted[1], 2),
        "projection_error_px": round(distance, 2),
        "speed_ended": round(speed_a, 3), "speed_candidate": round(speed_b, 3),
        "speed_ratio": round(speed_ratio, 2) if speed_ratio is not None else None,
        "direction_degrees": round(angle, 1) if angle is not None else None,
        "size_ended": [round(size_a[0], 2), round(size_a[1], 2)],
        "size_candidate": [round(size_b[0], 2), round(size_b[1], 2)],
        "size_ratio": round(size_ratio, 2),
        "overlap": overlap,
        "lane_ended": lane_end, "lane_candidate": lane_start, "lane_change": lane_change,
        "stationary": stationary,
    }
    if frame_provider is not None:
        if ended["last_frame"] <= candidate["first_frame"]:
            flow = optical_flow_signal(frame_provider, ended["last_frame"], ended["last_row"],
                                       candidate["first_frame"], first, settings)
            appearance = appearance_signal(frame_provider, ended["last_frame"], ended["last_row"],
                                           candidate["first_frame"], first)
        else:
            flow = optical_flow_signal(frame_provider, candidate["first_frame"], first,
                                       ended["last_frame"], ended["last_row"], settings)
            appearance = appearance_signal(frame_provider, candidate["first_frame"], first,
                                           ended["last_frame"], ended["last_row"])
        evidence["flow"] = flow
        evidence["appearance"] = appearance
        if flow:
            if flow.get("status") == "frame_error":
                warnings.append("flujo_degradado")
            elif flow.get("texture_points", 0) < settings["min_texture_points"]:
                warnings.append("flujo_sin_textura")
            elif flow.get("error_px") is not None and flow["error_px"] > settings["flow_warning_px"]:
                warnings.append("desacuerdo_flujo")
    return {
        "track_id": candidate["track_id"], "class": candidate["class"], "group": candidate["group"],
        "first_frame": candidate["first_frame"], "observations": candidate["observations"],
        "rejected": bool(reasons), "reasons": reasons, "warnings": warnings,
        "evidence": evidence,
    }


def evaluate_gap(profile, gap, settings, frame_provider=None, track_log_events=None):
    """Analiza un hueco interno del mismo ID y distingue continuidad de cambio."""
    before, after = gap["before"], gap["after"]
    rows_before = profile["rows"][:gap["index"]]
    fit = _fit(rows_before[-settings["projection_frames"]:])
    predicted = project(fit, after["frame"])
    error = math.hypot(predicted[0] - after["x"], predicted[1] - after["y"])
    size_a = _mean_size(rows_before[-min(5, len(rows_before)):])
    size_b = _mean_size(profile["rows"][gap["index"]:gap["index"] + 5])
    ratios = [max(size_a[i], size_b[i]) / max(1.0, min(size_a[i], size_b[i])) for i in (0, 1)]
    size_ratio = max(ratios)
    log_events = track_log_events or []
    class_changed = any(event.get("event") == "class_changed"
                        and int(event.get("frame", -1)) == int(after["frame"])
                        for event in log_events)
    observed_again = any(event.get("event") == "observed_again"
                         and int(event.get("frame", -1)) == int(after["frame"])
                         for event in log_events)
    reasons, warnings = [], []
    if class_changed:
        reasons.append("cambio_de_clase")
    if error > settings["max_projection_error_px"]:
        reasons.append("salto_sobre_proyeccion")
    if size_ratio > settings["max_size_ratio"]:
        reasons.append("tamano_incompatible")
    flow = optical_flow_signal(frame_provider, before["frame"], before, after["frame"], after, settings)
    if flow and flow.get("texture_points", 0) >= settings["min_texture_points"]:
        if flow.get("error_px") is not None and flow["error_px"] > settings["flow_warning_px"]:
            warnings.append("desacuerdo_flujo")
    elif flow:
        warnings.append("flujo_sin_textura")
    cause = "vehicle_change_same_id" if reasons else "same_id_gap"
    if not reasons and not warnings and not observed_again and error > 0:
        cause = "same_id_gap"
    if not rows_before or len(profile["rows"]) < 2:
        cause, warnings = "unknown", warnings + ["evidencia_insuficiente"]
    return {
        "track_id": profile["track_id"], "from_frame": before["frame"],
        "to_frame": after["frame"], "gap_frames": gap["frames"],
        "predicted_x": round(predicted[0], 2), "predicted_y": round(predicted[1], 2),
        "projection_error_px": round(error, 2), "size_ratio": round(size_ratio, 2),
        "cause": cause, "reasons": reasons, "warnings": warnings,
        "warning": bool(reasons or warnings), "flow": flow,
        "log_observed_again": observed_again, "log_class_changed": class_changed,
    }
