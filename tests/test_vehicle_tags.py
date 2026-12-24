import csv
import json

import cv2
import numpy as np
import pytest

from carcounter import projects, study_report, vehicle_tags, viewer_scene
from carcounter.viewer_server import Studies

FLIGHT = "acme/cruce/vuelo"


@pytest.fixture
def run(tmp_path):
    root = tmp_path / "clients"
    projects.create_client("acme", name="Acme", root=root)
    projects.create_project("acme/cruce", name="Cruce", site_type="street", root=root)
    projects.create_flight(FLIGHT, root=root)
    folder = projects.new_run_dir(FLIGHT, "prueba", root=root)
    video = tmp_path / "video.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    rows = []
    for index in range(40):
        image, x = np.full((240, 320, 3), 90, np.uint8), 40 + 4 * index
        cv2.rectangle(image, (x - 12, 94), (x + 12, 106), (20, 20, 220), -1)
        writer.write(image)
        for track in (5, 55):
            rows.append({"frame": index + 1, "source_frame": index + 1, "track_id": track, "x1": x - 12, "y1": 94,
                         "x2": x + 12, "y2": 106, "group": "ligeros"})
    writer.release()
    with open(folder / viewer_scene.POSITIONS, "w", newline="") as stream:
        table = csv.DictWriter(stream, rows[0])
        table.writeheader()
        table.writerows(rows)
    (folder / viewer_scene.JOURNEYS).write_text(json.dumps(
        {"journeys": [], "run": {"start_frame": 1, "processed_frames": 40, "source_fps": 30.0}}))
    projects.write_run_record(folder, FLIGHT, [], profile=None, video=str(video))
    viewer_scene.prepare(FLIGHT, folder.name, root)
    return root, folder, video


def test_tag_keeps_three_crops_with_the_vehicle(run):
    root, folder, _ = run
    saved = Studies(root).tag(FLIGHT, folder.name, 5, "taxi")
    assert saved == {"tags": {5: "taxi"}, "note": ""}
    pictures = sorted((folder / vehicle_tags.CROPS).glob("taxi-5-*.png"))
    assert len(pictures) == 3
    blue, _, red = cv2.imread(str(pictures[0]))[26, 26]
    assert red > 150 > blue


def test_changing_or_removing_a_tag_only_touches_its_own_crops(run):
    root, folder, _ = run
    studies = Studies(root)
    studies.tag(FLIGHT, folder.name, 5, "taxi")
    studies.tag(FLIGHT, folder.name, 55, "oficial")
    studies.tag(FLIGHT, folder.name, 5, "ambulancia")
    names = [path.name.rsplit("-", 1)[0] for path in (folder / vehicle_tags.CROPS).iterdir()]
    assert sorted(set(names)) == ["ambulancia-5", "oficial-55"] and len(names) == 6
    assert studies.tag(FLIGHT, folder.name, 5, "")["tags"] == {55: "oficial"}
    assert vehicle_tags.count(folder) == [("Vehículo oficial", 1)]
    assert len(list((folder / vehicle_tags.CROPS).iterdir())) == 3


def test_tag_is_kept_without_the_video(run):
    root, folder, video = run
    video.unlink()
    saved = Studies(root).tag(FLIGHT, folder.name, 5, "taxi")
    assert saved["tags"] == {5: "taxi"} and "sin recortes" in saved["note"]


def test_unknown_tags_and_vehicles_are_rejected(run):
    root, folder, _ = run
    for track, tag in ((5, "tractor"), (999, "taxi")):
        with pytest.raises(ValueError):
            Studies(root).tag(FLIGHT, folder.name, track, tag)
    assert vehicle_tags.load(folder) == {}


def test_report_mentions_tags_only_when_there_are_some():
    assert study_report.special_note([]) == ""
    assert "taxi: 2" in study_report.special_note([("Ambulancia", 1), ("Taxi", 2)])
