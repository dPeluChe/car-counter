import json

import pytest

from carcounter import street_marks
from carcounter.annotation_store import empty_vehicle, save_annotations
from carcounter.count_comparison import Comparison
from tests.test_street_marks import marks


def _row(key, entry, y, group="ligeros", destination="Calle 2"):
    return {**empty_vehicle(key), "access": "Poniente", "group": group, "entry_frame": entry,
            "destination": destination, "exit_frame": entry + 40, "end_frame": entry + 40,
            "control_points": [{"frame": entry, "x": 100, "y": y}, {"frame": entry + 40, "x": 300, "y": y}]}


def _journey(number, entry, *, exit_to="Calle 2", start=False, reason="exit_registered"):
    end = entry + (40 if exit_to else 20)
    return {"journey_number": number, "track_id": 10 + number, "access": "Poniente", "group": "ligeros",
            "class": "car", "admission_frame": entry, "present_at_start": start, "exit_destination": exit_to,
            "exit_frame": end if exit_to else None, "analysis_end_frame": end, "end_reason": reason}


def _seen(number, entry, y, frames=41):
    return [{"frame": entry + step, "track_id": 10 + number, "journey_number": number, "x": 100 + 5 * step,
             "y": y, "group": "ligeros"} for step in range(frames)]


@pytest.fixture
def comparison(tmp_path):
    path = tmp_path / "pasada.csv"
    save_annotations(path, [_row("H1", 10, 100), _row("H2", 30, 130), _row("H3", 60, 160), _row("H4", 90, 190),
                            _row("H5", 120, 100, group="pesados")])
    journeys = [_journey(1, 11, start=True), _journey(2, 31, exit_to="Calle 1"),
                _journey(3, 60, exit_to="", reason="track_lost"), _journey(4, 200)]
    package = {"selection": {"access": "Poniente", "group": "ligeros"}, "journeys": journeys,
               "run": {"processed_frames": 300,
                       "config_snapshot": street_marks.marks_to_config(marks(), {}, 640)}}
    rows = _seen(1, 10, 100) + _seen(2, 30, 130) + _seen(3, 60, 160, 21) + _seen(4, 200, 220)
    return Comparison(path, package, rows)


def test_each_vehicle_gets_its_result(comparison):
    state = comparison.state()
    results = {case["id"]: case["result"] for case in state["cases"]}
    assert results == {"H1": "coincide", "H2": "otra_salida", "H3": "rastro_perdido", "H4": "no_contado",
                       "H5": "aparte", "S4": "de_mas"}
    assert (state["totals"]["human"], state["totals"]["system"]) == (4, 4)
    assert state["cases"][0]["id"] == "H2" and state["cases"][-1]["id"] == "H5"


def test_vehicle_past_the_line_at_the_start_stays_apart(comparison):
    comparison.package["journeys"][3].update(admission_frame=1, present_at_start=True)
    assert {case["id"]: case["result"] for case in comparison.state()["cases"]}["S4"] == "aparte"


def test_corrections_live_outside_the_pass(comparison, tmp_path):
    before = (tmp_path / "pasada.csv").read_bytes()
    state = comparison.note({"id": "H4", "group": "dos_ruedas"})
    assert state["totals"]["no_contado"] == 0 and state["totals"]["human"] == 3
    comparison.note({"id": "H3", "verdict": "humano"})
    assert (tmp_path / "pasada.csv").read_bytes() == before
    saved = json.loads(comparison.path.read_text(encoding="utf-8"))
    assert saved["H4"]["original_group"] == "ligeros" and saved["H3"]["verdict"] == "humano"
    for wrong in ({"id": "H9", "verdict": "humano"}, {"id": "H1", "verdict": "x"}, {"id": "S4", "group": "pesados"}):
        with pytest.raises(ValueError):
            comparison.note(wrong)


def test_all_types_are_compared_together_with_their_own_reason(comparison):
    comparison.package["selection"]["group"] = "all"
    comparison.package["journeys"].append({**_journey(5, 121), "group": "ligeros"})
    comparison.observations += _seen(5, 120, 100)
    cases = {case["id"]: case for case in comparison.state()["cases"]}
    assert cases["H5"]["result"] == "coincide" and cases["H5"]["reason"] is None
    assert (cases["H5"]["group"], cases["H5"]["system_group"]) == ("pesados", "ligeros")


def test_apart_cases_say_why(comparison):
    comparison.rows[0]["borderline"] = True
    comparison.package["journeys"][3].update(admission_frame=1, present_at_start=True)
    reasons = {case["id"]: case["reason"] for case in comparison.state()["cases"] if case["result"] == "aparte"}
    assert reasons["H5"] == "otro_tipo" and reasons["H1"] == "limitrofe" and reasons["S4"] == "al_inicio"


def test_unsure_vehicle_without_entry_does_not_break_the_list(comparison):
    comparison.rows[0].update(indeterminate=True, entry_frame=None, notes="tapado")
    comparison.rows[1].update(indeterminate=True, notes="tapado")
    results = {case["id"]: case["result"] for case in comparison.state()["cases"]}
    assert results["H1"] == results["H2"] == "dudoso"
