"""Regresiones de A4, A6 y M5: aislamiento de la recuperación de identidad."""

import json

import pytest

from carcounter.identity_apply import build_derived_rows, replay_recovered, updated_journeys
from carcounter.identity_recovery import analyze_identities
from carcounter.identity_signals import recovery_settings
from carcounter.journey_replay import read_observation_rows, replay_counter


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def profile_config():
    return {
        "counting_mode": "zones",
        "zones": {"west_in": box(0, 0, 20, 40), "east_out": box(80, 0, 100, 40)},
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste"},
            "east_out": {"role": "exit", "access": "Este"},
        },
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def settings(**overrides):
    values = {
        "before_end_frames": 5, "after_end_frames": 20, "min_candidate_observations": 5,
        "projection_frames": 10, "end_margin_frames": 2, "min_gap_frames": 2,
        "max_projection_error_px": 15.0, "max_direction_degrees": 60.0,
        "max_size_ratio": 1.8, "flow_warning_px": 12.0,
    }
    values.update(overrides)
    return recovery_settings(overrides=values)


def row(track_id, frame, x, y=20, cls="car", journey=None, group="ligeros"):
    return {
        "frame": frame, "source_frame": frame + 100, "track_id": track_id,
        "journey_number": journey, "kind": "original", "x": int(round(x)), "y": int(round(y)),
        "bbox": (x - 5, y - 5, x + 5, y + 5), "class": cls, "group": group,
    }


def a4_fixture():
    """Reproducción del review: ID 2 ya tiene su propio evento fuera de la muestra."""
    rows = [row(1, frame, frame + 1, journey=1 if frame >= 20 else None) for frame in range(1, 23)]
    rows += [row(2, frame, frame - 5) for frame in range(23, 96)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 20,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 22, "last_observation_frame": 22,
    }}
    return rows, journeys


def global_sets(rows, config):
    counter = replay_counter(config, rows, frame_size=(120, 50))
    exits = {int(event["track_id"]) for event in counter.counting_events}
    entries = {int(data["track_id"]) for data in counter.get_track_data() if data.get("origin_confirmed")}
    return exits, entries, counter


def test_a4_candidate_with_own_event_outside_sample_is_never_appropriated():
    rows, journeys = a4_fixture()
    config = profile_config()
    exits, entries, counter = global_sets(rows, config)
    assert 2 in exits  # el ID 2 genera su propio evento en la corrida completa
    without_global = analyze_identities(rows, journeys, config, mode="recovery",
                                        settings=settings(), final_frame=120)
    assert without_global["accepted_links"], "la reproducción del review debe aceptar sin el conjunto global"
    with_global = analyze_identities(rows, journeys, config, mode="recovery",
                                     settings=settings(), final_frame=120,
                                     global_exits=exits, global_entries=entries)
    assert not with_global["accepted_links"]
    association = with_global["associations"][0]
    assert association["decision"] == "rejected"
    candidate = next((c for c in association["alternatives"] if c["track_id"] == 2), None)
    assert candidate is not None or association["candidate_track"] is None
    # el evento del 2 se conserva y el 1 queda sin salida
    counter_events = {event["track_id"]: event for event in counter.counting_events}
    assert 2 in counter_events and 1 not in counter_events


def test_a4_independent_entry_alone_excludes_candidate():
    rows, journeys = a4_fixture()
    config = profile_config()
    _exits, entries, _counter = global_sets(rows, config)
    assert 2 in entries  # el ID 2 confirma su propia entrada aunque no existiera su salida
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=120,
                                global_exits=set(), global_entries=entries)
    assert not result["accepted_links"]


def test_a4_continuation_without_entry_is_still_accepted():
    rows = [row(1, frame, frame + 1, journey=1 if frame >= 2 else None) for frame in range(1, 23)]
    rows += [row(3, frame, frame - 2) for frame in range(24, 60)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 2,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 22, "last_observation_frame": 22,
    }}
    config = profile_config()
    exits, entries, _counter = global_sets(rows, config)
    assert 3 not in entries  # el fragmento aparece en mitad de escena, sin entrada propia
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100,
                                global_exits=exits, global_entries=entries)
    assert len(result["accepted_links"]) == 1
    assert result["accepted_links"][0]["candidate_track"] == 3


def test_m5_projection_outside_image_goes_to_review_not_accepted():
    # Reproducción del review: el punto previsto es (-5, 20), fuera de la imagen.
    rows = [row(1, frame, 30 - frame, journey=1) for frame in range(1, 26)]
    rows += [row(2, frame, 44 - frame) for frame in range(35, 41)]
    rows += [row(2, frame, 44 - frame) for frame in range(41, 60)]  # observaciones suficientes
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 1,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 25, "last_observation_frame": 25,
    }}
    result = analyze_identities(rows, journeys, profile_config(), mode="recovery",
                                settings=settings(min_candidate_observations=5),
                                final_frame=100, frame_size=(120, 50))
    association = result["associations"][0]
    assert association["decision"] == "review"
    assert "proyeccion_fuera_de_escena" in association["warnings"]
    assert not result["accepted_links"]


def test_m5_projection_outside_roi_is_flagged():
    rows = [row(1, frame, 30 - frame, journey=1) for frame in range(1, 26)]
    rows += [row(2, frame, 44 - frame) for frame in range(35, 60)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 1,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 25, "last_observation_frame": 25,
    }}
    config = profile_config()
    config["settings"]["inference_roi"] = [0, 0, 60, 40]
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(min_candidate_observations=5),
                                final_frame=100, frame_size=(120, 50))
    assert result["associations"][0]["decision"] == "review"


def test_m5_projection_inside_scene_is_not_flagged():
    rows = [row(1, frame, frame + 1, journey=1) for frame in range(1, 23)]
    rows += [row(3, frame, frame - 2) for frame in range(24, 60)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 1,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 22, "last_observation_frame": 22,
    }}
    result = analyze_identities(rows, journeys, profile_config(), mode="recovery",
                                settings=settings(), final_frame=100, frame_size=(120, 50))
    association = result["accepted_links"][0]
    assert "proyeccion_fuera_de_escena" not in association["warnings"]


# A6 · resúmenes derivados consistentes con la secuencia canónica

def a6_fixture():
    """Recorrido recuperado: fragmento original 1-22 y candidato 24-90 con hueco y solape."""
    rows = [row(1, frame, frame + 1, journey=1) for frame in range(1, 23)]
    rows += [row(2, frame, frame - 1) for frame in range(24, 91)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 1,
        "status": "incomplete", "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 22, "last_observation_frame": 22,
        "observations": 22, "missing_frames": 0, "gap_count": 0, "longest_gap": 0,
    }}
    return rows, journeys


def test_a6_derived_summary_reflects_the_canonical_sequence():
    rows, journeys = a6_fixture()
    config = profile_config()
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100)
    associations = result["accepted_links"]
    assert len(associations) == 1
    derived, _identity_map = build_derived_rows(rows, associations)
    _counter, events = replay_recovered(config, derived, associations, frame_size=(120, 50))
    assert len(events) == 1
    updated = updated_journeys(list(journeys.values()), events, result["associations"], derived)
    summary = updated[0]
    exit_frame = events[0]["frame"]
    # la secuencia canónica: admisión a salida, fragmentos unidos, sin duplicar cuadros
    canonical = [
        row for row in derived
        if int(row["journey_number"] or 0) == 1 and row["frame"] <= exit_frame
        and row.get("kind") in ("original", "association_accepted")
    ]
    frames = sorted({item["frame"] for item in canonical})
    assert summary["observations"] == len(frames)
    assert summary["observations"] > 22  # ya no es el conteo del fragmento anterior
    assert summary["last_observation_frame"] == max(frames)
    last_row = max(canonical, key=lambda item: item["frame"])
    assert summary["last_x"] == last_row["x"] and summary["last_y"] == last_row["y"]
    gaps = [b - a - 1 for a, b in zip(frames, frames[1:]) if b - a > 1]
    assert summary["longest_gap"] == (max(gaps) if gaps else 0)
    assert summary["missing_frames"] == sum(gaps)


def test_a6_unrecovered_journey_keeps_original_summary():
    rows = [row(1, frame, frame + 1, journey=1) for frame in range(1, 23)]
    journeys = {1: {
        "journey_number": 1, "track_id": 1, "admission_frame": 1,
        "status": "incomplete", "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 22, "last_observation_frame": 22,
        "observations": 22, "missing_frames": 0, "gap_count": 0, "longest_gap": 0,
    }}
    config = profile_config()
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100)
    assert not result["accepted_links"]
    updated = updated_journeys(list(journeys.values()), [], result["associations"], rows)
    assert updated[0]["observations"] == 22
    assert updated[0]["status"] != "exit_counted"


def test_a6_recovered_link_without_rows_is_rejected():
    rows, journeys = a6_fixture()
    config = profile_config()
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100)
    with pytest.raises(ValueError, match="filas derivadas"):
        updated_journeys(list(journeys.values()), [], result["associations"])


def test_a6_audit_uses_the_canonical_sequence():
    from carcounter.journey_audit import build_cases
    rows, journeys = a6_fixture()
    config = profile_config()
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100)
    derived, _imap = build_derived_rows(rows, result["accepted_links"])
    _counter, events = replay_recovered(config, derived, result["accepted_links"], frame_size=(120, 50))
    updated = updated_journeys(list(journeys.values()), events, result["accepted_links"], derived)
    package = {
        "schema_version": 1, "journeys": updated, "events": events,
        "totals": {"journeys": 1, "events": 1, "exit_counted": 1, "incomplete": 0},
        "run": {"run_id": "run-a6", "start_frame": 100, "processed_frames": 100},
    }
    cases = build_cases(package, derived, config)
    case = cases[0]
    # la auditoria ve la secuencia unida: mucho mas que las 22 del fragmento original
    assert case["observations"] > 60
    assert case["longest_gap_frames"] <= 1
    # el hueco de 1 cuadro entre fragmentos no supera el umbral de incidente
    assert not [incident for incident in case["incidents"] if incident["kind"] == "hueco"]


def test_a6_render_bounds_accepted_rows_at_the_exit():
    from carcounter.journey_video import prepare_render_rows
    rows, journeys = a6_fixture()
    config = profile_config()
    result = analyze_identities(rows, journeys, config, mode="recovery",
                                settings=settings(), final_frame=100)
    derived, _imap = build_derived_rows(rows, result["accepted_links"])
    _counter, events = replay_recovered(config, derived, result["accepted_links"], frame_size=(120, 50))
    updated = updated_journeys(list(journeys.values()), events, result["accepted_links"], derived)
    journey_map = {1: updated[0]}
    prepared = prepare_render_rows(derived, journey_map)
    exit_frame = events[0]["frame"]
    leaked = [row for row in prepared if row["frame"] > exit_frame]
    assert not leaked
    assert any(row.get("kind") == "association_accepted" for row in prepared)


def test_a6_reader_preserves_group_and_provenance(tmp_path):
    import csv
    path = tmp_path / "obs.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class", "group",
            "source_track_id", "base_track_id"])
        writer.writeheader()
        writer.writerow({
            "run_id": "run-x", "frame": 1, "source_frame": 100, "track_id": 2,
            "journey_number": 1, "kind": "association_accepted", "x": 5, "y": 20,
            "x1": 1, "y1": 15, "x2": 9, "y2": 25, "class": "car", "group": "ligeros",
            "source_track_id": 2, "base_track_id": 1})
    rows = read_observation_rows(path)
    assert rows[0]["group"] == "ligeros"
    assert rows[0]["source_track_id"] == 2
    assert rows[0]["base_track_id"] == 1
