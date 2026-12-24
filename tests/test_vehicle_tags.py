import cv2
import pytest

from carcounter import study_report, vehicle_tags, viewer_scene
from carcounter.viewer_server import Studies
from tests import test_viewer
from tests.test_viewer import FLIGHT

root = test_viewer.root


@pytest.fixture
def run(root):
    folder = test_viewer._run(root, tracks=(5, 55))
    viewer_scene.prepare(FLIGHT, folder.name, root)
    return root, folder, root / "video.mp4"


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
