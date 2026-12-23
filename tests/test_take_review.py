"""Revisión de una toma: movimiento, cambio de encuadre, tamaño y veredicto."""
import json

import cv2
import numpy as np
import pytest

from carcounter import projects, take_review
from carcounter.street_marks import base_config
from carcounter.take_review import BAD, CAREFUL, GOOD

FACTS = {"width": 1920, "height": 1080, "seconds": 600}


def _ground(seed):
    rng, image = np.random.default_rng(seed), np.zeros((480, 640, 3), np.uint8)
    for x, y in rng.integers([0, 0], [640, 480], (900, 2)):
        cv2.circle(image, (int(x), int(y)), int(rng.integers(2, 9)), tuple(map(int, rng.integers(30, 255, 3))), -1)
    return image


@pytest.fixture(scope="module")
def grounds():
    return _ground(12), _ground(99)


def _shifted(image, px):
    return cv2.warpAffine(image, np.float32([[1, 0, px], [0, 1, 0]]), (640, 480), borderMode=cv2.BORDER_REFLECT)


def test_camera_measures_slow_drift(grounds):
    camera = take_review.camera_facts(lambda second: _shifted(grounds[0], second / 10), 121)
    assert camera["window_px"] == pytest.approx(3, abs=.5)
    assert camera["max_px"] == pytest.approx(12, abs=1)
    assert camera["same_until"] is None


def test_camera_finds_when_the_framing_changes(grounds):
    camera = take_review.camera_facts(lambda second: grounds[second > 300], 600)
    assert 297 <= camera["same_until"] <= 301
    assert "dividirlo en tramos" in take_review.verdict(FACTS, camera, take_review.vehicle_facts([[]]))[1][2]


def _shot(near):
    sides = [(20 + (near * 20 - 20) * row / 9, row) for row in range(10)]
    return [{"bbox": (col * 90, row * 100, col * 90 + side, row * 100 + side)} for side, row in sides for col in range(4)]


@pytest.mark.parametrize("near, level", [(1, GOOD), (2.2, CAREFUL), (14, BAD)])
def test_tilt_comes_from_near_and_far_sizes(near, level):
    vehicles = take_review.vehicle_facts([_shot(near)])
    camera = {"window_seconds": 30, "window_px": 1, "max_px": 2, "same_until": None}
    notes = take_review.verdict(FACTS, camera, vehicles)
    assert dict((topic, found) for topic, found, _ in notes)["Inclinación"] == level
    assert take_review.overall(notes) == level


def test_few_vehicles_do_not_pass():
    camera = {"window_seconds": 30, "window_px": 1, "max_px": 2, "same_until": None}
    assert take_review.overall(take_review.verdict(FACTS, camera, take_review.vehicle_facts([[], []]))) == BAD


def test_flight_without_profile_uses_the_aerial_model(tmp_path):
    projects.create_client("cliente", name="Cliente", root=tmp_path)
    projects.create_project("cliente/cruce", name="Cruce", site_type="street", root=tmp_path)
    projects.create_flight("cliente/cruce/vuelo", root=tmp_path)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    projects.add_item("cliente/cruce/vuelo", "video", video, root=tmp_path)
    base = base_config("cliente/cruce/vuelo", tmp_path)
    assert base["model_path"] == take_review.AERIAL_MODEL
    assert json.dumps(base["sahi"]) == '{"enabled": false}'
