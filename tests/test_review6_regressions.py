"""Regresiones de la validación del quinto review: lo que 5f565c4 aún aceptaba."""

import csv
import itertools
import json
from pathlib import Path

import pytest

from carcounter.evaluation_matching import assign_one_to_one
from carcounter.identity_apply import build_derived_rows, replay_recovered, updated_journeys
from scripts.evaluate_independent_minute import main as evaluate_main
from tests.test_identity_recovery import moving_track, profile_config
from tests.test_independent_evaluation import ref_row, write_reference
from tests.test_review4_regressions import (
    _criteria_status, _minute_like_package, _provenance_report, _valid_criteria)

LINK = {"journey_number": 1, "track_id": 10, "ended_track": 10, "candidate_track": 951,
        "applied": True, "decision": "accepted"}
OBSERVATION_FIELDS = ["run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
                      "x", "y", "x1", "y1", "x2", "y2", "class", "group",
                      "source_track_id", "base_track_id"]


def _write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=OBSERVATION_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            x1, y1, x2, y2 = (int(value) for value in row["bbox"])
            writer.writerow({**row, "run_id": "run-a", "x1": x1, "y1": y1, "x2": x2, "y2": y2})


def _journey(number, track, **extra):
    return {"journey_number": number, "track_id": track, "access": "Oeste", "group": "ligeros",
            "admission_frame": 1, "admission_source_frame": 101, "present_at_start": False,
            "status": "incomplete", "exit_destination": "", "exit_frame": "", **extra}


def _recovery_case(tmp_path, *, snapshot=True, alter_package=None, alter_rows=None):
    """Base con el recorrido 1 interrumpido y su variante derivada de verdad."""
    config = profile_config()
    rows = (moving_track(10, range(1, 31), 5, 50, journey=1)
            + moving_track(951, range(31, 61), 52, 95)
            + moving_track(20, range(1, 61), 5, 95, journey=2, y=30))
    for row in rows:
        row["bbox"] = tuple(int(value) for value in row["bbox"])
        row["group"] = "ligeros"
    _counter, events = replay_recovered(
        config, rows, [], frame_size=(120, 60), frame_offset=100)
    journeys = updated_journeys([_journey(1, 10), _journey(2, 20)], events, [], rows)
    base = {"journeys": journeys, "events": events, "totals": {"journeys": 2},
            "selection": {"admission_end_frame": 40, "followup_frames": 20},
            "run": {"run_id": "run-a", "source_fps": 30.0, "processed_frames": 60}}
    if snapshot:
        base["run"]["config_snapshot"] = config
    assert [event["journey_number"] for event in events] == [2]

    derived, _map = build_derived_rows(rows, [LINK])
    _counter, recovered = replay_recovered(
        config, derived, [LINK], frame_size=(120, 60), frame_offset=100)
    variant = json.loads(json.dumps({
        **base, "events": recovered,
        "journeys": updated_journeys(journeys, recovered, [LINK], derived)}))
    variant["run"]["derivation"] = {
        "parent_run_id": "run-a", "mode": "recovery", "settings": {}, "associations": [LINK]}
    variant["recovery"] = {"mode": "recovery", "settings": {}, "associations": [LINK],
                           "original_totals": base["totals"]}
    variant["totals"] = {
        "journeys": 2, "events": 2, "exit_counted": 2, "incomplete": 0}
    assert sorted(event["journey_number"] for event in recovered) == [1, 2]
    if alter_package:
        alter_package(variant)
    if alter_rows:
        alter_rows(derived)

    paths = {name: tmp_path / name for name in (
        "base.json", "base.csv", "variante.json", "variante.csv", "referencia.csv")}
    paths["base.json"].write_text(json.dumps(base), encoding="utf-8")
    paths["variante.json"].write_text(json.dumps(variant), encoding="utf-8")
    _write_rows(paths["base.csv"], rows)
    _write_rows(paths["variante.csv"], derived)
    write_reference(paths["referencia.csv"], [
        ref_row("H1", 5, destination="Este", exit_frame=58, cuadro_fin=60,
                puntos_control="10:19:20;20:34:20")])
    report = _provenance_report(
        tmp_path, paths["base.json"], paths["base.csv"], [LINK],
        recovery_package=paths["variante.json"], recovery_observations=paths["variante.csv"])
    code = evaluate_main([
        "--reference", str(paths["referencia.csv"]),
        "--base-package", str(paths["base.json"]), "--base-observations", str(paths["base.csv"]),
        "--recovery-package", str(paths["variante.json"]),
        "--recovery-observations", str(paths["variante.csv"]),
        "--recovery-report", str(report), "--output-dir", str(tmp_path / "eval")])
    target = tmp_path / "eval" / "evaluacion.json"
    return code, json.loads(target.read_text(encoding="utf-8")) if target.exists() else None


def test_authentic_variant_is_rederived(tmp_path):
    code, payload = _recovery_case(tmp_path)
    assert code == 0
    assert payload["recovery_rederivation"]["recalculada"] is True


def _set(number, **values):
    def alter(package):
        next(j for j in package["journeys"] if j["journey_number"] == number).update(values)
    return alter


def _linked_destination(package):
    _set(1, exit_destination="Norte")(package)
    next(e for e in package["events"] if e["journey_number"] == 1)["destination"] = "Norte"


def _duplicated_event(package):
    package["events"].append(dict(package["events"][0]))


def _orphan_event(package):
    package["events"].append(dict(package["events"][0], journey_number=7))


def _run_metadata(package):
    package["run"]["processed_frames"] = 10


@pytest.mark.parametrize("alter", [
    _set(2, group="pesados"), _set(2, access="Sur"), _set(2, present_at_start=True),
    _set(1, access="Sur"), _set(1, observations=1),
    _linked_destination, _duplicated_event, _orphan_event, _run_metadata])
def test_altered_variant_with_matching_hashes_is_rejected(tmp_path, alter, capsys):
    """Huellas recalculadas y enlace legítimo en el recorrido 1: solo el recálculo lo delata."""
    code, payload = _recovery_case(tmp_path, alter_package=alter)
    assert code == 2
    assert payload is None
    assert "error de procedencia" in capsys.readouterr().err


def test_altered_variant_positions_are_rejected(tmp_path, capsys):
    def shift(rows):
        next(row for row in rows if row["journey_number"] == 2)["x"] += 40
    code, payload = _recovery_case(tmp_path, alter_rows=shift)
    assert code == 2
    assert payload is None
    assert "error de procedencia" in capsys.readouterr().err


def test_variant_that_cannot_be_rederived_is_provisional(tmp_path):
    code, payload = _recovery_case(tmp_path, snapshot=False)
    assert code == 0
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("recalcular" in reason for reason in payload["resultado"]["razones"])


def test_profile_keys_outside_the_old_list_are_compared(tmp_path):
    import hashlib
    criteria = _valid_criteria()
    profile = json.loads(Path(criteria["perfil"]["archivo"]).read_text(encoding="utf-8"))
    profile["directions"] = {"Norte": [[0, 0], [0, 10]]}
    target = tmp_path / "perfil.json"
    target.write_text(json.dumps(profile), encoding="utf-8")
    criteria["perfil"] = {"archivo": str(target),
                          "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
    _status, error = _criteria_status(criteria, _minute_like_package())
    assert "directions" in error


@pytest.mark.parametrize("section,field", [
    ("run", "video_sha256"), ("run", "start_frame"), ("run", "processed_frames"),
    ("selection", "admission_end_frame"), ("selection", "followup_frames")])
def test_missing_run_metadata_blocks_verification(section, field):
    package = _minute_like_package()
    del package[section][field]
    status, error = _criteria_status(_valid_criteria(), package)
    assert error is None
    assert not status["verificado"]
    assert f"{section}.{field}" in status["incompleto"]


def _verdicts(costs, key_names, numbers):
    """Veredicto por vehículo físico, sin importar cómo se llamen claves y recorridos."""
    rows = [{"key": key, "borderline": False, "indeterminate": False} for key in key_names]
    scored = {key: [{"journey_number": numbers[j], "tier": tier, "within_cost": float(cost)}
                    for j, (tier, cost) in options.items()]
              for key, options in zip(key_names, costs)}
    assignment, _reverse, ambiguous, tied, undecided = assign_one_to_one(rows, scored)
    back = {number: j for j, number in enumerate(numbers)}
    return [
        ("empate", *sorted(back[number] for number in undecided[key])) if key in ambiguous | tied
        else (tuple(sorted(back[number] for number in undecided[key])), assignment[key]["tier"])
        if key in undecided
        else (back[assignment[key]["journey_number"]], assignment[key]["tier"])
        if key in assignment else "omitido"
        for key in key_names]


OK, BAD = "verificado", "fallido"


@pytest.mark.parametrize("costs", [
    # el perdedor del empate bajaba de nivel y salía como vehiculo_distinto
    [{0: (OK, 2)}, {0: (OK, 2), 1: (BAD, 0)}],
    # óptimos {A1,B2} y {B1,C2} con costes por pareja distintos: C salía omitido
    [{0: (OK, 1)}, {0: (OK, 0), 1: (OK, 1)}, {1: (OK, 2)}],
])
def test_tie_verdicts_do_not_depend_on_names(costs):
    results = [
        _verdicts(costs, keys, numbers)
        for keys in itertools.permutations("ABC"[:len(costs)])
        for numbers in itertools.permutations((1, 2))]
    assert all(result == results[0] for result in results)
    assert [verdict[0] for verdict in results[0]] == ["empate"] * len(costs)


@pytest.mark.parametrize("field,value,reason", [
    ("access", "", "acceso vacío"), ("exit_frame", 900, "fuera del tramo")])
def test_closure_reports_everything_the_import_rejects(tmp_path, field, value, reason):
    from carcounter.annotation_session import AnnotationSession
    session = AnnotationSession(tmp_path / "pasada.csv", total_frames=500, admission_end=200)
    vehicle = session.new_vehicle()
    vehicle.update(entry_frame=100, exit_frame=160, end_frame=900, destination="Norte",
                   control_points=[{"frame": 110, "x": 1, "y": 1}])
    if field == "access":
        vehicle["end_frame"] = 160
    vehicle[field] = value
    assert any(reason in text for text in session.pending_closure()[0]["reasons"])
