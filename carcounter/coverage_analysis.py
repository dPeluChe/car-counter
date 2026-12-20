"""Incidencias de cobertura por acceso: incompletos y salidas contadas sospechosas.

Funciones de datos sobre las mismas observaciones: no infieren ni modifican el
aforo. Las usa el configurador y ``scripts/analyze_access_coverage.py``.
"""

from __future__ import annotations

import math
from collections import defaultdict

from shapely import make_valid
from shapely.geometry import Point, Polygon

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


def counted_exit_incidents(rows, journeys, config, *, direction_window=20):
    """Investiga salidas ya contadas: sentido contrario o dirección nunca verificada.

    Una salida contada no se audita sola. Si el movimiento dentro de la zona fue
    contrario al vector calibrado, o la permanencia se cumplió antes de reunir
    desplazamiento suficiente para saber el sentido, el conteo es sospechoso y
    debe investigarse en vez de darse por correcto.
    """
    exit_shapes = _exit_geometries(config)
    if not exit_shapes:
        return []
    settings = config.get("settings") or {}
    min_dest = int(settings.get("min_dest_frames") or 3)
    rows_by_number = defaultdict(list)
    for row in rows:
        if row.get("kind", "original") == "original" and row.get("journey_number") not in (None, ""):
            rows_by_number[int(row["journey_number"])].append(row)
    incidents = []
    for number, journey in sorted(journeys.items()):
        exit_frame = journey.get("exit_frame")
        if exit_frame in (None, "") and journey.get("end_reason") != "exit_registered":
            continue
        if exit_frame in (None, ""):
            continue
        exit_frame = int(exit_frame)
        positions = _positions(rows_by_number.get(int(number), []), int(number), journey)
        at_exit = [position for position in positions if int(position["frame"]) <= exit_frame]
        if not at_exit:
            continue
        last = at_exit[-1]
        point = Point(float(last["x"]), float(last["y"]))
        containing = next((name for name, shape in exit_shapes.items() if shape.covers(point)), None)
        nearest = containing or min(exit_shapes, key=lambda name: exit_shapes[name].distance(point))
        reverse, reference, projection = _reverse_direction(at_exit, config, nearest, direction_window)
        zone_points = (config.get("zones") or {}).get(nearest)
        movement = 0.0
        zone_frames = 0
        if zone_points and len(zone_points) >= 3:
            shape = _polygon(zone_points)
            inside = [shape.covers(Point(float(row["x"]), float(row["y"]))) for row in at_exit]
            if any(inside):
                end = len(inside) - 1 - inside[::-1].index(True)
                start = end
                while start > 0 and inside[start - 1] and at_exit[start - 1]["frame"] == at_exit[start]["frame"] - 1:
                    start -= 1
                segment = at_exit[start:end + 1]
                zone_frames = len(segment)
                if len(segment) >= 2:
                    dx = segment[-1]["x"] - segment[0]["x"]
                    dy = segment[-1]["y"] - segment[0]["y"]
                    movement = float(math.hypot(dx, dy))
        causes = []
        if reverse:
            causes.append("counted_reverse_direction")
        elif reference and (config.get("directions") or {}).get(reference) and movement < 5:
            causes.append("counted_unverified_direction")
        if not causes:
            continue
        incidents.append({
            "journey_number": int(number), "track_id": journey.get("track_id"),
            "frame": int(last["frame"]), "source_frame": last.get("source_frame"),
            "x": last["x"], "y": last["y"],
            "last_frame": int(last["frame"]), "last_source_frame": last.get("source_frame"),
            "last_x": last["x"], "last_y": last["y"],
            "reason": causes[0], "causes": causes, "end_reason": journey.get("end_reason"),
            "zone": nearest, "nearest_exit": nearest,
            "distance_to_exit_px": 0.0, "exit_frames": zone_frames,
            "min_dest_frames": min_dest, "direction_zone": nearest,
            "direction_reference": reference,
            "direction_projection": round(float(projection), 3),
            "counted_exit": True, "exit_frame": exit_frame,
            "exit_zone_movement_px": round(movement, 2),
        })
    return incidents


def coverage_incidents(rows, journeys, config, *, lane_margin_px=30, direction_window=20):
    """Clasifica últimos puntos sin salida y revisa salidas contadas sospechosas."""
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
    incidents.extend(counted_exit_incidents(rows, journeys, config,
                                            direction_window=direction_window))
    return incidents


