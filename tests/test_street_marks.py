import http.client
import json
import sqlite3
import threading

import cv2
import numpy as np
import pytest

from carcounter import projects, street_flow, street_marks
from carcounter.app_config import AppConfig
from carcounter.counting import VehicleCounter
from carcounter.detection_cache import cache_start_frame
from carcounter.street_server import make_server

REF = "cliente/cruce/vuelo"


def mark(kind="O", street="1", line=((100, 50), (100, 150)), side=-1):
    return {"kind": kind, "street": street, "line": [list(p) for p in line], "side": side}


def marks():
    return {"frame": 3, "streets": {"1": "Poniente", "2": ""},
            "marks": [mark(), mark("D", "2", ((400, 50), (400, 150)))]}


@pytest.fixture
def root(tmp_path):
    video = tmp_path / "video.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
    for value in range(5):
        writer.write(np.full((360, 640, 3), value * 40, np.uint8))
    writer.release()
    base = tmp_path / "clients"
    projects.create_client("cliente", name="Cliente", root=base)
    projects.create_project("cliente/cruce", name="Cruce", site_type="street", root=base)
    projects.create_flight(REF, root=base)
    projects.add_item(REF, "video", video, root=base)
    return base


def cache(path, tracks, frames=60, start=1):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("CREATE TABLE frames (number INTEGER PRIMARY KEY, detections TEXT NOT NULL)")
        db.execute("INSERT INTO metadata VALUES ('signature', ?)", (json.dumps({"start_frame": start}),))
        for n in range(1, frames + 1):
            found = [{"bbox": [x + vx * n - 5, y - 5, x + vx * n + 5, y + 5]} for x, y, vx in tracks]
            db.execute("INSERT INTO frames VALUES (?, ?)", (n, json.dumps(found)))
    return path


def test_direction_and_zones_sit_on_the_right_side_of_the_line():
    entry, leaving = marks()["marks"]
    assert street_marks.travel_direction(entry) == (1, 0)
    assert min(p[0] for p in street_marks.mark_zone(entry, 40)) == 60
    assert max(p[0] for p in street_marks.mark_zone(leaving, 40)) == 440


@pytest.mark.parametrize("step, expected", [(2, 1), (-2, 0)])
def test_profile_counts_only_in_the_marked_direction(step, expected):
    config = street_marks.marks_to_config(marks(), {"exclusion_zones": {}}, 1920)
    assert AppConfig.from_dict(config).validate() == []
    zones = {name: np.array(points, np.int32) for name, points in config["zones"].items()}
    counter = VehicleCounter(zones, [], zone_roles=config["zone_roles"], directions=config["directions"])
    path = range(40, 470, 2) if step > 0 else range(470, 40, -2)
    for frame, x in enumerate(path, 1):
        counter.set_frame(frame)
        counter.update(1, x, 100, "car", "zones")
    assert len(counter.counting_events) == expected


def test_config_keeps_detection_settings_and_names():
    base = {"settings": {"imgsz": 896}, "tracker": {"track_buffer": 30}, "zones": {"vieja": []},
            "exclusion_zones": {"techo": [[0, 0], [5, 0], [5, 5]]}, "geometry_reference": {"x": 1}}
    config = street_marks.marks_to_config(marks(), base, 1920)
    assert config["settings"] == {"imgsz": 896} and config["tracker"] == {"track_buffer": 30}
    assert set(config["zones"]) == {"O1", "D2"} and "geometry_reference" not in config
    assert config["exclusion_zones"] == base["exclusion_zones"]
    assert config["zone_roles"]["O1"]["access"] == "Poniente"
    assert config["zone_roles"]["D2"] == {"role": "exit", "access": "Calle 2", "direction": "D2"}
    assert base["zones"] == {"vieja": []}


@pytest.mark.parametrize("change, message", [
    (lambda d: d["marks"].append(mark()), "repetida"),
    (lambda d: d["marks"][0].update(line=[[1, 1], [2, 2]]), "corta"),
    (lambda d: d["marks"][0].update(line=[[1, 1], [float("nan"), 2]]), "dos puntos"),
    (lambda d: d["marks"][0].update(side=0), "sentido"),
    (lambda d: d["marks"][0].update(street="9"), "sin calle"),
    (lambda d: d["streets"].update({"2": " poniente "}), "mismo nombre"),
    (lambda d: d.update(frame=0), "cuadro"),
])
def test_invalid_marks_are_explained(change, message):
    data = marks()
    change(data)
    assert message in " ".join(street_marks.marks_errors(data))


def test_save_creates_versions_and_clears_the_draft(root):
    street_marks.save_draft(REF, marks(), root)
    assert street_marks.load_marks(REF, root) == (marks(), True)
    first, errors, _ = street_marks.save_marks(REF, marks(), 640, root)
    assert not errors and first.stem == "vuelo-v1"
    assert street_marks.load_marks(REF, root) == (marks(), False)
    original = first.read_bytes()
    changed = marks()
    changed["marks"][0]["line"][1][1] = 170
    assert street_marks.save_marks(REF, changed, 640, root)[0].stem == "vuelo-v2"
    assert first.read_bytes() == original


def test_only_the_line_outside_the_analysed_area_warns():
    base = {"settings": {"inference_roi": [80, 40, 420, 200]}}
    config = street_marks.marks_to_config(marks(), base, 1920)
    assert min(p[0] for p in config["zones"]["O1"]) == 80
    parsed = AppConfig.from_dict(config)
    assert parsed.validate() == [] and parsed.geometry_findings()[1] == []
    assert street_marks.outside_warnings(marks()["marks"], [80, 40, 420, 200]) == []
    assert street_marks.outside_warnings(marks()["marks"], [80, 100, 420, 200])[0].startswith("O1: 50 %")


def test_incomplete_marks_stay_as_draft(root):
    data = marks()
    data["marks"].pop()
    street_marks.save_draft(REF, data, root)
    path, errors, _ = street_marks.save_marks(REF, data, 640, root)
    assert path is None and errors
    assert street_marks.load_marks(REF, root) == (data, True)


def test_flow_detects_wrong_way_and_narrow_lines(tmp_path):
    tracks = [(x, y, 2) for x in (0, 30, 60) for y in range(60, 181, 20)]
    samples = street_flow.flow_samples(cache(tmp_path / "c.sqlite", tracks))
    wide = street_flow.check_mark(mark(line=((100, 50), (100, 190))), samples)
    assert wide["enough"] and wide["same_way"] == 1 and wide["missed_a"] == wide["missed_b"] == 0 and wide["verdict"] == "ok"
    assert street_flow.check_mark(mark(line=((100, 50), (100, 190)), side=1), samples)["verdict"] == "reverse"
    narrow = street_flow.check_mark(mark(line=((100, 50), (100, 150))), samples)
    assert narrow["missed_a"] == 0 and narrow["missed_b"] > .2 and narrow["verdict"] == "narrow"
    assert all(arrow[2] == 1 for arrow in street_flow.flow_arrows(samples))


def test_reserved_segment_never_feeds_the_marker(root, tmp_path):
    projects.add_item(REF, "cache", cache(tmp_path / "reservado-9.sqlite", [(60, 60, 2)]), root=root)
    assert street_flow.flow_cache(REF, root) is None
    projects.add_item(REF, "cache", cache(tmp_path / "calibracion.sqlite", [(60, 60, 2)], start=4), root=root)
    chosen = street_flow.flow_cache(REF, root)
    assert chosen.stem == "calibracion" and cache_start_frame(chosen) == 4


@pytest.fixture
def request_(root):
    server = make_server(root=root)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        connection.request(method, path, None if body is None else json.dumps(body),
                           {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        content = response.read()
        connection.close()
        return response.status, content
    yield send
    server.shutdown()
    server.server_close()


def test_server_opens_marks_and_saves(request_, root):
    assert json.loads(request_("GET", "/api/flights")[1]) == [REF]
    info = json.loads(request_("GET", f"/api/flight?ref={REF}")[1])
    assert (info["width"], info["height"], info["marks"]["frame"], info["has_flow"]) == (640, 360, 1, False)
    assert request_("GET", f"/api/frame?ref={REF}&n=2")[1][:2] == b"\xff\xd8"
    assert b"Marcador de calles" in request_("GET", "/")[1]
    saved = json.loads(request_("POST", "/api/save", {"ref": REF, "marks": marks()})[1])
    assert saved["profile"] == "vuelo-v1" and saved["errors"] == []


def test_server_rejects_other_sites_and_bad_input(request_):
    body = {"ref": REF, "marks": marks()}
    assert request_("GET", "/api/flights", headers={"Host": "malo.example"})[0] == 403
    assert request_("POST", "/api/save", body, {"Content-Type": "text/plain"})[0] == 415
    assert request_("GET", "/api/flight?ref=../../x/y")[0] == 400
    assert request_("POST", "/api/save", [1])[0] == 400
    assert request_("GET", "/api/frame?ref=cliente/cruce/otro")[0] == 400


def _count(positions):
    config = street_marks.marks_to_config(marks(), {}, 1920)
    zones = {name: np.array(points, np.int32) for name, points in config["zones"].items()}
    counter = VehicleCounter(zones, [], zone_roles=config["zone_roles"], directions=config["directions"])
    states = []
    for frame, (x, y) in enumerate(positions, 1):
        counter.set_frame(frame)
        counter.update(1, x, y, "car", "zones")
        states.append(counter.tracks_info[1]["state"])
    return counter, states


def test_queue_jitter_at_the_back_of_the_zone_is_not_an_entry():
    waiting = [(55 + shift, 100) for shift in (1, 1, 1, 1, -1, -1, 1, 1, -1)]
    side = [(80, 60), (80, 60), (80, 60), (80, 48), (80, 48)]
    moving = [(x, 100) for x in range(60, 470, 2)]
    counter, states = _count(waiting + side + moving)
    queue = len(waiting) + len(side)
    assert "transit" not in states[:queue]
    assert (60 + 2 * (states.index("transit") - queue)) == 102
    assert [event["route"] for event in counter.counting_events] == ["Poniente → Calle 2"]


def _crossing(routes=None, exclusions=()):
    data = marks()
    data["streets"]["3"] = "Puente"
    data["marks"].append(mark("D", "3", ((250, 50), (250, 150))))
    data.update(routes=routes or {}, exclusions=list(exclusions))
    return data


@pytest.mark.parametrize("routes, expected", [({}, "Poniente → Puente"), ({"O1": ["D2"]}, "Poniente → Calle 2")])
def test_a_car_ignores_exits_its_street_cannot_reach(routes, expected):
    config = street_marks.marks_to_config(_crossing(routes), {}, 1920)
    assert AppConfig.from_dict(config).validate() == []
    zones = {name: np.array(points, np.int32) for name, points in config["zones"].items()}
    counter = VehicleCounter(zones, [], zone_roles=config["zone_roles"], directions=config["directions"])
    for frame, x in enumerate(range(60, 470, 2), 1):
        counter.set_frame(frame)
        counter.update(1, x, 100, "car", "zones")
    assert [event["route"] for event in counter.counting_events] == [expected]


def test_exclusions_and_routes_survive_saving(root):
    area = [[500, 200], [600, 200], [600, 300]]
    data = _crossing({"O1": ["D2"]}, [area])
    path, errors, _ = street_marks.save_marks(REF, data, 640, root)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert errors == [] and saved["exclusion_zones"] == {"Área 1": area}
    assert saved["zone_roles"]["O1"]["exits"] == ["D2"]
    assert street_marks.load_marks(REF, root) == (data, False)
    data["exclusions"] = []
    assert json.loads(street_marks.save_marks(REF, data, 640, root)[0].read_text(encoding="utf-8"))["exclusion_zones"] == {}


def test_marks_without_areas_keep_the_ones_of_the_profile():
    base = {"exclusion_zones": {"Patio": [[1, 1], [9, 1], [9, 9]]}}
    assert street_marks.marks_to_config(marks(), base, 1920)["exclusion_zones"] == base["exclusion_zones"]


@pytest.mark.parametrize("change, message", [
    ({"exclusions": [[[0, 0], [50, 0]]]}, "Área 1"), ({"exclusions": [[[0, 0], [50, 0], [90, 0]]]}, "Área 1"),
    ({"exclusions": None}, "lista"), ({"routes": []}, "objeto"), ({"routes": {"O1": []}}, "al menos una"),
    ({"routes": {"O1": ["D9"]}}, "D9"), ({"routes": {"O7": ["D2"]}}, "O7")])
def test_bad_areas_and_routes_are_explained(change, message):
    assert any(message in error for error in street_marks.marks_errors({**marks(), **change}))


def test_profile_rejects_routes_to_missing_exits():
    config = street_marks.marks_to_config(marks(), {}, 1920)
    config["zone_roles"]["O1"]["exits"] = ["D8"]
    assert any("O1: exits" in error for error in AppConfig.from_dict(config).validate())


def test_entry_line_needs_direction():
    config = street_marks.marks_to_config(marks(), {}, 1920)
    del config["zone_roles"]["O1"]["direction"]
    assert any("O1: line requiere" in error for error in AppConfig.from_dict(config).validate())
