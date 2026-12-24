import json
import math

import cv2
import numpy as np
import pytest

from carcounter import approach_queues, signal_measure, signal_plans, signal_study

ORDER, FPS, CENTER = ["1", "2", "3"], 30, (500, 500)


def at(angle, radius):
    return [CENTER[0] + radius * math.cos(math.radians(angle)), CENTER[1] - radius * math.sin(math.radians(angle))]


def site(**changes):
    ends = dict(zip(ORDER, (0, 120, 240)))
    data = {"frame": 1, "meters_per_pixel": .25, "center": list(CENTER), "order": ORDER, "ring_lanes": 2,
            "ring": {s: [at(a, 80), at(a, 120)] for s, a in ends.items()}, "lanes": dict.fromkeys(ORDER, 2),
            "tail": dict.fromkeys(ORDER, 10),
            "approaches": {s: {"axis": [at(a, 140), at(a, 340)], "half_width": [10, 10], "reach": 200} for s, a in ends.items()}}
    return {**data, **changes}


def circling(name, start_angle, degrees, start=1, speed=2.0, **extra):
    """Vehículo que gira contra las manecillas del reloj a «speed» grados por muestra."""
    angles = start_angle + np.arange(0, degrees, speed)
    flat = [value for angle in angles for value in (*(round(v * 10) for v in at(angle, 100)), 0)]
    return {"id": name, "group": "ligeros", "start": start, "path": flat, "trips": [], "length": 18, **extra}


def scene(*vehicles, frames=900):
    return {"fps": FPS, "frames": frames, "step": 3, "first_frame": 1, "reference_frame": 1, "marks": [], "vehicles": list(vehicles)}


def test_ring_marks_point_with_the_traffic():
    marks = signal_measure.all_marks(scene(), site())
    trip = scene(circling(1, -30, 300))
    assert [len(signal_measure.crossings(trip, marks)[f"R{s}"]) for s in ORDER] == [1, 1, 1]
    backwards = circling(2, 30, 300)
    path = np.array(backwards["path"]).reshape(-1, 3)[::-1]
    backwards["path"] = path.ravel().tolist()
    assert signal_measure.crossings(scene(backwards), marks)["R1"] == []


def test_parked_vehicles_do_not_cross_or_fill_the_ring():
    parked = scene(circling(1, -30, 300, parked=True))
    marks = signal_measure.all_marks(parked, site())
    assert signal_measure.crossings(parked, marks)["R1"] == []
    assert sum(part.sum() for part in signal_study.occupancy(parked, site()).values()) == 0


def test_occupancy_puts_each_vehicle_in_its_section():
    inside = signal_study.occupancy(scene(circling(1, 10, 230, speed=.77)), site())
    assert inside["1"][0] == 1 and inside["1"][5] == 1 and inside["2"][5] == 0
    assert inside["2"][25] == 1 and inside["1"][25] == 0


def test_axis_distance_starts_at_the_stop_line():
    distance, away = approach_queues.along(np.array([[5, 3], [10, 95]], float), [(0, 0), (10, 0), (10, 100)])
    assert distance.tolist() == [5, 105] and away.tolist() == [3, 0]


def test_queue_counts_the_sure_vehicles_in_sight_on_the_street():
    axis = site()["approaches"]["1"]["axis"]
    on, away, beyond = [axis[0][0] + 20, axis[0][1]], [axis[0][0] + 20, axis[0][1] + 60], [axis[0][0] + 210, axis[0][1]]
    moments, queues = approach_queues.read([[0, []], [.5, [[*on, .9], [*away, .9], [*beyond, .9], [axis[0][0] + 50, axis[0][1], .1]]]], site())
    assert moments.tolist() == [0, .5] and queues["1"].tolist() == [0, 1]
    assert queues["2"].sum() == 0


def test_scan_keeps_the_apparent_size_of_the_sweep():
    assert approach_queues.scale_for([0, 0, 720, 300], 896, [656, 216, 1376, 840], (1920, 1080)) == 896
    assert approach_queues.scale_for([0, 0, 360, 100], 896, [656, 216, 1376, 840], (1920, 1080)) == 448
    assert all(box[0] >= 0 and box[2] <= 1000 for box in approach_queues.scan_boxes(site(), (1000, 1000)).values())


def test_site_file_must_describe_every_street():
    with pytest.raises(ValueError, match="falta tail"):
        signal_study.checked_site({k: v for k, v in site().items() if k != "tail"})
    with pytest.raises(ValueError, match="lanes"):
        signal_study.checked_site(site(lanes={"1": 2}))


def test_seen_arrivals_add_visible_and_crossed():
    moments = np.arange(0, 20, .5)
    part = {"moments": moments, "queues": {s: np.zeros(len(moments)) for s in ORDER}, "found": {f"O{s}": [] for s in ORDER}}
    part["queues"]["1"][:] = 3
    part["found"]["O1"] = [(5.0, 1), (6.0, 2)]
    found = signal_study.seen_arrivals(part, site())
    assert len(found["1"]) == 5 and found["1"][:3] == [0, 0, 0]
    assert found["2"] == []


def plan():
    return {"cycle": 100, "entries": {s: (i * 30, 30) for i, s in enumerate(ORDER)}, "edges": dict.fromkeys(ORDER, (3, -1))}


def model(**changes):
    lines = [f"{kind}{s}" for kind in "OR" for s in ORDER]
    return {"order": ORDER, "spread": .1, "flow": dict.fromkeys(lines, 1.0), "join": dict.fromkeys(ORDER, 6),
            "leave": dict.fromkeys(ORDER, 5), "room": dict.fromkeys(ORDER, 30), "store": dict.fromkeys(ORDER, 15),
            "routes": {o: {d: 0 if o == d else 1 for d in ORDER} for o in ORDER}, **changes}


def needs(rate=.12):
    return {s: (rate, np.arange(0, 100, 7.0)) for s in ORDER}


def test_ring_gets_what_the_entry_does_not_use():
    lines = signal_plans.lines(plan())["lines"]
    assert lines["O2"] == (30, 30) and lines["R2"] == (63, 66)
    assert signal_plans.valid(plan()) and not signal_plans.valid(signal_plans.changed(plan(), "1", 60))


def test_more_green_shortens_the_wait_of_a_saturated_entry():
    busy = {**needs(), "1": (.33, np.arange(0, 100, 7.0))}
    before = signal_plans.evaluate(plan(), model(), busy, range(2))
    after = signal_plans.evaluate(signal_plans.changed(plan(), "1", 10), model(), busy, range(2))
    assert after["wait_1"] < before["wait_1"] and after["left"] <= before["left"]


def test_improve_never_returns_a_worse_or_invalid_plan():
    first = signal_plans.evaluate(plan(), model(), needs(), range(2))["seconds"]
    best, score = signal_plans.improve(plan(), [(model(), needs())], range(2), rounds=15)
    assert score <= first and signal_plans.valid(best) and best["cycle"] == 100


def test_disturbed_model_moves_but_keeps_its_shape():
    other, demand = signal_plans.disturbed(model(), needs(), 5)
    assert other["flow"] != model()["flow"] and set(demand) == set(ORDER)
    assert json.dumps(model()["routes"]) == json.dumps({o: {d: 0 if o == d else 1 for d in ORDER} for o in ORDER})


def test_effect_of_the_same_plan_is_zero():
    rows = signal_plans.on_each(plan(), [(model(), needs())] * 3)
    result = signal_plans.effect(rows, rows)
    assert result["percent"] == [0, 0, 0] and result["better"] == 0 and result["before"] == result["after"]


def test_a_ring_that_empties_and_then_jams_is_not_accepted():
    lines = {f"{kind}{s}": (50, 50.0) for kind in "ORD" for s in ORDER}
    pieces = [{"lines": lines, "queues": dict.fromkeys(ORDER, (10.0, 10.0)), "ring": ring, "seconds": 120}
              for ring in ((100.0, 70.0), (100.0, 130.0))]
    result = signal_study.verdict(pieces, ORDER)
    assert result["ring"] == (100, 100) and result["checks"]["ring"] == pytest.approx(.3) and not result["accepted"]


def test_plans_are_not_tried_when_a_small_error_changes_the_street(monkeypatch):
    monkeypatch.setattr(signal_plans, "disturbed", lambda model, needs, seed: (seed, needs))
    monkeypatch.setattr(signal_plans, "exam", lambda part, model, site, seeds: {"accepted": model % 4 == 0})
    assert signal_plans.plausible(None, None, None, "demanda", 3) == [(0, "demanda"), (4, "demanda"), (8, "demanda")]
    monkeypatch.setattr(signal_plans, "exam", lambda part, model, site, seeds: {"accepted": model == 5})
    with pytest.raises(ValueError, match="solo 1 de 24"):
        signal_plans.plausible(None, None, None, "demanda", 3)


def test_cut_restarts_the_clock_and_marks_incomplete_greens():
    moments = np.arange(0, 60, .5)
    part = {"found": {"O1": [(5.0, 1), (35.0, 2)]}, "greens": {"O1": [(20, 40, True), (45, 55, True)]}, "seconds": 60,
            "inside": {"1": np.arange(60)}, "moments": moments, "queues": {"1": np.zeros(120)}, "paths": {"1": [(31.0, 40.0)]}}
    half = signal_study.cut(part, 30, 60)
    assert half["found"]["O1"] == [(5.0, 2)]
    assert half["greens"]["O1"] == [(0, 10, False), (15, 25, True)]
    assert half["inside"]["1"][0] == 30 and half["moments"][0] == 0 and half["paths"]["1"] == [(1.0, 40.0)]


def test_verdict_rejects_a_model_that_does_not_look_like_the_street():
    lines = {f"{kind}{s}": (60, 60.0) for kind in "ORD" for s in ORDER}
    good = {"lines": lines, "queues": dict.fromkeys(ORDER, (10.0, 11.0)), "ring": (80.0, 78.0), "seconds": 120}
    assert signal_study.verdict([good], ORDER)["accepted"]
    bad = {**good, "lines": {line: (60, 95.0) for line in lines}}
    assert not signal_study.verdict([bad], ORDER)["accepted"]
    assert not signal_study.verdict([{**good, "ring": (80.0, 50.0)}], ORDER)["accepted"]


def test_geh_uses_hourly_flows():
    assert signal_study.geh(50, 50, 120) == 0 and signal_study.geh(0, 0, 120) == 0
    assert signal_study.geh(500, 600, 3600) == pytest.approx(4.26, abs=.01)


def test_scan_returns_positions_in_the_frame_of_the_site(tmp_path):
    rng, video = np.random.default_rng(2), tmp_path / "calle.mp4"
    road = cv2.GaussianBlur(rng.integers(60, 130, (300, 400, 3), dtype=np.uint8), (5, 5), 0)
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    for index in range(60):
        shift = index // 4
        writer.write(road[:240, shift:shift + 320])
    writer.release()
    street = {"axis": [[60, 120], [250, 120]], "half_width": [10, 10], "reach": 200}
    info = {"frame": 1, "order": ["1"], "approaches": {"1": street}}
    seen = []

    def detect(image, box):
        shift = seen.append(box) or (len(seen) - 1) * 15 // 4
        return [{"bbox": [100 - shift, 110, 120 - shift, 130], "conf": .9}]
    rows = approach_queues.scan(video, info, detect, 1, 60)
    assert [round(second, 2) for second, _ in rows] == [0, .5, 1, 1.5]
    assert all(found[0][:2] == pytest.approx([110, 120], abs=1.5) for _, found in rows)


def test_queues_must_cover_the_segment_and_the_streets_as_drawn_today(tmp_path):
    path, size = approach_queues.target(tmp_path, 1, 300), (1000, 1000)
    approach_queues.save(path, [[0, []]], 1, 300, "calle.mp4", site(), size)
    wanted = {"first_frame": 1, "frames": 300, "fps": 30}
    assert approach_queues.load(tmp_path, wanted, site()) == [[0, []]]
    with pytest.raises(ValueError, match="no hay filas medidas"):
        approach_queues.load(tmp_path, {**wanted, "frames": 900}, site())
    moved = site()
    moved["approaches"]["1"] = {**moved["approaches"]["1"], "half_width": [10, 90]}
    for other in (moved, site(frame=50)):
        with pytest.raises(ValueError, match="otro trazo"):
            approach_queues.load(tmp_path, wanted, other)


def test_the_check_needs_three_cycles_and_takes_the_worst_split(monkeypatch):
    monkeypatch.setattr(signal_study, "cycle", lambda part, order: 100)
    monkeypatch.setattr(signal_study, "held_out", lambda part, site, folds: folds)
    monkeypatch.setattr(signal_study, "verdict", lambda folds, order: {"accepted": folds == 3, "checks": {"flows": folds / 10}})
    result = signal_study.check({"seconds": 296}, site())
    assert not result["accepted"] and result["splits"] == [{"flows": .3}, {"flows": .4}]
    with pytest.raises(ValueError, match="3 ciclos"):
        signal_study.check({"seconds": 250}, site())


def test_scene_from_another_frame_is_rejected():
    with pytest.raises(ValueError, match="mismo"):
        signal_study.measured(scene(), site(frame=50), [])
