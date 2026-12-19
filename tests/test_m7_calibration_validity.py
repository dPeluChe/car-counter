"""Regresiones de M7: validez de calibración por niveles, manifiesto y falsas salidas."""

import numpy as np

from carcounter.access_calibration import (
    compare_access_profiles, comparison_validity, tracker_differences,
)
from carcounter.coverage_analysis import coverage_incidents


def profile(**overrides):
    base = {
        "counting_mode": "zones",
        "zones": {
            "west_in": [[0, 0], [10, 0], [10, 20], [0, 20]],
            "east_out": [[40, 0], [60, 0], [60, 20], [40, 20]],
        },
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste"},
            "east_out": {"role": "exit", "access": "Este", "direction": "hacia_este"},
        },
        "directions": {"hacia_este": [[0, 0], [10, 0]]},
        "lines": [], "exclusion_zones": {},
        "settings": {"min_area": 10, "max_area": 5000, "conf_threshold": 0.25, "imgsz": 640,
                     "min_origin_frames": 2, "min_dest_frames": 2},
        "sahi": {"slice_width": 512, "slice_height": 512, "overlap_ratio": 0.2, "nms_threshold": 0.3},
        "tracker": {"max_age": 30, "min_hits": 3, "iou_threshold": 0.3, "match_thresh": 0.8},
        "video_path": "video.mp4", "model_path": "model.pt",
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **value}
        else:
            base[key] = value
    return base


def rows_for_journey(xs, number=1, track_id=10):
    rows = []
    for frame, x in enumerate(xs, 1):
        rows.append({
            "frame": frame, "source_frame": frame, "track_id": track_id, "journey_number": number,
            "kind": "original", "x": x, "y": 10, "bbox": (x - 2, 8, x + 2, 12), "class": "car",
        })
    return rows


def test_m7_tracker_change_is_invalidation_requiring_tracker():
    # Reproducción del review: cambiar solo tracker.match_thresh no invalidaba nada.
    before = profile()
    after = profile(tracker={"match_thresh": 0.01})
    rows = rows_for_journey([5, 5, 20, 45, 50, 55])
    report = compare_access_profiles(before, after, rows, frame_size=(100, 30))
    assert report["valid"] is False
    assert any("match_thresh" in item for item in report["invalidated_by"])
    assert report["validity"]["requires_tracker"] == ["tracker.match_thresh"]
    assert report["validity"]["requires_inference"] == []


def test_m7_levels_distinguish_inference_tracker_and_counting():
    before = profile()
    inference_changed = profile(video_path="otro.mp4")
    validity = comparison_validity(before, inference_changed)
    assert validity["requires_inference"] == ["video_path"]
    assert validity["requires_tracker"] == []
    assert validity["valid"] is False
    zones_changed = profile()
    zones_changed["zones"]["east_out"] = [[42, 0], [62, 0], [62, 20], [42, 20]]
    validity = comparison_validity(before, zones_changed)
    assert validity["valid"] is True  # solo geometría: comparable en las mismas filas


def test_m7_manifest_mismatch_is_reported():
    recording = profile()
    before = profile()
    after = profile(tracker={"max_age": 15})
    validity = comparison_validity(before, after, manifest=recording)
    assert "despues:tracker.max_age" in validity["manifest_mismatches"]
    assert validity["valid"] is False
    same = comparison_validity(before, profile(), manifest=recording)
    assert same["valid"] is True
    assert same["manifest_mismatches"] == []


def _counted_journey(exit_frame):
    return {1: {
        "journey_number": 1, "track_id": 10, "status": "exit_counted",
        "end_reason": "exit_registered", "exit_destination": "Este", "exit_frame": exit_frame,
        "admission_frame": 1, "last_observation_frame": exit_frame,
    }}


def test_m7_counted_exit_with_reverse_direction_is_investigated():
    # Sale en el cuadro 7 pero dentro de la zona se movió hacia el oeste: conteo sospechoso.
    rows = rows_for_journey([5, 5, 20, 60, 55, 50, 45])
    incidents = coverage_incidents(rows, _counted_journey(7), profile())
    counted = [item for item in incidents if item.get("counted_exit")]
    assert len(counted) == 1
    assert counted[0]["reason"] == "counted_reverse_direction"
    assert counted[0]["exit_frame"] == 7


def test_m7_counted_exit_without_enough_displacement_is_unverified():
    # Pasos de 1 px: la permanencia se cumple sin saber el sentido (lo que A5 ahora evita).
    rows = rows_for_journey([5, 5, 20, 41, 42, 43])
    incidents = coverage_incidents(rows, _counted_journey(6), profile())
    counted = [item for item in incidents if item.get("counted_exit")]
    assert len(counted) == 1
    assert counted[0]["reason"] == "counted_unverified_direction"


def test_m7_clean_counted_exit_produces_no_incident():
    rows = rows_for_journey([5, 5, 20, 45, 50, 55, 58])
    incidents = coverage_incidents(rows, _counted_journey(7), profile())
    assert not [item for item in incidents if item.get("counted_exit")]


def test_m7_exit_without_calibrated_vector_is_not_flagged():
    config = profile()
    config["zone_roles"]["east_out"] = {"role": "exit", "access": "Este"}
    rows = rows_for_journey([5, 5, 20, 45, 44, 43])
    incidents = coverage_incidents(rows, _counted_journey(6), config)
    assert not [item for item in incidents if item.get("counted_exit")]
