"""Comparación de una corrida automática contra la muestra fija del acceso."""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import median

import numpy as np
from scipy.optimize import linear_sum_assignment

LARGE_COST = 1_000_000.0


def _original_rows(rows):
    return [row for row in rows if row.get("kind", "original") == "original"]


def reference_access_positions(reference_rows, correspondences):
    """Posición observada de cada ID de referencia en su cuadro de acceso."""
    index = {
        (row["track_id"], row["frame"]): row
        for row in _original_rows(reference_rows)
    }
    positioned = []
    missing = []
    for entry in correspondences:
        row = index.get((entry["track_id"], entry["access_frame"]))
        if row is None:
            missing.append(entry["number"])
            continue
        positioned.append({**entry, "x": row["x"], "y": row["y"]})
    if missing:
        raise ValueError(f"No hay posición de referencia en el cuadro de acceso para: {missing}")
    return positioned


def candidate_journeys(candidate_rows):
    """track_id -> journey_number leído del CSV automático; valida que sea único."""
    mapping = {}
    for row in candidate_rows:
        number = row.get("journey_number")
        if number is None:
            continue
        previous = mapping.setdefault(row["track_id"], number)
        if previous != number:
            raise ValueError(f"El ID candidato {row['track_id']} tiene dos números de recorrido")
    return mapping


def candidate_admission_frames(candidate_rows):
    """Primer cuadro numerado por track; en la exportación es la admisión."""
    frames = {}
    for row in candidate_rows:
        if row.get("journey_number") is None:
            continue
        current = frames.get(row["track_id"])
        if current is None or row["frame"] < current:
            frames[row["track_id"]] = row["frame"]
    return frames


def _entry_options(entry, rows_by_frame, *, frame_tolerance, position_tolerance):
    best_by_track = {}
    for frame in range(entry["access_frame"] - frame_tolerance,
                       entry["access_frame"] + frame_tolerance + 1):
        frame_delta = abs(frame - entry["access_frame"])
        for row in rows_by_frame.get(frame, []):
            distance = math.hypot(row["x"] - entry["x"], row["y"] - entry["y"])
            if distance > position_tolerance:
                continue
            cost = distance + frame_delta * 0.25
            current = best_by_track.get(row["track_id"])
            if current is None or cost < current["cost"]:
                best_by_track[row["track_id"]] = {
                    "track_id": row["track_id"], "cost": cost, "distance_px": distance,
                    "frame": frame, "frame_difference": frame - entry["access_frame"],
                    "x": row["x"], "y": row["y"],
                }
    return sorted(best_by_track.values(), key=lambda row: (row["cost"], row["track_id"]))


def match_entries(reference_entries, candidate_rows, *, frame_tolerance=10,
                  position_tolerance=6.0, tie_epsilon=0.5):
    """Empareja entradas uno a uno por cuadro/posición y reporta empates locales."""
    if frame_tolerance < 0 or position_tolerance < 0 or tie_epsilon < 0:
        raise ValueError("Las tolerancias de cuadro, posición y empate no pueden ser negativas")
    rows_by_frame = defaultdict(list)
    for row in _original_rows(candidate_rows):
        rows_by_frame[row["frame"]].append(row)

    options_by_entry = {}
    candidate_tracks = set()
    for entry in reference_entries:
        options = _entry_options(
            entry, rows_by_frame, frame_tolerance=frame_tolerance,
            position_tolerance=position_tolerance,
        )
        options_by_entry[entry["number"]] = options
        candidate_tracks.update(option["track_id"] for option in options)

    tracks = sorted(candidate_tracks)
    assignments = {}
    if reference_entries and tracks:
        track_index = {track_id: index for index, track_id in enumerate(tracks)}
        costs = np.full((len(reference_entries), len(tracks)), LARGE_COST)
        for row_index, entry in enumerate(reference_entries):
            for option in options_by_entry[entry["number"]]:
                costs[row_index, track_index[option["track_id"]]] = option["cost"]
        row_ind, col_ind = linear_sum_assignment(costs)
        for row_index, track_position in zip(row_ind, col_ind):
            cost = costs[row_index, track_position]
            if cost >= LARGE_COST:
                continue
            entry_number = reference_entries[row_index]["number"]
            track_id = tracks[track_position]
            assignments[entry_number] = next(
                option for option in options_by_entry[entry_number]
                if option["track_id"] == track_id
            )

    ties = []
    unresolved = set()
    for entry in reference_entries:
        options = options_by_entry[entry["number"]]
        if len(options) > 1 and options[1]["cost"] <= options[0]["cost"] + tie_epsilon:
            ties.append({
                "journey_number": entry["number"],
                "candidates": options[:4],
                "selected_track_id": assignments.get(entry["number"], {}).get("track_id"),
            })
            unresolved.add(entry["number"])
    return assignments, ties, unresolved, options_by_entry


def rows_by_track_and_frame(rows):
    indexed = {}
    for row in _original_rows(rows):
        indexed.setdefault(row["track_id"], {})[row["frame"]] = row
    return indexed


def overlap_metrics(reference_rows, candidate_rows, reference_track_id, candidate_track_id):
    """Coincidencia posicional cuadro a cuadro entre dos IDs ya emparejados."""
    return _overlap_metrics_from_index(
        rows_by_track_and_frame(reference_rows), rows_by_track_and_frame(candidate_rows),
        reference_track_id, candidate_track_id,
    )


def _overlap_metrics_from_index(reference_index, candidate_index, reference_track_id, candidate_track_id):
    reference = reference_index.get(reference_track_id, {})
    candidate = candidate_index.get(candidate_track_id, {})
    distances = []
    for frame in sorted(set(reference) & set(candidate)):
        distances.append(math.hypot(
            candidate[frame]["x"] - reference[frame]["x"],
            candidate[frame]["y"] - reference[frame]["y"],
        ))
    if not distances:
        return {"overlap_frames": 0, "median_error_px": None, "max_error_px": None,
                "within_1px": 0, "within_6px": 0}
    return {
        "overlap_frames": len(distances),
        "median_error_px": round(float(median(distances)), 2),
        "max_error_px": round(max(distances), 2),
        "within_1px": sum(distance <= 1 for distance in distances),
        "within_6px": sum(distance <= 6 for distance in distances),
    }


def _events_by_track(events):
    grouped = defaultdict(list)
    for event in events:
        grouped[event.get("track_id")].append(event)
    return grouped


def compare_journey_run(reference_rows, candidate_rows, correspondences,
                        reference_events, candidate_events, *, frame_tolerance=10,
                        position_tolerance=6.0):
    """Compara entradas y salidas por vehículo sin igualar totales a la fuerza."""
    positioned = reference_access_positions(reference_rows, correspondences)
    reference_index = rows_by_track_and_frame(reference_rows)
    candidate_index = rows_by_track_and_frame(candidate_rows)
    assignments, ties, unresolved, _ = match_entries(
        positioned, candidate_rows, frame_tolerance=frame_tolerance,
        position_tolerance=position_tolerance,
    )
    admitted = candidate_journeys(candidate_rows)
    admission_frames = candidate_admission_frames(candidate_rows)
    reference_events_by_track = _events_by_track(reference_events)
    candidate_events_by_track = _events_by_track(candidate_events)

    comparisons = []
    matched_tracks = set()
    tied_candidate_tracks = set()
    for tie in ties:
        tied_candidate_tracks.update(option["track_id"] for option in tie["candidates"])

    for entry in positioned:
        number = entry["number"]
        assignment = assignments.get(number)
        reference_track = entry["track_id"]
        expected = reference_events_by_track.get(reference_track, [])
        if number in unresolved:
            status = "entry_tie"
            candidate_event = []
            candidate_track = None
        elif assignment is None:
            status = "entry_missing"
            candidate_event = []
            candidate_track = None
        else:
            candidate_track = assignment["track_id"]
            matched_tracks.add(candidate_track)
            candidate_event = candidate_events_by_track.get(candidate_track, [])
            if candidate_track not in admitted:
                status = "entry_not_admitted"
            else:
                status = "entry_matched"

        event_status = "not_evaluable"
        event_detail = {}
        if expected and candidate_event:
            actual_event, expected_event = candidate_event[0], expected[0]
            event_detail = {
                "actual_frame": actual_event.get("frame"),
                "expected_frame": expected_event.get("frame"),
                "actual_destination": actual_event.get("destination"),
                "expected_destination": expected_event.get("destination"),
                "reference_event_count": len(expected),
                "candidate_event_count": len(candidate_event),
            }
            if len(expected) > 1 or len(candidate_event) > 1:
                event_status = "multiple_events"
            elif actual_event.get("destination") != expected_event.get("destination"):
                event_status = "destination_mismatch"
            elif actual_event.get("frame") != expected_event.get("frame"):
                event_status = "frame_mismatch"
            else:
                event_status = "exact"
        elif expected and status == "entry_matched":
            event_status = "missing_candidate_exit"
        elif expected:
            event_status = "missing_entry_for_expected_exit"
        elif candidate_event and status == "entry_matched":
            event_status = "unexpected_candidate_exit"
        elif status == "entry_matched":
            event_status = "no_exit_in_either"

        candidate_admission = admission_frames.get(candidate_track)
        detail = {
            "journey_number": number, "reference_track_id": reference_track,
            "candidate_track_id": candidate_track,
            "candidate_journey_number": admitted.get(candidate_track),
            "reference_access_frame": entry["access_frame"],
            "candidate_admission_frame": candidate_admission,
            "admission_frame_difference": (
                entry["access_frame"] - candidate_admission
                if candidate_admission is not None else None
            ),
            "entry_status": status, "event_status": event_status,
            **event_detail,
        }
        if assignment is not None:
            detail["entry_match"] = assignment
            detail["position_overlap"] = _overlap_metrics_from_index(
                reference_index, candidate_index, reference_track, candidate_track)
        comparisons.append(detail)

    matched_reference = {row["journey_number"] for row in comparisons
                         if row["entry_status"] in ("entry_matched", "entry_not_admitted")}
    missing_entries = sorted(set(entry["number"] for entry in positioned) - matched_reference - unresolved)
    additional_journeys = []
    for track_id, number in sorted(admitted.items(), key=lambda item: item[1]):
        if track_id not in matched_tracks and track_id not in tied_candidate_tracks:
            additional_journeys.append({"journey_number": number, "track_id": track_id})

    totals = {
        "reference_entries": len(positioned),
        "matched_entries": sum(row["entry_status"] == "entry_matched" for row in comparisons),
        "matched_but_not_admitted": sum(row["entry_status"] == "entry_not_admitted" for row in comparisons),
        "missing_entries": len(missing_entries),
        "entry_ties": len(ties),
        "additional_journeys": len(additional_journeys),
        "exact_events": sum(row["event_status"] == "exact" for row in comparisons),
        "frame_mismatches": sum(row["event_status"] == "frame_mismatch" for row in comparisons),
        "destination_mismatches": sum(row["event_status"] == "destination_mismatch" for row in comparisons),
        "missing_candidate_exits": sum(row["event_status"] == "missing_candidate_exit" for row in comparisons),
        "unexpected_candidate_exits": sum(row["event_status"] == "unexpected_candidate_exit" for row in comparisons),
        "multiple_event_journeys": sum(row["event_status"] == "multiple_events" for row in comparisons),
        "no_exit_in_either": sum(row["event_status"] == "no_exit_in_either" for row in comparisons),
    }
    different = any(
        totals[key] for key in (
            "missing_entries", "entry_ties", "additional_journeys",
            "matched_but_not_admitted", "frame_mismatches", "destination_mismatches",
            "missing_candidate_exits", "unexpected_candidate_exits", "multiple_event_journeys",
        )
    )
    return {
        "schema_version": 1,
        "mode": "tracker_cache_comparison",
        "parameters": {
            "frame_tolerance": frame_tolerance,
            "position_tolerance": position_tolerance,
        },
        "comparisons": comparisons,
        "ties": ties,
        "missing_entries": missing_entries,
        "additional_journeys": additional_journeys,
        "totals": totals,
        "different": different,
    }
