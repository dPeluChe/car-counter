import csv
import json

from carcounter.journey_compare import compare_journey_run
from carcounter.journey_replay import (
    compare_sample_events, infer_frame_offset, read_correspondences,
    read_observation_rows, replay_counter, sample_events, sample_track_mapping,
)


def config():
    return {
        "counting_mode": "zones",
        "zones": {
            "west_in": [[0, 0], [10, 0], [10, 20], [0, 20]],
            "east_out": [[40, 0], [60, 0], [60, 20], [40, 20]],
        },
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste"},
            "east_out": {"role": "exit", "access": "Este"},
        },
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def write_reference_files(tmp_path):
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["cuadro_relativo", "cuadro_original", "auto", "tipo", "id_motor",
                         "x", "y", "x1", "y1", "x2", "y2", "clase"])
        positions = [(1, 5, 10), (2, 5, 10), (3, 20, 10), (4, 50, 10), (5, 50, 10)]
        for frame, x, y in positions:
            writer.writerow([frame, frame + 100, 1, "original", 10, x, y,
                             x - 2, y - 2, x + 2, y + 2, "car"])
    correspondences = tmp_path / "correspondencias.csv"
    correspondences.write_text(
        "numero,id_anterior,carril,cuadro_acceso,id_actual,error_px,muestras,alternativa_px\n"
        "1,99,A,3,10,0,5,20\n",
        encoding="utf-8",
    )
    return observations, correspondences


def load_fixture(tmp_path):
    observations, correspondences = write_reference_files(tmp_path)
    rows = read_observation_rows(observations)
    entries = read_correspondences(correspondences)
    return rows, entries


def expected_event(track_id=10, frame=5):
    return [{
        "event_id": 1, "track_id": track_id, "frame": frame,
        "source_frame": frame + 100, "mode": "zones", "route": "Oeste → Este",
        "class": "car", "group": "ligeros", "origin": "Oeste", "destination": "Este",
        "position": [50.0, 10.0], "origin_zone": "west_in", "destination_zone": "east_out",
    }]


def test_fixed_observations_replay_matches_frame_destination_and_is_deterministic(tmp_path):
    rows, entries = load_fixture(tmp_path)
    mapping = sample_track_mapping(rows, entries)
    first = replay_counter(config(), rows, frame_size=(100, 40), frame_offset=infer_frame_offset(rows))
    second = replay_counter(config(), rows, frame_size=(100, 40), frame_offset=infer_frame_offset(rows))
    first_events = sample_events(first, mapping)
    assert first_events == sample_events(second, mapping)
    assert first_events[0]["journey_number"] == 1
    assert first_events[0]["frame"] == 5
    assert first_events[0]["source_frame"] == 105
    report = compare_sample_events(first_events, expected_event(), mapping, reference_numbers={1})
    assert not report["different"]
    assert report["totals"]["matches"] == 1


def test_fixed_replay_reports_frame_and_destination_differences(tmp_path):
    rows, entries = load_fixture(tmp_path)
    mapping = sample_track_mapping(rows, entries)
    counter = replay_counter(config(), rows, frame_size=(100, 40), frame_offset=100)
    events = sample_events(counter, mapping)
    wrong_frame = compare_sample_events(events, expected_event(frame=4), mapping, reference_numbers={1})
    assert wrong_frame["totals"]["frame_mismatches"] == 1
    wrong_destination = expected_event()
    wrong_destination[0]["destination"] = "Norte"
    report = compare_sample_events(events, wrong_destination, mapping, reference_numbers={1})
    assert report["totals"]["destination_mismatches"] == 1


def reidentified(rows, delta=100):
    return [dict(row, track_id=row["track_id"] + delta) for row in rows]


def test_tracker_comparison_matches_by_frame_and_position_when_id_changes(tmp_path):
    reference_rows, entries = load_fixture(tmp_path)
    candidate_rows = reidentified(reference_rows)
    report = compare_journey_run(
        reference_rows, candidate_rows, entries,
        expected_event(track_id=10), expected_event(track_id=110),
    )
    assert report["totals"]["matched_entries"] == 1
    assert report["totals"]["exact_events"] == 1
    row = report["comparisons"][0]
    assert row["reference_track_id"] == 10
    assert row["candidate_track_id"] == 110
    assert row["position_overlap"]["median_error_px"] == 0.0


def test_tracker_comparison_reports_ties_missing_and_additional(tmp_path):
    reference_rows, entries = load_fixture(tmp_path)
    candidate_rows = reidentified(reference_rows)
    duplicate = [dict(row, track_id=row["track_id"] + 1) for row in candidate_rows]
    candidate_rows += duplicate
    candidate_rows.append(dict(candidate_rows[-1], track_id=999, journey_number=2))
    report = compare_journey_run(
        reference_rows, candidate_rows, entries,
        expected_event(track_id=10), expected_event(track_id=110),
    )
    assert report["totals"]["entry_ties"] == 1
    assert report["ties"][0]["journey_number"] == 1

    missing = compare_journey_run(reference_rows, [], entries, expected_event(), [])
    assert missing["totals"]["missing_entries"] == 1

    single = reidentified(reference_rows)
    single.append(dict(single[-1], track_id=999, journey_number=2, x=90, y=30))
    additional = compare_journey_run(reference_rows, single, entries, expected_event(), expected_event(track_id=110))
    assert additional["totals"]["additional_journeys"] == 1
    assert additional["additional_journeys"] == [{"journey_number": 2, "track_id": 999}]


def test_tracker_comparison_flags_multiple_events_instead_of_using_only_the_first(tmp_path):
    reference_rows, entries = load_fixture(tmp_path)
    candidate_rows = reidentified(reference_rows)
    first = expected_event(track_id=10)[0]
    repeated = dict(first, frame=8, destination="west_in")
    candidate_first = dict(expected_event(track_id=110)[0])
    report = compare_journey_run(
        reference_rows, candidate_rows, entries,
        [first], [candidate_first, dict(repeated, track_id=110)],
    )
    row = report["comparisons"][0]
    assert row["event_status"] == "multiple_events"
    assert row["reference_event_count"] == 1 and row["candidate_event_count"] == 2
    assert report["totals"]["multiple_event_journeys"] == 1
    assert report["different"]


def test_replay_rejects_fixed_sample_ids_missing_from_observations():
    rows = [{"frame": 1, "source_frame": 101, "track_id": 2, "journey_number": None,
             "x": 5, "y": 5, "x1": 3, "y1": 3, "x2": 7, "y2": 7, "class": "car", "kind": "original"}]
    entries = [{"number": 1, "track_id": 9, "access_frame": 1, "x": 5, "y": 5}]
    try:
        sample_track_mapping(rows, entries)
        raise AssertionError("debió rechazar la correspondencia sin observaciones")
    except ValueError as error:
        assert "IDs fijados" in str(error)


def test_observation_reader_rejects_duplicate_track_in_same_frame(tmp_path):
    row = {"frame": 1, "source_frame": 101, "track_id": 10, "journey_number": 1,
           "kind": "original", "x": 5, "y": 10, "x1": 3, "y1": 8, "x2": 7, "y2": 12,
           "class": "car"}
    path = tmp_path / "observations.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerows([row, dict(row)])
    try:
        read_observation_rows(path)
        raise AssertionError("debió rechazar la observación duplicada")
    except ValueError as error:
        assert "observación duplicada" in str(error)


def test_replay_rejects_inconsistent_source_frames(tmp_path):
    rows, _entries = load_fixture(tmp_path)
    rows[0]["source_frame"] += 1
    try:
        infer_frame_offset(rows)
    except ValueError as error:
        assert "source_frame" in str(error)
    else:
        raise AssertionError("debió rechazar source_frame inconsistente")


def test_correspondences_reject_duplicate_ids(tmp_path):
    path = tmp_path / "correspondencias.csv"
    path.write_text(
        "numero,id_anterior,carril,cuadro_acceso,id_actual\n"
        "1,99,A,3,10\n2,98,A,4,10\n",
        encoding="utf-8",
    )
    try:
        read_correspondences(path)
    except ValueError as error:
        assert "repetidos" in str(error)
    else:
        raise AssertionError("debió rechazar IDs repetidos")
