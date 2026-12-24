import numpy as np
import pytest

from carcounter import signal_measure as measure
from carcounter.signal_model import Ring, cyclic
from carcounter.signal_plans import arrivals as random_arrivals

ORDER = ["1", "2", "3"]


def site(**changes):
    lines = [f"{kind}{street}" for kind in "ORD" for street in ORDER]
    base = {"order": ORDER, "spread": 0, "flow": dict.fromkeys(lines, 1.0), "join": dict.fromkeys(ORDER, 5),
            "leave": dict.fromkeys(ORDER, 4), "room": dict.fromkeys(ORDER, 30), "store": dict.fromkeys(ORDER, 15)}
    return {**base, **changes}


def always(**closed):
    windows = {f"{kind}{street}": [(0, 9999)] for kind in "OR" for street in ORDER}
    return {**windows, **closed}


def test_free_trip_takes_the_measured_times():
    result = Ring(site()).run(always(), {"1": [(10, "3")]}, 60)
    assert result["crossings"]["O1"] == [10]
    assert result["crossings"]["R2"] == [15]
    assert result["crossings"]["D3"] == [19]


def test_queue_waits_for_green_and_leaves_at_the_measured_rate():
    windows = always(O1=[(30, 50)])
    result = Ring(site(flow={**site()["flow"], "O1": 0.5})).run(windows, {"1": [(0, "2")] * 20}, 100)
    passed = result["crossings"]["O1"]
    assert min(passed) >= 30 and max(passed) < 50
    assert len(passed) == pytest.approx(10, abs=1)
    assert result["unserved"]["1"] == 20 - len(passed)


def test_full_ring_holds_the_entry():
    blocked = always(R2=[])
    result = Ring(site(room=dict.fromkeys(ORDER, 6))).run(blocked, {"1": [(0, "3")] * 20}, 100)
    assert len(result["crossings"]["O1"]) == 6


def test_long_ring_queue_also_blocks_the_exit():
    arrivals = {"1": [(0, "3")] * 10 + [(1, "2")] * 3}
    clear = Ring(site()).run(always(R2=[]), arrivals, 100)
    blocked = Ring(site(store=dict.fromkeys(ORDER, 5))).run(always(R2=[]), arrivals, 100)
    assert len(clear["crossings"]["D2"]) == 3
    assert blocked["crossings"]["D2"] == []


def test_vehicles_are_never_lost_or_invented():
    routes = {o: {d: int(d != o) for d in ORDER} for o in ORDER}
    arrivals = random_arrivals({s: (.2, np.arange(60)) for s in ORDER}, routes, ORDER, 60, 600, 3)
    plan = {"cycle": 60, "lines": {**{f"O{s}": (i * 20, 20) for i, s in enumerate(ORDER)},
                                   **{f"R{s}": (i * 20 + 22, 36) for i, s in enumerate(ORDER)}}}
    result = Ring(site(spread=.2)).run(cyclic(plan, 600), arrivals, 600, 3)
    entered = sum(len(result["crossings"][f"O{s}"]) for s in ORDER)
    assert entered + sum(result["unserved"].values()) == sum(map(len, arrivals.values()))
    assert entered == sum(len(result["crossings"][f"D{s}"]) for s in ORDER) + result["inside"][-1]


def test_cyclic_windows_cover_the_start_of_the_run():
    windows = cyclic({"cycle": 100, "lines": {"O1": (90, 20)}}, 250)["O1"]
    assert (-10, 10) in windows and (190, 210) in windows


def test_cycle_and_typical_green_come_back_from_repeated_greens():
    times = [[cycle * 120 + start + step for cycle in range(3) for step in range(0, 20, 2)] for start in (5, 60)]
    cycle, quality = measure.cycle_length(times)
    assert cycle == pytest.approx(120, abs=2) and quality > .9
    start, green = measure.typical_green([(115, 135, True), (236, 257, True), (355, 360, False)], 120)
    assert start == pytest.approx(115.5) and green == pytest.approx(20.5)


def ring_flow(routes):
    return {line: sum(amount for o, row in routes.items() for d, amount in row.items() if measure.passes(ORDER, line, o, d))
            for line in ORDER}


def test_balanced_routes_recover_the_long_trips_that_lost_their_track():
    real = {"1": {"1": 0, "2": 10, "3": 30}, "2": {"1": 25, "2": 0, "3": 10}, "3": {"1": 10, "2": 20, "3": 0}}
    tracked = {"1": {"1": 0, "2": 9, "3": 12}, "2": {"1": 9, "2": 0, "3": 9}, "3": {"1": 9, "2": 8, "3": 0}}
    entries, exits = {o: sum(row.values()) for o, row in real.items()}, {d: sum(real[o][d] for o in ORDER) for d in ORDER}
    ring = ring_flow(real)
    table = measure.balanced_routes(tracked, entries, exits, ring, ORDER)
    assert {o: round(sum(row.values())) for o, row in table.items()} == entries
    assert {d: round(sum(table[o][d] for o in ORDER)) for d in ORDER} == exits
    assert ring_flow(table) == pytest.approx(ring, abs=1)


def test_a_route_passes_only_the_inner_lines_on_its_way():
    routes = {"1": {"1": 0, "2": 4, "3": 6}, "2": {"1": 3, "2": 0, "3": 0}, "3": dict.fromkeys(ORDER, 0)}
    assert ring_flow(routes) == {"1": 0, "2": 6, "3": 3}
    assert [measure.hops(ORDER, "1", d) for d in ORDER] == [3, 1, 2]


def test_discharge_is_measured_while_there_is_a_queue():
    seen = np.arange(0, 60, .5)
    waiting = np.where(seen < 32, 9, 0)
    moments = [(float(t), 0) for t in np.arange(10, 32, .5)] + [(40.0, 0)]
    assert measure.discharge(moments, [(10, 50, True)], seen, waiting, 2) == [2.0]
    assert measure.discharge(moments, [(10, 18, True)], seen, waiting, 2) == []


def test_a_green_moves_as_many_vehicles_as_it_did_on_the_street():
    rng, seen = np.random.default_rng(1), np.arange(0, 80, .5)
    for rate in (.7, 1.4):
        counted, modelled = 0, 0
        for start in 20 + rng.uniform(size=60):
            moments = [(float(t), 0) for t in np.arange(start, start + 30, 1 / rate)]
            window = [(moments[0][0], moments[-1][0], True)]
            assert measure.discharge(moments, window, seen, np.full(160, 30), 2) == pytest.approx([rate])
            model = site(flow={**site()["flow"], "O1": rate}, room=dict.fromkeys(ORDER, 99))
            green = [pair[:2] for pair in measure.useful(window, moments, 80)]
            counted += len(moments)
            modelled += len(Ring(model).run(always(O1=green), {"1": [(0, "2")] * 60}, 80)["crossings"]["O1"])
        assert modelled / counted == pytest.approx(1, abs=.015)


def test_ring_discharge_needs_enough_vehicles_behind_the_line():
    moments, stock = [(float(t), 0) for t in np.arange(20, 40, .8)], np.full(60, 20)
    assert measure.ring_discharge(moments, [19.5], stock, 18) == pytest.approx([1.25])
    assert measure.ring_discharge(moments, [19.5], stock, 25) == []


def test_ring_edges_find_when_the_ring_stops_and_starts():
    ring = [(float(t), 0) for t in np.arange(0, 180, .5) if not (33 <= t % 90 < 58)]
    assert measure.ring_edges(ring, [(30, 60, True), (120, 150, True)]) == (-2, 3)
    assert measure.ring_edges(ring, []) == (0, 0)
