"""Análisis de cobertura y comparación de perfiles por acceso.

Las funciones son deliberadamente de datos: no infieren, no completan huecos y no
modifican el aforo. Sirven para calibrar geometría sobre las mismas observaciones.
"""

from __future__ import annotations

from collections import defaultdict

import cv2

from carcounter.coverage_analysis import coverage_incidents, counted_exit_incidents
from carcounter.journey_render import journey_color
from carcounter.journey_replay import (
    compare_sample_events, infer_frame_offset, replay_counter, sample_events,
    sample_track_mapping,
)

__all__ = [
    "access_plan", "compare_access_profiles", "comparison_validity", "coverage_incidents",
    "counted_exit_incidents", "draw_calibration_overlay", "inference_differences",
    "tracker_differences",
]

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
    """Cambios que exigirían repetir la inferencia: las observaciones serían otras."""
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


def tracker_differences(before, after):
    """Cambios que exigirían repetir el tracker: los IDs serían otros con las mismas cajas.

    Las observaciones guardan IDs producidos por el tracker de la corrida; una
    comparación con otro tracker solo aísla geometría, no valida el perfil.
    """
    changed = []
    before_tracker = before.get("tracker") or {}
    after_tracker = after.get("tracker") or {}
    for key in sorted(set(before_tracker) | set(after_tracker)):
        if _jsonable(before_tracker.get(key)) != _jsonable(after_tracker.get(key)):
            changed.append(f"tracker.{key}")
    for key in ("tracker_type", "tracker_parameters"):
        if _jsonable(before.get(key)) != _jsonable(after.get(key)):
            changed.append(key)
    return changed


def comparison_validity(before, after, *, manifest=None):
    """Clasifica qué invalida la comparación: inferencia, tracker o manifiesto de corrida.

    ``manifest`` es el config_snapshot (o perfil) de la corrida que produjo las
    observaciones. Un perfil cuya inferencia o tracker no coinciden con la
    corrida grabada no queda validado por la comparación, aunque la geometría
    sí sea comparable sobre las mismas filas.
    """
    requires_inference = inference_differences(before, after)
    requires_tracker = tracker_differences(before, after)
    manifest_mismatches = []
    if manifest:
        for label, profile in (("antes", before), ("despues", after)):
            for key in inference_differences(manifest, profile):
                manifest_mismatches.append(f"{label}:{key}")
            for key in tracker_differences(manifest, profile):
                manifest_mismatches.append(f"{label}:{key}")
    valid = not requires_inference and not requires_tracker and not manifest_mismatches
    return {
        "requires_inference": requires_inference,
        "requires_tracker": requires_tracker,
        "manifest_mismatches": sorted(set(manifest_mismatches)),
        "valid": valid,
    }


def compare_access_profiles(before, after, rows, *, frame_size, frame_offset=None,
                            correspondences=None, manifest=None):
    """Compara eventos antes/después por recorrido usando exactamente las mismas filas."""
    frame_offset = infer_frame_offset(rows) if frame_offset is None else frame_offset
    mapping = sample_track_mapping(rows, correspondences)
    before_counter = replay_counter(before, rows, frame_size=frame_size, frame_offset=frame_offset)
    after_counter = replay_counter(after, rows, frame_size=frame_size, frame_offset=frame_offset)
    before_events = sample_events(before_counter, mapping)
    after_events = sample_events(after_counter, mapping)
    report = compare_sample_events(
        after_events, before_events, mapping, reference_numbers=set(mapping.values()))
    validity = comparison_validity(before, after, manifest=manifest)
    invalidated_by = validity["requires_inference"] + validity["requires_tracker"]
    report.update({
        "events_before": len(before_events), "events_after": len(after_events),
        "invalidated_by": invalidated_by, "valid": validity["valid"],
        "validity": validity,
    })
    return report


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
