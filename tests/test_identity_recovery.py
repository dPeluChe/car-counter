import csv
import json

import numpy as np
import pytest

from carcounter.identity_apply import (
    build_derived_rows, recovery_variants, replay_recovered, updated_journeys,
)
from carcounter.identity_flow import optical_flow_signal
from carcounter.identity_recovery import analyze_identities
from carcounter.identity_signals import evaluate_gap, recovery_settings, track_profiles
from carcounter.journey_replay import replay_counter, sample_events
from carcounter.track_review import find_id_switch_candidates


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def profile_config(lanes=False):
    zones = {
        "west_in": box(0, 0, 20, 40),
        "east_out": box(80, 0, 100, 40),
    }
    roles = {
        "west_in": {"role": "entry", "access": "Oeste"},
        "east_out": {"role": "exit", "access": "Este"},
    }
    if lanes:
        zones.update({"lane_a": box(40, 0, 60, 40), "lane_b": box(60, 0, 80, 40)})
        roles["lane_a"] = {"role": "transit", "access": "", "lane": "A"}
        roles["lane_b"] = {"role": "transit", "access": "", "lane": "B"}
    return {
        "counting_mode": "zones", "zones": zones, "zone_roles": roles,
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


def row(track_id, frame, x, y=20, cls="car", journey=None, width=10, height=10):
    return {
        "frame": frame, "source_frame": frame + 100, "track_id": track_id,
        "journey_number": journey, "kind": "original", "x": int(round(x)), "y": int(round(y)),
        "bbox": (x - width / 2, y - height / 2, x + width / 2, y + height / 2),
        "class": cls,
    }


def moving_track(track_id, frames, x_start, x_end, journey=None, cls="car", y=20):
    rows = []
    count = max(1, len(frames) - 1)
    for index, frame in enumerate(frames):
        x = x_start + (x_end - x_start) * index / count
        rows.append(row(track_id, frame, x, y=y, cls=cls, journey=journey))
    return rows


def journey(number, track_id, **extra):
    base = {
        "journey_number": number, "track_id": track_id, "admission_frame": 1,
        "end_reason": "track_lost", "exit_frame": "", "exit_destination": "",
        "analysis_end_frame": 30, "last_observation_frame": 30,
    }
    base.update(extra)
    return base


def test_simultaneous_fragment_is_suggested_but_only_recovery_changes_count():
    rows = (moving_track(10, range(1, 31), 5, 60, journey=1)
            + moving_track(20, range(29, 46), 58, 90))
    config = profile_config()
    journeys = {1: journey(1, 10)}
    diagnostic = analyze_identities(rows, journeys, config, settings=settings())
    association = diagnostic["associations"][0]
    assert association["decision"] == "accepted"
    assert association["candidate_track"] == 20
    assert association["cause"] == "simultaneous_ids"
    assert association["status"] == "diagnostic"
    assert diagnostic["summary"]["accepted"] == 1

    suggested = analyze_identities(rows, journeys, config, mode="suggestions", settings=settings())
    assert suggested["associations"][0]["status"] == "suggested"
    assert suggested["associations"][0]["applied"] is False

    applied = analyze_identities(rows, journeys, config, mode="recovery", settings=settings())
    assert applied["associations"][0]["status"] == "applied"
    assert applied["associations"][0]["applied"] is True

    mapping = {10: 1}
    original = sample_events(replay_counter(config, rows, frame_size=(120, 60), frame_offset=100), mapping)
    assert original == []
    derived, identity_map = build_derived_rows(rows, applied["associations"])
    assert identity_map == {20: 10}
    counter, recovered = replay_recovered(
        config, derived, applied["associations"], frame_size=(120, 60), frame_offset=100)
    assert [event["journey_number"] for event in recovered] == [1]
    assert recovered[0]["destination"] == "Este"
    variants = recovery_variants(original, recovered, applied["associations"], [])
    assert variants["sin_recuperacion"]["events"] == 0
    assert variants["solo_sugerencias"]["events"] == 0
    assert variants["recuperacion"]["events"] == 1
    assert variants["recuperacion"]["gained_journeys"] == [1]
    assert variants["recuperacion"]["links_confirmed_by_exit"] == [1]
    updated = updated_journeys(journeys, recovered, applied["associations"], derived)
    assert updated[0]["status"] == "exit_counted"
    assert updated[0]["recovered_track_ids"] == [20]


def test_later_fragment_and_three_six_cases_start_before_or_after_cut():
    rows = (moving_track(10, range(1, 31), 5, 60, journey=1)
            + moving_track(20, range(33, 50), 66, 95))
    config = profile_config()
    report = analyze_identities(rows, {1: journey(1, 10)}, config, settings=settings())
    association = report["associations"][0]
    assert association["decision"] == "accepted"
    assert association["cause"] == "later_fragment"
    assert association["evidence"]["projection_error_px"] < 15


def test_stopped_row_is_review_not_automatic_recovery():
    rows = [row(10, frame, 50, journey=1) for frame in range(1, 21)]
    rows += [row(20, frame, 50) for frame in range(20, 35)]
    config = profile_config()
    report = analyze_identities(rows, {1: journey(1, 10)}, config, settings=settings())
    association = report["associations"][0]
    assert association["decision"] == "review"
    assert "sin_movimiento" in association["warnings"]
    assert report["accepted_links"] == []


def test_lane_change_goes_to_review():
    rows = (moving_track(10, range(1, 26), 5, 59, journey=1)
            + moving_track(20, range(25, 40), 61, 85))
    config = profile_config(lanes=True)
    report = analyze_identities(rows, {1: journey(1, 10)}, config, settings=settings())
    association = report["associations"][0]
    assert association["decision"] == "review"
    assert "cambio_de_carril" in association["warnings"]


def test_two_plausible_candidates_are_ambiguous_and_competition_is_one_to_one():
    rows = (moving_track(10, range(1, 26), 5, 59, journey=1)
            + moving_track(20, range(25, 40), 60, 85)
            + moving_track(30, range(25, 40), 61, 86))
    report = analyze_identities(rows, {1: journey(1, 10)}, profile_config(), settings=settings())
    association = report["associations"][0]
    assert association["decision"] == "ambiguous"
    assert association["reason"] == "multiples_candidatos_plausibles"
    assert len(association["alternatives"]) == 2

    shared = (moving_track(10, range(1, 26), 5, 59, journey=1)
              + moving_track(40, range(1, 27), 5, 60, journey=2)
              + moving_track(30, range(25, 41), 60, 85))
    journeys = {1: journey(1, 10, last_observation_frame=25),
                2: journey(2, 40, last_observation_frame=26)}
    report = analyze_identities(shared, journeys, profile_config(), settings=settings())
    assert report["summary"]["accepted"] == 0
    assert all(row["decision"] == "ambiguous" for row in report["associations"])
    assert all(row["reason"] == "competencia_por_candidato" for row in report["associations"])


def test_already_counted_candidate_is_rejected_and_end_of_segment_is_not_recovered():
    rows = (moving_track(10, range(1, 26), 5, 59, journey=1)
            + moving_track(20, range(25, 45), 60, 95, journey=2))
    journeys = {1: journey(1, 10), 2: journey(2, 20, exit_frame=44, end_reason="exit_registered",
                                               exit_destination="Este", last_observation_frame=44)}
    report = analyze_identities(rows, journeys, profile_config(), settings=settings())
    association = report["associations"][0]
    assert association["decision"] == "rejected"
    assert "otro_recorrido" in association["alternatives"][0]["reasons"] or association["reason"]

    video_end = analyze_identities(rows[:25], {1: journey(1, 10, end_reason="video_end")},
                                   profile_config(), settings=settings())
    assert video_end["associations"][0]["decision"] == "rejected"
    assert video_end["associations"][0]["cause"] == "end_of_segment"


def test_exit_outside_polygon_is_classified_without_candidate():
    rows = moving_track(10, range(1, 31), 5, 68, journey=1)
    report = analyze_identities(
        rows, {1: journey(1, 10)}, profile_config(), settings=settings(), final_frame=100)
    association = report["associations"][0]
    assert association["decision"] == "rejected"
    assert association["cause"] == "exit_outside_polygon"


def test_same_id_gap_and_vehicle_change_are_distinguished():
    rows = moving_track(10, range(1, 21), 5, 25, journey=1)
    rows += moving_track(10, range(26, 36), 31, 40, journey=1)
    profiles = track_profiles(rows, projection_frames=10)
    gap = profiles[10]["gaps"][0]
    incident = evaluate_gap(profiles[10], gap, settings())
    assert incident["cause"] == "same_id_gap"
    assert incident["gap_frames"] == 5

    jumped = moving_track(10, range(1, 21), 5, 25, journey=1)
    jumped += [row(10, frame, 90, y=20, journey=1) for frame in range(26, 36)]
    profiles = track_profiles(jumped, projection_frames=10)
    changed = evaluate_gap(profiles[10], profiles[10]["gaps"][0], settings())
    assert changed["cause"] == "vehicle_change_same_id"
    assert "salto_sobre_proyeccion" in changed["reasons"]


def test_optical_flow_reports_disagreement_and_low_texture():
    rng = np.random.default_rng(3)
    patch = rng.integers(0, 255, (30, 30, 3), dtype=np.uint8)
    frames = {}
    for index, frame in enumerate(range(10, 20)):
        canvas = np.zeros((80, 120, 3), dtype=np.uint8)
        left = 40 + index
        canvas[20:50, left:left + 30] = patch
        frames[frame] = canvas
    provider = frames.get
    first = {"frame": 10, "x": 55, "y": 35, "bbox": (40, 20, 70, 50)}
    observed = {"frame": 19, "x": 90, "y": 35, "bbox": (75, 20, 105, 50)}
    flow = optical_flow_signal(provider, 10, first, 19, observed, settings(flow_warning_px=5.0))
    assert flow["status"] == "ok" and flow["texture_points"] >= 5
    assert flow["error_px"] > 5.0

    blank = {frame: np.zeros((80, 120, 3), dtype=np.uint8) for frame in range(10, 20)}
    empty = optical_flow_signal(blank.get, 10, first, 19, observed, settings())
    assert empty["texture_points"] == 0 and empty["status"] in {"no_texture", "no_tracking"}


def test_find_id_switch_candidates_can_search_before_last_frame():
    def track_row(track_id, first, last, x):
        return {
            "track_id": track_id, "group": "ligeros", "class": "car",
            "first_seen_frame": first, "last_seen_frame": last,
            "first_x": x, "first_y": 20, "last_x": x, "last_y": 20,
            "avg_width": 10, "avg_height": 10, "observed_frames": last - first + 1,
        }
    tracks = [track_row(1, 1, 30, 59), track_row(2, 29, 40, 60)]
    assert find_id_switch_candidates(tracks, max_gap_frames=10) == []
    found = find_id_switch_candidates(tracks, max_gap_frames=10, before_frames=5)
    assert [(item["ended_track"], item["started_track"], item["gap_frames"]) for item in found] == [(1, 2, -1)]


def test_cli_diagnostic_and_recovery_preserve_original_files(tmp_path):
    from scripts.recover_identities import main as recover_main
    rows = (moving_track(10, range(1, 31), 5, 60, journey=1)
            + moving_track(20, range(29, 46), 58, 90))
    observations = tmp_path / "observaciones.csv"
    fields = ["run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
              "x", "y", "x1", "y1", "x2", "y2", "class"]
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for item in rows:
            x1, y1, x2, y2 = item["bbox"]
            writer.writerow({
                "run_id": "run-fixture", "frame": item["frame"], "source_frame": item["source_frame"],
                "track_id": item["track_id"], "journey_number": item["journey_number"] or "",
                "kind": "original", "x": item["x"], "y": item["y"],
                "x1": int(round(x1)), "y1": int(round(y1)), "x2": int(round(x2)), "y2": int(round(y2)),
                "class": item["class"],
            })
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(profile_config()), encoding="utf-8")
    package_path = tmp_path / "recorridos.json"
    profile = profile_config()
    package_path.write_text(json.dumps({
        "journeys": [journey(1, 10)], "events": [], "totals": {"journeys": 1},
        "run": {"run_id": "run-fixture", "source_fps": 30.0, "processed_frames": 100,
                "config_snapshot": profile},
    }), encoding="utf-8")
    base = ["--observations", str(observations), "--journey-package", str(package_path),
            "--config", str(config_path), "--no-video-signals",
            "--frame-width", "120", "--frame-height", "60", "--min-observations", "5",
            "--before-frames", "5", "--after-frames", "20", "--projection-frames", "10",
            "--min-gap-frames", "2", "--end-margin-frames", "2"]
    diagnostic_dir = tmp_path / "diagnostico"
    assert recover_main(base + ["--mode", "diagnostic", "--output-dir", str(diagnostic_dir)]) == 0
    diagnostic = json.loads((diagnostic_dir / "report.json").read_text())
    assert diagnostic["variants"]["sin_recuperacion"]["events"] == 0
    assert diagnostic["variants"]["recuperacion"]["events"] == 1
    assert not (diagnostic_dir / "observaciones-recuperadas.csv").exists()

    recovery_dir = tmp_path / "recuperado"
    assert recover_main(base + ["--mode", "recovery", "--output-dir", str(recovery_dir)]) == 0
    recovered = json.loads((recovery_dir / "recorridos-recuperados.json").read_text())
    assert recovered["journeys"][0]["status"] == "exit_counted"
    assert recovered["journeys"][0]["recovered_track_ids"] == [20]
    assert (recovery_dir / "observaciones-recuperadas.csv").exists()
    assert (recovery_dir / "asociaciones.csv").exists()
