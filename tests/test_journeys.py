import csv
import json

import numpy as np

from carcounter.counting import VehicleCounter
from carcounter.journeys import AccessJourneyMonitor, OBSERVATION_FIELDS


def make_counter():
    zones = {
        "west_in": np.array([[0, 0], [10, 0], [10, 20], [0, 20]], dtype=np.int32),
        "east_out": np.array([[40, 0], [60, 0], [60, 20], [40, 20]], dtype=np.int32),
    }
    roles = {
        "west_in": {"role": "entry", "access": "Oeste"},
        "east_out": {"role": "exit", "access": "Este"},
    }
    return VehicleCounter(zones, [], min_origin_frames=2, min_dest_frames=2,
                          frame_size=(100, 40), zone_roles=roles)


def box(track_id, x, y, cls="car"):
    return (x - 2, y - 2, x + 2, y + 2, track_id, cls)


def step(counter, monitor, frame, rows):
    counter.set_frame(frame)
    for x1, y1, x2, y2, track_id, cls in rows:
        counter.update(track_id, (x1 + x2) // 2, (y1 + y2) // 2, cls, "zones",
                       bbox=(x1, y1, x2, y2))
    monitor.update(frame, rows, counter)


def test_admission_numbering_events_and_summary(tmp_path):
    counter = make_counter()
    observations = tmp_path / "observations.csv"
    counter.frame_offset = 100
    monitor = AccessJourneyMonitor(
        zone_roles=counter.zone_roles, access="Oeste", group="ligeros",
        admission_end_frame=10, start_frame=101, fps=20,
        run_id="test-run", observation_path=observations,
    )
    step(counter, monitor, 1, [box(7, 5, 10), box(8, 5, 15)])
    step(counter, monitor, 2, [box(7, 5, 10), box(8, 5, 15)])
    step(counter, monitor, 3, [box(8, 20, 4), box(7, 20, 10)])
    step(counter, monitor, 4, [box(7, 50, 10), box(8, 30, 4)])
    step(counter, monitor, 5, [box(7, 50, 10), box(8, 30, 4)])
    result = monitor.finish(5, counter.counting_events)

    assert counter.routes_matrix == {"Oeste → Este": 1}
    assert [row["track_id"] for row in result["journeys"]] == [8, 7]
    first, second = result["journeys"]
    assert first["journey_number"] == 1
    assert first["status"] == "incomplete"
    assert first["end_reason"] == "video_end"
    assert second["status"] == "exit_counted"
    assert second["exit_destination"] == "Este"
    assert second["exit_frame"] == 5
    assert second["exit_source_frame"] == 105
    assert second["observations"] == 3
    assert second["missing_frames"] == 0
    assert result["events"][0]["journey_number"] == 2
    assert result["totals"]["journeys"] == 2

    monitor.close()
    with observations.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 10
    assert list(rows[0]) == OBSERVATION_FIELDS
    admission_rows = [row for row in rows if row["frame"] == "3"]
    assert {row["track_id"]: row["journey_number"] for row in admission_rows} == {"7": "2", "8": "1"}
    assert rows[0]["source_frame"] == "101"
    assert rows[0]["group"] == "ligeros"


def test_gap_metrics_and_track_loss():
    counter = make_counter()
    monitor = AccessJourneyMonitor(zone_roles=counter.zone_roles, access="Oeste", fps=30)
    step(counter, monitor, 1, [box(7, 5, 10)])
    step(counter, monitor, 2, [box(7, 5, 10)])
    step(counter, monitor, 3, [box(7, 20, 10)])
    step(counter, monitor, 4, [box(7, 23, 10)])
    step(counter, monitor, 7, [box(7, 30, 10)])
    result = monitor.finish(10, counter.counting_events)
    row = result["journeys"][0]
    assert row["status"] == "incomplete"
    assert row["end_reason"] == "track_lost"
    assert row["missing_frames"] == 2
    assert row["gap_count"] == 1
    assert row["longest_gap"] == 2
    assert row["max_step_px"] == 3
    assert row["max_reappearance_jump_px"] == 7
    assert row["max_reappearance_jump_frame"] == 7


def test_late_arrivals_are_excluded_from_sample():
    counter = make_counter()
    monitor = AccessJourneyMonitor(
        zone_roles=counter.zone_roles, access="Oeste", admission_end_frame=2)
    step(counter, monitor, 1, [box(7, 5, 10)])
    step(counter, monitor, 2, [box(7, 5, 10)])
    step(counter, monitor, 3, [box(7, 20, 10)])
    result = monitor.finish(3, counter.counting_events)
    assert result["journeys"] == []
    assert result["totals"]["excluded_after_admission"] == 1


def test_package_and_summary_exports(tmp_path):
    counter = make_counter()
    monitor = AccessJourneyMonitor(zone_roles=counter.zone_roles, access="Oeste", fps=30)
    step(counter, monitor, 1, [box(7, 5, 10)])
    step(counter, monitor, 2, [box(7, 5, 10)])
    step(counter, monitor, 3, [box(7, 20, 10)])
    monitor.finish(3, counter.counting_events)
    summary = tmp_path / "journeys.csv"
    package = tmp_path / "package.json"
    monitor.write_summary_csv(summary)
    monitor.write_package_json(package, {"run_id": "test"})
    with summary.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["journey_number"] == "1"
    payload = json.loads(package.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["selection"]["ordering"] == "frame,y,x,track_id"
    assert payload["run"]["run_id"] == "test"
    assert payload["totals"]["journeys"] == 1


def test_admission_window_includes_its_final_frame():
    counter = make_counter()
    monitor = AccessJourneyMonitor(
        zone_roles=counter.zone_roles, access="Oeste", admission_end_frame=3)
    step(counter, monitor, 1, [box(7, 5, 10)])
    step(counter, monitor, 2, [box(7, 5, 10)])
    step(counter, monitor, 3, [box(7, 20, 10)])
    result = monitor.finish(3, counter.counting_events)
    assert len(result["journeys"]) == 1
    assert result["totals"]["excluded_after_admission"] == 0


def test_journey_run_id_is_deterministic_for_the_same_inputs():
    from carcounter.journey_runtime import new_journey_run_id

    first = {"video": "a", "frames": [1, 2], "options": {"x": 1}}
    second = {"options": {"x": 1}, "frames": [1, 2], "video": "a"}
    assert new_journey_run_id(first) == new_journey_run_id(second)
    assert new_journey_run_id(first) != new_journey_run_id({**first, "frames": [1, 3]})
    assert new_journey_run_id(first).startswith("run-")


def test_followup_requires_and_extends_frame_coverage():
    from argparse import Namespace
    from carcounter.journey_runtime import prepare_journey_frame_plan

    args = Namespace(journey_admission_frames=10, journey_followup_frames=20, max_frames=None)
    prepare_journey_frame_plan(args)
    assert args.max_frames == 30

    args = Namespace(journey_admission_frames=10, journey_followup_frames=20, max_frames=29)
    try:
        prepare_journey_frame_plan(args)
    except SystemExit as error:
        assert "admisión + seguimiento" in str(error)
    else:
        raise AssertionError("debió exigir cobertura de seguimiento")

    args = Namespace(journey_admission_frames=None, journey_followup_frames=20, max_frames=30)
    try:
        prepare_journey_frame_plan(args)
    except SystemExit as error:
        assert "requiere" in str(error)
    else:
        raise AssertionError("debió requerir la ventana de admisión")
