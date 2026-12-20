"""Regresiones de M8: panel provisional en vivo y errores degradados explícitos."""

import threading

import cv2
import numpy as np
import pytest

from carcounter.identity_flow import appearance_signal, optical_flow_signal
from carcounter.identity_recovery import RISK_WARNINGS
from carcounter.identity_signals import evaluate_candidate
from carcounter.journey_render import JourneyOverlay


def _frame(value=255):
    return np.full((80, 120, 3), value, dtype=np.uint8)


def _panel_text_probe(overlay):
    canvas = np.zeros((600, 300, 3), dtype=np.uint8)
    overlay.frame_number = 1
    overlay.statuses = {}
    overlay.draw_panel(canvas, x0=0, width=300)
    return canvas


def test_m8_live_panel_is_labeled_provisional_and_offline_is_not():
    live = JourneyOverlay(provisional=True)
    offline = JourneyOverlay()
    assert live.provisional is True
    assert offline.provisional is False
    # el rotulo se dibuja sin error en ambos modos
    _panel_text_probe(live)
    _panel_text_probe(offline)


def test_m8_runtime_overlay_is_provisional():
    from types import SimpleNamespace
    from carcounter.journey_runtime import build_journey_overlay
    args = SimpleNamespace(journey_render=True, journey_access="oeste",
                           journey_trail_length=10, journey_render_style="full")
    overlay = build_journey_overlay(args, fps=30.0, start_frame=1)
    assert overlay.provisional is True


def test_m8_draw_error_counts_degraded_frames():
    from carcounter.journey_runtime import update_journey_overlay

    class BrokenOverlay:
        def update(self, *args, **kwargs):
            raise RuntimeError("fallo de dibujo")

    overlay = BrokenOverlay()
    monitor = type("M", (), {"journeys": {}, "track_to_journey": {}, "frame_offset": 0})()
    counter = type("C", (), {"counting_events": []})()
    update_journey_overlay(_frame(), overlay, monitor, counter, 1, [])
    update_journey_overlay(_frame(), overlay, monitor, counter, 2, [])
    assert overlay.degraded == 2
    assert "fallo de dibujo" in overlay.degraded_error


def test_m8_frame_provider_error_is_not_confused_with_absence():
    def failing_provider(frame):
        raise IOError("video corrupto")

    def absent_provider(frame):
        return None

    row = {"x": 30, "y": 30, "x1": 20, "y1": 20, "x2": 40, "y2": 40}
    settings = {"max_flow_frames": 90, "min_texture_points": 4}
    degraded = optical_flow_signal(failing_provider, 1, row, 5, row, settings)
    absent = optical_flow_signal(absent_provider, 1, row, 5, row, settings)
    assert degraded["status"] == "frame_error"
    assert "video corrupto" in degraded["detail"]
    assert absent["status"] == "no_frames"
    degraded_app = appearance_signal(failing_provider, 1, row, 5, row)
    assert degraded_app["status"] == "frame_error"


def _candidate_fixture():
    ended = {
        "track_id": 1, "group": "ligeros", "class": "car",
        "end_fit": (10.0, 20.0, 1.0, 1.0, 0.0), "last_frame": 22,
        "last_row": {"x": 30, "y": 20, "x1": 20, "y1": 10, "x2": 40, "y2": 30},
        "size_end": (20.0, 20.0), "rows": [],
    }
    candidate = {
        "track_id": 2, "group": "ligeros", "class": "car", "first_frame": 25,
        "observations": 8, "start_fit": (35.0, 20.0, 1.0, 1.0, 0.0),
        "first_row": {"x": 33, "y": 20, "x1": 23, "y1": 10, "x2": 43, "y2": 30},
        "size_start": (20.0, 20.0), "rows": [],
    }
    settings = {
        "min_candidate_observations": 5, "max_projection_error_px": 40.0,
        "min_speed_px_per_frame": 0.5, "max_direction_degrees": 45.0,
        "max_speed_ratio": 2.5, "max_size_ratio": 2.0, "min_overlap_iou": 0.1,
        "max_overlap_error_px": 40.0, "max_flow_frames": 90,
        "min_texture_points": 4, "flow_warning_px": 12.0,
    }
    return ended, candidate, settings


def test_m8_degraded_flow_derives_to_review():
    def failing_provider(frame):
        raise IOError("lectura rota")

    ended, candidate, settings = _candidate_fixture()
    result = evaluate_candidate(ended, candidate, settings,
                                frame_provider=failing_provider)
    assert "flujo_degradado" in result["warnings"]
    assert result["evidence"]["flow"]["status"] == "frame_error"
    assert "flujo_degradado" in RISK_WARNINGS


def test_m8_working_provider_keeps_normal_status():
    frames = {number: _frame(100 + number) for number in range(1, 40)}
    ended, candidate, settings = _candidate_fixture()
    result = evaluate_candidate(ended, candidate, settings,
                                frame_provider=lambda frame: frames.get(frame))
    assert result["evidence"]["flow"]["status"] != "frame_error"
    assert "flujo_degradado" not in result["warnings"]


def test_m8_crop_write_failure_raises(tmp_path, monkeypatch):
    from carcounter import journey_audit_video

    monkeypatch.setattr(cv2, "imwrite", lambda *args, **kwargs: False)
    case = {
        "journey_number": 1, "track_id": 1, "focus_kind": "corte", "focus_frame": 3,
        "incidents": [{
            "kind": "corte", "frame": 3,
            "moments": {"durante": {"relative_frame": 3, "source_frame": 3, "track_id": 1,
                                    "observed": True, "bbox": (30, 30, 60, 60), "role": "original",
                                    "center_x": 45, "center_y": 45}},
        }],
    }
    video = tmp_path / "video.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (120, 80))
    for _ in range(6):
        writer.write(_frame())
    writer.release()
    with pytest.raises(RuntimeError, match="No se pudo escribir el recorte"):
        journey_audit_video.export_case_media(case, video, {}, tmp_path / "out")


def test_m8_clip_writer_failure_raises(tmp_path, monkeypatch):
    from carcounter import journey_audit_video

    class BrokenWriter:
        def __init__(self, *args, **kwargs):
            pass

        def isOpened(self):
            return False

        def write(self, frame):
            pass

        def release(self):
            pass

    case = {
        "journey_number": 1, "track_id": 1, "focus_kind": "corte", "focus_frame": 3,
        "incidents": [{
            "kind": "corte", "frame": 3,
            "moments": {"durante": {"relative_frame": 3, "source_frame": 3, "track_id": 1,
                                    "observed": True, "bbox": (30, 30, 60, 60), "role": "original",
                                    "center_x": 45, "center_y": 45}},
        }],
    }
    video = tmp_path / "video.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (120, 80))
    for _ in range(6):
        writer.write(_frame())
    writer.release()
    monkeypatch.setattr(cv2, "VideoWriter", BrokenWriter)
    with pytest.raises(RuntimeError, match="No se pudo abrir el clip"):
        journey_audit_video.export_case_media(
            case, video, {}, tmp_path / "out", clips=True, clip_window=1)


def test_m8_unreadable_frames_inside_clip_span_are_reported(tmp_path, monkeypatch):
    from carcounter import journey_audit_video

    video = tmp_path / "video.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (120, 80))
    for _ in range(8):
        writer.write(_frame())
    writer.release()

    original_get = journey_audit_video.VideoAccessor.get

    def patched_get(self, frame):
        if frame == 3:
            return None  # cuadro ilegible en medio del tramo
        return original_get(self, frame)

    monkeypatch.setattr(journey_audit_video.VideoAccessor, "get", patched_get)
    case = {
        "journey_number": 1, "track_id": 1, "focus_kind": "corte", "focus_frame": 4,
        "incidents": [{
            "kind": "corte", "frame": 4,
            "moments": {"durante": {"relative_frame": 4, "source_frame": 4, "track_id": 1,
                                    "observed": True, "bbox": (30, 30, 60, 60), "role": "original",
                                    "center_x": 45, "center_y": 45}},
        }],
    }
    media = journey_audit_video.export_case_media(
        case, video, {}, tmp_path / "out", clips=True, clip_window=2)
    assert media.get("degraded") is True
    assert 3 in media["unreadable_frames"]


def test_m8_thread_exceptions_fail_the_suite_configuration():
    import configparser
    from pathlib import Path

    config = configparser.ConfigParser()
    config.read(Path(__file__).resolve().parent.parent / "pytest.ini")
    filters = config["pytest"]["filterwarnings"]
    assert "PytestUnhandledThreadExceptionWarning" in filters
