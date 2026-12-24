"""Tiempos, velocidades y semáforos estimados sobre recorridos inventados."""
import numpy as np
import pytest

from carcounter.viewer_times import measure

FPS, STEP = 30.0, 3
MARK = {"kind": "O", "street": "1", "line": [[100, 60], [100, 90]], "side": -1}
GEOREF = {"meters_per_pixel": 0.5}


def _vehicle(number, xs, start=1, trip=None):
    path = np.c_[np.array(xs) * 10, np.full(len(xs), 750), np.zeros(len(xs))].round().astype(int)
    trips = [{"in": trip[0], "out": trip[1], "end": trip[1] or trip[2]}] if trip else []
    return {"id": number, "group": "ligeros", "start": start, "length": 10, "width": 5, "parked": False,
            "path": path.ravel().tolist(), "trips": trips}


def _scene(vehicles, seconds=60):
    return {"fps": FPS, "step": STEP, "frames": int(seconds * FPS), "marks": [MARK], "vehicles": vehicles}


def test_time_and_speed_of_a_steady_car():
    # 2 px por muestra de 0.1 s = 20 px/s = 10 m/s = 36 km/h
    found = measure(_scene([_vehicle(7, 60 + 2 * np.arange(100), trip=(61, 241))]), GEOREF)
    assert found["meters_per_pixel"] == .5
    assert found["vehicles"][7] == {"max": 36, "min": 36, "average": 36, "stops": [], "before": 0,
                                    "seconds": 6.0}


def test_a_stop_counts_as_waiting_and_not_as_an_error():
    xs = np.r_[np.arange(60, 120, 2), np.full(200, 118), np.arange(118, 200, 2)]
    travel = measure(_scene([_vehicle(1, xs, trip=(1, 3 * len(xs) - 2))]), GEOREF)["vehicles"][1]
    assert travel["min"] == 0 and travel["max"] == 36
    assert travel["stops"] == [pytest.approx(20, abs=1.5)]


def test_without_exit_there_is_no_travel_time():
    travel = measure(_scene([_vehicle(1, 60 + 2 * np.arange(100), trip=(61, None, 298))]), GEOREF)["vehicles"][1]
    assert "seconds" not in travel and travel["average"] == 36


def test_without_a_map_the_scale_comes_from_the_cars():
    found = measure(_scene([_vehicle(1, 60 + 2 * np.arange(100), trip=(61, 241))]))
    assert found["meters_per_pixel"] == pytest.approx(.46)
    assert found["vehicles"][1]["average"] == pytest.approx(20 * .46 * 3.6, abs=1)


def test_queue_is_red_and_the_cars_that_leave_are_green():
    cars = []
    for number in range(6):
        place, leaves = 90 - 8 * number, 200 + 15 * number
        cars.append(_vehicle(number, np.r_[np.full(leaves, place), place + 2 * np.arange(1, 60)]))
    phases = measure(_scene(cars), GEOREF)["lights"]["O1"]
    assert [phase[2:] for phase in phases] == [["red", False, True], ["green", True, False], ["unknown", False, False]]
    assert phases[0][:2] == [1, pytest.approx(20.6 * FPS, abs=20)]
    assert phases[-1][1] == 60 * FPS + 1


def test_a_single_car_or_an_empty_street_says_nothing():
    assert measure(_scene([]), GEOREF)["lights"]["O1"] == [[1, 1801, "unknown", False, False]]
    alone = measure(_scene([_vehicle(1, 60 + 2 * np.arange(100))]), GEOREF)["lights"]["O1"]
    assert [phase[2] for phase in alone] == ["unknown"]


def test_a_short_wait_before_the_first_cars_is_part_of_the_green():
    cars = [_vehicle(n, 90 - 8 * n + 2 * np.arange(60)) for n in range(5)]
    assert measure(_scene(cars), GEOREF)["lights"]["O1"][0][:3:2] == [1, "green"]


def test_stops_are_counted_apart_from_the_wait_before_entering():
    def ahead(start, count):
        return start + 2 * np.arange(1, count + 1)
    xs = np.r_[np.full(80, 60), ahead(60, 30), np.full(60, 120), ahead(120, 3), np.full(60, 126),
               ahead(126, 40), np.full(100, 206), ahead(206, 30)]
    enters = 3 * 90 + 1
    travel = measure(_scene([_vehicle(1, xs, trip=(enters, 3 * len(xs) - 2))]), GEOREF)["vehicles"][1]
    assert travel["before"] == pytest.approx(8, abs=1)
    assert travel["stops"] == [pytest.approx(12.3, abs=1), pytest.approx(10, abs=1)]
