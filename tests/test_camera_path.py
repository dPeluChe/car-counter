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


def _ground(seed):
    rng, image = np.random.default_rng(seed), np.zeros((480, 640, 3), np.uint8)
    for x, y in rng.integers([0, 0], [640, 480], (900, 2)):
        cv2.circle(image, (int(x), int(y)), int(rng.integers(2, 9)), tuple(map(int, rng.integers(30, 255, 3))), -1)
    return image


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


@pytest.mark.parametrize("follow", [False, True])
def test_counting_uses_the_marked_place(monkeypatch, ground, follow):
    """El auto está quieto fuera de la zona; solo la cámara se mueve."""
    zone = {"O1": np.array([[300, 150], [340, 150], [340, 240], [300, 240]], np.int32)}
    counter = VehicleCounter(zone, [], frame_size=(640, 480))
    camera = CameraPath(ground) if follow else None
    seen = {}
    state = {"profiler": Profiler(), "fn_kwargs": {}, "consecutive_errors": 0}
    monkeypatch.setattr(runtime, "detect_and_track", lambda frame, **kwargs: seen.update(kwargs) or [
        (*(int(v) for v in seen["corner"]), *(int(v) + 20 for v in seen["corner"]), 1, "car")])
    for number, step in enumerate(range(0, 25, 4), 1):
        place = cv2.perspectiveTransform(np.float64([[[275, 220]]]), _drift(step))[0, 0]
        state["fn_kwargs"]["corner"] = place - 10
        boxes, _ = runtime.process_frame(
            _seen(ground, _drift(step)), frame_count=number, counter=counter, cfg={"counting_mode": "zones"},
            args=SimpleNamespace(headless=True, no_save=True, serve=False), detect_state=state,
            fps_samples=deque(maxlen=30), zones_np=zone, exclusion_np=zone, counting_lines=[], use_sahi=False,
            heatmap=None, vid_w=640, total_frames=9, camera=camera)
    assert boxes[0][0] == int(place[0] - 10)
    assert (counter.tracks_info[1]["origin"] is None) == follow
    assert (abs(seen["exclusion_np"]["O1"][0][0] - 300) > 20 if follow else "exclusion_np" not in seen)


def test_lines_and_trails_are_drawn_where_the_street_is(monkeypatch, ground):
    camera, drawn = CameraPath(ground), Mock()
    monkeypatch.setattr(runtime, "detect_and_track", Mock(return_value=[(100, 100, 120, 120, 1, "car")]))
    monkeypatch.setattr(runtime, "draw_lines", drawn)
    line = {"name": "Cruce", "pt1": (50, 60), "pt2": (90, 60), "tolerance": 15}
    counter = VehicleCounter({}, [line])
    runtime.process_frame(
        _seen(ground, _drift(20)), frame_count=1, counter=counter, cfg={"counting_mode": "lines"},
        args=SimpleNamespace(headless=True, no_save=False, serve=False, demo_mode=False, show_fps=False),
        detect_state={"profiler": Profiler(), "fn_kwargs": {}, "consecutive_errors": 0},
        fps_samples=deque(maxlen=30), zones_np={}, exclusion_np={}, counting_lines=[line], use_sahi=False,
        heatmap=None, vid_w=640, total_frames=9, camera=camera)
    moved = drawn.call_args.args[1][0]
    expected = cv2.perspectiveTransform(np.float64([[(50, 60)]]), _drift(20))[0, 0]
    assert moved["pt1"] == pytest.approx(expected, abs=1.5)
    assert moved["name"] == "Cruce" and line["pt1"] == (50, 60)
    assert counter.trails[1][0] != (110, 110)


def test_a_run_that_followed_the_camera_is_not_replayed_with_fixed_lines():
    with pytest.raises(ValueError, match="siguió la cámara"):
        replay_counter({"settings": {"follow_camera": True}}, [], frame_size=(10, 10))
