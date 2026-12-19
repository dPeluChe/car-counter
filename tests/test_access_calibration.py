import json

import numpy as np
import pytest

from carcounter.access_calibration import (
    access_plan, compare_access_profiles, coverage_incidents, draw_calibration_overlay,
    inference_differences,
)
from carcounter.access_routes import zone_role_errors


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def profile(exit_x1=40, exit_x2=60, directions=None, roles=None):
    zones = {
        "west_in": box(0, 0, 10, 20),
        "east_out": box(exit_x1, 0, exit_x2, 20),
        "ring": box(15, 0, 35, 20),
    }
    default_roles = {
        "west_in": {"role": "entry", "access": "Oeste", "lane": "externo"},
        "east_out": {"role": "exit", "access": "Este", "lane": "externo"},
        "ring": {"role": "transit", "access": "", "lane": "anillo"},
    }
    return {
        "counting_mode": "zones",
        "zones": zones,
        "zone_roles": roles or default_roles,
        "directions": directions or {},
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def rows_fixture():
    return [
        {"frame": 1, "source_frame": 101, "track_id": 7, "journey_number": 1,
         "kind": "original", "x": 5, "y": 10, "bbox": (3, 8, 7, 12), "class": "car"},
        {"frame": 2, "source_frame": 102, "track_id": 7, "journey_number": 1,
         "kind": "original", "x": 5, "y": 10, "bbox": (3, 8, 7, 12), "class": "car"},
        {"frame": 3, "source_frame": 103, "track_id": 7, "journey_number": 1,
         "kind": "original", "x": 20, "y": 10, "bbox": (18, 8, 22, 12), "class": "car"},
        {"frame": 4, "source_frame": 104, "track_id": 7, "journey_number": 1,
         "kind": "original", "x": 50, "y": 10, "bbox": (48, 8, 52, 12), "class": "car"},
        {"frame": 5, "source_frame": 105, "track_id": 7, "journey_number": 1,
         "kind": "original", "x": 50, "y": 10, "bbox": (48, 8, 52, 12), "class": "car"},
    ]


def test_roles_accept_transit_and_plan_supports_many_to_one():
    config = profile()
    assert not zone_role_errors(config["zones"], config["zone_roles"])
    plan = access_plan(config["zone_roles"])
    assert plan["Oeste"]["entries"] == ["west_in"]
    assert plan["Este"]["exits"] == ["east_out"]
    assert plan[""]["transit"] == ["ring"]
    assert plan["Oeste"]["lanes"] == ["externo"]

    many = access_plan({
        "oeste_a": {"role": "entry", "access": "Oeste"},
        "oeste_b": {"role": "entry", "access": "Oeste"},
        "este": {"role": "exit", "access": "Este"},
        "norte": {"role": "exit", "access": "Norte"},
    })
    assert many["Oeste"]["entries"] == ["oeste_a", "oeste_b"]
    assert len(many["Este"]["exits"] + many["Norte"]["exits"]) == 2

    roles = dict(config["zone_roles"])
    roles["south_in"] = {"role": "entry", "access": "Sur", "lane": "interno"}
    errors = zone_role_errors(config["zones"], roles)
    assert any("Asigna" in error for error in errors)


def test_inference_differences_ignore_counting_zones_but_reject_roi_and_exclusions():
    before = profile()
    after = profile(exit_x1=38, exit_x2=58)
    assert inference_differences(before, after) == []

    roi_changed = json.loads(json.dumps(after))
    roi_changed["settings"]["inference_roi"] = [0, 0, 100, 100]
    assert any("inference_roi" in item for item in inference_differences(before, roi_changed))

    exclusion_changed = json.loads(json.dumps(after))
    exclusion_changed["exclusion_zones"] = {"parking": box(0, 0, 5, 5)}
    assert any("exclusion_zones" in item for item in inference_differences(before, exclusion_changed))


def test_compare_profiles_reports_gained_lost_and_frame_changes():
    rows = rows_fixture()
    before = profile(exit_x1=80, exit_x2=95)
    after = profile()
    report = compare_access_profiles(before, after, rows, frame_size=(100, 30))
    assert report["totals"]["unexpected_actual"] == 1
    assert report["totals"]["missing_actual"] == 0
    assert report["events_after"] == 1
    assert report["events_before"] == 0
    assert not report["invalidated_by"]

    reverse = compare_access_profiles(after, before, rows, frame_size=(100, 30))
    assert reverse["totals"]["missing_actual"] == 1
    assert reverse["totals"]["unexpected_actual"] == 0


def incident_config(directions=None):
    roles = {
        "west_in": {"role": "entry", "access": "Oeste"},
        "east_out": {"role": "exit", "access": "Este", "direction": "sale_este"},
        "ring": {"role": "transit", "access": ""},
    }
    return profile(directions=directions or {}, roles=roles)


def journey(end_reason="track_lost", end=5):
    return {1: {
        "journey_number": 1, "track_id": 7, "admission_frame": 1,
        "analysis_end_frame": end, "last_observation_frame": end,
        "end_reason": end_reason, "exit_frame": "", "last_x": 0, "last_y": 0,
    }}


def test_coverage_incident_separates_omitted_lane_and_outside_coverage():
    config = incident_config()
    rows = rows_fixture()[:-1]
    near = [dict(row, x=65) if row["frame"] == 4 else row for row in rows]
    incidents = coverage_incidents(near, journey(end=4), config, lane_margin_px=8)
    assert incidents[0]["reason"] == "omitted_lane"
    assert incidents[0]["nearest_exit"] == "east_out"
    assert incidents[0]["distance_to_exit_px"] <= 8

    far = [dict(row, x=74) if row["frame"] == 4 else row for row in rows]
    incidents = coverage_incidents(far, journey(end=4), config, lane_margin_px=8)
    assert incidents[0]["reason"] == "outside_coverage"


def test_coverage_incident_detects_premature_exit_and_reverse_direction():
    config = incident_config(directions={"sale_este": [[0, 0], [10, 0]]})
    partial = rows_fixture()[:4]
    incidents = coverage_incidents(partial, journey(end=4), config)
    assert incidents[0]["reason"] == "premature_exit"
    assert incidents[0]["exit_frames"] == 1
    assert incidents[0]["min_dest_frames"] == 2

    backwards = [dict(row, x=50 - index * 4) for index, row in enumerate(partial)]
    incidents = coverage_incidents(backwards, journey(end=4), config)
    assert incidents[0]["reason"] == "reverse_direction"
    assert incidents[0]["direction_zone"] == "east_out"


def test_track_lost_inside_transit_zone_is_not_reported_as_missing_lane():
    rows = rows_fixture()[:3]
    incidents = coverage_incidents(rows, journey(end=3), incident_config())
    assert incidents[0]["reason"] == "interrupted_in_transit"
    assert incidents[0]["zone"] == "ring"


def test_video_end_without_exit_evidence_is_not_a_coverage_incident():
    incidents = coverage_incidents(rows_fixture()[:3], journey(end_reason="video_end", end=3), incident_config())
    assert incidents == []


def test_calibration_overlay_draws_tracks_and_incident_marks():
    frame = np.zeros((40, 100, 3), dtype=np.uint8)
    incidents = coverage_incidents(rows_fixture()[:4], journey(end=4), incident_config())
    summary = draw_calibration_overlay(frame, rows_fixture(), incidents, current_frame=4, window=10)
    assert summary["trails"] == 1
    assert summary["incidents"] == 1
    assert frame.sum() > 0


def test_overlay_can_use_original_video_frames_for_trimmed_observations():
    frame = np.zeros((40, 100, 3), dtype=np.uint8)
    incidents = coverage_incidents(rows_fixture()[:4], journey(end=4), incident_config())
    assert draw_calibration_overlay(frame, rows_fixture(), incidents, current_frame=4, window=10)["trails"] == 1
    source = np.zeros((40, 100, 3), dtype=np.uint8)
    summary = draw_calibration_overlay(
        source, rows_fixture(), incidents, current_frame=104, window=10, use_source_frames=True)
    assert summary["trails"] == 1 and summary["incidents"] == 1
    assert source.sum() > 0


def test_lane_direction_and_transit_metadata_survive_config_roundtrip():
    from carcounter.app_config import AppConfig
    data = profile(directions={"sale_este": [[0, 0], [10, 0]]})
    data["zone_roles"]["east_out"]["direction"] = "sale_este"
    roundtrip = AppConfig.from_dict(data).to_dict()
    assert roundtrip["zone_roles"] == data["zone_roles"]
    assert roundtrip["directions"] == data["directions"]


def write_observations_csv(path, rows):
    import csv
    with open(path, "w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "source_frame", "track_id", "journey_number", "kind",
                         "x", "y", "x1", "y1", "x2", "y2", "class"])
        for row in rows:
            writer.writerow([row["frame"], row["source_frame"], row["track_id"], row["journey_number"],
                             row["kind"], row["x"], row["y"], *row["bbox"], row["class"]])


def test_compare_profiles_cli_reports_gain_without_regression(tmp_path, capsys):
    from scripts.compare_access_profiles import main
    observations = tmp_path / "observations.csv"
    before_path = tmp_path / "before.json"
    after_path = tmp_path / "after.json"
    write_observations_csv(observations, rows_fixture())
    before_path.write_text(json.dumps(profile(exit_x1=80, exit_x2=95)))
    after_path.write_text(json.dumps(profile()))
    code = main([
        "--observations", str(observations), "--before-config", str(before_path),
        "--after-config", str(after_path), "--frame-width", "100", "--frame-height", "30",
        "--fail-on-regression"])
    assert code == 0
    assert "ganados=1" in capsys.readouterr().out


def test_compare_profiles_cli_fails_when_inference_inputs_change(tmp_path):
    from scripts.compare_access_profiles import main
    observations = tmp_path / "observations.csv"
    before_path = tmp_path / "before.json"
    after_path = tmp_path / "after.json"
    write_observations_csv(observations, rows_fixture())
    before_path.write_text(json.dumps(profile()))
    changed = profile()
    changed["settings"]["inference_roi"] = [0, 0, 100, 100]
    after_path.write_text(json.dumps(changed))
    code = main([
        "--observations", str(observations), "--before-config", str(before_path),
        "--after-config", str(after_path), "--frame-width", "100", "--frame-height", "30",
        "--fail-on-regression"])
    assert code == 1


def test_calibration_window_rows_indexes_absolute_frames_once():
    from setup_panels.access_calibration_ui import calibration_window_rows
    calibration = {"rows": rows_fixture()}
    selected = calibration_window_rows(calibration, 104, 3)
    assert [row["frame"] for row in selected] == [2, 3, 4]
    assert calibration_window_rows(calibration, 104, 3) == selected
    assert len(calibration["rows_by_display_frame"]) == 5


def test_comparison_text_names_frame_changes_and_incidents():
    from setup_panels.access_calibration_ui import _comparison_text
    rows = rows_fixture()
    report = compare_access_profiles(profile(), profile(exit_x1=38, exit_x2=58), rows, frame_size=(100, 30))
    text = _comparison_text(report, [{"journey_number": 1, "reason": "omitted_lane", "frame": 4,
                                      "source_frame": 104, "distance_to_exit_px": 2.5}])
    assert "Eventos antes" in text and "omitted_lane" in text and "cuadro 104" in text
