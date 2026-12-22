import http.client
import json
import shutil
import threading

import cv2
import numpy as np
import pytest

from carcounter import count_server, street_marks
from carcounter.annotation_seal import check_closed, read_record
from carcounter.annotation_store import empty_vehicle, load_annotations, save_annotations
from carcounter.count_pass import CountPass, pass_lines
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.road_view import RoadView, empty_road, find_vehicle
from carcounter.visual_follower import CAR_BOX, Follower, _box, crossed_exit
from tests.test_street_marks import marks


def _package():
    config = street_marks.marks_to_config(marks(), {}, 640)
    return {"selection": {"access": "Poniente", "admission_end_frame": 60}, "run": {"config_snapshot": config}}


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360))
    for _ in range(100):
        writer.write(np.zeros((360, 640, 3), np.uint8))
    writer.release()
    return path


@pytest.fixture
def target(tmp_path, clip):
    path = tmp_path / "pasadas" / "referencia-pasada-1.csv"
    record_annotation_clip(path, clip)
    return path


def _open(target):
    return CountPass(target, _package(), 100, (640, 360))


def _entry(counting, frame=10, x=100, y=100):
    return counting.act({"action": "entry", "frame": frame, "x": x, "y": y})["key"]


def test_full_pass_is_closed_and_reopens(target):
    counting = _open(target)
    key = _entry(counting)
    for frame, x in ((30, 200), (50, 300)):
        counting.act({"action": "point", "key": key, "frame": frame, "x": x, "y": 100})
    counting.act({"action": "exit", "key": key, "frame": 70, "street": "2"})
    assert counting.finish() == []
    assert check_closed(target)["estado"] == "cerrada"
    row = load_annotations(target)[0]
    assert (row["access"], row["entry_frame"], row["destination"], row["exit_frame"]) == ("Poniente", 10, "Calle 2", 70)
    record_annotation_clip(target, target.parents[1] / "clip.avi")
    assert _open(target).state()["vehicles"][0]["spot"] == [100, 100]


def test_entry_click_rules(target):
    counting = _open(target)
    assert _entry(counting) == "H1"
    with pytest.raises(ValueError, match="ya es el 1"):
        _entry(counting, frame=13, x=104)
    with pytest.raises(ValueError, match="cruza la línea"):
        _entry(counting, x=400)
    assert _entry(counting, frame=10, y=115) == "H2"
    late = _entry(counting, frame=70)
    assert [v["borderline"] for v in counting.state()["vehicles"]] == [False, False, True]
    counting.act({"action": "move_entry", "key": late, "frame": 60})
    assert not counting.state()["vehicles"][2]["borderline"]


def test_rejected_marks_change_nothing(target):
    counting = _open(target)
    key = _entry(counting)
    counting.act({"action": "point", "key": key, "frame": 30, "x": 200, "y": 100})
    before = target.read_bytes()
    for bad in ({"action": "point", "frame": 5, "x": 200, "y": 100}, {"action": "point", "frame": 40, "x": 640, "y": 1},
                {"action": "exit", "frame": 20, "street": "2"}, {"action": "exit", "frame": 40, "street": "9"},
                {"action": "no_exit", "frame": 20}, {"action": "move_entry", "frame": 31},
                {"action": "unsure", "frame": 40, "note": " "}, {"action": "otra", "frame": 40},
                {"action": "exit", "frame": 101, "street": "2"}):
        with pytest.raises(ValueError):
            counting.act({"key": key, **bad})
    assert target.read_bytes() == before


def test_paused_click_corrects_a_late_entry_and_same_car_is_reported(target):
    counting = _open(target)
    first, second = _entry(counting, frame=40), _entry(counting, frame=42, y=130)
    counting.act({"action": "point", "key": first, "frame": 34, "x": 95, "y": 100})
    assert load_annotations(target)[0]["entry_frame"] == 34 and not counting.state()["vehicles"][0]["borderline"]
    with pytest.raises(ValueError, match="parece ser el auto 1"):
        counting.act({"action": "point", "key": second, "frame": 35, "x": 98, "y": 101})
    with pytest.raises(ValueError, match="anterior a la entrada"):
        counting.act({"action": "point", "key": second, "frame": 11, "x": 98, "y": 130})


def test_unsure_then_exit_and_delete(target):
    counting = _open(target)
    key = _entry(counting)
    counting.act({"action": "unsure", "key": key, "frame": 40, "note": "lo tapó\nun camión"})
    assert load_annotations(target)[0]["notes"] == "lo tapó un camión" and counting.finish() == []
    state = counting.act({"action": "exit", "key": key, "frame": 50, "street": "2"})["vehicles"][0]
    assert not state["indeterminate"] and state["missing_points"] == 2
    assert state["issues"] == ["faltan 2 clics en el auto"]
    assert counting.finish() == [{"key": key, "reasons": state["issues"]}]
    assert counting.act({"action": "delete", "key": key})["vehicles"] == []


def test_blank_vehicles_are_dropped_but_marked_ones_stay(target):
    save_annotations(target, [empty_vehicle("H1", "Poniente"), {**empty_vehicle("H2", "Poniente"), "notes": "ojo"}])
    assert [v["key"] for v in _open(target).state()["vehicles"]] == ["H2"]
    assert read_record(target)["csv_sha256"]


def test_package_without_marks_is_refused(target):
    with pytest.raises(ValueError, match="calles marcadas"):
        CountPass(target, {"selection": {"access": "Oeste"}}, 100, (640, 360))


def test_server_serves_ranges_and_only_its_own_page(target, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(bytes(range(100)))
    server = count_server.make_server(_open(target), video, desk=object())
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        connection.request(method, path, body, headers or {})
        answer = connection.getresponse()
        return answer.status, answer.read(), answer.getheader("Content-Range")

    try:
        assert ask("GET", "/video", headers={"Range": "bytes=10-19"}) == (206, bytes(range(10, 20)), "bytes 10-19/100")
        assert ask("GET", "/video", headers={"Range": "bytes=90-"})[1] == bytes(range(90, 100))
        assert ask("GET", "/video", headers={"Range": "bytes=100-"})[0] == 416
        assert ask("GET", "/video")[:2] == (200, bytes(range(100)))
        assert ask("GET", "/api/state", headers={"Host": "otro.com"})[0] == 403
        body = json.dumps({"action": "entry", "frame": 10, "x": 100, "y": 100})
        assert ask("POST", "/api/act", body, {"Content-Type": "text/plain"})[0] == 415
        status, answer, _ = ask("POST", "/api/act", body, {"Content-Type": "application/json"})
        assert status == 200 and json.loads(answer)["key"] == "H1"
        assert "Conteo de autos" in ask("GET", "/")[1].decode()
    finally:
        server.shutdown()
        server.server_close()


def test_state_never_carries_system_results(target):
    package = {**_package(), "journeys": [{"track_id": 777}], "events": [{"track_id": 777}]}
    assert "777" not in json.dumps(CountPass(target, package, 100, (640, 360)).state())


def test_playback_copy_keeps_every_frame(clip, tmp_path):
    if count_server.shutil.which("ffmpeg") is None:
        pytest.skip("sin ffmpeg")
    copy = count_server.playback_copy(clip, tmp_path, "a" * 64)
    assert count_server.frame_count(copy) == 100
    assert count_server.playback_copy(clip, tmp_path, "a" * 64) == copy


class _Road:
    """Auto claro que avanza 3 px por cuadro junto a otro igual en el carril vecino."""

    total_frames, width, height = 90, 640, 360

    def __init__(self, vanish=None):
        self.vanish = vanish
        self.floor = cv2.GaussianBlur(np.random.default_rng(1).integers(60, 90, (360, 640, 3), np.uint8), (0, 0), 2)

    def frame(self, number):
        image = self.floor.copy()
        for x, y, color in ((100 + 3 * number, 100, (210, 200, 190)), (112 + 3 * number, 118, (60, 40, 170))):
            if self.vanish is None or number < self.vanish:
                cv2.rectangle(image, (x - 12, y - 5), (x + 12, y + 5), color, -1)
                cv2.rectangle(image, (x + 2, y - 4), (x + 6, y + 4), (20, 20, 20), -1)
        return image


EXIT = {"street": "2", "line": [[300, 80], [300, 130]], "direction": (1.0, 0.0)}


def _follow(road, point, exits):
    return Follower(RoadView(road, [{"line": [[60, 60], [60, 140]]}, EXIT]), 1, point, 0.0, exits)


def test_follower_keeps_its_car_and_stops_at_the_exit():
    follower = _follow(_Road(), (108, 95), [EXIT])
    path = follower.advance(500)
    assert follower.outcome["kind"] == "exit" and follower.outcome["street"] == "2"
    assert abs(follower.outcome["frame"] - 67) <= 2
    assert all(abs(y - 100) < 3 for _x, y in path)


def test_follower_reports_lost_and_end():
    lost = _follow(_Road(vanish=20), (103, 100), [])
    lost.advance(500)
    assert lost.outcome["kind"] == "lost" and lost.outcome["frame"] < 60
    ends = _follow(_Road(), (103, 100), [])
    assert len(ends.advance(500)) == 89 and ends.outcome == {"kind": "end", "frame": 90}


def test_exit_only_counts_in_its_direction_and_width():
    assert crossed_exit((298, 100), (302, 100), [EXIT]) == "2"
    assert crossed_exit((302, 100), (298, 100), [EXIT]) is None
    assert crossed_exit((298, 160), (302, 160), [EXIT]) is None


def test_click_finds_the_vehicle_and_refuses_empty_road():
    view = RoadView(_Road(), [EXIT])
    now = view.at(30)
    assert np.allclose(now.original(find_vehicle(now, (198, 88))[0]), (190, 100), atol=2)
    assert find_vehicle(now, (400, 250)) is None
    with pytest.raises(ValueError, match="no veo un vehículo"):
        Follower(view, 30, (400, 250), 0.0, [])


def test_small_vehicle_gets_a_small_box():
    assert _box(9, 5)[0] < CAR_BOX[0] == _box(25, 13)[0] < _box(50, 15)[0]


def test_follow_desk_continues_and_a_new_click_replaces_it(tmp_path):
    video, road = tmp_path / "calle.avi", _Road()
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360))
    for number in range(1, 91):
        writer.write(road.frame(number))
    writer.release()
    desk = count_server.FollowDesk(video, *pass_lines(_package(), "Poniente"))
    assert desk.find({"frame": 30, "x": 190, "y": 96})["found"][1] == pytest.approx(100, abs=2)
    first = desk.follow({"frame": 1, "x": 103, "y": 100})
    assert len(first["path"]) == count_server.FOLLOW_FRAMES and 18 < first["length"] < 34
    assert desk.follow({"id": first["id"]})["outcome"]["kind"] == "end"
    desk.follow({"frame": 5, "x": 115, "y": 100})
    with pytest.raises(ValueError, match="ya terminó"):
        desk.follow({"id": first["id"]})
    with pytest.raises(ValueError, match="fuera"):
        desk.find({"frame": 1, "x": 900, "y": 100})
    # A mano: la recta entre dos clics propone la salida en el cuadro del cruce
    by_hand = {"from": {"frame": 60, "x": 379, "y": 100}, "to": {"frame": 80, "x": 419, "y": 100}}
    assert desk.hand(by_hand)["outcome"] == {"kind": "exit", "street": "2", "frame": 71}
    by_hand["to"]["x"] = 290
    assert desk.hand(by_hand) == {"outcome": None}


def test_restart_replaces_the_earlier_clicks(target):
    counting = _open(target)
    key = _entry(counting, frame=20)
    for body in ({"frame": 22, "x": 110}, {"frame": 30, "x": 150}, {"frame": 15, "x": 95, "restart": True}):
        counting.act({"action": "point", "key": key, "y": 100, **body})
    row = load_annotations(target)[0]
    assert row["entry_frame"] == 15 and [point["frame"] for point in row["control_points"]] == [15]


def test_a_long_queue_does_not_become_the_empty_road():
    views = []
    for index in range(100):
        queue = 20 <= index < 80
        passing = not queue and index % 4 == 0
        views.append(np.full((8, 8, 3), 200 if queue else 150 if passing else 70, np.uint8))
    assert np.abs(empty_road(views).astype(int) - 70).max() <= 8


def test_dim_motorcycle_wins_over_the_bright_car_beside_it():
    class Street(_Road):
        def frame(self, number):
            image = super().frame(number)
            if number == 30:
                image[92:106, 300:326] = 250
                image[112:116, 319:326] = 45
            return image

    now = RoadView(Street(), [EXIT]).at(30)
    assert np.allclose(now.original(find_vehicle(now, (322, 109))[0]), (322, 114), atol=2)


def _with_clean_road(monkeypatch, road):
    monkeypatch.setattr(RoadView, "_load", lambda self, _cache: road.floor[self._area].astype(np.float32))
    return road


def test_marker_does_not_stick_to_the_crosswalk(monkeypatch):
    class Crosswalk(_Road):
        def __init__(self):
            super().__init__()
            for x in range(84, 132, 8):
                self.floor[84:118, x:x + 4] = 235

        def frame(self, number):
            image = self.floor.copy()
            x = 100 + 2 * number
            image[95:106, x - 12:x + 13] = 50
            image[96:105, x + 2:x + 7] = 80
            return image

    follower = _follow(_with_clean_road(monkeypatch, Crosswalk()), (102, 100), [])
    path = follower.advance(50)
    assert follower.outcome is None and np.allclose(path[-1], (100 + 2 * 51, 100), atol=2)


def test_marker_stays_put_while_the_vehicle_is_stopped(monkeypatch):
    class Queue(_Road):
        total_frames = 260

        def frame(self, number):
            image = super().frame(number if number <= 30 else max(30, number - 60))
            noise = np.random.default_rng(number).integers(0, 7, image.shape, np.uint8)
            return cv2.add(image, noise)

    follower = _follow(_with_clean_road(monkeypatch, Queue()), (103, 100), [])
    path = follower.advance(85)
    assert follower.stopped and np.ptp(np.array(path[-40:]), axis=0).max() < 1
    assert np.allclose(path[-1], (190, 100), atol=4)
    assert np.allclose(follower.advance(40)[-1], (100 + 3 * 66, 100), atol=5) and not follower.stopped


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sin ffmpeg")
def test_playback_copy_has_an_exact_frame_rate(tmp_path, clip):
    copy = cv2.VideoCapture(str(count_server.playback_copy(clip, tmp_path, "a" * 64)))
    copy.read()
    for number in range(2, 101):
        assert copy.read()[0] and copy.get(cv2.CAP_PROP_POS_MSEC) == pytest.approx((number - 1) * 1000 / 30, abs=0.1)
