"""Las calles marcadas siguen a la cámara y las cajas quedan en el cuadro del video."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from carcounter import runtime
from carcounter.camera_path import CameraLost, CameraPath, open_camera_path
from carcounter.counting import VehicleCounter
from carcounter.journey_replay import replay_counter
from carcounter.profiler import Profiler
from tests.test_take_review import _ground


@pytest.fixture(scope="module")
def ground():
    return _ground(12)


def _seen(ground, matrix):
    return cv2.warpPerspective(ground, matrix, (640, 480), borderMode=cv2.BORDER_REFLECT)


def _drift(step):
    return np.float64([[1 + step * 2e-4, -step * 3e-4, step * 1.5], [step * 3e-4, 1, -step], [step * 1e-7, 0, 1]])


def test_points_return_to_the_marked_frame(ground):
    camera = CameraPath(ground, 7)
    for step in range(0, 25, 2):
        camera.update(_seen(ground, _drift(step)))
        for point in ((120, 90), (500, 400)):
            now = cv2.perspectiveTransform(np.float64([[point]]), _drift(step))[0, 0]
            assert camera.to_reference(*now) == pytest.approx(point, abs=.5)
            assert camera.to_frame({"a": [point]})["a"][0] == pytest.approx(now, abs=1)
    assert camera.summary()["reference_frame"] == 7
    assert camera.summary()["max_shift_px"] > 30
    assert camera.to_frame({}) == {}


def test_short_gap_keeps_the_last_position_and_a_new_framing_stops(ground):
    camera = CameraPath(ground, patience=2)
    camera.update(_seen(ground, _drift(6)))
    before = camera.to_reference(300, 200)
    other = _ground(99)
    camera.update(other)
    camera.update(other)
    assert camera.to_reference(300, 200) == before
    camera.update(_seen(ground, _drift(6)))
    for _ in range(2):
        camera.update(other)
    with pytest.raises(CameraLost):
        camera.update(other)
    assert camera.summary()["frames_without_estimate"] == 5


def test_a_first_frame_from_another_place_is_rejected(ground):
    with pytest.raises(CameraLost):
        CameraPath(ground).update(_ground(99))


def test_flat_reference_and_unmarked_profile_are_rejected():
    with pytest.raises(CameraLost):
        CameraPath(np.zeros((200, 200, 3), np.uint8))
    with pytest.raises(ValueError, match="calles marcadas"):
        open_camera_path({}, "video.mp4", 30)


def _process(frame, counter, camera, mode, *, number=1, no_save=True, zones=None, exclusions=None, lines=()):
    state = {"profiler": Profiler(), "fn_kwargs": {}, "consecutive_errors": 0}
    args = SimpleNamespace(headless=True, no_save=no_save, serve=False, demo_mode=False, show_fps=False)
    return runtime.process_frame(
        frame, frame_count=number, counter=counter, cfg={"counting_mode": mode}, args=args, detect_state=state,
        fps_samples=deque(maxlen=30), zones_np=zones or {}, exclusion_np=exclusions or {},
        counting_lines=list(lines), use_sahi=False, heatmap=None, vid_w=640, total_frames=9, camera=camera)[0]


@pytest.mark.parametrize("follow", [False, True])
def test_counting_uses_the_marked_place(monkeypatch, ground, follow):
    """El auto está quieto fuera de la zona; solo la cámara se mueve."""
    zone = {"O1": np.array([[300, 150], [340, 150], [340, 240], [300, 240]], np.int32)}
    counter = VehicleCounter(zone, [], frame_size=(640, 480))
    camera = CameraPath(ground) if follow else None
    detect = Mock()
    monkeypatch.setattr(runtime, "detect_and_track", detect)
    for number, step in enumerate(range(0, 25, 4), 1):
        place = cv2.perspectiveTransform(np.float64([[[275, 220]]]), _drift(step))[0, 0]
        x, y = (int(value) for value in place - 10)
        detect.return_value = [(x, y, x + 20, y + 20, 1, "car")]
        boxes = _process(_seen(ground, _drift(step)), counter, camera, "zones",
                         number=number, zones=zone, exclusions=zone)
    assert boxes[0][0] == x
    assert (counter.tracks_info[1]["origin"] is None) == follow
    used = detect.call_args.kwargs
    assert (abs(used["exclusion_np"]["O1"][0][0] - 300) > 20 if follow else "exclusion_np" not in used)


def test_lines_and_trails_are_drawn_where_the_street_is(monkeypatch, ground):
    camera, drawn = CameraPath(ground), Mock()
    monkeypatch.setattr(runtime, "detect_and_track", Mock(return_value=[(100, 100, 120, 120, 1, "car")]))
    monkeypatch.setattr(runtime, "draw_lines", drawn)
    line = {"name": "Cruce", "pt1": (50, 60), "pt2": (90, 60), "tolerance": 15}
    counter = VehicleCounter({}, [line])
    _process(_seen(ground, _drift(20)), counter, camera, "lines", no_save=False, lines=[line])
    moved = drawn.call_args.args[1][0]
    expected = cv2.perspectiveTransform(np.float64([[(50, 60)]]), _drift(20))[0, 0]
    assert moved["pt1"] == pytest.approx(expected, abs=1.5)
    assert moved["name"] == "Cruce" and line["pt1"] == (50, 60)
    assert counter.trails[1][0] != (110, 110)


def test_a_run_that_followed_the_camera_is_not_replayed_with_fixed_lines():
    with pytest.raises(ValueError, match="siguió la cámara"):
        replay_counter({"settings": {"follow_camera": True}}, [], frame_size=(10, 10))
