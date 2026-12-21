import http.client
import json
import threading

import cv2
import numpy as np
import pytest

from carcounter import count_server, street_marks
from carcounter.annotation_seal import check_closed, read_record
from carcounter.annotation_store import empty_vehicle, load_annotations, save_annotations
from carcounter.count_pass import CountPass, pass_lines
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.visual_follower import Follower, crossed_exit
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
    assert load_annotations(target)[0]["entry_frame"] == 34 and not counting.state()["vehicles"][0]["issues"][1:]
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
    assert not state["indeterminate"] and state["missing_points"] == 2 and not state["issues"]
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
    server = count_server.make_server(_open(target), video)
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


def test_follower_keeps_its_car_and_stops_at_the_exit():
    follower = Follower(_Road(), 1, (104, 101), 0.0, [EXIT])
    path = follower.advance(500)
    assert follower.outcome["kind"] == "exit" and follower.outcome["street"] == "2"
    assert abs(follower.outcome["frame"] - 67) <= 2
    assert all(abs(y - 101) < 3 for _x, y in path)


def test_follower_reports_lost_and_end():
    lost = Follower(_Road(vanish=20), 1, (103, 100), 0.0, [])
    lost.advance(500)
    assert lost.outcome["kind"] == "lost" and lost.outcome["frame"] < 60
    ends = Follower(_Road(), 1, (103, 100), 0.0, [])
    assert len(ends.advance(500)) == 89 and ends.outcome == {"kind": "end", "frame": 90}


def test_exit_only_counts_in_its_direction_and_width():
    assert crossed_exit((298, 100), (302, 100), [EXIT]) == "2"
    assert crossed_exit((302, 100), (298, 100), [EXIT]) is None
    assert crossed_exit((298, 160), (302, 160), [EXIT]) is None


def test_follow_continues_and_a_new_click_replaces_it(target, clip):
    desk = count_server.FollowDesk(clip, *pass_lines(_package(), "Poniente"))
    first = desk.follow({"frame": 1, "x": 100, "y": 100})
    assert first["first"] == 2
    desk.follow({"frame": 5, "x": 100, "y": 100})
    with pytest.raises(ValueError, match="ya terminó"):
        desk.follow({"id": first["id"]})
    with pytest.raises(ValueError, match="fuera"):
        desk.follow({"frame": 1, "x": 900, "y": 100})
