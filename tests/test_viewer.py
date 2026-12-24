"""Visor de estudios: alta y ubicación, relación video-mapa y escena de recorridos."""
import csv
import json
import math
import shutil

import cv2
import numpy as np
import pytest

from carcounter import projects, viewer_data, viewer_fit, viewer_scene
from carcounter.viewer_export import Exporter

ORIGIN = (20.0, -103.0)
FLIGHT = "acme/cruce/vuelo-1"


def _place(x, y, turn=0.3, scale=0.25):
    """Lugar real de un píxel con la cámara girada y a escala conocida."""
    east = scale * (x * math.cos(turn) + y * math.sin(turn)) - 100
    north = scale * (x * math.sin(turn) - y * math.cos(turn)) + 60
    lat = ORIGIN[0] + math.degrees(north / viewer_data.EARTH)
    lon = ORIGIN[1] + math.degrees(east / viewer_data.EARTH / math.cos(math.radians(ORIGIN[0])))
    return {"x": x, "y": y, "lat": lat, "lon": lon}


@pytest.fixture
def root(tmp_path):
    viewer_data.save_project({"client_name": "Acmé", "name": "Cruce", "site_type": "street",
                              "location": {"address": "Centro", "lat": 20, "lon": -103}}, tmp_path)
    projects.create_flight(FLIGHT, root=tmp_path)
    return tmp_path


def test_project_is_created_and_edited_without_losing_its_profiles(root):
    folder, data = projects.load("acme/cruce", root)
    data["profiles"], data["active_profile"] = {"v1": "profiles/v1.json"}, "v1"
    projects.write_json(folder, projects.PROJECT_FILE, data)
    (folder / viewer_data.MAP_FILE).write_text("{}")
    edit = {"ref": "acme/cruce", "name": "Cruce Norte", "site_type": "street",
            "location": {"address": "Centro", "lat": 20, "lon": -103}}
    assert viewer_data.save_project(edit, root) == "acme/cruce"
    assert (folder / viewer_data.MAP_FILE).is_file()
    viewer_data.save_project({**edit, "location": {"lat": 21, "lon": -103}}, root)
    after = projects.load("acme/cruce", root)[1]
    assert after["name"] == "Cruce Norte" and after["active_profile"] == "v1" and after["location"]["lat"] == 21
    assert not (folder / viewer_data.MAP_FILE).exists()


@pytest.mark.parametrize("change", [{"name": " "}, {"site_type": "otro"}, {"location": {"lat": 200, "lon": 0}}])
def test_project_rejects_bad_input(root, change):
    body = {"ref": "acme/cruce", "name": "Cruce", "site_type": "street", "location": {}}
    with pytest.raises(ValueError):
        viewer_data.save_project({**body, **change}, root)


@pytest.mark.parametrize("count", [3, 4, 5, 6, 8])
def test_georeference_recovers_scale_and_places(count):
    spots = [(100, 100), (1800, 150), (900, 1000), (1700, 950), (150, 900), (950, 80), (400, 500), (1300, 600)]
    found = viewer_data.georeference([_place(*spot) for spot in spots[:count]], ORIGIN)
    assert found["meters_per_pixel"] == pytest.approx(0.25, abs=1e-3)
    assert found["errors"] == ([None] * 3 if count == 3 else pytest.approx([0] * count, abs=0.1))
    target = _place(1000, 520)
    got = viewer_data.project(np.array(found["matrix"]), np.array([[1000, 520]]))[0]
    assert got == pytest.approx(viewer_data.to_meters(target["lat"], target["lon"], ORIGIN), abs=0.05)


def test_a_misplaced_point_has_the_largest_error():
    points = [_place(x, y) for x, y in ((100, 100), (1800, 150), (900, 1000), (1700, 950), (150, 900))]
    points[2]["lat"] += 0.0003
    errors = viewer_data.georeference(points, ORIGIN)["errors"]
    assert errors.index(max(errors)) == 2 and max(errors) > 20


def test_hand_alignment_matches_the_same_camera_and_is_saved(root):
    align = {"x": 1000, "y": 520, "turn": math.degrees(0.3), "scale": 0.25}
    viewer_data.save_place(FLIGHT, {"points": [], "streets": {}, "align": align}, root)
    found = viewer_data.aligned(viewer_data.load_place(FLIGHT, root)["align"])
    home, other = _place(1000, 520), _place(1500, 200)
    got = viewer_data.project(np.array(found["matrix"]), np.array([[1000, 520], [1500, 200]]))
    here = np.array(viewer_data.to_meters(other["lat"], other["lon"], (home["lat"], home["lon"])))
    assert got[0] == pytest.approx([0, 0], abs=1e-6) and got[1] == pytest.approx(here, abs=0.1)
    with pytest.raises(ValueError):
        viewer_data.save_place(FLIGHT, {"align": {**align, "scale": 0}}, root)


def test_points_in_a_line_are_rejected():
    with pytest.raises(ValueError, match="en línea"):
        viewer_data.georeference([_place(x, 100) for x in (100, 500, 900)], ORIGIN)


def test_each_line_gets_the_named_road_that_runs_its_way():
    points = [_place(x, y) for x, y in ((100, 100), (1800, 150), (900, 1000), (1700, 950))]
    georef = viewer_data.georeference(points, ORIGIN)
    ends = [_place(400, 300), _place(400, 700)]
    ways = [{"tags": {"highway": "primary", "name": "Avenida Uno", "oneway": "yes"}, "line": [[p["lat"], p["lon"]] for p in ends]},
            {"tags": {"building": "yes", "name": "Edificio"}, "line": [[p["lat"], p["lon"]] for p in ends]}]
    marks = [{"street": "1", "line": [[390, 480], [430, 480]], "kind": "O", "side": 1},
             {"street": "1", "line": [[390, 480], [430, 480]], "kind": "D", "side": -1},
             {"street": "2", "line": [[1500, 480], [1540, 480]], "kind": "O", "side": 1}]
    assert viewer_fit.streets_on_map(marks, georef, ways, ORIGIN) == {"O1": "Avenida Uno"}


def test_auto_align_recovers_the_map_from_the_trips():
    place = viewer_data.aligned({"x": 900, "y": 500, "turn": 12, "scale": 0.25})
    back = np.linalg.inv(place["matrix"])
    ways, vehicles = [], []
    for a, b in (((-200, 110), (200, 110)), ((130, 180), (130, -180)), ((-190, -40), (60, -170))):
        ends = [[ORIGIN[0] + math.degrees(n / viewer_data.EARTH),
                 ORIGIN[1] + math.degrees(e / viewer_data.EARTH / math.cos(math.radians(ORIGIN[0])))] for e, n in (a, b)]
        ways.append({"tags": {"highway": "primary", "oneway": "yes", "lanes": "1"}, "line": ends})
        path = viewer_data.project(back, np.linspace(a, b, 260))
        vehicles += [{"path": np.c_[path * 10, np.zeros(260)].ravel().tolist()}] * 3
    found, inside = viewer_fit.auto_align(vehicles, ways, ORIGIN, {"x": 915, "y": 480, "turn": 8, "scale": 0.26})
    assert inside > .95 and abs(found["turn"] - 12) < 1 and abs(found["scale"] - .25) < .005
    assert math.dist((found["x"], found["y"]), (900, 500)) < 10


def test_map_is_downloaded_once_and_only_with_the_coordinate(root):
    asked = []
    way = {"type": "way", "tags": {"highway": "primary", "name": "Uno", "source": "x"},
           "geometry": [{"lat": 20, "lon": -103}, {"lat": 20.001, "lon": -103}]}

    def download(*place):
        asked.append(place)
        return {"elements": [way]}
    for _ in range(2):
        found = viewer_data.site_map("acme/cruce", root, download)
    assert asked == [(20.0, -103.0)] and found["ways"][0]["tags"] == {"highway": "primary", "name": "Uno"}


def test_heading_follows_motion_and_holds_while_stopped():
    path = np.array([[10.0 * i, 0.0] for i in range(8)] + [[70.0, 0.0]] * 8)
    assert set(viewer_scene.headings(path)) == {0}
    assert viewer_scene.headings(np.zeros((9, 2))) is None


def _run(root, frames=60, tracks=(5,), drift=0, marks_frame=None):
    run = projects.new_run_dir(FLIGHT, "prueba", root=root)
    video = root / "video.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    rng = np.random.default_rng(3)
    road = cv2.GaussianBlur(rng.integers(60, 130, (240, 320 + frames, 3), dtype=np.uint8), (5, 5), 0)
    rows = []
    for index in range(frames):
        shift = round(drift * index)
        image, x = road[:, shift:shift + 320].copy(), 40 + 4 * index - shift
        cv2.rectangle(image, (x - 12, 94), (x + 12, 106), (20, 20, 220), -1)
        writer.write(image)
        if not 20 < index < 26:
            rows += [{"frame": index + 1, "source_frame": index + 1, "track_id": track, "x1": x - 12, "y1": 94, "x2": x + 12, "y2": 106, "group": "ligeros"} for track in tracks]
    writer.release()
    with open(run / viewer_scene.POSITIONS, "w", newline="") as stream:
        table = csv.DictWriter(stream, rows[0])
        table.writeheader()
        table.writerows(rows)
    journey = {"journey_number": 1, "track_id": 5, "access": "A", "group": "ligeros", "admission_frame": 5,
               "exit_destination": "B", "exit_frame": 55, "analysis_end_frame": 55, "end_reason": "exit_registered"}
    package = {"journeys": [journey], "run": {"start_frame": 1, "processed_frames": frames, "source_fps": 30.0}}
    if marks_frame:
        package["run"]["config_snapshot"] = {"street_marks": {"frame": marks_frame, "streets": {}, "marks": []}}
    (run / viewer_scene.JOURNEYS).write_text(json.dumps(package))
    projects.write_run_record(run, FLIGHT, [], profile=None, video=str(video))
    return run


def test_scene_keeps_the_trip_position_size_and_color(root):
    run = _run(root)
    target = viewer_scene.prepare(FLIGHT, run.name, root)
    scene = json.loads((target / viewer_scene.SCENE).read_text())
    [car] = scene["vehicles"]
    assert car["trips"][0]["origin"] == "A" and car["trips"][0]["out"] == 55
    assert (car["length"], car["width"]) == (24, 12)
    red, green, blue = (int(car["color"][at:at + 2], 16) for at in (1, 3, 5))
    assert red > 150 and green < 90 and blue < 90
    middle = (30 - car["start"]) // viewer_scene.STEP * 3
    assert car["path"][middle] / 10 == pytest.approx(40 + 4 * 27, abs=3) and car["path"][middle + 2] == 0
    stamp = (target / viewer_scene.SCENE).stat().st_mtime_ns
    viewer_scene.prepare(FLIGHT, run.name, root)
    assert (target / viewer_scene.SCENE).stat().st_mtime_ns == stamp


def test_scene_uses_the_frame_where_the_lines_were_drawn(root):
    run = _run(root, drift=.5, marks_frame=41)
    scene = json.loads((viewer_scene.prepare(FLIGHT, run.name, root) / viewer_scene.SCENE).read_text())
    [car] = scene["vehicles"]
    assert scene["reference_frame"] == 41
    start = viewer_scene.positions(car)[(10 - car["start"]) // viewer_scene.STEP]
    assert start[0] == pytest.approx(40 + 4 * 9 - 20, abs=3)


def _still(x, y, trips=(), count=40):
    return {"length": 18, "trips": list(trips), "path": [x * 10, y * 10, 0] * count}


def test_parked_are_off_the_road_and_a_queue_is_not():
    driving = [{"length": 18, "trips": [], "path": [v for x in range(0, 400, 4) for v in (x * 10, 1000 + lane, 0)]}
               for lane in (0, 10)]
    queue, lot, counted = _still(200, 102), _still(200, 180), _still(300, 180, trips=[{"number": 1}])
    viewer_scene.mark_parked([*driving, queue, lot, counted])
    assert [item["parked"] for item in (*driving, queue, lot, counted)] == [False, False, False, True, False]


def test_hidden_zones_are_saved_and_need_an_area(root):
    zone = [[0, 0], [10, 0], [10, 10]]
    viewer_data.save_place(FLIGHT, {"zones": [zone]}, root)
    assert viewer_data.load_place(FLIGHT, root)["zones"] == [zone]
    with pytest.raises(ValueError):
        viewer_data.save_place(FLIGHT, {"zones": [zone[:2]]}, root)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requiere ffmpeg")
def test_export_writes_every_frame_in_order_and_cancel_leaves_nothing(tmp_path):
    exporter, shades = Exporter(), range(40, 220, 12)
    images = [cv2.imencode(".jpg", np.full((120, 160, 3), shade, np.uint8))[1].tobytes() for shade in shades]
    exporter.start(tmp_path)
    exporter.add(0, images[0])
    with pytest.raises(ValueError):
        exporter.add(2, images[2])
    for number, image in enumerate(images[1:], 1):
        exporter.add(number, image)
    capture = cv2.VideoCapture(str(exporter.finish()))
    assert [int(capture.read()[1].mean()) for _ in images] == pytest.approx(list(shades), abs=4)
    assert not capture.read()[0] and capture.get(cv2.CAP_PROP_FPS) == 30
    exporter.start(tmp_path)
    exporter.cancel()
    assert len(list(tmp_path.iterdir())) == 1


def test_catalog_offers_only_runs_with_positions(root):
    projects.new_run_dir(FLIGHT, "sin-posiciones", root=root)
    run = _run(root)
    [client] = viewer_data.catalog(root)
    [flight] = client["projects"][0]["flights"]
    assert client["name"] == "Acmé" and [item["id"] for item in flight["analyses"]] == [run.name]
    with pytest.raises(ValueError):
        viewer_scene.run_folder(FLIGHT, "../../..", root)
