import csv
import json
import math
import signal

import cv2
import numpy as np
import pytest

from carcounter.journey_render import (
    JourneyOverlay, RenderTransform, journey_color, journey_status_at,
    load_journey_package, runtime_observations,
)
from carcounter.journey_video import prepare_render_rows, render_access_journey_video
from main import build_parser


def observation(number, x, y, kind="original"):
    return {
        "track_id": 70 + number, "journey_number": number, "kind": kind,
        "x": x, "y": y, "bbox": (x - 4, y - 4, x + 4, y + 4), "class": "car",
    }


def test_journey_color_is_stable_and_transform_respects_crop_and_scale():
    assert journey_color(3) == journey_color(3)
    assert journey_color(1) != journey_color(2)
    with pytest.raises(ValueError, match="positivo"):
        journey_color(0)

    transform = RenderTransform(crop=(10, 20, 110, 120), scale=0.5)
    assert transform.output_size(200, 200) == (50, 50)
    assert transform.point(20, 40) == (5, 10)
    assert transform.box((20, 40, 30, 60)) == (5, 10, 10, 20)
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    assert transform.apply(frame).shape[:2] == (50, 50)
    with pytest.raises(ValueError, match="recorte"):
        RenderTransform(crop=(20, 20, 20, 30))


def test_overlay_interrupts_trail_marks_loss_and_does_not_invent_positions():
    overlay = JourneyOverlay(show_panel=False, trail_length=10)
    overlay.update(1, [observation(1, 10, 10)], {}, source_frame=101)
    overlay.update(2, [observation(1, 12, 10)], {}, source_frame=102)
    overlay.update(3, [], {}, source_frame=103)

    assert overlay.current_observations == {}
    assert overlay.lost_mark_count(1) == 1
    assert len(overlay.trail_segments(1)) == 1

    overlay.update(4, [observation(1, 30, 10)], {}, source_frame=104)
    segments = overlay.trail_segments(1)
    assert len(segments) == 2
    assert segments[0] == [(10, 10), (12, 10)]
    assert segments[1] == [(30, 10)]

    frame = np.zeros((60, 80, 3), dtype=np.uint8)
    overlay.draw(frame)
    assert frame.sum() > 0


def test_overlay_closes_registered_end_without_false_loss_mark():
    journeys = {1: {"analysis_end_frame": 2, "end_reason": "exit_registered"}}
    overlay = JourneyOverlay(show_panel=False, trail_length=10, journeys=journeys)
    overlay.update(1, [observation(1, 10, 10)], {})
    overlay.update(2, [observation(1, 12, 10)], {})
    overlay.update(3, [], {})
    assert overlay.lost_mark_count(1) == 0

    lost = JourneyOverlay(show_panel=False, trail_length=10, journeys={
        1: {"analysis_end_frame": 2, "end_reason": "track_lost"},
    })
    lost.update(1, [observation(1, 10, 10)], {})
    lost.update(2, [observation(1, 12, 10)], {})
    lost.update(3, [], {})
    assert lost.lost_mark_count(1) == 1


def test_overlay_keeps_simultaneous_proposed_association_as_separate_series():
    overlay = JourneyOverlay(show_panel=False, trail_length=10)
    candidate = dict(observation(1, 50, 10, kind="candidato"), track_id=99)
    next_candidate = dict(observation(1, 52, 10, kind="candidato"), track_id=99)
    overlay.update(1, [observation(1, 10, 10)], {})
    overlay.update(2, [observation(1, 12, 10), candidate], {})
    assert len(overlay.current_observations) == 2
    overlay.update(3, [next_candidate], {})

    segments = overlay.trail_segments(1)
    assert [(10, 10), (12, 10)] in segments
    assert [(50, 10), (52, 10)] in segments
    assert not any((12, 10) in segment and (50, 10) in segment for segment in segments)


def test_overlay_spreads_close_numbered_labels():
    overlay = JourneyOverlay(show_panel=False)
    overlay.update(1, [observation(1, 30, 30), observation(2, 30, 30)], {})
    positions = overlay._spread_current_labels(100, 60, 8)
    first, second = sorted(positions.values())
    assert math.hypot(second[0] - first[0], second[1] - first[1]) >= 18


def test_overlay_distinguishes_proposed_from_accepted_positions():
    proposed = JourneyOverlay(show_panel=False)
    accepted = JourneyOverlay(show_panel=False)
    proposed.update(1, [observation(1, 30, 30, kind="association_proposed")], {})
    accepted.update(1, [observation(1, 30, 30, kind="original")], {})
    proposed_frame = np.zeros((60, 60, 3), dtype=np.uint8)
    accepted_frame = np.zeros((60, 60, 3), dtype=np.uint8)
    proposed.draw(proposed_frame)
    accepted.draw(accepted_frame)

    proposed_core = proposed_frame[26:35, 26:35].mean()
    accepted_core = accepted_frame[26:35, 26:35].mean()
    assert proposed_core < accepted_core


def test_journey_status_separates_exit_interruption_and_video_end():
    row = {"admission_frame": 2, "exit_frame": 8, "exit_destination": "Este"}
    assert journey_status_at(row, 7)["key"] == "transit"
    assert journey_status_at(row, 7)["destination"] == ""
    assert journey_status_at(row, 8)["key"] == "exit"
    assert journey_status_at(row, 8)["destination"] == "Este"

    lost = {"admission_frame": 2, "exit_frame": "", "end_reason": "track_lost",
            "last_observation_frame": 9}
    assert journey_status_at(lost, 9)["key"] == "transit"
    assert journey_status_at(lost, 10)["key"] == "interruption"

    ended = {"admission_frame": 2, "exit_frame": "", "end_reason": "video_end",
             "last_observation_frame": 12}
    assert journey_status_at(ended, 12)["key"] == "video_end"
    assert journey_status_at({"admission_frame": 5}, 4)["key"] == "pending"


def test_prepare_render_rows_clips_to_admission_and_analysis_end():
    journeys = {1: {"track_id": 7, "journey_number": 1, "admission_frame": 2, "analysis_end_frame": 3}}
    rows = [
        {"track_id": 7, "journey_number": 1, "frame": 1, "x": 1, "y": 2},
        {"track_id": 7, "journey_number": 1, "frame": 2, "x": 2, "y": 2},
        {"track_id": 7, "journey_number": 1, "frame": 3, "x": 3, "y": 2},
        {"track_id": 9, "journey_number": 1, "frame": 4, "x": 4, "y": 2, "kind": "candidato"},
        {"track_id": 8, "journey_number": None, "frame": 2, "x": 5, "y": 2},
    ]
    prepared = prepare_render_rows(rows, journeys)
    assert [(row["frame"], row.get("kind", "original")) for row in prepared] == [
        (2, "original"), (3, "original"), (4, "candidato"),
    ]


def test_journey_package_rejects_duplicate_numbers(tmp_path):
    path = tmp_path / "package.json"
    path.write_text(json.dumps({"journeys": [
        {"journey_number": 1}, {"journey_number": 1},
    ]}), encoding="utf-8")
    with pytest.raises(ValueError, match="repetidos"):
        load_journey_package(path)


def write_render_fixture(root, frames=20, fps=10.0, size=(320, 180)):
    video = root / "input.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert writer.isOpened()
    width, height = size
    for frame_number in range(1, frames + 1):
        image = np.full((height, width, 3), 25 + frame_number, dtype=np.uint8)
        writer.write(image)
    writer.release()

    observations = root / "observations.csv"
    fields = ["run_id", "frame", "source_frame", "time_seconds", "source_time_seconds",
              "track_id", "journey_number", "x", "y", "x1", "y1", "x2", "y2", "class", "group"]
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        for frame in range(1, frames + 1):
            if frame <= 7:
                x, y = 20 + frame * 4, 80
                writer.writerow(["run-render", frame, frame, (frame - 1) / fps, (frame - 1) / fps,
                                 7, 1, x, y, x - 5, y - 5, x + 5, y + 5, "car", "ligeros"])
            if frame >= 5:
                x, y = 180 + frame, 95
                writer.writerow(["run-render", frame, frame, (frame - 1) / fps, (frame - 1) / fps,
                                 8, 2, x, y, x - 5, y - 5, x + 5, y + 5, "car", "ligeros"])

    package = {
        "schema_version": 1,
        "selection": {"access": "Oeste"},
        "events": [],
        "journeys": [
            {"journey_number": 1, "track_id": 7, "admission_frame": 1,
             "status": "incomplete", "end_reason": "track_lost", "exit_frame": "",
             "last_observation_frame": 7, "analysis_end_frame": 7, "exit_destination": ""},
            {"journey_number": 2, "track_id": 8, "admission_frame": 5,
             "status": "exit_counted", "end_reason": "exit_registered", "exit_frame": 18,
             "last_observation_frame": 20, "analysis_end_frame": 18, "exit_destination": "Este"},
        ],
        "totals": {},
        "run": {
            "run_id": "run-render", "start_frame": 1, "processed_frames": frames,
            "config_snapshot": {"zones": {"oeste": [[5, 5], [80, 5], [80, 120], [5, 120]]}},
        },
    }
    package_path = root / "package.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    return video, observations, package_path


def test_offline_render_preserves_speed_counts_and_is_playable(tmp_path):
    video, observations, package = write_render_fixture(tmp_path)
    output = tmp_path / "render.mp4"
    report = tmp_path / "render.json"
    result = render_access_journey_video(
        video_path=video, observations_path=observations, journey_package_path=package,
        output_path=output, output_json=report, max_frames=20, frame_step=2, style="full",
    )

    assert result["status"] == "completed"
    assert result["frames_read"] == 20
    assert result["frames_written"] == 10
    assert result["output_fps"] == 5.0
    assert result["output_probe"]["fps"] == pytest.approx(5.0)
    assert result["output_probe"]["frames"] == 10
    assert result["output_frame_count_matches"]
    assert result["package_outcomes"]["exit_counted"] == 1
    assert result["package_outcomes"]["interruption"] == 1
    assert result["panel_status_counts"]["exit"] == 1
    assert result["panel_status_counts"]["interruption"] == 1
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["frame_equivalence"] == "relative_frame = source_frame - frame_offset"


def test_offline_render_applies_crop_scale_and_cancellation(tmp_path):
    video, observations, package = write_render_fixture(tmp_path)
    output = tmp_path / "crop.mp4"
    result = render_access_journey_video(
        video_path=video, observations_path=observations, journey_package_path=package,
        output_path=output, max_frames=20, frame_step=1, style="clean",
        crop=(10, 20, 210, 120), scale=0.5,
    )
    assert result["status"] == "completed"
    capture = cv2.VideoCapture(str(output))
    assert int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) == 100
    assert int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 50
    capture.release()

    cancelled_output = tmp_path / "cancelled.mp4"
    cancelled = render_access_journey_video(
        video_path=video, observations_path=observations, journey_package_path=package,
        output_path=cancelled_output, max_frames=20, style="clean",
        progress_callback=lambda written, _source: written < 2,
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["frames_written"] == 2
    assert cancelled["output_probe"]["readable"]


def test_offline_render_can_reserve_panel_outside_video(tmp_path):
    video, observations, package = write_render_fixture(tmp_path)
    output = tmp_path / "side-panel.mp4"
    result = render_access_journey_video(
        video_path=video, observations_path=observations, journey_package_path=package,
        output_path=output, max_frames=4, frame_step=1, style="clean",
        crop=(10, 20, 210, 120), scale=0.5, side_panel=True,
    )
    assert result["video_width"] == 100
    assert result["side_panel_width"] == 280
    assert result["output_width"] == 380
    capture = cv2.VideoCapture(str(output))
    assert int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) == 380
    assert int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 50
    capture.release()


def test_offline_render_diagnoses_writer_open_failure(tmp_path, monkeypatch):
    video, observations, package = write_render_fixture(tmp_path)

    class BrokenWriter:
        def __init__(self, *args, **kwargs):
            pass

        def isOpened(self):
            return False

        def release(self):
            pass

    monkeypatch.setattr("carcounter.journey_video.cv2.VideoWriter", BrokenWriter)
    with pytest.raises(RuntimeError, match="codec=mp4v"):
        render_access_journey_video(
            video_path=video, observations_path=observations, journey_package_path=package,
            output_path=tmp_path / "broken.mp4", max_frames=2, style="clean",
        )


def test_runtime_observations_only_exports_numbered_journeys():
    class Monitor:
        track_to_journey = {7: 1}

    rows = runtime_observations([
        (10, 20, 20, 30, 7, "car"), (30, 20, 40, 30, 8, "car"),
    ], Monitor())
    assert len(rows) == 1
    assert rows[0]["journey_number"] == 1
    assert rows[0]["x"] == 15
    assert rows[0]["kind"] == "original"


def test_runtime_overlay_error_does_not_stop_counting_loop():
    from carcounter.journey_runtime import update_journey_overlay

    class BrokenOverlay:
        def update(self, *args, **kwargs):
            raise RuntimeError("fallo de dibujo")

    class Monitor:
        frame_offset = 0

    update_journey_overlay(np.zeros((10, 10, 3), dtype=np.uint8), BrokenOverlay(), Monitor(),
                           counter=type("Counter", (), {"counting_events": []})(),
                           frame_number=1, tracked_boxes=[])


def test_render_cli_defers_sigint_until_after_write_and_restores_handler(monkeypatch):
    import scripts.render_access_journeys as cli

    installed = []
    def fake_signal(_signum, handler):
        installed.append(handler)
        return "previous-handler"

    def fake_render(**kwargs):
        callback = kwargs["progress_callback"]
        assert callback(1, 1) is True
        installed[-1](signal.SIGINT, None)
        with pytest.raises(KeyboardInterrupt):
            callback(2, 2)
        return {
            "status": "cancelled", "frames_written": 1, "frames_read": 1,
            "render_start_frame": 1, "output_fps": 5.0,
            "frame_equivalence": "relative_frame = source_frame - frame_offset",
        }

    monkeypatch.setattr(cli.signal, "signal", fake_signal)
    monkeypatch.setattr(cli, "render_access_journey_video", fake_render)
    code = cli.main([
        "--video", "input.mp4", "--observations", "obs.csv",
        "--journey-package", "package.json", "--output", "render.mp4",
    ])
    assert code == 130
    assert installed[-1] == "previous-handler"


def test_parser_accepts_journey_render_options():
    args = build_parser().parse_args([
        "--journey-render", "--journey-render-style", "clean", "--journey-trail-length", "30",
    ])
    assert args.journey_render
    assert args.journey_render_style == "clean"
    assert args.journey_trail_length == 30
