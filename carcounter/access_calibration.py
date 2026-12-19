"""Análisis de cobertura y comparación de perfiles por acceso.

Las funciones son deliberadamente de datos: no infieren, no completan huecos y no
modifican el aforo. Sirven para calibrar geometría sobre las mismas observaciones.
"""

from __future__ import annotations

import math
from collections import defaultdict

import cv2
from shapely import make_valid
from shapely.geometry import Point, Polygon

from carcounter.journey_render import journey_color
from carcounter.journey_replay import (
    compare_sample_events, infer_frame_offset, replay_counter, sample_events,
    sample_track_mapping,
)

INFERENCE_SETTING_KEYS = (
    "inference_roi", "imgsz", "conf_threshold", "conf_per_class", "min_area", "max_area",
    "sample_constraints", "cross_class_nms_iou",
)


def access_plan(zone_roles):
    """Agrupa entradas, salidas, tránsito, carriles y sentidos por acceso."""
    plan = defaultdict(lambda: {"entries": [], "exits": [], "transit": [], "lanes": [], "directions": []})
    for zone, spec in sorted((zone_roles or {}).items()):
        access = (spec.get("access") or "").strip()
        role = spec.get("role")
        lane = (spec.get("lane") or "").strip()
        direction = (spec.get("direction") or "").strip()
        if role == "entry":
            plan[access]["entries"].append(zone)
        elif role == "exit":
            plan[access]["exits"].append(zone)
        elif role == "transit":
            plan[access]["transit"].append(zone)
        if lane and lane not in plan[access]["lanes"]:
            plan[access]["lanes"].append(lane)
        if direction and direction not in plan[access]["directions"]:
            plan[access]["directions"].append(direction)
    return dict(plan)


def _jsonable(value):
    if isinstance(value, dict):
        return {str(key): _jsonable(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def inference_differences(before, after):
    """Partes que invalidan una comparación sobre observaciones ya filtradas."""
    changed = []
    for key in ("video_path", "model_path", "counting_mode"):
        if _jsonable(before.get(key)) != _jsonable(after.get(key)):
            changed.append(key)
    before_settings = before.get("settings") or {}
    after_settings = after.get("settings") or {}
    for key in INFERENCE_SETTING_KEYS:
        if _jsonable(before_settings.get(key)) != _jsonable(after_settings.get(key)):
            changed.append(f"settings.{key}")
    for key in ("sahi", "exclusion_zones"):
        if _jsonable(before.get(key) or {}) != _jsonable(after.get(key) or {}):
            changed.append(key)
    return changed


def compare_access_profiles(before, after, rows, *, frame_size, frame_offset=None, correspondences=None):
    """Compara eventos antes/después por recorrido usando exactamente las mismas filas."""
    frame_offset = infer_frame_offset(rows) if frame_offset is None else frame_offset
    mapping = sample_track_mapping(rows, correspondences)
    before_counter = replay_counter(before, rows, frame_size=frame_size, frame_offset=frame_offset)
    after_counter = replay_counter(after, rows, frame_size=frame_size, frame_offset=frame_offset)
    before_events = sample_events(before_counter, mapping)
    after_events = sample_events(after_counter, mapping)
    report = compare_sample_events(
        after_events, before_events, mapping, reference_numbers=set(mapping.values()))
    invalidated_by = inference_differences(before, after)
    report.update({
        "events_before": len(before_events), "events_after": len(after_events),
        "invalidated_by": invalidated_by, "valid": not invalidated_by,
    })
    return report


def _polygon(points):
    shape = Polygon(points)
    return shape if shape.is_valid else make_valid(shape)


def _exit_geometries(config):
    zones = config.get("zones") or {}
    roles = config.get("zone_roles") or {}
    if roles:
        names = [name for name, spec in roles.items()
                 if spec.get("role") == "exit" and name in zones]
    else:
        names = list(zones)
    return {name: _polygon(zones[name]) for name in names if len(zones[name]) >= 3}


def _positions(rows, number, journey):
    admission = int(journey.get("admission_frame") or 1)
    end = journey.get("analysis_end_frame")
    end = int(end) if end not in (None, "") else None
    positions = []
    for row in rows:
        if row.get("kind", "original") != "original" or row.get("journey_number") != number:
            continue
        frame = int(row["frame"])
        if frame < admission or (end is not None and frame > end):
            continue
        positions.append({"frame": frame, "source_frame": row.get("source_frame"),
                           "x": int(row["x"]), "y": int(row["y"])})
    return sorted(positions, key=lambda row: row["frame"])


def _longest_exit_run(positions, exit_shapes):
    runs = []
    current = None
    for row in positions:
        point = Point(float(row["x"]), float(row["y"]))
        zone = next((name for name, shape in exit_shapes.items() if shape.covers(point)), None)
        if zone and current and zone == current["zone"] and row["frame"] == current["end_frame"] + 1:
            current["frames"] += 1
            current["end_frame"] = row["frame"]
            current["end_x"], current["end_y"] = row["x"], row["y"]
            current["end_source_frame"] = row.get("source_frame")
        elif zone:
            current = {
                "zone": zone, "frames": 1, "start_frame": row["frame"], "end_frame": row["frame"],
                "end_x": row["x"], "end_y": row["y"], "end_source_frame": row.get("source_frame"),
            }
            runs.append(current)
        else:
            current = None
    return max(runs, key=lambda run: run["frames"], default={"frames": 0})


def _expected_direction(config, zone):
    spec = (config.get("zone_roles") or {}).get(zone) or {}
    reference = spec.get("direction")
    points = (config.get("directions") or {}).get(reference)
    if isinstance(points, (list, tuple)) and len(points) >= 2:
        try:
            return (float(points[1][0]) - float(points[0][0]),
                    float(points[1][1]) - float(points[0][1])), reference
        except (TypeError, ValueError, IndexError):
            pass
    return None, reference


def _reverse_direction(positions, config, zone, window):
    vector, reference = _expected_direction(config, zone)
    if vector is None or len(positions) < 2:
        return False, reference, 0.0
    vx, vy = vector
    expected_norm = math.hypot(vx, vy)
    if expected_norm <= 0:
        return False, reference, 0.0
    segment = []
    zone_points = (config.get("zones") or {}).get(zone)
    if zone_points and len(zone_points) >= 3:
        shape = _polygon(zone_points)
        inside = [shape.covers(Point(float(row["x"]), float(row["y"]))) for row in positions]
        if any(inside):
            end = len(inside) - 1 - inside[::-1].index(True)
            start = end
            while start > 0 and inside[start - 1] and positions[start - 1]["frame"] == positions[start]["frame"] - 1:
                start -= 1
            segment = positions[start:end + 1]
    if len(segment) < 2:
        return False, reference, 0.0
    segment = segment[-max(2, int(window)):]
    dx = segment[-1]["x"] - segment[0]["x"]
    dy = segment[-1]["y"] - segment[0]["y"]
    movement_norm = math.hypot(dx, dy)
    if movement_norm < 5:
        return False, reference, 0.0
    projection = (dx * vx + dy * vy) / (movement_norm * expected_norm)
    return projection < -0.25, reference, projection


def coverage_incidents(rows, journeys, config, *, lane_margin_px=30, direction_window=20):
    """Clasifica últimos puntos sin salida con causa, cuadro y distancia de cobertura."""
    exit_shapes = _exit_geometries(config)
    if not exit_shapes:
        return []
    all_shapes = {name: _polygon(points) for name, points in (config.get("zones") or {}).items()
                  if len(points) >= 3}
    settings = config.get("settings") or {}
    min_dest = int(settings.get("min_dest_frames") or 3)
    rows_by_number = defaultdict(list)
    for row in rows:
        if row.get("kind", "original") == "original" and row.get("journey_number") not in (None, ""):
            rows_by_number[int(row["journey_number"])].append(row)
    incidents = []
    for number, journey in sorted(journeys.items()):
        if journey.get("exit_frame") not in (None, "") or journey.get("end_reason") == "exit_registered":
            continue
        positions = _positions(rows_by_number.get(int(number), []), int(number), journey)
        if not positions:
            continue
        last = positions[-1]
        point = Point(float(last["x"]), float(last["y"]))
        distances = {name: shape.distance(point) for name, shape in exit_shapes.items()}
        nearest = min(distances, key=distances.get)
        distance = float(distances[nearest])
        containing_zone = next((name for name, shape in all_shapes.items() if shape.covers(point)), None)
        longest = _longest_exit_run(positions, exit_shapes)
        reverse, direction_ref, projection = _reverse_direction(
            positions, config, nearest, direction_window)
        causes = []
        if reverse:
            causes.append("reverse_direction")
        if 0 < longest.get("frames", 0) < min_dest or distance == 0.0:
            if "premature_exit" not in causes:
                causes.append("premature_exit")
        if not causes and journey.get("end_reason") != "video_end":
            if containing_zone and containing_zone != nearest:
                causes.append("interrupted_in_transit")
            else:
                causes.append("omitted_lane" if distance <= lane_margin_px else "outside_coverage")
        if not causes:
            continue
        inspect = last
        if "premature_exit" in causes and longest.get("frames"):
            inspect = {"frame": longest["end_frame"], "source_frame": longest.get("end_source_frame"),
                       "x": longest["end_x"], "y": longest["end_y"]}
        incidents.append({
            "journey_number": int(number), "track_id": journey.get("track_id"),
            "frame": inspect["frame"], "source_frame": inspect.get("source_frame"),
            "x": inspect["x"], "y": inspect["y"],
            "last_frame": last["frame"], "last_source_frame": last.get("source_frame"),
            "last_x": last["x"], "last_y": last["y"],
            "reason": causes[0], "causes": causes, "end_reason": journey.get("end_reason"),
            "zone": longest.get("zone") or containing_zone or nearest, "nearest_exit": nearest,
            "distance_to_exit_px": round(distance, 2), "exit_frames": longest.get("frames", 0),
            "min_dest_frames": min_dest, "direction_zone": nearest,
            "direction_reference": direction_ref, "direction_projection": round(projection, 3),
        })
    return incidents


def draw_calibration_overlay(frame, rows, incidents, *, current_frame, window=90,
                             use_source_frames=False):
    """Dibuja trayectorias recientes y X de incidencias sobre un frame RGB."""
    def display_frame(row):
        return int(row.get("source_frame") or row["frame"]) if use_source_frames else int(row["frame"])

    first_frame = max(1, int(current_frame) - int(window) + 1)
    grouped = defaultdict(list)
    for row in rows:
        number = row.get("journey_number")
        if number in (None, "") or row.get("kind", "original") != "original":
            continue
        frame_number = display_frame(row)
        if first_frame <= frame_number <= current_frame:
            grouped[(int(number), int(row.get("track_id") or 0))].append(row)

    trails = 0
    for (number, _track_id), points in sorted(grouped.items()):
        color = journey_color(number)[::-1]
        points = sorted(points, key=lambda row: row["frame"])
        trails += 1
        for previous, current in zip(points, points[1:]):
            if current["frame"] != previous["frame"] + 1:
                continue
            cv2.line(frame, (int(previous["x"]), int(previous["y"])),
                     (int(current["x"]), int(current["y"])), color, 2, cv2.LINE_AA)
        if points and display_frame(points[-1]) == int(current_frame):
            cv2.circle(frame, (int(points[-1]["x"]), int(points[-1]["y"])), 4, color, -1, cv2.LINE_AA)

    drawn_incidents = 0
    for incident in incidents:
        incident_frame = int(incident.get("source_frame") or incident["frame"]) if use_source_frames else int(incident["frame"])
        if not first_frame <= incident_frame <= current_frame:
            continue
        x, y = int(incident["x"]), int(incident["y"])
        cv2.line(frame, (x - 7, y - 7), (x + 7, y + 7), (240, 40, 40), 2, cv2.LINE_AA)
        cv2.line(frame, (x - 7, y + 7), (x + 7, y - 7), (240, 40, 40), 2, cv2.LINE_AA)
        cv2.putText(frame, f"#{incident['journey_number']} {incident['reason']}", (x + 9, max(12, y - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (240, 40, 40), 1, cv2.LINE_AA)
        drawn_incidents += 1
    return {"trails": trails, "incidents": drawn_incidents}
